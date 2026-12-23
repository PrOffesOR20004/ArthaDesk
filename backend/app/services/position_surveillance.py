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
    "HOLD WITH CAUTION",
    "EXIT REVIEW",
    "URGENT EXIT REVIEW",
    "REDUCE EXPOSURE REVIEW",
    "TARGET REACHED",
    "DATA STALE",
    "BROKER RECONCILIATION REQUIRED",
)

SEVERITY_LADDER: tuple[str, ...] = ("INFO", "WATCH", "WARNING", "URGENT")

# Max age for an observation to be treated as live during open NSE session
LIVE_TICK_STALE_SECONDS = 90
REST_QUOTE_STALE_SECONDS = 180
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
    stop_loss_source: str = "UNCONFIGURED"
    target_price: float | None = None
    target_source: str = "UNCONFIGURED"
    vwap: float | None = None
    support_level: float | None = None
    resistance_level: float | None = None
    latest_completed_close: float | None = None
    latest_completed_open: float | None = None
    latest_completed_ts: str | None = None
    forming_candle: dict[str, Any] | None = None
    relative_volume: float | None = None
    recent_drop_pct_5m: float | None = None
    volatility_expanding: bool = False
    declining_volume_expansion: bool = False
    momentum_weakening: bool = False
    ist_hhmm: str | None = None
    squareoff_hhmm: str = "15:15"
    market_is_open: bool = True
    now_utc: datetime | None = None
    latest_alert_delivery_status: str = "NONE"


def _fmt_rs(val: float | None) -> str:
    if val is None:
        return "unavailable"
    return f"{val:.2f} rupees"


def _fmt_pnl_spoken(net_pnl: float | None) -> str:
    if net_pnl is None:
        return "unavailable"
    if net_pnl > 0:
        return f"a profit of {abs(net_pnl):.2f} rupees"
    if net_pnl < 0:
        return f"a loss of {abs(net_pnl):.2f} rupees"
    return "breakeven"


def _build_eight_point_explanation(
    *,
    what_happened: str,
    ltp: float | None,
    entry_price: float,
    gross_pnl: float | None,
    net_pnl: float | None,
    evidence: list[str],
    stop_or_support: str,
    why_risky: str,
    review_immediately: str,
) -> dict[str, Any]:
    return {
        "what_happened": what_happened,
        "latest_verified_price": round(ltp, 2) if ltp is not None else None,
        "entry_price": round(entry_price, 2),
        "estimated_gross_pnl": gross_pnl,
        "estimated_net_pnl": net_pnl,
        "technical_evidence": evidence,
        "stop_loss_or_support": stop_or_support,
        "why_risky": why_risky,
        "review_immediately": review_immediately,
    }


