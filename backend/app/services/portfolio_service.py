"""Actual Groww Portfolio (Read-Only), Indicative P&L, Holding Review, CSV Tradebook FIFO & Reconciliation (Parts 8–10)."""

from __future__ import annotations

import csv
import io
from collections import defaultdict, deque
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from sqlalchemy.orm import Session

from app.config import IST, get_settings
from app.models.tables import (
    ActualGrowwHolding,
    ActualGrowwPosition,
    BrokerConnection,
    InstrumentMaster,
    ManualActualTradeRecord,
    MarketObservation,
    OHLCVCandle,
    PaperAccount,
    PaperPosition,
    PaperTrade,
    ProviderHealthLog,
    UserSetting,
)
from app.providers.base import ProviderError
from app.providers.groww.client import GrowwAPIClient
from app.quant.accuracy_engine import evaluate_instrument_accuracy
from app.quant.data_quality import CandleBar
from app.quant.exit_intelligence import evaluate_exit_intelligence
from app.quant.indicators import compute_ema, compute_rsi
from app.security import decrypt_secret
from app.services.data_mode import CANDLE_SOURCES_BY_MODE, OBSERVATION_SOURCES_BY_MODE, get_active_data_mode


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _get_user_prefs(settings_row: UserSetting | None) -> dict[str, Any]:
    if not settings_row or not isinstance(settings_row.cost_config, dict):
        return {}
    prefs = settings_row.cost_config.get("preferences")
    return dict(prefs) if isinstance(prefs, dict) else {}


def _latest_obs_by_sources(db: Session, sources: tuple[str, ...]) -> dict[str, MarketObservation]:
    """Return exact latest MarketObservation per trading_symbol — zero LIMIT clipping across 4,165+ symbols."""
    from sqlalchemy import func

    if not sources:
        return {}
    subq = (
        db.query(
            MarketObservation.instrument_id,
            func.max(MarketObservation.id).label("max_id"),
        )
        .filter(MarketObservation.source.in_(sources))
        .group_by(MarketObservation.instrument_id)
        .subquery()
    )
    obs_by_sym: dict[str, MarketObservation] = {}
    for inst, obs in (
        db.query(InstrumentMaster, MarketObservation)
        .join(MarketObservation, MarketObservation.instrument_id == InstrumentMaster.id)
        .join(subq, MarketObservation.id == subq.c.max_id)
        .all()
    ):
        # Prefer NSE cash row if duplicate symbol exists on BSE
        sym = inst.trading_symbol.upper()
        if sym not in obs_by_sym or inst.exchange == "NSE":
            obs_by_sym[sym] = obs
    return obs_by_sym


def compute_tradebook_fifo_summary(db: Session) -> dict[str, Any]:
    """Compute FIFO realised P&L, remaining lots, and Groww reconciliation strictly from IMPORTED_TRADEBOOK_CSV rows."""
    rows = (
        db.query(ManualActualTradeRecord)
        .filter(ManualActualTradeRecord.provenance == "IMPORTED_TRADEBOOK_CSV")
        .order_by(ManualActualTradeRecord.entered_at.asc(), ManualActualTradeRecord.id.asc())
        .all()
    )
    if not rows:
        return {
            "accounting_method": "FIFO (First-In, First-Out)",
            "provenance": "IMPORTED_TRADEBOOK_CSV",
            "broker_api_transaction_history_supported": False,
            "transactions_count": 0,
            "total_realised_pnl": None,
            "total_charges": "0.00",
            "incomplete_history": False,
            "incomplete_symbols": [],
            "realised_by_symbol": [],
            "reconciliation": [],
            "note": (
                "Groww read-only API provides Holdings and Positions only (not historical tradebook transactions). "
                "Import your verified broker tradebook / contract-note CSV to compute FIFO realised P&L without inventing numbers."
            ),
        }

    lots: dict[str, deque[dict[str, Any]]] = defaultdict(deque)
    realised_by_sym: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    charges_by_sym: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    unmatched_sell_qty: dict[str, int] = defaultdict(int)
    corp_actions_count = 0
    total_charges = Decimal("0.00")

    for r in rows:
        sym = r.trading_symbol.upper()
        direction = (r.direction or "").upper()
        qty = int(r.quantity or 0)
        price = Decimal(str(r.entry_price or "0"))
        chg = Decimal(str(r.charges or "0"))
        total_charges += chg
        charges_by_sym[sym] += chg

        if direction == "BUY" and qty > 0:
            unit_cost = (price * Decimal(qty) + chg) / Decimal(qty)
            lots[sym].append({"qty": qty, "unit_cost": unit_cost, "date": r.entered_at.isoformat()})
        elif direction == "BONUS" and qty > 0:
            corp_actions_count += 1
            lots[sym].append({"qty": qty, "unit_cost": Decimal("0"), "date": r.entered_at.isoformat()})
        elif direction == "SPLIT" and price > 0:
            # price field stores split multiplier (e.g., 2.0 for 2:1 stock split)
            corp_actions_count += 1
            ratio = price
            for lot in lots[sym]:
                lot["qty"] = int((Decimal(lot["qty"]) * ratio).to_integral_value(rounding=ROUND_HALF_UP))
                lot["unit_cost"] = lot["unit_cost"] / ratio
        elif direction == "SELL" and qty > 0:
            remaining = qty
            sell_net_per_share = (price * Decimal(qty) - chg) / Decimal(qty)
            while remaining > 0 and lots[sym]:
                lot = lots[sym][0]
                matched = min(remaining, lot["qty"])
                pnl = (sell_net_per_share - lot["unit_cost"]) * Decimal(matched)
                realised_by_sym[sym] += pnl
                lot["qty"] -= matched
                remaining -= matched
                if lot["qty"] == 0:
                    lots[sym].popleft()
            if remaining > 0:
                unmatched_sell_qty[sym] += remaining

    groww_holdings = {h.trading_symbol.upper(): h for h in db.query(ActualGrowwHolding).all()}
    all_syms = sorted(set(lots.keys()) | set(realised_by_sym.keys()) | set(unmatched_sell_qty.keys()))

    symbol_rows: list[dict[str, Any]] = []
    reconciliation: list[dict[str, Any]] = []
    total_realised = Decimal("0.00")

    for sym in all_syms:
        rem_qty = sum(l["qty"] for l in lots[sym])
        rem_cost = sum(l["unit_cost"] * Decimal(l["qty"]) for l in lots[sym])
        avg_cost = _q2(rem_cost / Decimal(rem_qty)) if rem_qty > 0 else None
        realised = _q2(realised_by_sym[sym])
        total_realised += realised
        symbol_rows.append(
            {
                "symbol": sym,
                "realised_pnl": str(realised),
                "charges": str(_q2(charges_by_sym[sym])),
                "remaining_qty_fifo": rem_qty,
                "remaining_avg_cost_fifo": str(avg_cost) if avg_cost is not None else None,
                "unmatched_sell_qty": unmatched_sell_qty[sym],
                "incomplete_history": unmatched_sell_qty[sym] > 0,
            }
        )
        gh = groww_holdings.get(sym)
        if gh is not None or rem_qty > 0:
            broker_qty = gh.quantity if gh else 0
            broker_avg = _q2(gh.average_price) if gh else None
            qty_diff = rem_qty - broker_qty
            cost_diff = _q2(avg_cost - broker_avg) if (avg_cost is not None and broker_avg is not None) else None
            status = "MATCHED" if (qty_diff == 0 and unmatched_sell_qty[sym] == 0) else "DISCREPANCY"
            reconciliation.append(
                {
                    "symbol": sym,
                    "fifo_remaining_qty": rem_qty,
                    "groww_holding_qty": broker_qty,
                    "qty_diff": qty_diff,
                    "fifo_avg_cost": str(avg_cost) if avg_cost is not None else None,
                    "groww_avg_price": str(broker_avg) if broker_avg is not None else None,
                    "avg_cost_diff": str(cost_diff) if cost_diff is not None else None,
                    "status": status,
                }
            )

    incomplete_syms = sorted(s for s, q in unmatched_sell_qty.items() if q > 0)
    return {
        "accounting_method": "FIFO (First-In, First-Out)",
        "provenance": "IMPORTED_TRADEBOOK_CSV",
        "broker_api_transaction_history_supported": False,
        "transactions_count": len(rows),
        "corporate_actions_count": corp_actions_count,
        "total_realised_pnl": str(_q2(total_realised)),
        "total_charges": str(_q2(total_charges)),
        "incomplete_history": len(incomplete_syms) > 0,
        "incomplete_symbols": incomplete_syms,
        "realised_by_symbol": symbol_rows,
        "reconciliation": reconciliation,
        "note": (
            "FIFO realised P&L computed strictly from user-imported CSV tradebook records (stored separately from Groww API records). "
            + (
                f"Incomplete buy history detected for {', '.join(incomplete_syms)} — earlier buy transactions are missing."
                if incomplete_syms
                else "All sell quantities matched against prior buy lots."
            )
        ),
    }


