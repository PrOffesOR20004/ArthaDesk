"""Real-Time Actual Groww Position Surveillance & Deduplicated Alert Engine (v0.7.5 Sections 5 & 16).

Monitors actual Groww open intraday positions (strictly separate from holdings & paper positions)
with separated cadences:
  - Broker reconciliation cadence (30s during open NSE hours, strictly read-only)
  - Live price & P&L surveillance (Groww WS -> Groww REST -> Delayed -> NO_DATA/STALE)
  - Completed-candle vs forming-candle structural evaluation (VWAP, stop-loss, target, square-off)
  - Deduplicated alert generation with truthful 6-state delivery tracking

SAFETY: Permanently read-only. Never places, modifies, or cancels Groww orders.
"""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app import database
from app.config import IST
from app.models.tables import (
    ActualGrowwPosition,
    BrokerConnection,
    InstrumentMaster,
    MarketObservation,
    OHLCVCandle,
    UserSetting,
)
from app.providers.groww.feed import groww_feed_manager, stream_hub
from app.quant.costs import calculate_roundtrip_charges
from app.quant.data_quality import CandleBar, get_market_phase
from app.quant.indicators import compute_vwap
from app.services.analytics_service import emit_alert
from app.services.data_mode import CANDLE_SOURCES_BY_MODE, get_active_data_mode
from app.services.position_reconciliation import (
    position_reconciliation_tracker,
    sync_and_reconcile_groww_portfolio,
)

logger = logging.getLogger(__name__)

VALID_SURVEILLANCE_ACTIONS: tuple[str, ...] = (
    "HOLD",
    "EXIT REVIEW",
    "REDUCE EXPOSURE REVIEW",
    "STOP-LOSS AT RISK",
    "STOP-LOSS CROSSED",
    "TARGET REACHED",
    "VWAP BREAKDOWN",
    "MOMENTUM DETERIORATION",
    "DATA STALE",
    "BROKER RECONCILIATION REQUIRED",
)

# Max age for an observation to be treated as live during open NSE session
LIVE_TICK_STALE_SECONDS = 120
REST_QUOTE_STALE_SECONDS = 300
ALERT_DEDUP_WINDOW_SECONDS = 300  # 5 minutes per (symbol, event_type)


@dataclass
class SurveillanceInput:
    symbol: str
    exchange: str
    product: str
    side: str  # BUY | SHORT
    net_quantity: int
    average_price: float
    current_ltp: float | None
    price_source: str
    price_timestamp: datetime | None
    broker_sync_timestamp: datetime | None
    broker_connected: bool
    reconciliation_status: str
    stop_loss: float | None = None
    target_price: float | None = None
    vwap: float | None = None
    latest_completed_close: float | None = None
    latest_completed_open: float | None = None
    latest_completed_ts: str | None = None
    forming_candle: dict[str, Any] | None = None
    relative_volume: float | None = None
    ist_hhmm: str | None = None
    squareoff_hhmm: str = "15:15"
    market_is_open: bool = True
    now_utc: datetime | None = None