def evaluate_single_position_surveillance(inp: SurveillanceInput) -> dict[str, Any]:
    """Deterministic position management evaluation returning exact Section 4D/5 action + alerts."""
    now = inp.now_utc or datetime.now(timezone.utc)
    ist_now = now.astimezone(IST)
    ist_hhmm = inp.ist_hhmm or ist_now.strftime("%H:%M")

    qty_abs = abs(inp.net_quantity)
    is_long = inp.side.upper() in ("BUY", "LONG")

    # 1. Check broker connectivity & reconciliation state first
    alerts: list[dict[str, Any]] = []
    missing_inputs: list[str] = []
    if inp.stop_loss is None or inp.stop_loss <= 0:
        missing_inputs.append("stop_loss (not configured)")
    if inp.target_price is None or inp.target_price <= 0:
        missing_inputs.append("target_price (not configured)")
    if inp.vwap is None or inp.vwap <= 0:
        missing_inputs.append("vwap (awaiting verified volume candles)")

    if not inp.broker_connected or inp.reconciliation_status in ("ERROR", "RECONCILIATION REQUIRED"):
        missing_inputs.append(f"broker_reconciliation ({inp.reconciliation_status})")
        alerts.append({
            "event_type": "BROKER_DISCONNECTED",
            "severity": "URGENT",
            "reason": f"Broker reconciliation status is {inp.reconciliation_status}; actual Groww position state cannot be confirmed.",
            "recommended_action": "Check Groww Connection and verify live position directly in Groww.",
        })
        return _build_result(
            inp=inp,
            action="BROKER RECONCILIATION REQUIRED",
            severity="URGENT",
            monitoring_state="RECONCILIATION_REQUIRED",
            data_is_stale=True,
            price_age_sec=None,
            missing_inputs=missing_inputs,
            trend_condition="UNKNOWN (BROKER UNSYNCED)",
            momentum_condition="UNKNOWN",
            unrealised_pnl=None,
            pnl_pct=None,
            reason=(
                f"BROKER RECONCILIATION REQUIRED — Groww connection/sync status is {inp.reconciliation_status}. "
                "Verify live quantity and price directly in Groww before acting."
            ),
            evidence=[f"Broker connected: {inp.broker_connected}", f"Reconciliation: {inp.reconciliation_status}"],
            alerts=alerts,
            spoken_update=(
                f"Urgent alert. Broker reconciliation is required for {inp.symbol}. "
                f"Your Groww connection status is {inp.reconciliation_status}. Please verify your position directly on Groww."
            ),
        )

    # 2. Check price freshness strictly — NEVER fire false stop/target alerts from stale prices!
    price_age_sec: float | None = None
    if inp.price_timestamp is not None:
        pts = inp.price_timestamp.replace(tzinfo=timezone.utc) if inp.price_timestamp.tzinfo is None else inp.price_timestamp.astimezone(timezone.utc)
        price_age_sec = max(0.0, (now - pts).total_seconds())

    stale_limit = LIVE_TICK_STALE_SECONDS if inp.price_source == "groww_ws_ltp" else REST_QUOTE_STALE_SECONDS
    if inp.current_ltp is None or inp.current_ltp <= 0:
        missing_inputs.append("live_ltp")
    if inp.price_timestamp is None:
        missing_inputs.append("price_timestamp")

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
        age_str = f"{round(price_age_sec, 1)}s" if price_age_sec is not None else "unknown"
        if price_age_sec is not None and price_age_sec > stale_limit:
            missing_inputs.append(f"fresh_price (age {age_str} > {stale_limit}s limit)")
        alerts.append({
            "event_type": "STALE_MARKET_DATA",
            "severity": "WARNING",
            "reason": (
                f"No fresh verified market price for {inp.symbol} "
                f"(source={inp.price_source}, age={age_str}, missing={', '.join(missing_inputs)}). "
                "Price-triggered stop/target alerts suppressed to prevent false alarms."
            ),
            "recommended_action": "Verify live quote in Groww before making exit decisions.",
        })
        return _build_result(
            inp=inp,
            action="DATA STALE",
            severity="WARNING",
            monitoring_state="STALE_DATA",
            data_is_stale=True,
            price_age_sec=price_age_sec,
            missing_inputs=missing_inputs,
            trend_condition="UNVERIFIED (DATA STALE)",
            momentum_condition="UNVERIFIED",
            unrealised_pnl=unr_pnl,
            pnl_pct=pnl_pct,
            reason=(
                f"DATA STALE — Latest observation for {inp.symbol} is unavailable or older than {stale_limit}s "
                f"({inp.price_source}). Missing: {', '.join(missing_inputs) or 'fresh tick'}."
            ),
            evidence=[
                f"Source: {inp.price_source}",
                f"Age: {age_str}",
                f"Missing: {', '.join(missing_inputs) or 'none'}",
            ],
            alerts=alerts,
            spoken_update=(
                f"Warning. Live market data for {inp.symbol} is stale. "
                f"Actual risk cannot be reliably assessed right now. Please verify your position directly on Groww."
            ),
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

    # 7. Additional deterministic risk detectors (support breakdown, rapid decline, volatility, volume selling)
    support_broken = False
    if inp.support_level is not None and inp.support_level > 0:
        cmp_px = inp.latest_completed_close if inp.latest_completed_close is not None else ltp
        if is_long and cmp_px < inp.support_level:
            support_broken = True
            evidence.append(f"Support ₹{inp.support_level:.2f} broken (₹{cmp_px:.2f})")
            alerts.append({
                "event_type": "SUPPORT_BREAKDOWN",
                "severity": "WARNING",
                "reason": f"{inp.symbol} moved below verified support level ₹{inp.support_level:.2f} (price ₹{cmp_px:.2f}).",
                "recommended_action": "Review position immediately; downside risk increasing.",
            })
        elif (not is_long) and inp.resistance_level is not None and cmp_px > inp.resistance_level:
            support_broken = True
            evidence.append(f"Resistance ₹{inp.resistance_level:.2f} broken against short (₹{cmp_px:.2f})")
            alerts.append({
                "event_type": "SUPPORT_BREAKDOWN",
                "severity": "WARNING",
                "reason": f"Short {inp.symbol} broke above verified resistance ₹{inp.resistance_level:.2f}.",
                "recommended_action": "Review short covering risk immediately.",
            })

    rapid_decline = bool(
        inp.recent_drop_pct_5m is not None
        and ((is_long and inp.recent_drop_pct_5m <= -1.0) or ((not is_long) and inp.recent_drop_pct_5m >= 1.0))
    )
    if rapid_decline:
        evidence.append(f"Rapid 5m adverse move {inp.recent_drop_pct_5m:+.2f}%")
        alerts.append({
            "event_type": "RAPID_PRICE_DECLINE",
            "severity": "WARNING",
            "reason": f"{inp.symbol} experienced a rapid adverse move ({inp.recent_drop_pct_5m:+.2f}%) in recent bars.",
            "recommended_action": "Review position risk and protective stop immediately in Groww.",
        })

    if inp.declining_volume_expansion:
        evidence.append("Volume expansion accompanying adverse price move")
        alerts.append({
            "event_type": "SELLING_VOLUME_EXPANSION",
            "severity": "WARNING",
            "reason": f"{inp.symbol} shows elevated selling/adverse volume expansion.",
            "recommended_action": "Monitor downside follow-through closely.",
        })

    if inp.volatility_expanding:
        evidence.append("Intraday volatility expanding")

    # Estimate net P&L early so spoken alerts include exact verified net P&L
    _ch_preview = calculate_roundtrip_charges(
        entry_price=Decimal(str(round(inp.average_price, 4))),
        exit_price=Decimal(str(round(ltp, 4))),
        quantity=qty_abs,
        direction="BUY" if is_long else "SELL",
        product="INTRADAY" if inp.product.upper() == "MIS" else "DELIVERY",
    ) if (inp.average_price > 0 and qty_abs > 0) else None
    est_net_preview = round(unr_pnl - float(_ch_preview.total_charges), 2) if (_ch_preview is not None and unr_pnl is not None) else None

    # Compute trend & momentum descriptors deterministically
    if vwap_broken and support_broken:
        trend_condition = "BEARISH BREAKDOWN" if is_long else "BULLISH SQUEEZE"
    elif vwap_broken:
        trend_condition = "BELOW VWAP (WEAK)" if is_long else "ABOVE VWAP (WEAK)"
    elif inp.vwap is not None:
        trend_condition = "ABOVE VWAP (SUPPORTIVE)" if is_long else "BELOW VWAP (SUPPORTIVE)"
    else:
        trend_condition = "NEUTRAL (VWAP UNAVAILABLE)"

    if rapid_decline or inp.declining_volume_expansion:
        momentum_condition = "SHARP ADVERSE PRESSURE"
    elif inp.momentum_weakening:
        momentum_condition = "WEAKENING"
    elif pnl_pct is not None and pnl_pct > 0.5:
        momentum_condition = "CONSTRUCTIVE"
    else:
        momentum_condition = "STEADY"

    # 8. Final authoritative management action across severity ladder INFO -> WATCH -> WARNING -> URGENT
    if stop_crossed:
        action = "URGENT EXIT REVIEW"
        severity = "URGENT"
        state = "STOP_BREACHED"
        reason = (
            f"URGENT EXIT REVIEW — {inp.symbol} crossed configured stop-loss ₹{inp.stop_loss:.2f} (LTP ₹{ltp:.2f}). "
            "Original trade thesis is invalidated. Review live Groww position immediately."
        )
        what_happened = f"{inp.symbol} traded at ₹{ltp:.2f}, crossing your configured stop-loss at ₹{inp.stop_loss:.2f}."
        why_it_matters = "The configured risk boundary is breached; holding risks accelerating losses."
        what_to_monitor = "Verify live quote and manage your exit manually on Groww immediately."
        spoken = (
            f"Urgent alert. Your {inp.symbol} position has crossed its configured stop-loss of {inp.stop_loss:.2f} rupees. "
            f"Latest verified price is {_fmt_rs(ltp)}, compared with your entry price of {_fmt_rs(inp.average_price)}. "
            f"Estimated net P&L is {_fmt_pnl_spoken(est_net_preview)}. Please review the position immediately on Groww."
        )
    elif inp.product.upper() == "MIS" and inp.market_is_open and ist_hhmm >= inp.squareoff_hhmm:
        action = "URGENT EXIT REVIEW"
        severity = "URGENT"
        state = "SQUAREOFF_WINDOW"
        reason = (
            f"URGENT EXIT REVIEW — Intraday MIS square-off cutoff ({inp.squareoff_hhmm} IST) reached at {ist_hhmm} IST. "
            "Close manually in Groww to avoid broker auto-square-off charges."
        )
        what_happened = f"IST clock reached {ist_hhmm} with open MIS position in {inp.symbol} at ₹{ltp:.2f}."
        why_it_matters = f"Groww auto-square-off applies after {inp.squareoff_hhmm} IST with additional charges."
        what_to_monitor = "Confirm manual exit fill on Groww."
        spoken = (
            f"Urgent alert. Intraday square-off window has started for {inp.symbol}. "
            f"Latest verified price is {_fmt_rs(ltp)}. Estimated net P&L is {_fmt_pnl_spoken(est_net_preview)}. "
            "Please review and close your intraday position manually on Groww."
        )
    elif rapid_decline and (vwap_broken or support_broken or (pnl_pct is not None and pnl_pct <= -1.25)):
        action = "URGENT EXIT REVIEW"
        severity = "URGENT"
        state = "ADVERSE_SURGE"
        cond_text = "price declined rapidly and broke key support or VWAP"
        reason = (
            f"URGENT EXIT REVIEW — {inp.symbol} at ₹{ltp:.2f} ({pnl_pct:+.2f}%): {cond_text}. "
            "Review exit or risk reduction immediately on Groww."
        )
        what_happened = f"{inp.symbol} fell sharply to ₹{ltp:.2f} ({inp.recent_drop_pct_5m:+.2f}% recent move) alongside structure breakdown."
        why_it_matters = "Rapid downside expansion with structural failure significantly increases tail-loss risk."
        what_to_monitor = "Check Groww order book and decide on manual exit or stop tightening immediately."
        spoken = (
            f"Urgent position alert. {inp.symbol} is showing significant downside risk. "
            f"The latest verified price is {_fmt_rs(ltp)}, compared with your entry price of {_fmt_rs(inp.average_price)}. "
            f"Estimated net P&L is {_fmt_pnl_spoken(est_net_preview)}. {cond_text}. "
            "An exit review is recommended. Please review your position on Groww."
        )
    elif target_reached:
        action = "TARGET REACHED"
        severity = "INFO"
        state = "TARGET_HIT"
        reason = (
            f"TARGET REACHED — {inp.symbol} reached ₹{inp.target_price:.2f} (LTP ₹{ltp:.2f}, gross ₹{unr_pnl:+.2f}). "
            "Review profit protection or tightening your stop manually on Groww."
        )
        what_happened = f"{inp.symbol} reached ₹{ltp:.2f}, meeting target ₹{inp.target_price:.2f}."
        why_it_matters = "Planned reward target achieved; unprotected gains can reverse intraday."
        what_to_monitor = f"Next completed candle around ₹{inp.target_price:.2f}."
        spoken = (
            f"Position update. {inp.symbol} has reached your target at {_fmt_rs(ltp)}. "
            f"Estimated net P&L is {_fmt_pnl_spoken(est_net_preview)}. Consider reviewing profit protection on Groww."
        )
    elif stop_approaching:
        action = "EXIT REVIEW"
        severity = "WARNING"
        state = "NEAR_STOP"
        reason = (
            f"EXIT REVIEW — {inp.symbol} (₹{ltp:.2f}) is within 0.35% of stop-loss ₹{inp.stop_loss:.2f}. "
            "Do not widen stop-loss."
        )
        what_happened = f"{inp.symbol} moved to ₹{ltp:.2f}, approaching stop-loss ₹{inp.stop_loss:.2f}."
        why_it_matters = "Risk buffer is nearly exhausted; a completed close below stop invalidates the trade."
        what_to_monitor = f"Watch next completed candle against ₹{inp.stop_loss:.2f}."
        spoken = (
            f"Warning. {inp.symbol} is approaching your configured stop-loss of {inp.stop_loss:.2f} rupees. "
            f"Latest verified price is {_fmt_rs(ltp)}. Estimated net P&L is {_fmt_pnl_spoken(est_net_preview)}. "
            "Please review your position on Groww."
        )
    elif (vwap_broken and (pnl_pct is not None and pnl_pct < -0.5)) or support_broken:
        action = "EXIT REVIEW"
        severity = "WARNING"
        state = "THESIS_WEAKENING"
        level_desc = (
            f"below support ₹{inp.support_level:.2f}"
            if (support_broken and inp.support_level is not None)
            else f"on the wrong side of VWAP ₹{inp.vwap:.2f}"
        )
        reason = (
            f"EXIT REVIEW — {inp.symbol} moved {level_desc} (LTP ₹{ltp:.2f}, {pnl_pct:+.2f}%). "
            "Evaluate reducing exposure or exiting on completed candle confirmation."
        )
        what_happened = f"{inp.symbol} moved {level_desc} with gross P&L ₹{unr_pnl:+.2f}."
        why_it_matters = "Loss of intraday VWAP or support shifts control against your position."
        what_to_monitor = "Watch whether the next completed candle reclaims the broken level."
        spoken = (
            f"Attention. {inp.symbol} momentum is weakening and the price has moved {level_desc}. "
            f"Your latest verified price is {_fmt_rs(ltp)} and estimated current net P&L is {_fmt_pnl_spoken(est_net_preview)}. "
            "Please review your position now on Groww."
        )
    elif rapid_decline or inp.declining_volume_expansion or (pnl_pct is not None and pnl_pct <= -1.25):
        action = "REDUCE EXPOSURE REVIEW"
        severity = "WARNING"
        state = "MOMENTUM_WEAK"
        reason = (
            f"REDUCE EXPOSURE REVIEW — {inp.symbol} shows adverse move ({pnl_pct:+.2f}% vs entry ₹{inp.average_price:.2f}). "
            "Review exposure and stop-loss placement manually on Groww."
        )
        what_happened = f"{inp.symbol} is trading at ₹{ltp:.2f} ({pnl_pct:+.2f}% from entry) with elevated downside pressure."
        why_it_matters = "Adverse momentum is expanding without confirmation of recovery."
        what_to_monitor = f"Watch next completed candle and stop-loss {f'₹{inp.stop_loss:.2f}' if inp.stop_loss else '(currently unset)'}."
        spoken = (
            f"Warning. {inp.symbol} momentum is weakening against your entry price of {_fmt_rs(inp.average_price)}. "
            f"Latest verified price is {_fmt_rs(ltp)}. Estimated net P&L is {_fmt_pnl_spoken(est_net_preview)}. "
            "Please review reducing exposure or tightening risk on Groww."
        )
    elif inp.momentum_weakening or inp.volatility_expanding or (pnl_pct is not None and pnl_pct <= -0.6):
        action = "HOLD WITH CAUTION"
        severity = "WATCH"
        state = "CAUTION"
        reason = (
            f"HOLD WITH CAUTION — {inp.symbol} at ₹{ltp:.2f} ({pnl_pct:+.2f}%). "
            "Early weakening or volatility expansion detected; watch next completed candle."
        )
        what_happened = f"{inp.symbol} shows early caution signals at ₹{ltp:.2f} ({pnl_pct:+.2f}%)."
        why_it_matters = "Early deterioration often precedes VWAP or support breakdowns."
        what_to_monitor = f"Monitor next completed 1m/5m candle{f' and VWAP ₹{inp.vwap:.2f}' if inp.vwap else ''}."
        spoken = (
            f"Watch alert. {inp.symbol} is showing early momentum weakening at {_fmt_rs(ltp)}. "
            f"Estimated net P&L is {_fmt_pnl_spoken(est_net_preview)}. Continue monitoring closely."
        )
    else:
        action = "HOLD"
        severity = "INFO"
        state = "MONITORING_OK"
        vwap_clause = f"VWAP ₹{inp.vwap:.2f} remains supportive" if (inp.vwap and not vwap_broken) else "structure monitored (VWAP unavailable)"
        sl_clause = f"stop-loss ₹{inp.stop_loss:.2f} intact" if inp.stop_loss else "no stop-loss configured"
        reason = (
            f"HOLD — {inp.symbol} at ₹{ltp:.2f} ({pnl_pct:+.2f}%), {vwap_clause}, and {sl_clause}. "
            "Reassess on the next completed candle."
        )
        what_happened = f"{inp.symbol} is trading at ₹{ltp:.2f} ({pnl_pct:+.2f}% vs entry ₹{inp.average_price:.2f})."
        why_it_matters = f"{vwap_clause.capitalize()} and {sl_clause}."
        what_to_monitor = f"Reassess on the next completed candle{f' around VWAP ₹{inp.vwap:.2f}' if inp.vwap else ''}."
        pnl_word = "in profit" if (est_net_preview or 0) > 0 else ("at a small loss" if (est_net_preview or 0) < 0 else "near breakeven")
        spoken = (
            f"{inp.symbol}: Your position is currently {pnl_word} at {_fmt_rs(ltp)}. "
            f"Estimated net P&L is {_fmt_pnl_spoken(est_net_preview)}. No stop-loss breach detected."
        )

    return _build_result(
        inp=inp,
        action=action,
        severity=severity,
        monitoring_state=state,
        data_is_stale=False,
        price_age_sec=price_age_sec,
        missing_inputs=missing_inputs,
        trend_condition=trend_condition,
        momentum_condition=momentum_condition,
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
    severity: str = "INFO",
    price_age_sec: float | None = None,
    missing_inputs: list[str] | None = None,
    trend_condition: str = "UNKNOWN",
    momentum_condition: str = "UNKNOWN",
    what_happened: str | None = None,
    why_it_matters: str | None = None,
    what_to_monitor_next: str | None = None,
    spoken_update: str | None = None,
) -> dict[str, Any]:
    est_charges: float | None = None
    est_net_pnl: float | None = None
    exposure: float | None = None
    qty_abs = abs(inp.net_quantity)
    if inp.current_ltp is not None and inp.current_ltp > 0 and qty_abs > 0:
        exposure = round(inp.current_ltp * qty_abs, 2)
    if inp.current_ltp is not None and inp.current_ltp > 0 and inp.average_price > 0 and qty_abs > 0:
        ch = calculate_roundtrip_charges(
            entry_price=Decimal(str(round(inp.average_price, 4))),
            exit_price=Decimal(str(round(inp.current_ltp, 4))),
            quantity=qty_abs,
            direction="BUY" if inp.side.upper() in ("BUY", "LONG") else "SELL",
            product="INTRADAY" if inp.product.upper() == "MIS" else "DELIVERY",
        )
        est_charges = round(float(ch.total_charges), 2)
        if unrealised_pnl is not None:
            est_net_pnl = round(unrealised_pnl - est_charges, 2)

    stop_or_support = (
        f"Stop-loss ₹{inp.stop_loss:.2f} ({inp.stop_loss_source})"
        if (inp.stop_loss is not None and inp.stop_loss > 0)
        else (f"Support ₹{inp.support_level:.2f}" if inp.support_level is not None else "No stop-loss configured")
    )
    explanation_8pt = _build_eight_point_explanation(
        what_happened=what_happened or reason,
        ltp=inp.current_ltp,
        entry_price=inp.average_price,
        gross_pnl=unrealised_pnl,
        net_pnl=est_net_pnl,
        evidence=evidence,
        stop_or_support=stop_or_support,
        why_risky=why_it_matters or (evidence[0] if evidence else "Active risk surveillance condition."),
        review_immediately=what_to_monitor_next or "Verify live Groww quote and next completed candle.",
    )

    return {
        "trading_symbol": inp.symbol,
        "exchange": inp.exchange,
        "product": inp.product,
        "side": inp.side,
        "net_quantity": inp.net_quantity,
        "average_entry_price": round(inp.average_price, 2),
        "current_ltp": round(inp.current_ltp, 2) if inp.current_ltp is not None else None,
        "position_exposure": exposure,
        "unrealised_pnl": unrealised_pnl,
        "estimated_charges": est_charges,
        "estimated_net_pnl": est_net_pnl,
        "pnl_pct": pnl_pct,
        "stop_loss": inp.stop_loss,
        "stop_loss_source": inp.stop_loss_source,
        "target_price": inp.target_price,
        "target_source": inp.target_source,
        "vwap": round(inp.vwap, 2) if inp.vwap is not None else None,
        "support_level": round(inp.support_level, 2) if inp.support_level is not None else None,
        "resistance_level": round(inp.resistance_level, 2) if inp.resistance_level is not None else None,
        "trend_condition": trend_condition,
        "momentum_condition": momentum_condition,
        "severity": severity,
        "data_age_sec": round(price_age_sec, 1) if price_age_sec is not None else None,
        "missing_inputs": list(missing_inputs or []),
        "latest_alert_delivery_status": inp.latest_alert_delivery_status,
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
        "explanation": explanation_8pt,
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

    def mark_browser_delivered(
        self,
        alert_id: int,
        *,
        displayed: bool = True,
        client_id: str | None = None,
    ) -> bool:
        """Record browser receipt/display confirmation for an alert."""
        matched = False
        for rec in self.delivery_log:
            if rec.get("alert_id") == alert_id:
                ds = rec.setdefault("delivery_states", {})
                ds["browser_received"] = True
                ds["browser_notification_displayed"] = bool(displayed)
                ds["browser_received_at_ist"] = datetime.now(IST).isoformat()
                if client_id:
                    ds["browser_client_id"] = client_id
                matched = True
        return matched

    def get_delivery_status(self) -> dict[str, Any]:
        """Return truthful delivery pipeline counters across recent dispatched alerts."""
        items = list(self.delivery_log)
        return {
            "total_dispatched": len(items),
            "persisted": sum(1 for r in items if (r.get("delivery_states") or {}).get("event_persisted")),
            "ws_delivered": sum(1 for r in items if (r.get("delivery_states") or {}).get("websocket_delivered")),
            "browser_received": sum(1 for r in items if (r.get("delivery_states") or {}).get("browser_received")),
            "browser_displayed": sum(1 for r in items if (r.get("delivery_states") or {}).get("browser_notification_displayed")),
            "failed": sum(1 for r in items if (r.get("delivery_states") or {}).get("delivery_failed")),
            "raw_ws_sockets": stream_hub.client_count,
            "unique_browser_sessions": stream_hub.unique_client_count,
            "external_push_status": "NOT_CONFIGURED",
        }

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
        active_ws = stream_hub.client_count
        if active_ws > 0:
            try:
                sent_count = await stream_hub.broadcast({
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
                ws_delivered = sent_count > 0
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
            # Truthful delivery lifecycle tracking
            "delivery_states": {
                "event_created": True,
                "event_persisted": persisted_id is not None,
                "websocket_delivered": ws_delivered,
                "browser_received": False,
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

        # Ensure EVERY current open Groww position has highest-priority WS subscription
        if open_rows and phase.get("is_open") and conn and conn.status == "CONNECTED":
            try:
                from app.providers.groww.live_service import groww_live_service
                groww_live_service.ensure_open_positions_subscribed(db)
            except Exception as exc:
                logger.warning("Open-position WS subscription check warning: %s", exc)

        monitored_positions: list[dict[str, Any]] = []
        candle_sources = CANDLE_SOURCES_BY_MODE.get(active_mode, ("groww_historical_candles", "groww_live_canonical"))
        ws_diag = groww_feed_manager.get_diagnostics()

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

            # Fetch completed 1m/5m candles for VWAP, S/R, momentum & volatility (never mix incomplete as confirmed)
            vwap_val: float | None = None
            support_lvl: float | None = None
            resistance_lvl: float | None = None
            comp_close: float | None = None
            comp_open: float | None = None
            comp_ts: str | None = None
            recent_drop_5m: float | None = None
            vol_expanding = False
            dec_vol_expansion = False
            mom_weakening = False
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

                    # Support / resistance from prior completed bars (exclude latest bar so breakdown is detectable)
                    prior = comp_bars[:-1][-20:] if len(comp_bars) >= 5 else []
                    if prior:
                        support_lvl = round(min(b.low for b in prior), 2)
                        resistance_lvl = round(max(b.high for b in prior), 2)

                    # Rapid adverse move over last 3-5 completed bars
                    if len(comp_bars) >= 4 and comp_bars[-4].close > 0:
                        recent_drop_5m = round(((comp_bars[-1].close - comp_bars[-4].close) / comp_bars[-4].close) * 100.0, 2)

                    # Volatility expansion & declining volume expansion
                    if len(comp_bars) >= 8:
                        recent_ranges = [(b.high - b.low) for b in comp_bars[-3:]]
                        base_ranges = [(b.high - b.low) for b in comp_bars[-8:-3]]
                        avg_base = sum(base_ranges) / max(1, len(base_ranges))
                        if avg_base > 0 and (sum(recent_ranges) / len(recent_ranges)) > avg_base * 1.6:
                            vol_expanding = True
                        r_vols = [b.volume for b in comp_bars[-3:] if b.volume is not None and b.volume > 0]
                        b_vols = [b.volume for b in comp_bars[-8:-3] if b.volume is not None and b.volume > 0]
                        if r_vols and b_vols:
                            avg_bv = sum(b_vols) / len(b_vols)
                            if avg_bv > 0 and (sum(r_vols) / len(r_vols)) > avg_bv * 1.5 and recent_drop_5m is not None:
                                if (p.quantity > 0 and recent_drop_5m < -0.4) or (p.quantity < 0 and recent_drop_5m > 0.4):
                                    dec_vol_expansion = True
                        # Consecutive weakening closes
                        if p.quantity > 0 and comp_bars[-1].close < comp_bars[-2].close < comp_bars[-3].close:
                            mom_weakening = True
                        elif p.quantity < 0 and comp_bars[-1].close > comp_bars[-2].close > comp_bars[-3].close:
                            mom_weakening = True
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
            latest_deliv = next(
                (r for r in self.delivery_log if r.get("symbol") == sym),
                None,
            )
            deliv_label = "NONE"
            if latest_deliv:
                ds = latest_deliv.get("delivery_states") or {}
                if ds.get("browser_notification_displayed"):
                    deliv_label = "BROWSER_DISPLAYED"
                elif ds.get("websocket_delivered"):
                    deliv_label = "WS_DELIVERED"
                elif ds.get("event_persisted"):
                    deliv_label = "DB_PERSISTED"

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
                    stop_loss_source="USER_CONFIGURED" if p.configured_stop_loss is not None else "UNCONFIGURED",
                    target_price=float(p.configured_target) if p.configured_target is not None else None,
                    target_source="USER_CONFIGURED" if p.configured_target is not None else "UNCONFIGURED",
                    vwap=vwap_val,
                    support_level=support_lvl,
                    resistance_level=resistance_lvl,
                    latest_completed_close=comp_close,
                    latest_completed_open=comp_open,
                    latest_completed_ts=comp_ts,
                    forming_candle=forming,
                    recent_drop_pct_5m=recent_drop_5m,
                    volatility_expanding=vol_expanding,
                    declining_volume_expansion=dec_vol_expansion,
                    momentum_weakening=mom_weakening,
                    squareoff_hhmm=sq_hhmm,
                    market_is_open=bool(phase.get("is_open")),
                    now_utc=now,
                    latest_alert_delivery_status=deliv_label,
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

    async def poll_high_priority_quotes_for_open_positions(self, db: Session) -> dict[str, Any]:
        """Priority-1 fast quote poll (3-5s target) ONLY for open paper + actual positions.

        Uses Groww /v1/live-data/quote (verified volume + 5-level depth) via shared rate limiter.
        Never exhausts API budget; gracefully aborts on 401/expired token.
        """
        open_actual_syms = [
            p.trading_symbol.upper()
            for p in db.query(ActualGrowwPosition).filter(ActualGrowwPosition.quantity != 0).all()
        ]
        open_paper_syms = [
            p.trading_symbol.upper()
            for p in db.query(PaperPosition).filter(PaperPosition.quantity != 0).all()
        ]
        all_open_syms = sorted(set(open_actual_syms + open_paper_syms))
        if not all_open_syms:
            return {"ok": True, "polled": 0, "symbols": []}

        conn = db.query(BrokerConnection).filter_by(provider="groww").first()
        token = decrypt_secret(conn.encrypted_access_token) if conn else ""
        if not token:
            return {"ok": False, "polled": 0, "error": "Groww access token unavailable."}

        client = GrowwAPIClient(access_token=token)
        polled = 0
        for sym in all_open_syms:
            if groww_rate_limiter.remaining_minute_budget("live_data") <= 2:
                break
            inst = (
                db.query(InstrumentMaster)
                .filter_by(exchange="NSE", segment="CASH", trading_symbol=sym)
                .first()
            )
            if not inst:
                continue
            try:
                q = await client.get_quote(sym, exchange="NSE", segment="CASH")
                if q.ltp is not None and q.ltp > 0:
                    db.add(
                        MarketObservation(
                            instrument_id=inst.id,
                            source="groww_rest_quote",
                            data_classification="LIVE",
                            quality_status=q.quality_status or "VALID",
                            ltp=q.ltp,
                            open_price=q.open_price,
                            high_price=q.high_price,
                            low_price=q.low_price,
                            prev_close=q.prev_close,
                            average_price=q.average_price,
                            change_abs=q.change_abs,
                            change_pct=q.change_pct,
                            volume=q.volume,
                            traded_value=q.traded_value,
                            bid_price=q.bid_price,
                            ask_price=q.ask_price,
                            bid_qty=q.bid_qty,
                            ask_qty=q.ask_qty,
                            provider_timestamp=q.provider_timestamp,
                            received_at=q.received_at,
                            raw_metadata=q.raw_metadata or {},
                        )
                    )
                    polled += 1
            except Exception as exc:
                logger.debug("High-priority open-position quote poll failed for %s: %s", sym, exc)
                if "401" in str(exc) or "EXPIRED" in str(exc).upper():
                    break
        if polled > 0:
            db.commit()
        return {"ok": True, "polled": polled, "symbols": all_open_syms}

    async def evaluate_open_paper_positions(
        self,
        db: Session,
        *,
        now_utc: datetime | None = None,
    ) -> dict[str, Any]:
        """Evaluate all open PaperPosition rows (strictly separated from Actual Groww positions).

        Never disables/delays hard stop-loss protection; uses Groww primary quotes first and
        Yahoo backup (explicitly tagged delayed) only when Groww is unavailable.
        """
        now = now_utc or datetime.now(timezone.utc)
        phase = get_market_phase(now)
        active_mode = get_active_data_mode(db)
        settings_row = db.query(UserSetting).first()
        sq_hhmm = settings_row.intraday_squareoff_time_ist if settings_row else "15:15"
        candle_sources = CANDLE_SOURCES_BY_MODE.get(active_mode, ("groww_historical_candles", "groww_live_canonical"))

        paper_rows = (
            db.query(PaperPosition)
            .filter(PaperPosition.quantity != 0)
            .order_by(PaperPosition.trading_symbol.asc())
            .all()
        )
        monitored_paper: list[dict[str, Any]] = []
        dispatched_alerts: list[dict[str, Any]] = []

        for pp in paper_rows:
            sym = pp.trading_symbol.upper()
            inst = (
                db.query(InstrumentMaster)
                .filter_by(exchange="NSE", segment="CASH", trading_symbol=sym)
                .first()
                or db.query(InstrumentMaster)
                .filter_by(segment="CASH", trading_symbol=sym)
                .first()
            )
            ltp: float | None = None
            price_source = "NO_DATA"
            price_ts: datetime | None = None
            cum_vol: int | None = None
            buy_depth_5: int | None = None
            sell_depth_5: int | None = None

            if inst is not None:
                g_obs = (
                    db.query(MarketObservation)
                    .filter(
                        MarketObservation.instrument_id == inst.id,
                        MarketObservation.source.in_(("groww_rest_quote", "groww_ws_ltp", "groww_rest_ltp", "groww_rest_ohlc")),
                    )
                    .order_by(MarketObservation.id.desc())
                    .first()
                )
                if g_obs is not None and g_obs.ltp is not None:
                    ltp = float(g_obs.ltp)
                    price_source = g_obs.source
                    price_ts = g_obs.provider_timestamp or g_obs.received_at
                    cum_vol = g_obs.volume
                    rm = g_obs.raw_metadata or {}
                    buy_depth_5 = rm.get("depth_buy_qty_5") or rm.get("total_buy_quantity") or g_obs.bid_qty
                    sell_depth_5 = rm.get("depth_sell_qty_5") or rm.get("total_sell_quantity") or g_obs.ask_qty
                else:
                    y_obs = (
                        db.query(MarketObservation)
                        .filter(
                            MarketObservation.instrument_id == inst.id,
                            MarketObservation.source.in_(("yahoo_finance_demo_quote", "yahoo_finance_demo_candle")),
                        )
                        .order_by(MarketObservation.id.desc())
                        .first()
                    )
                    if y_obs is not None and y_obs.ltp is not None:
                        ltp = float(y_obs.ltp)
                        price_source = f"DELAYED_BACKUP:{y_obs.source}"
                        price_ts = y_obs.provider_timestamp or y_obs.received_at
                        cum_vol = y_obs.volume

            vwap_val = support_lvl = resistance_lvl = comp_close = comp_open = recent_drop_5m = None
            comp_ts = None
            lower_low_flag = ema_det_flag = False
            if inst is not None:
                c_rows = (
                    db.query(OHLCVCandle)
                    .filter(
                        OHLCVCandle.instrument_id == inst.id,
                        OHLCVCandle.interval.in_(("1m", "5m")),
                        OHLCVCandle.source.in_(candle_sources),
                        OHLCVCandle.is_complete.is_(True),
                    )
                    .order_by(OHLCVCandle.timestamp.desc())
                    .limit(60)
                    .all()
                )
                c_rows.reverse()
                if c_rows:
                    comp_close = float(c_rows[-1].close)
                    comp_open = float(c_rows[-1].open)
                    comp_ts = c_rows[-1].timestamp.astimezone(IST).isoformat()
                    bars = [
                        CandleBar(
                            timestamp=c.timestamp.replace(tzinfo=timezone.utc) if c.timestamp.tzinfo is None else c.timestamp,
                            open=float(c.open), high=float(c.high), low=float(c.low), close=float(c.close),
                            volume=c.volume, interval=c.interval, is_complete=c.is_complete,
                            volume_source=c.volume_source, source=c.source,
                            data_classification=c.data_classification, quality_status=c.quality_status,
                        )
                        for c in c_rows
                    ]
                    vs = compute_vwap(bars)
                    vwap_val = vs[-1] if vs else None
                    prior = bars[:-1][-20:] if len(bars) >= 5 else []
                    if prior:
                        support_lvl = round(min(b.low for b in prior), 2)
                        resistance_lvl = round(max(b.high for b in prior), 2)
                    if len(bars) >= 4 and bars[-4].close > 0:
                        recent_drop_5m = round(((bars[-1].close - bars[-4].close) / bars[-4].close) * 100.0, 2)
                    if len(bars) >= 3:
                        lower_low_flag = (
                            (bars[-1].low < bars[-2].low < bars[-3].low)
                            if pp.quantity > 0
                            else (bars[-1].high > bars[-2].high > bars[-3].high)
                        )
                    if len(bars) >= 21:
                        e9 = compute_ema([b.close for b in bars], 9)
                        e21 = compute_ema([b.close for b in bars], 21)
                        if e9[-1] is not None and e21[-1] is not None:
                            ema_det_flag = (e9[-1] < e21[-1]) if pp.quantity > 0 else (e9[-1] > e21[-1])

            side = "BUY" if pp.quantity > 0 else "SHORT"
            avg_px = float(pp.avg_entry_price)
            unr_preview = (
                round(((ltp - avg_px) * abs(pp.quantity)) if pp.quantity > 0 else ((avg_px - ltp) * abs(pp.quantity)), 2)
                if (ltp is not None and avg_px > 0)
                else None
            )
            telem = self.telemetry.record_and_analyze(
                key=f"PAPER:{pp.id}:{sym}",
                side=side,
                ts=price_ts or now,
                ltp=ltp,
                cumulative_volume=cum_vol,
                buy_depth_5=int(buy_depth_5) if buy_depth_5 is not None else None,
                sell_depth_5=int(sell_depth_5) if sell_depth_5 is not None else None,
                unrealised_pnl_inr=unr_preview,
                cfg=self.config,
            )
            mkt_weak = evaluate_broad_market_weakness(
                db,
                sector=(inst.sector if inst else None),
                cfg=self.config,
                now_utc=now,
            )

            res = evaluate_single_position_surveillance(
                SurveillanceInput(
                    symbol=sym,
                    exchange=pp.exchange,
                    product="MIS" if pp.product_type.upper() == "INTRADAY" else "CNC",
                    side=side,
                    net_quantity=pp.quantity,
                    average_price=avg_px,
                    current_ltp=ltp,
                    price_source=price_source,
                    price_timestamp=price_ts,
                    broker_sync_timestamp=pp.opened_at,
                    broker_connected=True,
                    reconciliation_status="PAPER_SIMULATOR",
                    stop_loss=float(pp.stop_loss) if pp.stop_loss is not None else None,
                    stop_loss_source="PAPER_TRADE_PLAN" if pp.stop_loss is not None else "UNCONFIGURED",
                    target_price=float(pp.target_price) if pp.target_price is not None else None,
                    target_source="PAPER_TRADE_PLAN" if pp.target_price is not None else "UNCONFIGURED",
                    vwap=vwap_val,
                    support_level=support_lvl,
                    resistance_level=resistance_lvl,
                    latest_completed_close=comp_close,
                    latest_completed_open=comp_open,
                    latest_completed_ts=comp_ts,
                    recent_drop_pct_5m=recent_drop_5m,
                    squareoff_hhmm=sq_hhmm,
                    market_is_open=bool(phase.get("is_open")),
                    now_utc=now,
                    position_domain="PAPER_SIMULATOR",
                    heavy_selling_detected=telem["heavy_selling_detected"],
                    volume_pace_ratio=telem["volume_pace_ratio"],
                    order_book_pressure_detected=telem["order_book_pressure_detected"],
                    order_book_sell_ratio=telem["order_book_sell_ratio"],
                    bid_depth_shrinking=telem["bid_depth_shrinking"],
                    mfe_peak_inr=telem["mfe_peak_inr"],
                    mfe_giveback_pct=telem["mfe_giveback_pct"],
                    mfe_giveback_threshold_pct=self.config.mfe_giveback_trigger_pct,
                    lower_low_formed=lower_low_flag,
                    ema_deteriorating=ema_det_flag,
                    broad_market_selloff=mkt_weak["market_selloff_detected"],
                    nifty_change_window_pct=mkt_weak["nifty_change_window_pct"],
                    nifty_below_vwap=mkt_weak["nifty_below_vwap"],
                )
            )
            res["position_id"] = pp.id
            res["company_name"] = inst.company_name if inst and inst.company_name else sym
            monitored_paper.append(res)

            for a in res["triggered_alerts"]:
                disp = await self.dispatch_alert(
                    db,
                    symbol=sym,
                    position_label=f"PAPER {pp.product_type} {side} ({pp.quantity})",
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

        paper_snap = {
            "evaluated_at_ist": now.astimezone(IST).isoformat(),
            "open_paper_count": len(monitored_paper),
            "paper_open_positions_surveillance": monitored_paper,
            "dispatched_alerts": dispatched_alerts,
            "live_order_execution_enabled": False,
        }
        self.last_paper_snapshot = paper_snap
        return paper_snap

    def get_warning_summary(self) -> dict[str, Any]:
        """Dashboard summary of open positions under surveillance and active Upgrade-2 warnings."""
        actual_items = (self.last_snapshot or {}).get("actual_open_intraday_trades") or []
        paper_items = (getattr(self, "last_paper_snapshot", None) or {}).get("paper_open_positions_surveillance") or []
        all_items = list(actual_items) + list(paper_items)

        heavy_selling = 0
        order_book = 0
        mfe_giveback = 0
        market_weakness = 0
        for item in all_items:
            ev_types = {a.get("event_type") for a in (item.get("triggered_alerts") or [])}
            if "HEAVY_SELLING_DETECTED" in ev_types or "HEAVY_BUYING_DETECTED" in ev_types:
                heavy_selling += 1
            if "SELL_SIDE_ORDER_BOOK_PRESSURE" in ev_types or "BUY_SIDE_ORDER_BOOK_PRESSURE" in ev_types:
                order_book += 1
            if "MFE_GIVEBACK_URGENT_EXIT" in ev_types:
                mfe_giveback += 1
            if "MARKET_WIDE_SELLOFF" in ev_types:
                market_weakness += 1

        from dataclasses import asdict as _asdict
        from app.providers.groww.client import groww_rate_limiter as _rl

        cfg_obj = getattr(self, "config", None)
        return {
            "last_run_at_ist": self.last_run_at.astimezone(IST).isoformat() if self.last_run_at else None,
            "open_actual_positions_count": len(actual_items),
            "open_paper_positions_count": len(paper_items),
            "total_positions_under_surveillance": len(all_items),
            "active_warnings": {
                "heavy_selling_warnings": heavy_selling,
                "order_book_imbalance_warnings": order_book,
                "mfe_giveback_warnings": mfe_giveback,
                "market_weakness_warnings": market_weakness,
            },
            "config": _asdict(cfg_obj) if cfg_obj is not None else {},
            "api_rate_limiter": _rl.stats(),
        }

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