def import_tradebook_csv(db: Session, csv_text: str) -> dict[str, Any]:
    """Validate, deduplicate, and persist broker CSV tradebook rows under IMPORTED_TRADEBOOK_CSV provenance."""
    cleaned = (csv_text or "").strip()
    if not cleaned:
        raise ValueError("CSV content is empty.")

    reader = csv.DictReader(io.StringIO(cleaned))
    if not reader.fieldnames:
        raise ValueError("CSV must contain a header row (e.g. date,symbol,exchange,action,quantity,price,charges,trade_id).")

    # Normalize existing imported keys to detect duplicates reliably
    existing_rows = (
        db.query(ManualActualTradeRecord)
        .filter(ManualActualTradeRecord.provenance == "IMPORTED_TRADEBOOK_CSV")
        .all()
    )
    existing_keys: set[tuple[str, ...]] = set()
    existing_trade_ids: set[str] = set()
    for r in existing_rows:
        if r.strategy_code and r.strategy_code.startswith("CSV_ID:"):
            existing_trade_ids.add(r.strategy_code)
        existing_keys.add(
            (
                r.trading_symbol.upper(),
                r.exchange.upper(),
                r.direction.upper(),
                str(r.quantity),
                str(_q2(r.entry_price)),
                r.entered_at.strftime("%Y-%m-%d"),
            )
        )

    imported_count = 0
    duplicates_skipped = 0
    validation_errors: list[dict[str, Any]] = []

    for row_num, raw_row in enumerate(reader, start=2):
        norm = {str(k).strip().lower(): (str(v).strip() if v is not None else "") for k, v in raw_row.items() if k is not None}
        if not any(norm.values()):
            continue

        sym = (norm.get("symbol") or norm.get("trading_symbol") or norm.get("scrip") or "").upper()
        exch = (norm.get("exchange") or "NSE").upper()
        action = (norm.get("action") or norm.get("side") or norm.get("type") or norm.get("trade_type") or "").upper()
        date_str = norm.get("date") or norm.get("trade_date") or norm.get("execution_date") or ""
        qty_str = norm.get("quantity") or norm.get("qty") or ""
        price_str = norm.get("price") or norm.get("rate") or norm.get("ratio") or "0"
        charges_str = norm.get("charges") or norm.get("brokerage_and_taxes") or "0"
        trade_id = norm.get("trade_id") or norm.get("order_id") or ""
        notes = norm.get("notes") or norm.get("remarks") or ""

        if not sym:
            validation_errors.append({"row": row_num, "error": "Missing symbol."})
            continue
        if action not in ("BUY", "SELL", "BONUS", "SPLIT"):
            validation_errors.append({"row": row_num, "symbol": sym, "error": f"Unsupported action '{action}' (expected BUY, SELL, BONUS, SPLIT)."})
            continue

        parsed_dt: datetime | None = None
        for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
            try:
                parsed_dt = datetime.strptime(date_str[:19], fmt).replace(tzinfo=timezone.utc)
                break
            except ValueError:
                continue
        if parsed_dt is None:
            try:
                parsed_dt = datetime.fromisoformat(date_str.replace("Z", "+00:00"))
                if parsed_dt.tzinfo is None:
                    parsed_dt = parsed_dt.replace(tzinfo=timezone.utc)
            except ValueError:
                validation_errors.append({"row": row_num, "symbol": sym, "error": f"Unparseable date '{date_str}'."})
                continue

        try:
            qty = int(Decimal(qty_str)) if qty_str else (1 if action == "SPLIT" else 0)
            price = Decimal(price_str)
            charges = Decimal(charges_str or "0")
        except (InvalidOperation, ValueError):
            validation_errors.append({"row": row_num, "symbol": sym, "error": "Invalid numeric quantity, price, or charges."})
            continue

        if action in ("BUY", "SELL") and (qty <= 0 or price <= 0):
            validation_errors.append({"row": row_num, "symbol": sym, "error": "BUY/SELL requires positive quantity and positive price."})
            continue
        if action == "BONUS" and qty <= 0:
            validation_errors.append({"row": row_num, "symbol": sym, "error": "BONUS requires positive share quantity."})
            continue
        if action == "SPLIT" and price <= 0:
            validation_errors.append({"row": row_num, "symbol": sym, "error": "SPLIT requires positive split ratio in price/ratio column (e.g. 2 for 2:1)."})
            continue
        if charges < 0:
            validation_errors.append({"row": row_num, "symbol": sym, "error": "Charges cannot be negative."})
            continue

        tid_tag = f"CSV_ID:{trade_id}" if trade_id else None
        dedup_key = (sym, exch, action, str(qty), str(_q2(price)), parsed_dt.strftime("%Y-%m-%d"))
        if (tid_tag and tid_tag in existing_trade_ids) or dedup_key in existing_keys:
            duplicates_skipped += 1
            continue

        if tid_tag:
            existing_trade_ids.add(tid_tag)
        existing_keys.add(dedup_key)

        db.add(
            ManualActualTradeRecord(
                trading_symbol=sym,
                exchange=exch,
                position_type="DELIVERY" if action in ("BUY", "SELL") else "CORPORATE_ACTION",
                direction=action,
                quantity=qty,
                entry_price=_q2(price),
                charges=_q2(charges),
                status="IMPORTED",
                strategy_code=tid_tag or "CSV_TRADEBOOK",
                thesis=notes or f"Imported {action} tradebook entry",
                provenance="IMPORTED_TRADEBOOK_CSV",
                entered_at=parsed_dt,
            )
        )
        imported_count += 1

    db.commit()
    fifo_summary = compute_tradebook_fifo_summary(db)
    return {
        "imported_count": imported_count,
        "duplicates_skipped": duplicates_skipped,
        "validation_errors_count": len(validation_errors),
        "validation_errors": validation_errors,
        "fifo_summary": fifo_summary,
    }