def evaluate_single_position_surveillance(inp: SurveillanceInput) -> dict[str, Any]:
    """Deterministic position management evaluation returning exact Section 4D/5 action + alerts."""
    now = inp.now_utc or datetime.now(timezone.utc)
    ist_now = now.astimezone(IST)
    ist_hhmm = inp.ist_hhmm or ist_now.strftime("%H:%M")

    qty_abs = abs(inp.net_quantity)
    is_long = inp.side.upper() in ("BUY", "LONG")

    # 1. Check broker connectivity & reconciliation state first
    alerts: list[dict[str, Any]] = []
    if not inp.broker_connected or inp.reconciliation_status in ("ERROR", "RECONCILIATION REQUIRED"):
        alerts.append({
            "event_type": "BROKER_DISCONNECTED",
            "severity": "CRITICAL",
            "reason": f"Broker reconciliation status is {inp.reconciliation_status}; actual Groww position state cannot be confirmed.",
            "recommended_action": "Check Groww Connection and verify live position directly in Groww.",
        })
        return _build_result(
            inp=inp,
            action="BROKER RECONCILIATION REQUIRED",
            monitoring_state="RECONCILIATION_REQUIRED",
            data_is_stale=True,
            unrealised_pnl=None,
            pnl_pct=None,
            reason=(
                f"BROKER RECONCILIATION REQUIRED — Groww connection/sync status is {inp.reconciliation_status}. "
                "Verify live quantity and price directly in Groww before acting."
            ),
            evidence=[f"Broker connected: {inp.broker_connected}", f"Reconciliation: {inp.reconciliation_status}"],
            alerts=alerts,
        )

    # 2. Check price freshness strictly — NEVER fire false stop/target alerts from stale prices!
    price_age_sec: float | None = None
    if inp.price_timestamp is not None:
        pts = inp.price_timestamp.replace(tzinfo=timezone.utc) if inp.price_timestamp.tzinfo is None else inp.price_timestamp.astimezone(timezone.utc)
        price_age_sec = max(0.0, (now - pts).total_seconds())

    stale_limit = LIVE_TICK_STALE_SECONDS if inp.price_source == "groww_ws_ltp" else REST_QUOTE_STALE_SECONDS
    is_stale = (
        inp.current_ltp is None
        or inp.current_ltp <= 0
        or (inp.market_is_open and price_age_sec is not None and price_age_sec > stale_limit)
        or (inp.market_is_open and inp.price_timestamp is None)
    )

    unr_pnl: float | None = None
    pnl_pct: float | None = None
    if inp.current_ltp is not None and inp.current_ltp > 0 and inp.average_price > 0 and qty_abs > 0:
        diff = (inp.current_ltp - inp.average_price) if is_long else (inp.average_price - inp.current_ltp)
        unr_pnl = round(diff * qty_abs, 2)
        pnl_pct = round((diff / inp.average_price) * 100.0, 2)

    if is_stale:
        alerts.append({
            "event_type": "STALE_MARKET_DATA",
            "severity": "HIGH",
            "reason": (
                f"No fresh verified market price for {inp.symbol} "
                f"(source={inp.price_source}, age={round(price_age_sec, 1) if price_age_sec is not None else 'unknown'}s). "
                "Price-triggered stop/target alerts suppressed to prevent false alarms."
            ),
            "recommended_action": "Verify live quote in Groww before making exit decisions.",
        })
        return _build_result(
            inp=inp,
            action="DATA STALE",
            monitoring_state="STALE_DATA",
            data_is_stale=True,
            unrealised_pnl=unr_pnl,
            pnl_pct=pnl_pct,
            reason=(
                f"DATA STALE — Latest observation for {inp.symbol} is unavailable or older than {stale_limit}s "
                f"({inp.price_source}). Automated stop/target triggers paused until fresh Groww price arrives."
            ),
            evidence=[
                f"Source: {inp.price_source}",
                f"Age: {round(price_age_sec, 1)}s" if price_age_sec is not None else "No timestamp",
            ],
            alerts=alerts,
        )

    assert inp.current_ltp is not None
    ltp = inp.current_ltp
    evidence: list[str] = [
        f"LTP ₹{ltp:.2f} vs Entry ₹{inp.average_price:.2f} ({pnl_pct:+.2f}% / ₹{unr_pnl:+.2f})",
        f"Source: {inp.price_source}",
    ]

    # 3. Intraday square-off window check (MIS)
    if inp.product.upper() == "MIS" and inp.market_is_open and ist_hhmm >= "15:05":
        alerts.append({
            "event_type": "MARKET_SQUAREOFF_APPROACHING",
            "severity": "CRITICAL" if ist_hhmm >= inp.squareoff_hhmm else "HIGH",
            "reason": f"IST time {ist_hhmm} approaching mandatory MIS square-off cutoff ({inp.squareoff_hhmm} IST).",
            "recommended_action": "Review and close open MIS position manually in Groww before broker auto-square-off.",
        })

    # 4. Stop-loss crossed / approaching (fresh data verified!)
    stop_crossed = False
    stop_approaching = False
    if inp.stop_loss is not None and inp.stop_loss > 0:
        if is_long:
            stop_crossed = ltp <= inp.stop_loss
            dist_pct = ((ltp - inp.stop_loss) / ltp) * 100.0
            stop_approaching = (not stop_crossed) and (0.0 < dist_pct <= 0.35)
        else:
            stop_crossed = ltp >= inp.stop_loss
            dist_pct = ((inp.stop_loss - ltp) / ltp) * 100.0
            stop_approaching = (not stop_crossed) and (0.0 < dist_pct <= 0.35)

        if stop_crossed:
            evidence.append(f"Stop-loss ₹{inp.stop_loss:.2f} CROSSED at ₹{ltp:.2f}")
            alerts.append({
                "event_type": "STOP_LOSS_CROSSED",
                "severity": "CRITICAL",
                "reason": f"{inp.symbol} ({inp.side}) crossed protective stop-loss ₹{inp.stop_loss:.2f} (LTP ₹{ltp:.2f}).",
                "recommended_action": "EXIT REVIEW — original trade thesis invalidated. Verify and manage exit manually in Groww.",
            })
        elif stop_approaching:
            evidence.append(f"Stop-loss ₹{inp.stop_loss:.2f} within {dist_pct:.2f}%")
            alerts.append({
                "event_type": "STOP_LOSS_APPROACHING",
                "severity": "HIGH",
                "reason": f"{inp.symbol} is within {dist_pct:.2f}% of configured stop-loss ₹{inp.stop_loss:.2f}.",
                "recommended_action": "Monitor closely on the next completed 1m/5m candle; prepare manual exit in Groww if breached.",
            })

    # 5. Target reached check
    target_reached = False
    if inp.target_price is not None and inp.target_price > 0:
        target_reached = (ltp >= inp.target_price) if is_long else (ltp <= inp.target_price)
        if target_reached:
            evidence.append(f"Target ₹{inp.target_price:.2f} REACHED at ₹{ltp:.2f}")
            alerts.append({
                "event_type": "TARGET_REACHED",
                "severity": "MEDIUM",
                "reason": f"{inp.symbol} reached target ₹{inp.target_price:.2f} (LTP ₹{ltp:.2f}, unrealised ₹{unr_pnl:+.2f}).",
                "recommended_action": "Review profit booking or tighten protective stop manually in Groww.",
            })

    # 6. Structural checks on COMPLETED candle (VWAP breakdown, sudden adverse move, abnormal volume)
    vwap_broken = False
    if inp.vwap is not None and inp.vwap > 0:
        cmp_px = inp.latest_completed_close if inp.latest_completed_close is not None else ltp
        if is_long and cmp_px < inp.vwap:
            vwap_broken = True
            evidence.append(f"Completed close ₹{cmp_px:.2f} below VWAP ₹{inp.vwap:.2f}")
            alerts.append({
                "event_type": "VWAP_BREAKDOWN",
                "severity": "HIGH",
                "reason": f"{inp.symbol} closed below intraday VWAP ₹{inp.vwap:.2f} (close ₹{cmp_px:.2f}).",
                "recommended_action": "Review position risk; thesis weakens below VWAP.",
            })
        elif (not is_long) and cmp_px > inp.vwap:
            vwap_broken = True
            evidence.append(f"Completed close ₹{cmp_px:.2f} reclaimed above VWAP ₹{inp.vwap:.2f}")
            alerts.append({
                "event_type": "VWAP_BREAKDOWN",
                "severity": "HIGH",
                "reason": f"Short {inp.symbol} closed above intraday VWAP ₹{inp.vwap:.2f} (close ₹{cmp_px:.2f}).",
                "recommended_action": "Review short covering risk manually in Groww.",
            })
        else:
            evidence.append(f"Price aligned with VWAP ₹{inp.vwap:.2f}")

    if pnl_pct is not None and pnl_pct <= -1.5:
        alerts.append({
            "event_type": "SUDDEN_ADVERSE_MOVEMENT",
            "severity": "HIGH",
            "reason": f"{inp.symbol} adverse move of {pnl_pct:.2f}% from entry ₹{inp.average_price:.2f}.",
            "recommended_action": "Verify protective stop-loss immediately in Groww.",
        })

    if inp.relative_volume is not None and inp.relative_volume >= 2.5:
        evidence.append(f"Elevated Relative Volume {inp.relative_volume:.2f}x")
        alerts.append({
            "event_type": "ABNORMAL_VOLUME",
            "severity": "INFO",
            "reason": f"{inp.symbol} trading at {inp.relative_volume:.2f}x relative volume.",
            "recommended_action": "Check whether volume confirms trend continuation or reversal.",
        })

    # 7. Final authoritative management action across all 10 Section 11 states
    if stop_crossed:
        action = "STOP-LOSS CROSSED"
        state = "STOP_BREACHED"
        reason = (
            f"STOP-LOSS CROSSED / EXIT REVIEW — {inp.symbol} crossed protective stop-loss ₹{inp.stop_loss:.2f} (LTP ₹{ltp:.2f}). "
            "Original trade thesis is invalidated. Check live Groww position before taking manual action."
        )
        what_happened = f"{inp.symbol} traded at ₹{ltp:.2f}, crossing your predefined stop-loss at ₹{inp.stop_loss:.2f}."
        why_it_matters = "The original trade thesis and risk boundary are breached."
        what_to_monitor = "Verify live quote and order book in Groww immediately."
        spoken = f"{inp.symbol}: Important update. Price has breached your predefined stop level at {inp.stop_loss:.2f} rupees. Please review the position in Groww immediately."
    elif inp.product.upper() == "MIS" and inp.market_is_open and ist_hhmm >= inp.squareoff_hhmm:
        action = "EXIT REVIEW"
        state = "SQUAREOFF_WINDOW"
        reason = (
            f"EXIT REVIEW — Intraday MIS square-off cutoff ({inp.squareoff_hhmm} IST) reached at {ist_hhmm} IST. "
            "Close manually in Groww to avoid broker auto-square-off charges."
        )
        what_happened = f"IST clock reached {ist_hhmm} with open MIS position in {inp.symbol} at ₹{ltp:.2f}."
        why_it_matters = f"Groww auto-square-off applies after {inp.squareoff_hhmm} IST and incurs extra square-off charges."
        what_to_monitor = "Confirm manual exit fill in Groww."
        spoken = f"{inp.symbol}: Intraday square-off window has started. Please review and close your intraday position manually in Groww."
    elif target_reached:
        action = "TARGET REACHED"
        state = "TARGET_HIT"
        reason = (
            f"TARGET REACHED — {inp.symbol} reached ₹{inp.target_price:.2f} (LTP ₹{ltp:.2f}, unrealised ₹{unr_pnl:+.2f}). "
            "Review partial/full profit booking or trail protective stop manually in Groww."
        )
        what_happened = f"{inp.symbol} reached ₹{ltp:.2f}, meeting your target of ₹{inp.target_price:.2f}."
        why_it_matters = "Planned reward target achieved; unprotected gains can reverse quickly intraday."
        what_to_monitor = f"Next completed 1-minute candle above/below ₹{inp.target_price:.2f} or VWAP."
        spoken = f"{inp.symbol}: Target reached at {ltp:.2f} rupees. Your position is currently in profit. Consider reviewing profit booking or tightening your stop in Groww."
    elif stop_approaching:
        action = "STOP-LOSS AT RISK"
        state = "NEAR_STOP"
        reason = (
            f"STOP-LOSS AT RISK — {inp.symbol} (₹{ltp:.2f}) is approaching stop-loss ₹{inp.stop_loss:.2f}. "
            "Reassess on next completed candle; do not widen stop-loss."
        )
        what_happened = f"{inp.symbol} moved to ₹{ltp:.2f}, within 0.35% of your stop-loss at ₹{inp.stop_loss:.2f}."
        why_it_matters = "Risk buffer is nearly exhausted; a completed close below stop invalidates the trade."
        what_to_monitor = f"Watch whether the next completed 1-minute candle holds above ₹{inp.stop_loss:.2f}."
        spoken = f"{inp.symbol}: Caution. Price is approaching your stop-loss at {inp.stop_loss:.2f} rupees. Monitor the next completed candle closely."
    elif vwap_broken and pnl_pct is not None and pnl_pct < -0.5:
        action = "VWAP BREAKDOWN"
        state = "THESIS_WEAKENING"
        reason = (
            f"VWAP BREAKDOWN — {inp.symbol} closed on the wrong side of intraday VWAP ₹{inp.vwap:.2f} with unrealised P&L {pnl_pct:+.2f}%. "
            "Evaluate reducing exposure or reviewing exit on completed candle confirmation."
        )
        what_happened = f"{inp.symbol} lost intraday VWAP (₹{inp.vwap:.2f}) on a completed candle while unrealised P&L is {pnl_pct:+.2f}%."
        why_it_matters = "Loss of VWAP indicates institutional intraday control shifted against the trade."
        what_to_monitor = f"Monitor whether price reclaims VWAP ₹{inp.vwap:.2f} on the next completed candle or breaks lower."
        spoken = f"{inp.symbol}: The latest completed candle has moved against intraday VWAP. Please review your position and risk level in Groww."
    elif pnl_pct is not None and pnl_pct <= -1.25:
        action = "MOMENTUM DETERIORATION"
        state = "MOMENTUM_WEAK"
        reason = (
            f"MOMENTUM DETERIORATION — {inp.symbol} moved {pnl_pct:.2f}% against entry ₹{inp.average_price:.2f}. "
            "Review exposure and stop-loss placement manually in Groww."
        )
        what_happened = f"{inp.symbol} is trading at ₹{ltp:.2f}, down {abs(pnl_pct):.2f}% from entry."
        why_it_matters = "Adverse intraday momentum is expanding without confirmation of recovery."
        what_to_monitor = f"Watch next completed 1m/5m candle and stop-loss {f'₹{inp.stop_loss:.2f}' if inp.stop_loss else '(currently unset)'}."
        spoken = f"{inp.symbol}: Momentum is deteriorating against your entry price. Please review your stop-loss and exposure in Groww."
    else:
        action = "HOLD"
        state = "MONITORING_OK"
        vwap_clause = f"VWAP ₹{inp.vwap:.2f} remains supportive" if (inp.vwap and not vwap_broken) else "structure monitored"
        sl_clause = f"stop-loss ₹{inp.stop_loss:.2f} intact" if inp.stop_loss else "no stop-loss configured (set one!)"
        reason = (
            f"HOLD — {inp.symbol} at ₹{ltp:.2f} ({pnl_pct:+.2f}%), {vwap_clause}, and {sl_clause}. "
            "Reassess on the next completed candle."
        )
        what_happened = f"{inp.symbol} is trading at ₹{ltp:.2f} ({pnl_pct:+.2f}% vs entry ₹{inp.average_price:.2f})."
        why_it_matters = f"{vwap_clause.capitalize()} and {sl_clause}."
        what_to_monitor = f"Reassess on the next completed 1-minute candle{f' around VWAP ₹{inp.vwap:.2f}' if inp.vwap else ''}."
        pnl_word = "in profit" if (unr_pnl or 0) >= 0 else "slightly below entry"
        spoken = f"{inp.symbol}: Your position is currently {pnl_word}. No stop-loss breach detected. Continue monitoring on the next completed candle."

    return _build_result(
        inp=inp,
        action=action,
        monitoring_state=state,
        data_is_stale=False,
        unrealised_pnl=unr_pnl,
        pnl_pct=pnl_pct,
        reason=reason,
        evidence=evidence,
        alerts=alerts,
        what_happened=what_happened,
        why_it_matters=why_it_matters,
        what_to_monitor_next=what_to_monitor,
        spoken_update=spoken,
    )


