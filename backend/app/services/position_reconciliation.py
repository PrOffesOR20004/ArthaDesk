"""Authoritative Groww Read-Only Position, Holdings, Order-Book & Margin Reconciliation Service (v0.7.5).

Solves all confirmed v0.7.4.1 / v0.7.5 broker-sync defects:
1. Never overwrites verified DB holdings/positions when a Groww API call fails, times out,
   expires (401/403), or returns a malformed payload.
2. Cleanly distinguishes a genuine HTTP 200 empty positions list (`[]`) from an API failure.
3. Correctly parses `net_quantity` / `quantity` / `credit_quantity` / `debit_quantity`,
   supporting BUY (+qty), SHORT (-qty), partial fills, partial exits, reversals, and net-zero closed trades.
4. Correctly nets cross-exchange (BSE + NSE) intraday legs sharing the same ISIN + product + segment
   (e.g., BUY 1 DRREDDY on BSE + SELL 1 DRREDDY on NSE -> net_quantity=0 CLOSED, NOT 2 open positions!)
   and deduplicates Groww's repeated cross-exchange `realised_pnl` instead of double-counting it.
5. Enriches intraday positions with verified executed orders from GET /v1/order/list (strictly ignoring
   PENDING/OPEN/CANCELLED/REJECTED orders so unfilled orders are NEVER treated as positions) and computes
   deterministic Groww brokerage + Indian statutory charges for transparent gross vs estimated net P&L.
6. Retrieves verified available cash & margins via read-only GET /v1/margins/detail/user.
7. Tracks explicit reconciliation status: SYNCED | SYNCING | STALE | ERROR | RECONCILIATION REQUIRED.

SAFETY: Permanently read-only. Zero order-writing calls exist anywhere in this module.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from sqlalchemy.orm import Session

from app.config import IST, get_settings
from app.models.tables import (
    ActualGrowwHolding,
    ActualGrowwPosition,
    BrokerConnection,
    InstrumentMaster,
    ProviderHealthLog,
)
from app.providers.base import ProviderError
from app.providers.groww.client import GrowwAPIClient
from app.quant.costs import calculate_roundtrip_charges
from app.security import decrypt_secret

logger = logging.getLogger(__name__)

STALE_RECONCILIATION_SECONDS = 300  # 5 minutes during open market hours


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _dec(val: Any, default: Decimal = Decimal("0")) -> Decimal:
    if val is None or val == "":
        return default
    try:
        return Decimal(str(val))
    except (InvalidOperation, ValueError):
        return default


def _int(val: Any, default: int = 0) -> int:
    if val is None or val == "":
        return default
    try:
        return int(float(val))
    except (ValueError, TypeError):
        return default


def _parse_order_time(val: Any) -> datetime | None:
    if not val or not isinstance(val, str):
        return None
    cleaned = val.strip()
    for fmt in (
        "%Y-%m-%dT%H:%M:%S.%f",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%dT%H:%M:%S.%f%z",
    ):
        try:
            dt = datetime.strptime(cleaned, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=IST)
            return dt.astimezone(timezone.utc)
        except ValueError:
            continue
    return None


@dataclass
class ReconciledPosition:
    trading_symbol: str
    exchange: str
    exchanges: list[str]
    isin: str | None
    segment: str
    product: str
    buy_quantity: int
    sell_quantity: int
    net_quantity: int
    buy_avg_price: Decimal
    sell_avg_price: Decimal
    average_price: Decimal
    side: str  # BUY | SHORT | CLOSED
    status: str  # OPEN | CLOSED
    realised_pnl_gross: Decimal | None
    estimated_charges: Decimal
    realised_pnl_net_est: Decimal | None
    entry_time_ist: str | None = None
    exit_time_ist: str | None = None
    holding_duration_sec: int | None = None
    executed_order_ids: list[str] = field(default_factory=list)
    cross_exchange_netted: bool = False
    raw_legs_count: int = 1
    raw_legs: list[dict[str, Any]] = field(default_factory=list)


def validate_raw_position_row(raw: Any) -> tuple[bool, str | None]:
    if not isinstance(raw, dict):
        return False, "Position item is not a JSON object."
    sym = str(raw.get("trading_symbol") or raw.get("symbol") or "").strip()
    if not sym:
        return False, "Position item missing trading_symbol."
    has_qty_field = any(
        k in raw for k in ("net_quantity", "quantity", "credit_quantity", "debit_quantity", "buy_quantity", "sell_quantity")
    )
    if not has_qty_field:
        return False, f"Position {sym} missing quantity / net_quantity fields."
    return True, None


def validate_raw_holding_row(raw: Any) -> tuple[bool, str | None]:
    if not isinstance(raw, dict):
        return False, "Holding item is not a JSON object."
    sym = str(raw.get("trading_symbol") or raw.get("symbol") or "").strip()
    if not sym:
        return False, "Holding item missing trading_symbol."
    if "quantity" not in raw:
        return False, f"Holding {sym} missing quantity field."
    return True, None


def reconcile_raw_groww_positions(
    raw_positions: list[dict[str, Any]],
    raw_orders: list[dict[str, Any]] | None = None,
) -> tuple[list[ReconciledPosition], list[str]]:
    """Deterministically normalize and net Groww /v1/positions/user rows (including BSE+NSE cross-exchange netting).

    Rules:
    - Rejects malformed rows cleanly and surfaces validation warnings instead of crashing or dropping valid rows.
    - Groups legs by (ISIN or trading_symbol, segment, product) so a BUY on BSE and closing SELL on NSE
      for the SAME ISIN & MIS product net to `net_quantity = 0` (`CLOSED`) with deduplicated `realised_pnl`.
    - Keeps MIS and CNC strictly separate (different product key).
    - Keeps multiple symbols and short positions (negative `net_quantity`) intact.
    - Enriches entry/exit timestamps strictly from EXECUTED / FILLED orders (never OPEN/PENDING/CANCELLED).
    """
    warnings: list[str] = []
    if not isinstance(raw_positions, list):
        raise ValueError("raw_positions must be a list")

    # Index genuinely executed orders by (trading_symbol, product) for timestamp & fill enrichment
    executed_orders_by_key: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for o in raw_orders or []:
        if not isinstance(o, dict):
            continue
        status = str(o.get("order_status") or o.get("status") or "").upper().strip()
        filled_qty = _int(o.get("filled_quantity"), 0)
        # NEVER treat OPEN / PENDING / TRIGGER_PENDING / CANCELLED / REJECTED with 0 fills as a position!
        if status not in ("EXECUTED", "COMPLETE", "COMPLETED", "FILLED", "PARTIALLY_EXECUTED", "PARTIAL") and filled_qty <= 0:
            continue
        if filled_qty <= 0:
            continue
        osym = str(o.get("trading_symbol") or "").upper().strip()
        oprod = str(o.get("product") or "MIS").upper().strip()
        if osym:
            executed_orders_by_key[(osym, oprod)].append(o)

    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for idx, raw in enumerate(raw_positions):
        ok, err = validate_raw_position_row(raw)
        if not ok:
            warnings.append(f"Row {idx}: {err}")
            continue
        sym = str(raw.get("trading_symbol") or raw.get("symbol") or "").upper().strip()
        isin = str(raw.get("symbol_isin") or raw.get("isin") or "").upper().strip() or None
        seg = str(raw.get("segment") or "CASH").upper().strip()
        prod = str(raw.get("product") or "MIS").upper().strip()
        # Group by (ISIN or symbol, segment, product) so cross-exchange BSE+NSE MIS trades net accurately!
        group_key = (isin or sym, seg, prod)
        grouped[group_key].append(raw)

    reconciled: list[ReconciledPosition] = []
    for (_key_id, seg, prod), legs in grouped.items():
        # Prefer NSE trading symbol when multiple legs exist; otherwise first leg's symbol
        nse_leg = next((l for l in legs if str(l.get("exchange") or "").upper() == "NSE"), None)
        primary = nse_leg or legs[0]
        sym = str(primary.get("trading_symbol") or primary.get("symbol")).upper().strip()
        isin = str(primary.get("symbol_isin") or primary.get("isin") or "").upper().strip() or None
        exchanges = sorted({str(l.get("exchange") or "NSE").upper().strip() for l in legs})
        cross_exchange = len(exchanges) > 1
        exchange_label = "/".join(exchanges) if cross_exchange else exchanges[0]

        total_buy_qty = 0
        total_buy_val = Decimal("0")
        total_sell_qty = 0
        total_sell_val = Decimal("0")
        total_net_qty = 0
        leg_realised_vals: list[Decimal] = []
        leg_net_prices: list[tuple[int, Decimal]] = []

        for leg in legs:
            # Groww schema uses credit_quantity = BUY qty, debit_quantity = SELL qty (plus carry_forward_*)
            cq = _int(leg.get("credit_quantity") if "credit_quantity" in leg else leg.get("buy_quantity"), 0)
            cp = _dec(leg.get("credit_price") if "credit_price" in leg else leg.get("buy_price"), Decimal("0"))
            dq = _int(leg.get("debit_quantity") if "debit_quantity" in leg else leg.get("sell_quantity"), 0)
            dp = _dec(leg.get("debit_price") if "debit_price" in leg else leg.get("sell_price"), Decimal("0"))
            cf_cq = _int(leg.get("carry_forward_credit_quantity"), 0)
            cf_cp = _dec(leg.get("carry_forward_credit_price"), Decimal("0"))
            cf_dq = _int(leg.get("carry_forward_debit_quantity"), 0)
            cf_dp = _dec(leg.get("carry_forward_debit_price"), Decimal("0"))

            buy_q = cq + cf_cq
            sell_q = dq + cf_dq
            if "net_quantity" in leg and leg.get("net_quantity") is not None:
                leg_net = _int(leg.get("net_quantity"), 0)
            elif "quantity" in leg and leg.get("quantity") is not None:
                leg_net = _int(leg.get("quantity"), 0)
            else:
                leg_net = buy_q - sell_q

            # Fallback if a mock/alternate payload sets only quantity + average_price without credit/debit breakdown
            if buy_q == 0 and sell_q == 0 and leg_net != 0:
                fallback_px = _dec(leg.get("net_price") or leg.get("average_price"), Decimal("0"))
                if leg_net > 0:
                    buy_q = leg_net
                    cp = fallback_px
                else:
                    sell_q = abs(leg_net)
                    dp = fallback_px

            total_buy_qty += buy_q
            total_buy_val += Decimal(cq) * cp + Decimal(cf_cq) * cf_cp
            if cq == 0 and cf_cq == 0 and buy_q > 0:
                total_buy_val += Decimal(buy_q) * cp

            total_sell_qty += sell_q
            total_sell_val += Decimal(dq) * dp + Decimal(cf_dq) * cf_dp
            if dq == 0 and cf_dq == 0 and sell_q > 0:
                total_sell_val += Decimal(sell_q) * dp

            total_net_qty += leg_net
            lp = _dec(leg.get("net_price") or leg.get("average_price"), Decimal("0"))
            if lp > 0:
                leg_net_prices.append((max(1, abs(leg_net)), lp))
            if leg.get("realised_pnl") is not None:
                leg_realised_vals.append(_dec(leg.get("realised_pnl"), Decimal("0")))

        buy_avg = _q2(total_buy_val / Decimal(total_buy_qty)) if total_buy_qty > 0 else Decimal("0.00")
        sell_avg = _q2(total_sell_val / Decimal(total_sell_qty)) if total_sell_qty > 0 else Decimal("0.00")

        if total_net_qty > 0:
            side = "BUY"
            status = "OPEN"
            avg_price = buy_avg if buy_avg > 0 else (leg_net_prices[0][1] if leg_net_prices else Decimal("0.00"))
        elif total_net_qty < 0:
            side = "SHORT"
            status = "OPEN"
            avg_price = sell_avg if sell_avg > 0 else (leg_net_prices[0][1] if leg_net_prices else Decimal("0.00"))
        else:
            side = "CLOSED"
            status = "CLOSED"
            avg_price = buy_avg if buy_avg > 0 else (sell_avg if sell_avg > 0 else Decimal("0.00"))

        # Authoritative gross realised P&L calculation (eliminates Groww's BSE+NSE duplicate realised_pnl!)
        matched_qty = min(total_buy_qty, total_sell_qty)
        computed_realised = (
            _q2((sell_avg - buy_avg) * Decimal(matched_qty))
            if (matched_qty > 0 and buy_avg > 0 and sell_avg > 0)
            else None
        )
        if not leg_realised_vals:
            realised_gross = computed_realised
        elif cross_exchange and len(leg_realised_vals) >= 2:
            # Groww repeats the SAME net realised_pnl on both BSE & NSE legs (e.g. -3.2 on BSE and -3.2 on NSE).
            # Check whether a single leg's value matches computed_realised (or all legs carry identical value).
            unique_vals = {_q2(v) for v in leg_realised_vals}
            if len(unique_vals) == 1 and (
                computed_realised is None or abs(next(iter(unique_vals)) - computed_realised) <= Decimal("0.50")
            ):
                realised_gross = next(iter(unique_vals))
            elif computed_realised is not None:
                realised_gross = computed_realised
            else:
                realised_gross = _q2(sum(leg_realised_vals, Decimal("0")))
        else:
            realised_gross = _q2(sum(leg_realised_vals, Decimal("0")))

        # Estimate realistic Groww + NSE/BSE statutory charges for matched closed quantity
        est_charges = Decimal("0.00")
        if matched_qty > 0 and buy_avg > 0 and sell_avg > 0:
            cost_prod = "INTRADAY" if prod == "MIS" else "DELIVERY"
            ch = calculate_roundtrip_charges(
                entry_price=buy_avg,
                exit_price=sell_avg,
                quantity=matched_qty,
                direction="BUY",
                product=cost_prod,
            )
            est_charges = _q2(ch.total_charges)

        realised_net_est = _q2(realised_gross - est_charges) if realised_gross is not None else None

        # Enrich entry & exit timestamps from verified executed Groww orders
        sym_orders = executed_orders_by_key.get((sym, prod), [])
        order_times: list[tuple[datetime, dict[str, Any]]] = []
        for o in sym_orders:
            dt = _parse_order_time(o.get("exchange_time") or o.get("created_at"))
            if dt is not None:
                order_times.append((dt, o))
        order_times.sort(key=lambda pair: pair[0])

        entry_dt = order_times[0][0] if order_times else None
        exit_dt = order_times[-1][0] if (status == "CLOSED" and len(order_times) >= 2) else None
        holding_sec = int((exit_dt - entry_dt).total_seconds()) if (entry_dt and exit_dt and exit_dt >= entry_dt) else None
        order_ids = [str(o.get("groww_order_id")) for _dt, o in order_times if o.get("groww_order_id")]

        reconciled.append(
            ReconciledPosition(
                trading_symbol=sym,
                exchange=exchange_label,
                exchanges=exchanges,
                isin=isin,
                segment=seg,
                product=prod,
                buy_quantity=total_buy_qty,
                sell_quantity=total_sell_qty,
                net_quantity=total_net_qty,
                buy_avg_price=buy_avg,
                sell_avg_price=sell_avg,
                average_price=_q2(avg_price),
                side=side,
                status=status,
                realised_pnl_gross=realised_gross,
                estimated_charges=est_charges,
                realised_pnl_net_est=realised_net_est,
                entry_time_ist=entry_dt.astimezone(IST).isoformat() if entry_dt else None,
                exit_time_ist=exit_dt.astimezone(IST).isoformat() if exit_dt else None,
                holding_duration_sec=holding_sec,
                executed_order_ids=order_ids,
                cross_exchange_netted=cross_exchange,
                raw_legs_count=len(legs),
                raw_legs=legs,
            )
        )

    reconciled.sort(key=lambda r: (0 if r.status == "OPEN" else 1, r.trading_symbol, r.product))
    return reconciled, warnings


class PositionReconciliationTracker:
    """In-memory state tracker for broker reconciliation health, margins, orders, and position diffs."""

    def __init__(self) -> None:
        self.status: str = "STALE"  # SYNCED | SYNCING | STALE | ERROR | RECONCILIATION REQUIRED
        self.last_sync_at: datetime | None = None
        self.last_attempt_at: datetime | None = None
        self.last_error: str | None = None
        self.last_error_category: str | None = None
        self.last_reconciled_positions: list[ReconciledPosition] = []
        self.last_orders: list[dict[str, Any]] = []
        self.last_margins: dict[str, Any] | None = None
        self.last_warnings: list[str] = []
        self.last_diff_events: list[dict[str, Any]] = []

    def compute_status(self, db_last_sync_at: datetime | None = None) -> str:
        if self.status == "SYNCING":
            return "SYNCING"
        if self.status in ("ERROR", "RECONCILIATION REQUIRED"):
            return self.status
        ref = self.last_sync_at or db_last_sync_at
        if ref is None:
            return "STALE"
        ref_utc = ref.replace(tzinfo=timezone.utc) if ref.tzinfo is None else ref.astimezone(timezone.utc)
        age = (datetime.now(timezone.utc) - ref_utc).total_seconds()
        if age > STALE_RECONCILIATION_SECONDS:
            return "STALE"
        return "SYNCED"

    def snapshot(self, db: Session | None = None) -> dict[str, Any]:
        db_sync: datetime | None = None
        if db is not None:
            conn = db.query(BrokerConnection).filter_by(provider="groww").first()
            db_sync = conn.last_portfolio_sync_at if conn else None
        effective_status = self.compute_status(db_sync)
        ref_sync = self.last_sync_at or db_sync
        margins_out = None
        if self.last_margins:
            margins_out = {
                "clear_cash": str(self.last_margins["clear_cash"]) if self.last_margins.get("clear_cash") is not None else None,
                "net_margin_used": str(self.last_margins["net_margin_used"]) if self.last_margins.get("net_margin_used") is not None else None,
                "cnc_balance_available": str(self.last_margins["cnc_balance_available"]) if self.last_margins.get("cnc_balance_available") is not None else None,
                "mis_balance_available": str(self.last_margins["mis_balance_available"]) if self.last_margins.get("mis_balance_available") is not None else None,
                "retrieved_at": self.last_margins.get("retrieved_at"),
                "source": "groww_margins_api_readonly",
            }
        return {
            "reconciliation_status": effective_status,
            "last_sync_at": ref_sync.isoformat() if ref_sync else None,
            "last_attempt_at": self.last_attempt_at.isoformat() if self.last_attempt_at else None,
            "last_error": self.last_error,
            "last_error_category": self.last_error_category,
            "warnings": list(self.last_warnings),
            "recent_diff_events": list(self.last_diff_events),
            "margins": margins_out,
            "reconciled_positions": [
                {
                    "trading_symbol": rp.trading_symbol,
                    "exchange": rp.exchange,
                    "exchanges": rp.exchanges,
                    "isin": rp.isin,
                    "segment": rp.segment,
                    "product": rp.product,
                    "buy_quantity": rp.buy_quantity,
                    "sell_quantity": rp.sell_quantity,
                    "net_quantity": rp.net_quantity,
                    "buy_avg_price": str(rp.buy_avg_price),
                    "sell_avg_price": str(rp.sell_avg_price),
                    "average_price": str(rp.average_price),
                    "side": rp.side,
                    "status": rp.status,
                    "realised_pnl_gross": str(rp.realised_pnl_gross) if rp.realised_pnl_gross is not None else None,
                    "estimated_charges": str(rp.estimated_charges),
                    "realised_pnl_net_est": str(rp.realised_pnl_net_est) if rp.realised_pnl_net_est is not None else None,
                    "entry_time_ist": rp.entry_time_ist,
                    "exit_time_ist": rp.exit_time_ist,
                    "holding_duration_sec": rp.holding_duration_sec,
                    "executed_order_ids": rp.executed_order_ids,
                    "cross_exchange_netted": rp.cross_exchange_netted,
                    "raw_legs_count": rp.raw_legs_count,
                }
                for rp in self.last_reconciled_positions
            ],
            "today_executed_orders_count": sum(
                1 for o in self.last_orders if _int(o.get("filled_quantity"), 0) > 0
            ),
            "today_orders_total": len(self.last_orders),
        }


position_reconciliation_tracker = PositionReconciliationTracker()


async def sync_and_reconcile_groww_portfolio(
    db: Session,
    *,
    client: GrowwAPIClient | None = None,
) -> dict[str, Any]:
    """Authoritative, non-destructive Groww holdings + positions + orders + margins sync & reconciliation."""
    conn = db.query(BrokerConnection).filter_by(provider="groww").first()
    if not conn:
        conn = BrokerConnection(provider="groww", status="DISCONNECTED")
        db.add(conn)
        db.flush()

    position_reconciliation_tracker.status = "SYNCING"
    position_reconciliation_tracker.last_attempt_at = datetime.now(timezone.utc)

    if client is None:
        token = decrypt_secret(conn.encrypted_access_token) or (get_settings().groww_access_token or "").strip()
        if not token:
            err_msg = "Groww API is not connected. Configure your Groww token in Groww Connection (/groww-connection) first."
            position_reconciliation_tracker.status = "ERROR"
            position_reconciliation_tracker.last_error = err_msg
            position_reconciliation_tracker.last_error_category = "CREDENTIALS_MISSING"
            raise ProviderError(
                code="CREDENTIALS_MISSING",
                message=err_msg,
                http_status=401,
                category="CREDENTIALS_MISSING",
            )
        client = GrowwAPIClient(access_token=token)

    try:
        raw_holdings = await client.get_holdings()
        raw_positions = await client.get_positions(segment="CASH")
    except ProviderError as exc:
        # CRITICAL SAFETY RULE: NEVER delete or overwrite existing DB holdings/positions on broker error!
        conn.last_error = exc.message
        diag = dict(conn.diagnostics or {})
        diag["last_error_category"] = exc.category
        conn.diagnostics = diag
        position_reconciliation_tracker.status = (
            "RECONCILIATION REQUIRED" if exc.category == "INVALID_OR_EXPIRED_TOKEN" else "ERROR"
        )
        position_reconciliation_tracker.last_error = exc.message
        position_reconciliation_tracker.last_error_category = exc.category
        db.add(
            ProviderHealthLog(
                provider="groww",
                component="portfolio_reconciliation",
                status="DOWN",
                message=f"[{exc.category}] {exc.message} (existing verified snapshot preserved)",
            )
        )
        db.commit()
        raise

    # Best-effort read-only orders & margins enrichment (non-fatal if unentitled on free plans)
    raw_orders: list[dict[str, Any]] = []
    try:
        raw_orders = await client.get_order_list(segment="CASH", page=0, page_size=100)
    except ProviderError as exc:
        logger.info("Groww order_list optional enrichment unavailable: %s", exc.message)

    margins: dict[str, Any] | None = None
    try:
        margins = await client.get_margins()
    except ProviderError as exc:
        logger.info("Groww margins optional enrichment unavailable: %s", exc.message)

    # Validate holdings before touching DB
    valid_holdings: list[dict[str, Any]] = []
    warnings: list[str] = []
    for idx, h in enumerate(raw_holdings):
        ok, err = validate_raw_holding_row(h)
        if not ok:
            warnings.append(f"Holding {idx}: {err}")
            continue
        valid_holdings.append(h)

    if raw_holdings and not valid_holdings:
        err_msg = f"All {len(raw_holdings)} holding rows failed validation — preserving previous verified snapshot."
        position_reconciliation_tracker.status = "RECONCILIATION REQUIRED"
        position_reconciliation_tracker.last_error = err_msg
        position_reconciliation_tracker.last_warnings = warnings
        raise ProviderError("MALFORMED_HOLDINGS_RESPONSE", err_msg, http_status=502, category="PROVIDER_OUTAGE")

    reconciled_positions, pos_warnings = reconcile_raw_groww_positions(raw_positions, raw_orders)
    warnings.extend(pos_warnings)
    if raw_positions and not reconciled_positions:
        err_msg = f"All {len(raw_positions)} position rows failed validation — preserving previous verified snapshot."
        position_reconciliation_tracker.status = "RECONCILIATION REQUIRED"
        position_reconciliation_tracker.last_error = err_msg
        position_reconciliation_tracker.last_warnings = warnings
        raise ProviderError("MALFORMED_POSITIONS_RESPONSE", err_msg, http_status=502, category="PROVIDER_OUTAGE")

    now = datetime.now(timezone.utc)

    # Compute diff against previous DB positions BEFORE replacing snapshot (for position surveillance alerts!)
    prev_positions_by_key: dict[tuple[str, str], ActualGrowwPosition] = {
        (p.trading_symbol.upper(), p.product.upper()): p
        for p in db.query(ActualGrowwPosition).all()
    }
    diff_events: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()
    for rp in reconciled_positions:
        key = (rp.trading_symbol.upper(), rp.product.upper())
        seen_keys.add(key)
        prev = prev_positions_by_key.get(key)
        prev_qty = prev.quantity if prev else 0
        if prev is None and rp.net_quantity != 0:
            diff_events.append({
                "event": "NEW_POSITION_DETECTED",
                "symbol": rp.trading_symbol,
                "product": rp.product,
                "previous_qty": 0,
                "new_qty": rp.net_quantity,
                "side": rp.side,
                "average_price": str(rp.average_price),
                "detected_at": now.isoformat(),
            })
        elif prev is not None and prev_qty != rp.net_quantity:
            evt_type = (
                "POSITION_CLOSED_AT_BROKER"
                if (prev_qty != 0 and rp.net_quantity == 0)
                else ("POSITION_REVERSED" if (prev_qty * rp.net_quantity < 0) else "QUANTITY_CHANGED")
            )
            diff_events.append({
                "event": evt_type,
                "symbol": rp.trading_symbol,
                "product": rp.product,
                "previous_qty": prev_qty,
                "new_qty": rp.net_quantity,
                "side": rp.side,
                "average_price": str(rp.average_price),
                "realised_pnl_gross": str(rp.realised_pnl_gross) if rp.realised_pnl_gross is not None else None,
                "detected_at": now.isoformat(),
            })
    for key, prev in prev_positions_by_key.items():
        if key not in seen_keys and prev.quantity != 0:
            diff_events.append({
                "event": "POSITION_CLOSED_AT_BROKER",
                "symbol": prev.trading_symbol,
                "product": prev.product,
                "previous_qty": prev.quantity,
                "new_qty": 0,
                "side": "CLOSED",
                "detected_at": now.isoformat(),
            })

    # Preserve user-configured stops/targets/theses keyed by (symbol, product)
    existing_h_meta = {
        h.trading_symbol.upper(): (h.configured_stop_loss, h.configured_target, h.original_strategy, h.original_thesis)
        for h in db.query(ActualGrowwHolding).all()
    }
    existing_p_meta = {
        (p.trading_symbol.upper(), p.product.upper()): (
            p.configured_stop_loss,
            p.configured_target,
            p.original_strategy,
            p.original_thesis,
        )
        for p in prev_positions_by_key.values()
    }

    # Atomically replace verified snapshots inside the same SQL transaction
    db.query(ActualGrowwHolding).delete()
    db.query(ActualGrowwPosition).delete()

    for h in valid_holdings:
        sym = str(h.get("trading_symbol") or h.get("symbol")).upper().strip()
        sl, tgt, strat, thesis = existing_h_meta.get(sym, (None, None, None, None))
        db.add(
            ActualGrowwHolding(
                trading_symbol=sym,
                exchange=str(h.get("exchange") or "NSE").upper(),
                isin=h.get("isin"),
                quantity=_int(h.get("quantity"), 0),
                t1_quantity=_int(h.get("t1_quantity"), 0),
                average_price=_dec(h.get("average_price"), Decimal("0")),
                configured_stop_loss=sl,
                configured_target=tgt,
                original_strategy=strat,
                original_thesis=thesis,
                source="groww_readonly_sync",
                synced_at=now,
            )
        )

    for rp in reconciled_positions:
        sl, tgt, strat, thesis = existing_p_meta.get(
            (rp.trading_symbol.upper(), rp.product.upper()),
            (None, None, None, None),
        )
        db.add(
            ActualGrowwPosition(
                trading_symbol=rp.trading_symbol,
                exchange=rp.exchange,
                segment=rp.segment,
                product=rp.product,
                quantity=rp.net_quantity,
                average_price=rp.average_price,
                realised_pnl=rp.realised_pnl_gross,
                configured_stop_loss=sl,
                configured_target=tgt,
                original_strategy=strat,
                original_thesis=thesis,
                source="groww_readonly_sync",
                synced_at=now,
            )
        )

    open_cnt = sum(1 for rp in reconciled_positions if rp.status == "OPEN")
    closed_cnt = sum(1 for rp in reconciled_positions if rp.status == "CLOSED")

    conn.last_portfolio_sync_at = now
    conn.last_verified_at = now
    conn.entitlement_portfolio = True
    conn.status = "CONNECTED"
    conn.last_error = None
    diag = dict(conn.diagnostics or {})
    diag["last_auth_success_at"] = now.isoformat()
    diag["last_error_category"] = None
    diag["portfolio"] = f"OK ({len(valid_holdings)} holdings, {open_cnt} open / {closed_cnt} closed positions)"
    if margins:
        diag["margins"] = {
            "clear_cash": str(margins["clear_cash"]) if margins.get("clear_cash") is not None else None,
            "net_margin_used": str(margins["net_margin_used"]) if margins.get("net_margin_used") is not None else None,
            "cnc_balance_available": str(margins["cnc_balance_available"]) if margins.get("cnc_balance_available") is not None else None,
            "mis_balance_available": str(margins["mis_balance_available"]) if margins.get("mis_balance_available") is not None else None,
            "retrieved_at": margins.get("retrieved_at"),
        }
    conn.diagnostics = diag

    db.add(
        ProviderHealthLog(
            provider="groww",
            component="portfolio_reconciliation",
            status="HEALTHY",
            message=(
                f"Reconciled Groww portfolio: {len(valid_holdings)} holdings, "
                f"{open_cnt} open / {closed_cnt} closed positions "
                f"({len(raw_positions)} raw legs, {len(raw_orders)} daily orders)."
            ),
        )
    )
    db.commit()

    position_reconciliation_tracker.status = "RECONCILIATION REQUIRED" if warnings else "SYNCED"
    position_reconciliation_tracker.last_sync_at = now
    position_reconciliation_tracker.last_error = None
    position_reconciliation_tracker.last_error_category = None
    position_reconciliation_tracker.last_reconciled_positions = reconciled_positions
    position_reconciliation_tracker.last_orders = raw_orders
    position_reconciliation_tracker.last_margins = margins
    position_reconciliation_tracker.last_warnings = warnings
    position_reconciliation_tracker.last_diff_events = diff_events

    return {
        "reconciliation_status": position_reconciliation_tracker.status,
        "holdings_synced": len(valid_holdings),
        "positions_synced": len(reconciled_positions),
        "raw_position_legs": len(raw_positions),
        "open_intraday_positions": open_cnt,
        "closed_intraday_positions": closed_cnt,
        "today_orders_fetched": len(raw_orders),
        "margins_verified": margins is not None,
        "margins": diag.get("margins"),
        "diff_events": diff_events,
        "warnings": warnings,
        "synced_at": now.isoformat(),
        "domain_label": "ACTUAL_GROWW_READONLY",
    }