def evaluate_holding_review(db: Session) -> dict[str, Any]:
    """Part 9: Hold / Review / Reduce / Exit Intelligence Dashboard for actual Groww holdings.

    Classifications:
      - HOLD / THESIS INTACT
      - REVIEW — WEAKENING
      - REDUCE RISK — CONCENTRATION OR RISK ISSUE
      - EXIT REVIEW — THESIS INVALIDATED
      - INSUFFICIENT DATA

    Safety guarantee: NEVER recommends EXIT solely from delayed or stale data, and NEVER auto-executes!
    """
    settings_row = db.query(UserSetting).first()
    prefs = _get_user_prefs(settings_row)
    max_conc_pct = float(prefs.get("max_portfolio_concentration_pct") or 25.0)

    holdings = db.query(ActualGrowwHolding).order_by(ActualGrowwHolding.trading_symbol.asc()).all()
    if not holdings:
        return {
            "domain_label": "ACTUAL_GROWW_HOLDING_REVIEW",
            "max_concentration_threshold_pct": max_conc_pct,
            "holdings_count": 0,
            "summary_counts": {
                "HOLD / THESIS INTACT": 0,
                "REVIEW — WEAKENING": 0,
                "REDUCE RISK — CONCENTRATION OR RISK ISSUE": 0,
                "EXIT REVIEW — THESIS INVALIDATED": 0,
                "INSUFFICIENT DATA": 0,
            },
            "reviews": [],
            "safety_note": "No Groww holdings synced. Never executes broker orders automatically.",
        }

    active_mode = get_active_data_mode(db)
    conn = db.query(BrokerConnection).filter_by(provider="groww").first()
    groww_live_exclusive = (active_mode == "GROWW_LIVE") and bool(
        conn and conn.status == "CONNECTED" and conn.entitlement_live_data
    )
    groww_obs_map = _latest_obs_by_sources(db, OBSERVATION_SOURCES_BY_MODE["GROWW_LIVE"])
    # Strict v0.6.2 Section 7 rule: when GROWW_LIVE is verified & active, NEVER use Yahoo data for Groww portfolio review!
    demo_obs_map = (
        {}
        if groww_live_exclusive
        else _latest_obs_by_sources(db, OBSERVATION_SOURCES_BY_MODE["DEMO_FEED"])
    )
    inst_map = {
        i.trading_symbol: i
        for i in db.query(InstrumentMaster)
        .filter(
            InstrumentMaster.trading_symbol.in_([h.trading_symbol for h in holdings]),
            InstrumentMaster.segment == "CASH",
        )
        .all()
    }

    total_invested = sum((_q2(h.average_price * Decimal(h.quantity)) for h in holdings), Decimal("0.00"))
    summary_counts = {
        "HOLD / THESIS INTACT": 0,
        "REVIEW — WEAKENING": 0,
        "REDUCE RISK — CONCENTRATION OR RISK ISSUE": 0,
        "EXIT REVIEW — THESIS INVALIDATED": 0,
        "INSUFFICIENT DATA": 0,
    }
    reviews: list[dict[str, Any]] = []

    for h in holdings:
        invested = _q2(h.average_price * Decimal(h.quantity))
        weight_pct = round(float(invested / total_invested * Decimal("100")), 2) if total_invested > 0 else 0.0
        inst = inst_map.get(h.trading_symbol)

        # Strict isolation: when GROWW_LIVE is verified, use Groww observations/candles ONLY (zero Yahoo fallback!)
        g_obs = groww_obs_map.get(h.trading_symbol)
        d_obs = None if groww_live_exclusive else demo_obs_map.get(h.trading_symbol)
        obs = g_obs or d_obs
        is_live_verified = g_obs is not None
        price_mode = "GROWW_LIVE" if is_live_verified else ("DEMO_FEED" if d_obs is not None else "UNAVAILABLE")

        candle_sources = (
            CANDLE_SOURCES_BY_MODE["GROWW_LIVE"]
            if (groww_live_exclusive or is_live_verified)
            else CANDLE_SOURCES_BY_MODE["DEMO_FEED"]
        )
        bars: list[CandleBar] = []
        if inst is not None:
            c_rows = (
                db.query(OHLCVCandle)
                .filter(
                    OHLCVCandle.instrument_id == inst.id,
                    OHLCVCandle.interval.in_(("1d", "5m")),
                    OHLCVCandle.source.in_(candle_sources),
                )
                .order_by(OHLCVCandle.interval.asc(), OHLCVCandle.timestamp.desc())
                .limit(120)
                .all()
            )
            # Prefer daily bars for delivery holding review if >= 20 exist; else fallback to 5m
            daily_rows = [r for r in c_rows if r.interval == "1d"]
            chosen_rows = list(reversed(daily_rows)) if len(daily_rows) >= 15 else list(reversed([r for r in c_rows if r.interval == "5m"]))
            bars = [
                CandleBar(
                    timestamp=r.timestamp.replace(tzinfo=timezone.utc) if r.timestamp.tzinfo is None else r.timestamp,
                    open=float(r.open),
                    high=float(r.high),
                    low=float(r.low),
                    close=float(r.close),
                    volume=r.volume,
                    interval=r.interval,
                    is_complete=r.is_complete,
                    volume_source=r.volume_source,
                    source=r.source,
                    data_classification=r.data_classification,
                    quality_status=r.quality_status,
                )
                for r in chosen_rows
            ]

        accuracy = (
            evaluate_instrument_accuracy(
                inst,
                obs,
                bars,
                mode=price_mode if price_mode != "UNAVAILABLE" else "GROWW_LIVE",
                interval_minutes=1440 if (bars and bars[0].interval == "1d") else 5,
            )
            if inst is not None
            else {"quality_classification": "UNAVAILABLE", "reasons": ["Instrument metadata not found."]}
        )
        quality = accuracy["quality_classification"]

        closes = [b.close for b in bars]
        ema21 = compute_ema(closes, 21)[-1] if closes else None
        ema50 = compute_ema(closes, 50)[-1] if closes else None
        rsi14 = compute_rsi(closes, 14)[-1] if closes else None

        ref_price = float(obs.ltp) if obs is not None else (float(h.current_price) if h.current_price is not None else None)
        avg_price = float(h.average_price)
        stop_loss = float(h.configured_stop_loss) if h.configured_stop_loss is not None else None
        target_price = float(h.configured_target) if h.configured_target is not None else None

        reasons: list[str] = []
        risk_flags: list[str] = []
        weakening_signals = 0
        concentration_breached = weight_pct > max_conc_pct and len(holdings) >= 2
        if concentration_breached:
            risk_flags.append(
                f"Concentration {weight_pct:.1f}% exceeds configured limit {max_conc_pct:.1f}%."
            )
        elif weight_pct > 40.0:
            risk_flags.append(f"Single-holding weight is {weight_pct:.1f}% of invested Groww portfolio.")

        stop_breached = ref_price is not None and stop_loss is not None and ref_price <= stop_loss
        target_reached = ref_price is not None and target_price is not None and ref_price >= target_price

        if ref_price is not None and avg_price > 0:
            pnl_pct = round((ref_price - avg_price) / avg_price * 100.0, 2)
            reasons.append(
                f"Reference price ₹{ref_price:.2f} vs avg buy ₹{avg_price:.2f} ({pnl_pct:+.2f}%, {'LIVE Groww' if is_live_verified else 'DELAYED / INDICATIVE Yahoo Demo'})."
            )
            if pnl_pct <= -10.0:
                weakening_signals += 1
                risk_flags.append(f"Unrealised drawdown of {pnl_pct:.2f}% from average cost.")
        else:
            pnl_pct = None

        if ref_price is not None and ema50 is not None:
            if ref_price >= ema50:
                reasons.append(f"Trend intact: price ₹{ref_price:.2f} >= EMA50 ₹{ema50:.2f}.")
            else:
                weakening_signals += 1
                reasons.append(f"Trend weakening: price ₹{ref_price:.2f} below EMA50 ₹{ema50:.2f}.")
        if rsi14 is not None:
            if rsi14 < 40:
                weakening_signals += 1
                reasons.append(f"Momentum soft: RSI(14) = {rsi14:.1f} (< 40).")
            else:
                reasons.append(f"Momentum healthy: RSI(14) = {rsi14:.1f}.")
        if stop_breached:
            risk_flags.append(f"Reference price ₹{ref_price:.2f} is at/below configured stop-loss ₹{stop_loss:.2f}.")
        if target_reached:
            reasons.append(f"Reference price ₹{ref_price:.2f} reached configured target ₹{target_price:.2f} — consider partial profit review.")
        if not h.original_thesis:
            risk_flags.append("No original investment thesis recorded — add thesis & stop-loss for disciplined review.")

        # Determine 5-tier classification with strict delayed-data exit safeguard!
        delayed_exit_blocked = False
        if ref_price is None or quality in ("UNAVAILABLE", "INVALID"):
            classification = "INSUFFICIENT DATA"
            reasons.append("No verified Groww or valid demo market observation available for this holding.")
        elif stop_breached:
            if is_live_verified and quality == "VERIFIED":
                classification = "EXIT REVIEW — THESIS INVALIDATED"
                reasons.append("Verified live Groww price breached configured stop-loss invalidation level.")
            else:
                delayed_exit_blocked = True
                classification = "REDUCE RISK — CONCENTRATION OR RISK ISSUE" if concentration_breached else "REVIEW — WEAKENING"
                reasons.append(
                    "Delayed/non-live observation cannot trigger an EXIT recommendation — verify live NSE/BSE price on Groww before acting."
                )
        elif concentration_breached:
            classification = "REDUCE RISK — CONCENTRATION OR RISK ISSUE"
            reasons.append(f"Position size ({weight_pct:.1f}%) breaches max concentration threshold ({max_conc_pct:.1f}%).")
        elif weakening_signals >= 2 or quality == "STALE":
            classification = "REVIEW — WEAKENING"
            if quality == "STALE":
                reasons.append("Observation is STALE — review once fresh exchange data arrives.")
        else:
            classification = "HOLD / THESIS INTACT"
            reasons.append("No structural invalidation or concentration breach detected.")

        summary_counts[classification] += 1
        reviews.append(
            {
                "holding_id": h.id,
                "symbol": h.trading_symbol,
                "exchange": h.exchange,
                "sector": (inst.sector if inst and inst.sector else "Unclassified"),
                "quantity": h.quantity,
                "average_price": str(h.average_price),
                "invested_value": str(invested),
                "portfolio_weight_pct": weight_pct,
                "reference_price": ref_price,
                "price_source": obs.source if obs else "UNAVAILABLE",
                "price_classification": "LIVE" if is_live_verified else ("DELAYED / INDICATIVE" if d_obs else "UNAVAILABLE"),
                "observation_timestamp": (
                    obs.provider_timestamp.astimezone(IST).isoformat()
                    if (obs and obs.provider_timestamp)
                    else (obs.received_at.astimezone(IST).isoformat() if obs else None)
                ),
                "data_quality": quality,
                "classification": classification,
                "delayed_exit_blocked": delayed_exit_blocked,
                "pnl_pct_reference": pnl_pct,
                "configured_stop_loss": str(h.configured_stop_loss) if h.configured_stop_loss is not None else None,
                "configured_target": str(h.configured_target) if h.configured_target is not None else None,
                "original_thesis": h.original_thesis,
                "indicators": {
                    "ema21": round(ema21, 2) if ema21 is not None else None,
                    "ema50": round(ema50, 2) if ema50 is not None else None,
                    "rsi14": round(rsi14, 2) if rsi14 is not None else None,
                    "bars_used": len(bars),
                    "bar_interval": bars[0].interval if bars else None,
                },
                "material_events_status": "UNAVAILABLE (no verified exchange corporate-announcement feed connected)",
                "reasons": reasons,
                "risk_flags": risk_flags,
            }
        )

    return {
        "domain_label": "ACTUAL_GROWW_HOLDING_REVIEW",
        "max_concentration_threshold_pct": max_conc_pct,
        "holdings_count": len(reviews),
        "summary_counts": summary_counts,
        "reviews": reviews,
        "safety_note": (
            "Advisory review only — live broker execution is permanently disabled (LIVE_ORDER_EXECUTION_ENABLED=false). "
            "ArthaDesk never recommends an exit based solely on delayed or stale prices."
        ),
    }