def _build_result(
    *,
    inp: SurveillanceInput,
    action: str,
    monitoring_state: str,
    data_is_stale: bool,
    unrealised_pnl: float | None,
    pnl_pct: float | None,
    reason: str,
    evidence: list[str],
    alerts: list[dict[str, Any]],
    what_happened: str | None = None,
    why_it_matters: str | None = None,
    what_to_monitor_next: str | None = None,
    spoken_update: str | None = None,
) -> dict[str, Any]:
    est_charges: float | None = None
    est_net_pnl: float | None = None
    if inp.current_ltp is not None and inp.current_ltp > 0 and inp.average_price > 0 and abs(inp.net_quantity) > 0:
        ch = calculate_roundtrip_charges(
            entry_price=Decimal(str(round(inp.average_price, 4))),
            exit_price=Decimal(str(round(inp.current_ltp, 4))),
            quantity=abs(inp.net_quantity),
            direction="BUY" if inp.side.upper() in ("BUY", "LONG") else "SELL",
            product="INTRADAY" if inp.product.upper() == "MIS" else "DELIVERY",
        )
        est_charges = round(float(ch.total_charges), 2)
        if unrealised_pnl is not None:
            est_net_pnl = round(unrealised_pnl - est_charges, 2)

    return {
        "trading_symbol": inp.symbol,
        "exchange": inp.exchange,
        "product": inp.product,
        "side": inp.side,
        "net_quantity": inp.net_quantity,
        "average_entry_price": round(inp.average_price, 2),
        "current_ltp": round(inp.current_ltp, 2) if inp.current_ltp is not None else None,
        "unrealised_pnl": unrealised_pnl,
        "estimated_charges": est_charges,
        "estimated_net_pnl": est_net_pnl,
        "pnl_pct": pnl_pct,
        "stop_loss": inp.stop_loss,
        "target_price": inp.target_price,
        "vwap": round(inp.vwap, 2) if inp.vwap is not None else None,
        "candle_timeframe": "1m / 5m",
        "latest_completed_candle": (
            {"close": inp.latest_completed_close, "open": inp.latest_completed_open, "timestamp": inp.latest_completed_ts}
            if inp.latest_completed_close is not None
            else None
        ),
        "forming_candle": inp.forming_candle,
        "price_source": inp.price_source,
        "data_is_stale": data_is_stale,
        "last_price_timestamp": inp.price_timestamp.astimezone(IST).isoformat() if inp.price_timestamp else None,
        "last_broker_sync_timestamp": inp.broker_sync_timestamp.astimezone(IST).isoformat() if inp.broker_sync_timestamp else None,
        "monitoring_state": monitoring_state,
        "suggested_action": action,
        "briefing": {
            "what_happened": what_happened or reason,
            "why_it_matters": why_it_matters or (evidence[0] if evidence else "Active risk surveillance condition."),
            "what_to_monitor_next": what_to_monitor_next or "Verify live Groww quote and next completed candle.",
            "action": action,
        },
        "spoken_update": spoken_update or f"{inp.symbol}: Status is {action.lower()}. Please review your live position in Groww.",
        "reason": reason,
        "evidence": evidence,
        "triggered_alerts": alerts,
        "live_order_execution_enabled": False,
    }