async def sync_groww_portfolio_readonly(db: Session) -> dict[str, Any]:
    """Fetch read-only Holdings & Positions from Groww API and persist snapshots."""
    conn = db.query(BrokerConnection).filter_by(provider="groww").first()
    if not conn:
        conn = BrokerConnection(provider="groww", status="DISCONNECTED")
        db.add(conn)
        db.flush()

    token = decrypt_secret(conn.encrypted_access_token) or (get_settings().groww_access_token or "").strip()
    if not token:
        raise ProviderError(
            code="CREDENTIALS_MISSING",
            message="Groww API is not connected. Configure your Groww token in Groww API & Health (/groww-connection) or .env first.",
            http_status=401,
            category="CREDENTIALS_MISSING",
        )

    client = GrowwAPIClient(access_token=token)
    try:
        raw_holdings = await client.get_holdings()
        raw_positions = await client.get_positions(segment="CASH")
    except ProviderError as exc:
        conn.last_error = exc.message
        diag = dict(conn.diagnostics or {})
        diag["last_error_category"] = exc.category
        conn.diagnostics = diag
        db.add(
            ProviderHealthLog(
                provider="groww",
                component="portfolio",
                status="DOWN",
                message=f"[{exc.category}] {exc.message}",
            )
        )
        db.commit()
        raise
    now = datetime.now(timezone.utc)

    # Preserve user-configured stop/target/thesis per symbol before refreshing broker snapshot
    existing_h_meta = {
        h.trading_symbol: (h.configured_stop_loss, h.configured_target, h.original_strategy, h.original_thesis)
        for h in db.query(ActualGrowwHolding).all()
    }
    existing_p_meta = {
        p.trading_symbol: (p.configured_stop_loss, p.configured_target, p.original_strategy, p.original_thesis)
        for p in db.query(ActualGrowwPosition).all()
    }

    db.query(ActualGrowwHolding).delete()
    db.query(ActualGrowwPosition).delete()

    for h in raw_holdings:
        sym = str(h.get("trading_symbol") or "").upper()
        if not sym:
            continue
        sl, tgt, strat, thesis = existing_h_meta.get(sym, (None, None, None, None))
        db.add(
            ActualGrowwHolding(
                trading_symbol=sym,
                exchange=str(h.get("exchange") or "NSE").upper(),
                isin=h.get("isin"),
                quantity=int(h.get("quantity") or 0),
                t1_quantity=int(h.get("t1_quantity") or 0),
                average_price=Decimal(str(h.get("average_price") or "0")),
                configured_stop_loss=sl,
                configured_target=tgt,
                original_strategy=strat,
                original_thesis=thesis,
                source="groww_readonly_sync",
                synced_at=now,
            )
        )

    for p in raw_positions:
        sym = str(p.get("trading_symbol") or "").upper()
        if not sym:
            continue
        sl, tgt, strat, thesis = existing_p_meta.get(sym, (None, None, None, None))
        db.add(
            ActualGrowwPosition(
                trading_symbol=sym,
                exchange=str(p.get("exchange") or "NSE").upper(),
                segment=str(p.get("segment") or "CASH").upper(),
                product=str(p.get("product") or "MIS").upper(),
                quantity=int(p.get("quantity") or 0),
                average_price=Decimal(str(p.get("net_price") or p.get("average_price") or "0")),
                realised_pnl=Decimal(str(p["realised_pnl"])) if p.get("realised_pnl") is not None else None,
                configured_stop_loss=sl,
                configured_target=tgt,
                original_strategy=strat,
                original_thesis=thesis,
                source="groww_readonly_sync",
                synced_at=now,
            )
        )

    conn.last_portfolio_sync_at = now
    conn.last_verified_at = now
    conn.entitlement_portfolio = True
    conn.status = "CONNECTED"
    conn.last_error = None
    diag = dict(conn.diagnostics or {})
    diag["last_auth_success_at"] = now.isoformat()
    diag["last_error_category"] = None
    diag["portfolio"] = f"OK ({len(raw_holdings)} holdings, {len(raw_positions)} positions)"
    conn.diagnostics = diag
    db.add(
        ProviderHealthLog(
            provider="groww",
            component="portfolio",
            status="HEALTHY",
            message=f"Read-only Groww portfolio synced: {len(raw_holdings)} holdings, {len(raw_positions)} positions.",
        )
    )
    db.commit()
    return {
        "holdings_synced": len(raw_holdings),
        "positions_synced": len(raw_positions),
        "synced_at": now.isoformat(),
        "domain_label": "ACTUAL_GROWW_READONLY",
    }


def get_portfolio_dashboard(db: Session) -> dict[str, Any]:
    """Return actual Groww holdings, separate optional indicative (delayed) P&L, analytics, positions, manual records & FIFO tradebook."""
    settings_row = db.query(UserSetting).first()
    prefs = _get_user_prefs(settings_row)
    max_conc_pct = float(prefs.get("max_portfolio_concentration_pct") or 25.0)
    total_capital = (
        settings_row.total_trading_capital
        if (settings_row and settings_row.total_trading_capital is not None)
        else None
    )
    sq_time = settings_row.intraday_squareoff_time_ist if settings_row else "15:15"
    ist_hhmm = datetime.now(IST).strftime("%H:%M")

    active_mode = get_active_data_mode(db)
    conn = db.query(BrokerConnection).filter_by(provider="groww").first()
    groww_live_exclusive = (active_mode == "GROWW_LIVE") and bool(
        conn and conn.status == "CONNECTED" and conn.entitlement_live_data
    )
    # 1. Official Groww observations ONLY (strictly for actual broker valuation)
    groww_obs_by_sym = _latest_obs_by_sources(db, ("groww_rest_quote", "groww_ws_ltp", "groww_rest_ltp"))
    # 2. Strict v0.6.2 Section 7 rule: NEVER use Yahoo data for actual Groww portfolio valuation when GROWW_LIVE is verified!
    demo_obs_by_sym = {} if groww_live_exclusive else _latest_obs_by_sources(db, ("yahoo_finance_demo_quote",))

    all_holdings = db.query(ActualGrowwHolding).order_by(ActualGrowwHolding.trading_symbol.asc()).all()
    inst_by_sym = {
        i.trading_symbol: i
        for i in db.query(InstrumentMaster)
        .filter(
            InstrumentMaster.trading_symbol.in_([h.trading_symbol for h in all_holdings] or ["__NONE__"]),
            InstrumentMaster.segment == "CASH",
        )
        .all()
    }

    holdings_out: list[dict[str, Any]] = []
    total_invested = Decimal("0.00")
    total_current_verified = Decimal("0.00")
    has_all_verified_prices = True

    indicative_invested_covered = Decimal("0.00")
    indicative_current_total = Decimal("0.00")
    indicative_covered_count = 0
    sector_invested: dict[str, dict[str, Any]] = {}

    verified_perf: list[dict[str, Any]] = []
    indicative_perf: list[dict[str, Any]] = []

    for h in all_holdings:
        inst = inst_by_sym.get(h.trading_symbol)
        sector = (inst.sector if (inst and inst.sector) else "Unclassified")
        obs = groww_obs_by_sym.get(h.trading_symbol)
        d_obs = demo_obs_by_sym.get(h.trading_symbol)

        curr_p = obs.ltp if obs else h.current_price
        invested = _q2(h.average_price * Decimal(h.quantity))
        total_invested += invested

        if sector not in sector_invested:
            sector_invested[sector] = {"sector": sector, "invested": Decimal("0.00"), "holdings_count": 0}
        sector_invested[sector]["invested"] += invested
        sector_invested[sector]["holdings_count"] += 1

        if curr_p is not None:
            curr_val = _q2(curr_p * Decimal(h.quantity))
            total_current_verified += curr_val
            unr = _q2(curr_val - invested)
            unr_pct = round(float(unr / invested * Decimal("100")), 2) if invested > 0 else 0.0
            verified_perf.append({"symbol": h.trading_symbol, "pnl": float(unr), "pnl_pct": unr_pct})
        else:
            has_all_verified_prices = False
            curr_val = unr = None
            unr_pct = None

        # Separate optional indicative delayed P&L (NEVER overwrites Groww fields!)
        ind_p = d_obs.ltp if d_obs is not None else None
        if ind_p is not None:
            ind_val = _q2(ind_p * Decimal(h.quantity))
            ind_unr = _q2(ind_val - invested)
            ind_pct = round(float(ind_unr / invested * Decimal("100")), 2) if invested > 0 else 0.0
            indicative_invested_covered += invested
            indicative_current_total += ind_val
            indicative_covered_count += 1
            indicative_perf.append({"symbol": h.trading_symbol, "pnl": float(ind_unr), "pnl_pct": ind_pct})
        else:
            ind_val = ind_unr = None
            ind_pct = None

        exit_intel = evaluate_exit_intelligence(
            symbol=h.trading_symbol,
            domain="ACTUAL_GROWW",
            side="LONG",
            entry_price=float(h.average_price),
            observed_price=float(curr_p) if curr_p is not None else None,
            stop_loss=float(h.configured_stop_loss) if h.configured_stop_loss is not None else None,
            target_price=float(h.configured_target) if h.configured_target is not None else None,
            source=obs.source if obs else h.source,
            timestamp=obs.provider_timestamp if obs else h.synced_at,
            is_intraday=False,
            data_is_fresh=obs is not None,
        )

        holdings_out.append(
            {
                "id": h.id,
                "domain_label": "ACTUAL_GROWW_DELIVERY",
                "trading_symbol": h.trading_symbol,
                "company_name": (inst.company_name if (inst and inst.company_name) else h.trading_symbol),
                "display_name": (
                    f"{inst.company_name} ({h.trading_symbol})"
                    if (inst and inst.company_name and inst.company_name.upper() != h.trading_symbol.upper())
                    else h.trading_symbol
                ),
                "exchange": h.exchange,
                "sector": sector,
                "isin": h.isin or (inst.isin if inst else None),
                "quantity": h.quantity,
                "t1_quantity": h.t1_quantity,
                "average_price": str(h.average_price),
                "current_price": str(curr_p) if curr_p is not None else None,
                "invested_value": str(invested),
                "current_value": str(curr_val) if curr_val is not None else None,
                "unrealised_pnl": str(unr) if unr is not None else None,
                "pnl_pct": unr_pct,
                "price_source": obs.source if obs else ("UNAVAILABLE" if groww_live_exclusive else "UNAVAILABLE_GROWW_FREE_PLAN"),
                "price_timestamp": (obs.provider_timestamp or obs.received_at).isoformat() if obs else None,
                # Strictly separated Optional Indicative (Delayed) P&L fields
                "indicative": {
                    "available": ind_p is not None,
                    "label": "DELAYED / INDICATIVE" if ind_p is not None else "UNAVAILABLE",
                    "provider": "Yahoo Finance (Delayed Demo)" if ind_p is not None else None,
                    "source": d_obs.source if d_obs is not None else None,
                    "price": str(ind_p) if ind_p is not None else None,
                    "current_value": str(ind_val) if ind_val is not None else None,
                    "unrealised_pnl": str(ind_unr) if ind_unr is not None else None,
                    "pnl_pct": ind_pct,
                    "observation_timestamp": (
                        d_obs.provider_timestamp.astimezone(IST).isoformat()
                        if (d_obs and d_obs.provider_timestamp)
                        else None
                    ),
                    "retrieval_timestamp": d_obs.received_at.astimezone(IST).isoformat() if d_obs else None,
                    "data_quality": d_obs.quality_status if d_obs else "UNAVAILABLE",
                },
                "configured_stop_loss": str(h.configured_stop_loss) if h.configured_stop_loss else None,
                "configured_target": str(h.configured_target) if h.configured_target else None,
                "original_strategy": h.original_strategy,
                "original_thesis": h.original_thesis,
                "exit_intelligence": exit_intel.to_dict(),
                "synced_at": h.synced_at.isoformat(),
            }
        )

    # Attach BOTH invested-cost weight AND current-market-value weight + flag ALL concentration breaches (Section 10.4)
    max_weight_sym = None
    max_weight_pct = 0.0
    breached_holdings: list[dict[str, Any]] = []
    for h_row in holdings_out:
        inv_d = Decimal(h_row["invested_value"])
        w_pct = round(float(inv_d / total_invested * Decimal("100")), 2) if total_invested > 0 else 0.0
        mv_w_pct = (
            round(float(Decimal(h_row["current_value"]) / total_current_verified * Decimal("100")), 2)
            if (h_row["current_value"] is not None and total_current_verified > 0)
            else None
        )
        h_row["weight_pct"] = w_pct
        h_row["invested_weight_pct"] = w_pct
        h_row["market_value_weight_pct"] = mv_w_pct
        is_breached = w_pct > max_conc_pct or (mv_w_pct is not None and mv_w_pct > max_conc_pct)
        h_row["concentration_breached"] = is_breached
        h_row["concentration_risk"] = (
            "HIGH" if is_breached else ("MODERATE" if w_pct > max_conc_pct * 0.75 else "LOW")
        )
        if is_breached:
            breached_holdings.append(
                {
                    "symbol": h_row["trading_symbol"],
                    "display_name": h_row["display_name"],
                    "invested_weight_pct": w_pct,
                    "market_value_weight_pct": mv_w_pct,
                    "threshold_pct": max_conc_pct,
                    "excess_pct": round(w_pct - max_conc_pct, 2),
                }
            )
        if w_pct > max_weight_pct:
            max_weight_pct = w_pct
            max_weight_sym = h_row["trading_symbol"]

    sector_allocation = [
        {
            "sector": s["sector"],
            "invested_value": str(_q2(s["invested"])),
            "weight_pct": round(float(s["invested"] / total_invested * Decimal("100")), 2) if total_invested > 0 else 0.0,
            "holdings_count": s["holdings_count"],
        }
        for s in sorted(sector_invested.values(), key=lambda x: x["invested"], reverse=True)
    ]

    positions_out: list[dict[str, Any]] = []
    open_positions_out: list[dict[str, Any]] = []
    closed_positions_out: list[dict[str, Any]] = []
    broker_pos_realised: Decimal | None = None
    open_pos_unr_total: Decimal = Decimal("0.00")
    has_open_pos_unr = False
    pos_inst_map = {
        i.trading_symbol: i
        for i in db.query(InstrumentMaster)
        .filter(InstrumentMaster.segment == "CASH", InstrumentMaster.exchange == "NSE")
        .filter(
            InstrumentMaster.trading_symbol.in_(
                [p.trading_symbol for p in db.query(ActualGrowwPosition).all()] or ["__NONE__"]
            )
        )
        .all()
    }
    for p in db.query(ActualGrowwPosition).order_by(ActualGrowwPosition.trading_symbol.asc()).all():
        p_inst = pos_inst_map.get(p.trading_symbol)
        obs = groww_obs_by_sym.get(p.trading_symbol)
        curr_p = obs.ltp if obs else p.current_price
        is_open = p.quantity != 0
        side = "CLOSED" if not is_open else ("LONG" if p.quantity > 0 else "SHORT")
        abs_qty = abs(p.quantity)
        unr = None
        if curr_p is not None and abs_qty > 0:
            unr = _q2(((curr_p - p.average_price) if side == "LONG" else (p.average_price - curr_p)) * Decimal(abs_qty))
            open_pos_unr_total += unr
            has_open_pos_unr = True
        if p.realised_pnl is not None:
            broker_pos_realised = (broker_pos_realised or Decimal("0.00")) + p.realised_pnl

        exit_intel = evaluate_exit_intelligence(
            symbol=p.trading_symbol,
            domain="ACTUAL_GROWW",
            side="LONG" if p.quantity >= 0 else "SHORT",
            entry_price=float(p.average_price),
            observed_price=float(curr_p) if curr_p is not None else None,
            stop_loss=float(p.configured_stop_loss) if p.configured_stop_loss is not None else None,
            target_price=float(p.configured_target) if p.configured_target is not None else None,
            source=obs.source if obs else p.source,
            timestamp=obs.provider_timestamp if obs else p.synced_at,
            is_intraday=(p.product == "MIS"),
            ist_hhmm=ist_hhmm,
            squareoff_hhmm=sq_time,
            data_is_fresh=obs is not None,
        )
        p_dict = {
            "id": p.id,
            "domain_label": "ACTUAL_GROWW_INTRADAY_OPEN" if is_open else "ACTUAL_GROWW_INTRADAY_CLOSED_TODAY",
            "trading_symbol": p.trading_symbol,
            "company_name": (p_inst.company_name if (p_inst and p_inst.company_name) else p.trading_symbol),
            "display_name": (
                f"{p_inst.company_name} ({p.trading_symbol})"
                if (p_inst and p_inst.company_name and p_inst.company_name.upper() != p.trading_symbol.upper())
                else p.trading_symbol
            ),
            "exchange": p.exchange,
            "product": p.product,
            "status": "OPEN" if is_open else "CLOSED",
            "side": side,
            "quantity": p.quantity,
            "average_price": str(p.average_price),
            "current_price": str(curr_p) if curr_p is not None else None,
            "unrealised_pnl": str(unr) if unr is not None else None,
            "realised_pnl": str(p.realised_pnl) if p.realised_pnl is not None else None,
            "realised_pnl_basis": "GROSS_BROKER_POSITION_PNL_BEFORE_CHARGES",
            "configured_stop_loss": str(p.configured_stop_loss) if p.configured_stop_loss else None,
            "configured_target": str(p.configured_target) if p.configured_target else None,
            "original_strategy": p.original_strategy,
            "original_thesis": p.original_thesis,
            "exit_intelligence": exit_intel.to_dict() if is_open else {"status": "CLOSED", "action": "NO ACTION", "reasons": ["Intraday position closed (quantity = 0)."]},
            "synced_at": p.synced_at.isoformat(),
        }
        positions_out.append(p_dict)
        if is_open:
            open_positions_out.append(p_dict)
        else:
            closed_positions_out.append(p_dict)

    manual_rows = (
        db.query(ManualActualTradeRecord)
        .filter(ManualActualTradeRecord.provenance != "IMPORTED_TRADEBOOK_CSV")
        .order_by(ManualActualTradeRecord.entered_at.desc())
        .all()
    )
    groww_syms = {h["trading_symbol"]: h["quantity"] for h in holdings_out}
    for p in positions_out:
        groww_syms[p["trading_symbol"]] = groww_syms.get(p["trading_symbol"], 0) + p["quantity"]

    discrepancies: list[dict[str, Any]] = []
    manual_out: list[dict[str, Any]] = []
    for m in manual_rows:
        broker_qty = groww_syms.get(m.trading_symbol)
        recon = "MATCHED_WITH_GROWW" if (m.status == "OPEN" and broker_qty == m.quantity) else ("DISCREPANCY" if m.status == "OPEN" else "CLOSED_MANUAL")
        if recon == "DISCREPANCY":
            discrepancies.append(
                {
                    "trading_symbol": m.trading_symbol,
                    "manual_quantity": m.quantity,
                    "groww_synced_quantity": broker_qty if broker_qty is not None else 0,
                    "note": "Manual open record does not match synced Groww quantity. Never silently overwritten — reconcile manually.",
                }
            )
        manual_out.append(
            {
                "id": m.id,
                "domain_label": "MANUAL_ACTUAL_UNVERIFIED",
                "trading_symbol": m.trading_symbol,
                "exchange": m.exchange,
                "position_type": m.position_type,
                "direction": m.direction,
                "quantity": m.quantity,
                "entry_price": str(m.entry_price),
                "exit_price": str(m.exit_price) if m.exit_price else None,
                "stop_loss": str(m.stop_loss) if m.stop_loss else None,
                "target_price": str(m.target_price) if m.target_price else None,
                "charges": str(m.charges),
                "status": m.status,
                "strategy_code": m.strategy_code,
                "thesis": m.thesis,
                "reconciliation_status": recon,
                "entered_at": m.entered_at.isoformat(),
            }
        )

    def _perf_stats(items: list[dict[str, Any]]) -> dict[str, Any]:
        if not items:
            return {
                "profitable_holdings": None,
                "losing_holdings": None,
                "best_performer": None,
                "worst_performer": None,
            }
        sorted_p = sorted(items, key=lambda x: x["pnl_pct"], reverse=True)
        return {
            "profitable_holdings": sum(1 for x in items if x["pnl"] > 0),
            "losing_holdings": sum(1 for x in items if x["pnl"] < 0),
            "best_performer": sorted_p[0],
            "worst_performer": sorted_p[-1],
        }

    verified_unr = _q2(total_current_verified - total_invested) if (holdings_out and has_all_verified_prices) else None
    verified_ret_pct = (
        round(float(verified_unr / total_invested * Decimal("100")), 2)
        if (verified_unr is not None and total_invested > 0)
        else None
    )
    ind_unr_total = (
        _q2(indicative_current_total - indicative_invested_covered)
        if indicative_covered_count > 0
        else None
    )
    ind_ret_pct = (
        round(float(ind_unr_total / indicative_invested_covered * Decimal("100")), 2)
        if (ind_unr_total is not None and indicative_invested_covered > 0)
        else None
    )
    tradebook_fifo = compute_tradebook_fifo_summary(db)

    paper_acct = db.query(PaperAccount).first()
    paper_open_cnt = db.query(PaperPosition).filter(PaperPosition.quantity != 0).count()
    paper_trades_cnt = db.query(PaperTrade).count()

    conn = db.query(BrokerConnection).filter_by(provider="groww").first()
    return {
        "domain_label": "ACTUAL_GROWW_PORTFOLIO",
        "broker_connected": bool(conn and conn.status == "CONNECTED"),
        "live_quotes_entitled": bool(conn and conn.entitlement_live_data),
        "last_portfolio_sync_at": conn.last_portfolio_sync_at.isoformat() if (conn and conn.last_portfolio_sync_at) else None,
        "summary": {
            "holdings_count": len(holdings_out),
            "positions_count": len(positions_out),
            "open_positions_count": len(open_positions_out),
            "closed_positions_today_count": len(closed_positions_out),
            "manual_records_count": len(manual_out),
            "total_invested": str(total_invested),
            "total_current_value": str(total_current_verified) if (holdings_out and has_all_verified_prices) else None,
            "total_unrealised_pnl": str(verified_unr) if verified_unr is not None else None,
            "overall_return_pct": verified_ret_pct,
            "open_positions_unrealised_pnl": str(_q2(open_pos_unr_total)) if has_open_pos_unr else ("0.00" if len(open_positions_out) == 0 else None),
            "today_realised_pnl_gross": str(_q2(broker_pos_realised)) if broker_pos_realised is not None else "0.00",
            "today_realised_pnl_note": "Gross broker intraday realised P&L before Groww brokerage & statutory taxes (never labelled net).",
            "broker_realised_pnl": str(_q2(broker_pos_realised)) if broker_pos_realised is not None else None,
            "imported_realised_pnl": tradebook_fifo["total_realised_pnl"],
            **_perf_stats(verified_perf),
            "portfolio_exposure_pct": (
                round(float(total_invested / total_capital * Decimal("100")), 2)
                if (total_capital is not None and total_capital > 0)
                else None
            ),
            "configured_capital": str(total_capital) if total_capital is not None else None,
        },
        "five_ledgers": {
            "ledger_1_actual_demat_holdings": {
                "count": len(holdings_out),
                "invested": str(total_invested),
                "current_value": str(total_current_verified) if (holdings_out and has_all_verified_prices) else None,
                "unrealised_pnl": str(verified_unr) if verified_unr is not None else None,
            },
            "ledger_2_actual_open_intraday_positions": {
                "count": len(open_positions_out),
                "unrealised_pnl": str(_q2(open_pos_unr_total)) if has_open_pos_unr else "0.00",
            },
            "ledger_3_closed_groww_today_positions": {
                "count": len(closed_positions_out),
                "gross_realised_pnl": str(_q2(broker_pos_realised)) if broker_pos_realised is not None else "0.00",
                "basis": "GROSS_BEFORE_CHARGES",
            },
            "ledger_4_manual_and_csv_actual_trades": {
                "manual_count": len(manual_out),
                "csv_fifo_transactions": tradebook_fifo["transactions_count"],
                "csv_fifo_realised_pnl": tradebook_fifo["total_realised_pnl"],
            },
            "ledger_5_paper_simulator_separate": {
                "strictly_separate_from_actual": True,
                "paper_open_positions": paper_open_cnt,
                "paper_completed_trades": paper_trades_cnt,
                "paper_virtual_cash": str(getattr(paper_acct, "available_cash", getattr(paper_acct, "current_cash", "0.00"))) if paper_acct else None,
            },
        },
        "indicative_summary": {
            "label": "DELAYED / INDICATIVE (YAHOO FINANCE DEMO — NOT ACTUAL BROKER VALUE)",
            "covered_holdings": indicative_covered_count,
            "total_holdings": len(holdings_out),
            "covered_invested": str(indicative_invested_covered) if indicative_covered_count > 0 else None,
            "current_value": str(indicative_current_total) if indicative_covered_count > 0 else None,
            "unrealised_pnl": str(ind_unr_total) if ind_unr_total is not None else None,
            "return_pct": ind_ret_pct,
            **_perf_stats(indicative_perf),
            "disclaimer": (
                "Optional indicative valuation uses ~15-minute delayed Yahoo Finance prices for covered symbols only. "
                "Actual Groww portfolio records are never overwritten."
            ),
        },
        "analytics": {
            "sector_allocation": sector_allocation,
            "concentration_risk": {
                "max_single_holding_symbol": max_weight_sym,
                "max_single_holding_weight_pct": max_weight_pct,
                "threshold_pct": max_conc_pct,
                "breached": len(breached_holdings) > 0,
                "breached_count": len(breached_holdings),
                "breached_holdings": breached_holdings,
                "level": "HIGH" if breached_holdings else ("MODERATE" if max_weight_pct > max_conc_pct * 0.75 else "LOW"),
            },
        },
        "tradebook_fifo": tradebook_fifo,
        "holdings": holdings_out,
        "positions": positions_out,
        "open_positions": open_positions_out,
        "closed_positions": closed_positions_out,
        "manual_records": manual_out,
        "reconciliation_discrepancies": discrepancies,
    }