class PositionSurveillanceEngine:
    """Background surveillance runner with deduplicated alerts & 6-state delivery tracking."""

    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self._stop_event = asyncio.Event()
        self.reconcile_interval_sec: int = 30
        self.last_run_at: datetime | None = None
        self.last_error: str | None = None
        self.last_snapshot: dict[str, Any] | None = None
        self._dedup_cache: dict[tuple[str, str], datetime] = {}
        self._last_material_state: dict[str, tuple[str, str | None]] = {}
        self.delivery_log: deque[dict[str, Any]] = deque(maxlen=100)

    def has_material_state_changed(self, symbol: str, action: str, completed_candle_ts: str | None) -> bool:
        """Suppress spammy repeated unchanged HOLD updates; fire ONLY on material state or completed-candle transitions."""
        key = symbol.upper()
        cur = (action.upper(), completed_candle_ts)
        prev = self._last_material_state.get(key)
        if prev == cur and action.upper() == "HOLD":
            return False
        self._last_material_state[key] = cur
        return True

    def _is_duplicate_alert(self, symbol: str, event_type: str, now: datetime) -> bool:
        key = (symbol.upper(), event_type.upper())
        prev = self._dedup_cache.get(key)
        if prev is not None and (now - prev).total_seconds() < ALERT_DEDUP_WINDOW_SECONDS:
            return True
        self._dedup_cache[key] = now
        return False

    def clear_dedup_cache(self) -> None:
        self._dedup_cache.clear()

    async def dispatch_alert(
        self,
        db: Session,
        *,
        symbol: str,
        position_label: str,
        event_type: str,
        price: float | None,
        source: str,
        severity: str,
        reason: str,
        recommended_action: str,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Persist & broadcast a deduplicated alert with truthful 6-state delivery tracking."""
        ts = now or datetime.now(timezone.utc)
        if self._is_duplicate_alert(symbol, event_type, ts):
            return {"deduplicated": True, "symbol": symbol, "event_type": event_type}

        persisted_id: int | None = None
        delivery_failed = False
        try:
            row = emit_alert(
                db,
                event_type=event_type,
                trading_symbol=symbol,
                trigger_condition=f"{position_label} @ {price if price is not None else 'N/A'}",
                message=f"{reason} Recommended action: {recommended_action}",
                source=source,
                data_freshness="STALE" if event_type == "STALE_MARKET_DATA" else "LIVE",
                priority=severity,
            )
            persisted_id = getattr(row, "id", None)
        except Exception as exc:
            logger.warning("Alert persistence failed for %s/%s: %s", symbol, event_type, exc)
            delivery_failed = True

        # Only report websocket_delivered=True if at least 1 active browser WS received it
        ws_delivered = False
        active_ws = getattr(stream_hub, "client_count", len(getattr(stream_hub, "_clients", ())))
        if active_ws > 0:
            try:
                await stream_hub.broadcast({
                    "type": "POSITION_SURVEILLANCE_ALERT",
                    "data": {
                        "id": persisted_id,
                        "symbol": symbol,
                        "position": position_label,
                        "event": event_type,
                        "price": price,
                        "time_ist": ts.astimezone(IST).isoformat(),
                        "data_source": source,
                        "severity": severity,
                        "reason": reason,
                        "recommended_action": recommended_action,
                    },
                })
                ws_delivered = True
            except Exception:
                ws_delivered = False

        record = {
            "deduplicated": False,
            "alert_id": persisted_id,
            "symbol": symbol,
            "position": position_label,
            "event": event_type,
            "price": price,
            "time_ist": ts.astimezone(IST).isoformat(),
            "data_source": source,
            "severity": severity,
            "reason": reason,
            "recommended_action": recommended_action,
            # Truthful 6-state delivery audit (Section 16)
            "delivery_states": {
                "event_created": True,
                "event_persisted": persisted_id is not None,
                "websocket_delivered": ws_delivered,
                "browser_notification_displayed": False,
                "remote_push_delivered": False,
                "remote_push_status": "NOT_CONFIGURED",
                "delivery_failed": delivery_failed,
            },
        }
        self.delivery_log.appendleft(record)
        return record

    async def evaluate_all_actual_positions(
        self,
        db: Session,
        *,
        sync_broker: bool = False,
        now_utc: datetime | None = None,
    ) -> dict[str, Any]:
        """Run one full surveillance pass over all actual Groww open intraday positions."""
        now = now_utc or datetime.now(timezone.utc)
        phase = get_market_phase(now)
        active_mode = get_active_data_mode(db)
        conn = db.query(BrokerConnection).filter_by(provider="groww").first()
        settings_row = db.query(UserSetting).first()
        sq_hhmm = settings_row.intraday_squareoff_time_ist if settings_row else "15:15"

        diff_events: list[dict[str, Any]] = []
        if sync_broker and conn and conn.status == "CONNECTED":
            try:
                sync_res = await sync_and_reconcile_groww_portfolio(db)
                diff_events = sync_res.get("diff_events") or []
            except Exception as exc:
                self.last_error = str(exc)

        recon = position_reconciliation_tracker.snapshot(db)
        open_rows = (
            db.query(ActualGrowwPosition)
            .filter(ActualGrowwPosition.quantity != 0)
            .order_by(ActualGrowwPosition.trading_symbol.asc())
            .all()
        )
        closed_rows = (
            db.query(ActualGrowwPosition)
            .filter(ActualGrowwPosition.quantity == 0)
            .order_by(ActualGrowwPosition.trading_symbol.asc())
            .all()
        )

        # Emit deduplicated alerts for broker position diffs (opened, qty changed, closed at broker)
        dispatched_alerts: list[dict[str, Any]] = []
        for ev in diff_events:
            res = await self.dispatch_alert(
                db,
                symbol=ev["symbol"],
                position_label=f"{ev['product']} {ev.get('side', '')}",
                event_type=ev["event"],
                price=float(ev["average_price"]) if ev.get("average_price") else None,
                source="groww_positions_reconciliation",
                severity="HIGH" if ev["event"] == "POSITION_CLOSED_AT_BROKER" else "MEDIUM",
                reason=f"Groww position change: {ev['event']} ({ev.get('previous_qty')} -> {ev.get('new_qty')}).",
                recommended_action="Confirm position status in ArthaDesk Intraday Command Centre.",
                now=now,
            )
            if not res.get("deduplicated"):
                dispatched_alerts.append(res)

        monitored_positions: list[dict[str, Any]] = []
        candle_sources = CANDLE_SOURCES_BY_MODE.get(active_mode, ("groww_historical_candles", "groww_live_canonical"))
        ws_diag = groww_feed_manager.get_diagnostics()
        latest_ticks = getattr(groww_feed_manager, "latest_ticks", {}) or {}

        for p in open_rows:
            sym = p.trading_symbol.upper()
            inst = (
                db.query(InstrumentMaster)
                .filter_by(exchange="NSE", segment="CASH", trading_symbol=sym)
                .first()
                or db.query(InstrumentMaster)
                .filter_by(segment="CASH", trading_symbol=sym)
                .first()
            )

            # Preferred price priority: 1. Groww WS tick -> 2. Groww REST quote -> 3. Delayed (non-GROWW_LIVE) -> 4. NONE
            ltp: float | None = None
            price_source = "NO_DATA"
            price_ts: datetime | None = None

            ws_tick = groww_feed_manager.get_latest_tick_by_symbol(sym)
            if ws_tick is not None and ws_tick.ltp is not None and float(ws_tick.ltp) > 0:
                ltp = float(ws_tick.ltp)
                price_source = "groww_ws_ltp"
                price_ts = ws_tick.provider_timestamp or ws_tick.received_at or now

            if ltp is None and inst is not None:
                obs = (
                    db.query(MarketObservation)
                    .filter(
                        MarketObservation.instrument_id == inst.id,
                        MarketObservation.source.in_(("groww_ws_ltp", "groww_rest_quote", "groww_rest_ltp")),
                    )
                    .order_by(MarketObservation.id.desc())
                    .first()
                )
                if obs is not None and obs.ltp is not None:
                    ltp = float(obs.ltp)
                    price_source = obs.source
                    price_ts = obs.provider_timestamp or obs.received_at
                elif active_mode != "GROWW_LIVE":
                    d_obs = (
                        db.query(MarketObservation)
                        .filter(MarketObservation.instrument_id == inst.id)
                        .order_by(MarketObservation.id.desc())
                        .first()
                    )
                    if d_obs is not None and d_obs.ltp is not None:
                        ltp = float(d_obs.ltp)
                        price_source = f"DELAYED:{d_obs.source}"
                        price_ts = d_obs.provider_timestamp or d_obs.received_at

            # Fetch completed 1m/5m candles for VWAP & candle structure (never mix incomplete as confirmed)
            vwap_val: float | None = None
            comp_close: float | None = None
            comp_open: float | None = None
            comp_ts: str | None = None
            forming: dict[str, Any] | None = None
            if inst is not None:
                c_rows = (
                    db.query(OHLCVCandle)
                    .filter(
                        OHLCVCandle.instrument_id == inst.id,
                        OHLCVCandle.interval.in_(("1m", "5m")),
                        OHLCVCandle.source.in_(candle_sources),
                    )
                    .order_by(OHLCVCandle.timestamp.desc())
                    .limit(60)
                    .all()
                )
                c_rows.reverse()
                completed = [c for c in c_rows if c.is_complete]
                incomplete = [c for c in c_rows if not c.is_complete]
                if completed:
                    last_c = completed[-1]
                    comp_close = float(last_c.close)
                    comp_open = float(last_c.open)
                    comp_ts = last_c.timestamp.astimezone(IST).isoformat()
                    comp_bars = [
                        CandleBar(
                            timestamp=c.timestamp.replace(tzinfo=timezone.utc) if c.timestamp.tzinfo is None else c.timestamp,
                            open=float(c.open), high=float(c.high), low=float(c.low), close=float(c.close),
                            volume=c.volume, interval=c.interval, is_complete=c.is_complete,
                            volume_source=c.volume_source, source=c.source,
                            data_classification=c.data_classification, quality_status=c.quality_status,
                        )
                        for c in completed
                    ]
                    vwap_series = compute_vwap(comp_bars)
                    vwap_val = vwap_series[-1] if vwap_series else None
                if incomplete:
                    fc = incomplete[-1]
                    forming = {
                        "interval": fc.interval,
                        "open": float(fc.open),
                        "high": float(fc.high),
                        "low": float(fc.low),
                        "close": float(fc.close),
                        "volume": fc.volume,
                        "timestamp": fc.timestamp.astimezone(IST).isoformat(),
                        "state": "FORMING_CANDLE",
                    }

            side = "BUY" if p.quantity > 0 else "SHORT"
            result = evaluate_single_position_surveillance(
                SurveillanceInput(
                    symbol=sym,
                    exchange=p.exchange,
                    product=p.product,
                    side=side,
                    net_quantity=p.quantity,
                    average_price=float(p.average_price),
                    current_ltp=ltp,
                    price_source=price_source,
                    price_timestamp=price_ts,
                    broker_sync_timestamp=p.synced_at,
                    broker_connected=bool(conn and conn.status == "CONNECTED"),
                    reconciliation_status=recon["reconciliation_status"],
                    stop_loss=float(p.configured_stop_loss) if p.configured_stop_loss is not None else None,
                    target_price=float(p.configured_target) if p.configured_target is not None else None,
                    vwap=vwap_val,
                    latest_completed_close=comp_close,
                    latest_completed_open=comp_open,
                    latest_completed_ts=comp_ts,
                    forming_candle=forming,
                    squareoff_hhmm=sq_hhmm,
                    market_is_open=bool(phase.get("is_open")),
                    now_utc=now,
                )
            )
            result["company_name"] = inst.company_name if inst and inst.company_name else sym
            result["position_id"] = p.id
            monitored_positions.append(result)

            for a in result["triggered_alerts"]:
                disp = await self.dispatch_alert(
                    db,
                    symbol=sym,
                    position_label=f"{p.product} {side} ({p.quantity})",
                    event_type=a["event_type"],
                    price=ltp,
                    source=price_source,
                    severity=a["severity"],
                    reason=a["reason"],
                    recommended_action=a["recommended_action"],
                    now=now,
                )
                if not disp.get("deduplicated"):
                    dispatched_alerts.append(disp)

        self.last_run_at = now
        self.last_error = None
        snapshot = {
            "evaluated_at_ist": now.astimezone(IST).isoformat(),
            "market_phase": phase,
            "reconciliation_status": recon["reconciliation_status"],
            "last_broker_sync_at": recon["last_sync_at"],
            "reconciliation_error": recon["last_error"],
            "verified_margins": recon["margins"],
            "update_cadence": {
                "broker_sync_interval_sec": self.reconcile_interval_sec,
                "live_feed_source": "GrowwFeed WebSocket" if ws_diag.get("status") == "CONNECTED" else "Groww REST Quote / Reconciliation",
                "websocket_status": ws_diag.get("status", "DISCONNECTED"),
                "note": "Price & P&L update on ticks/quotes; confirmed signals evaluate strictly on completed candles.",
            },
            "open_intraday_count": len(monitored_positions),
            "closed_intraday_today_count": len(closed_rows),
            "actual_open_intraday_trades": monitored_positions,
            "actual_closed_intraday_trades": [
                {
                    "position_id": c.id,
                    "trading_symbol": c.trading_symbol,
                    "exchange": c.exchange,
                    "product": c.product,
                    "quantity": c.quantity,
                    "average_price": str(c.average_price),
                    "realised_pnl_gross": str(c.realised_pnl) if c.realised_pnl is not None else None,
                    "synced_at": c.synced_at.astimezone(IST).isoformat() if c.synced_at else None,
                }
                for c in closed_rows
            ],
            "dispatched_alerts": dispatched_alerts,
            "recent_alert_deliveries": list(self.delivery_log)[:25],
            "live_order_execution_enabled": False,
        }
        self.last_snapshot = snapshot
        return snapshot

    def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._loop(), name="arthadesk-position-surveillance")

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _loop(self) -> None:
        await asyncio.sleep(5)
        while not self._stop_event.is_set():
            try:
                phase = get_market_phase()
                if phase.get("is_open"):
                    db = database.SessionLocal()
                    try:
                        await self.evaluate_all_actual_positions(db, sync_broker=True)
                    finally:
                        db.close()
            except Exception as exc:
                self.last_error = str(exc)
                logger.warning("Position surveillance cycle error: %s", exc)
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=self.reconcile_interval_sec)
            except asyncio.TimeoutError:
                pass


position_surveillance_engine = PositionSurveillanceEngine()
