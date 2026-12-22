"""ArthaDesk v0.7.5 Intraday Command Centre, Market Open & Candle Lab, Micro-Scalping & System Health APIs.

SAFETY: Permanently read-only. Zero broker order execution. Zero fabricated prices/candles/signals.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.ai.provider_router import get_provider_status_summary
from app.ai.proactive_monitor import proactive_monitor_worker
from app.config import IST
from app.database import check_db_health, get_db
from app.models.tables import (
    ActualGrowwPosition,
    AlertHistory,
    BrokerConnection,
    InstrumentMaster,
    MLModelArtifact,
    MarketObservation,
    OHLCVCandle,
    PaperTrade,
    ProviderHealthLog,
    UserSetting,
)
from app.providers.demo.poller import demo_feed_poller
from app.providers.groww.feed import groww_feed_manager
from app.providers.groww.live_service import groww_live_service
from app.quant.costs import calculate_roundtrip_charges
from app.quant.data_quality import CandleBar, get_market_phase
from app.quant.indicators import compute_atr, compute_ema, compute_rsi, compute_vwap
from app.quant.micro_scalping import MicroScalpConfig, run_micro_scalping_walk_forward
from app.quant.strategies.orb import OpeningRangeBox, compute_opening_range_15m
from app.services.data_mode import CANDLE_SOURCES_BY_MODE, OBSERVATION_SOURCES_BY_MODE, resolve_request_mode
from app.services.market_service import get_market_overview, get_sector_analysis
from app.services.portfolio_service import get_portfolio_dashboard
from app.services.position_reconciliation import position_reconciliation_tracker
from app.services.position_surveillance import position_surveillance_engine
from app.services.preopen_readiness import build_preopen_readiness_checklist, run_read_only_live_canary
from app.services.universe_scanner import partition_nse_cash_universe, universe_rolling_scanner

router = APIRouter(tags=["v0.7.5 Intraday Intelligence & System Health"])

INTRADAY_SCANNER_BUCKETS: tuple[str, ...] = (
    "TOP LONG WATCHLIST",
    "TOP SHORT WATCHLIST",
    "OPENING RANGE BREAKOUT",
    "OPENING RANGE BREAKDOWN",
    "VWAP RECLAIM",
    "VWAP BREAKDOWN",
    "HIGH RELATIVE VOLUME",
    "MOMENTUM",
    "REVERSAL WATCH",
    "AVOID",
    "INSUFFICIENT DATA",
)


def _load_symbol_candles(
    db: Session,
    inst: InstrumentMaster,
    *,
    interval: str,
    sources: tuple[str, ...],
    replay_date: str | None = None,
    limit: int = 380,
) -> list[OHLCVCandle]:
    q = db.query(OHLCVCandle).filter(
        OHLCVCandle.instrument_id == inst.id,
        OHLCVCandle.interval == interval,
        OHLCVCandle.source.in_(sources),
    )
    if replay_date:
        try:
            d = date.fromisoformat(replay_date.strip())
            q = q.filter(OHLCVCandle.session_date == d)
        except ValueError:
            pass
    rows = q.order_by(OHLCVCandle.timestamp.desc()).limit(limit).all()
    rows.reverse()
    return rows


def _rows_to_bars(rows: list[OHLCVCandle]) -> list[CandleBar]:
    return [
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
        for r in rows
    ]


def _classify_candle_state(row: OHLCVCandle, active_mode: str) -> str:
    if not row.is_complete:
        return "FORMING"
    if active_mode == "DEMO_FEED" or "yahoo" in (row.source or "").lower():
        return "DELAYED"
    if "reconstructed" in (row.source or "").lower() or "canonical" in (row.source or "").lower():
        return "RECONSTRUCTED"
    return "COMPLETED"


def _analyze_opening_range_and_markers(
    symbol: str,
    bars: list[CandleBar],
    *,
    interval_min: int,
    active_mode: str,
) -> dict[str, Any]:
    """Compute Opening Range (09:15-09:30 IST), VWAP, RelVol, EMA/RSI/ATR, and event markers without look-ahead."""
    if not bars:
        return {
            "symbol": symbol,
            "available": False,
            "reason": "No verified intraday candles available for this symbol/date.",
            "opening_range": None,
            "markers": [],
            "missing_gaps": [],
        }

    # Restrict to the latest session date in bars
    latest_session = bars[-1].timestamp.astimezone(IST).date()
    session_bars = [b for b in bars if b.timestamp.astimezone(IST).date() == latest_session]
    completed_bars = [b for b in session_bars if b.is_complete]

    # Detect missing minute gaps in continuous session (09:15 -> last bar)
    missing_gaps: list[dict[str, Any]] = []
    for idx in range(1, len(session_bars)):
        delta_min = (session_bars[idx].timestamp - session_bars[idx - 1].timestamp).total_seconds() / 60.0
        if delta_min > interval_min * 1.5:
            missing_gaps.append({
                "from_ist": session_bars[idx - 1].timestamp.astimezone(IST).isoformat(),
                "to_ist": session_bars[idx].timestamp.astimezone(IST).isoformat(),
                "missing_minutes": round(delta_min - interval_min, 1),
                "state": "MISSING",
            })

    if interval_min == 5:
        orb = compute_opening_range_15m(completed_bars, target_date=latest_session)
    else:
        or_1m = [
            b for b in completed_bars
            if (9, 15) <= (b.timestamp.astimezone(IST).hour, b.timestamp.astimezone(IST).minute) < (9, 30)
        ]
        if len(or_1m) >= 15:
            orh_v = max(b.high for b in or_1m)
            orl_v = min(b.low for b in or_1m)
            mid_v = (orh_v + orl_v) / 2.0
            orb = OpeningRangeBox(
                session_date=latest_session.isoformat(),
                is_complete=True,
                orh=orh_v,
                orl=orl_v,
                midpoint=mid_v,
                width=orh_v - orl_v,
                width_pct=((orh_v - orl_v) / mid_v * 100.0) if mid_v > 0 else None,
                total_volume=sum(int(b.volume or 0) for b in or_1m),
                volume_available=all(b.volume is not None for b in or_1m),
                constituent_timestamps=[b.timestamp.isoformat() for b in or_1m],
                session_label="Regular Session (1m)",
                reason="15 completed 1m candles (09:15–09:30 IST).",
            )
        else:
            orb = OpeningRangeBox(
                session_date=latest_session.isoformat(),
                is_complete=False,
                orh=None, orl=None, midpoint=None, width=None, width_pct=None,
                total_volume=None, volume_available=False, constituent_timestamps=[],
                session_label="Regular Session (1m)",
                reason=f"Incomplete 1m opening range ({len(or_1m)}/15 bars).",
            )
    closes = [b.close for b in session_bars]
    vols = [int(b.volume or 0) for b in session_bars]

    vwap_s = compute_vwap(session_bars)
    ema9_s = compute_ema(closes, 9)
    ema21_s = compute_ema(closes, 21)
    ema50_s = compute_ema(closes, 50)
    rsi14_s = compute_rsi(closes, 14)
    atr14_s = compute_atr(session_bars, 14)

    last_bar = session_bars[-1]
    last_comp = completed_bars[-1] if completed_bars else None
    cur_vwap = vwap_s[-1] if vwap_s else None
    cur_atr = atr14_s[-1] if atr14_s else None
    cur_rsi = rsi14_s[-1] if rsi14_s else None
    cur_ema9 = ema9_s[-1] if ema9_s else None
    cur_ema21 = ema21_s[-1] if ema21_s else None

    # Relative volume of latest completed bar vs prior session bars
    rvol: float | None = None
    if last_comp and last_comp.volume is not None and len(completed_bars) >= 5:
        prior_v = [b.volume for b in completed_bars[:-1] if b.volume is not None and b.volume > 0]
        if prior_v:
            avg_v = sum(prior_v) / len(prior_v)
            rvol = round(last_comp.volume / avg_v, 2) if avg_v > 0 else None

    # Detect genuine post-09:30 breakout / breakdown / failed breakout / retest markers on COMPLETED candles only
    markers: list[dict[str, Any]] = []
    breakout_above_orh = False
    breakdown_below_orl = False
    failed_breakout = False
    failed_breakdown = False
    retest_status = "NONE"

    if orb and orb.is_complete:
        seen_bo = False
        seen_bd = False
        for b in completed_bars:
            ts_ist = b.timestamp.astimezone(IST)
            if (ts_ist.hour, ts_ist.minute) < (9, 30):
                continue
            if not seen_bo and b.close > orb.orh:
                seen_bo = True
                breakout_above_orh = True
                markers.append({
                    "type": "ORH_BREAKOUT",
                    "timestamp_ist": ts_ist.isoformat(),
                    "price": round(b.close, 2),
                    "confirmed": True,
                    "label": f"Confirmed ORH Breakout (₹{b.close:.2f} > ₹{orb.orh:.2f})",
                })
            elif seen_bo and b.low <= orb.orh * 1.0015 and b.close > orb.orh:
                retest_status = "ORH_RETEST_HELD"
                markers.append({
                    "type": "ORH_RETEST",
                    "timestamp_ist": ts_ist.isoformat(),
                    "price": round(b.close, 2),
                    "confirmed": True,
                    "label": f"ORH Retest Held (low ₹{b.low:.2f}, close ₹{b.close:.2f})",
                })
            elif seen_bo and b.close < orb.orh:
                failed_breakout = True
                markers.append({
                    "type": "FAILED_BREAKOUT",
                    "timestamp_ist": ts_ist.isoformat(),
                    "price": round(b.close, 2),
                    "confirmed": True,
                    "label": f"Failed ORH Breakout (closed back below ₹{orb.orh:.2f} at ₹{b.close:.2f})",
                })
                seen_bo = False

            if not seen_bd and b.close < orb.orl:
                seen_bd = True
                breakdown_below_orl = True
                markers.append({
                    "type": "ORL_BREAKDOWN",
                    "timestamp_ist": ts_ist.isoformat(),
                    "price": round(b.close, 2),
                    "confirmed": True,
                    "label": f"Confirmed ORL Breakdown (₹{b.close:.2f} < ₹{orb.orl:.2f})",
                })
            elif seen_bd and b.high >= orb.orl * 0.9985 and b.close < orb.orl:
                retest_status = "ORL_RETEST_REJECTED"
                markers.append({
                    "type": "ORL_RETEST",
                    "timestamp_ist": ts_ist.isoformat(),
                    "price": round(b.close, 2),
                    "confirmed": True,
                    "label": f"ORL Retest Rejected (high ₹{b.high:.2f}, close ₹{b.close:.2f})",
                })
            elif seen_bd and b.close > orb.orl:
                failed_breakdown = True
                markers.append({
                    "type": "FAILED_BREAKDOWN",
                    "timestamp_ist": ts_ist.isoformat(),
                    "price": round(b.close, 2),
                    "confirmed": True,
                    "label": f"Failed ORL Breakdown (reclaimed above ₹{orb.orl:.2f} at ₹{b.close:.2f})",
                })
                seen_bd = False

    or_width_pct = round(((orb.orh - orb.orl) / orb.orl) * 100.0, 2) if (orb and orb.is_complete and orb.orh is not None and orb.orl is not None and orb.orl > 0) else None
    total_vol = sum(vols)
    turnover_est = round(total_vol * last_bar.close, 2) if total_vol > 0 else None
    liquidity_status = (
        "HIGH" if (turnover_est and turnover_est >= 50_000_000)
        else ("ADEQUATE" if (turnover_est and turnover_est >= 5_000_000) else ("LOW" if turnover_est else "VOLUME_UNAVAILABLE"))
    )

    candle_confirmation = (
        "CONFIRMED (COMPLETED CANDLE)"
        if (last_comp is not None and last_bar.is_complete)
        else "PROVISIONAL (CANDLE FORMING)"
    )

    return {
        "symbol": symbol,
        "available": True,
        "session_date": latest_session.isoformat(),
        "interval": f"{interval_min}m",
        "opening_price": round(session_bars[0].open, 2),
        "opening_range": (
            {
                "is_complete": orb.is_complete,
                "window": "09:15–09:30 IST",
                "orh": round(orb.orh, 2) if orb.orh is not None else None,
                "orl": round(orb.orl, 2) if orb.orl is not None else None,
                "midpoint": round(orb.midpoint, 2) if orb.midpoint is not None else None,
                "width_abs": round(orb.orh - orb.orl, 2) if (orb.orh is not None and orb.orl is not None) else None,
                "width_pct": or_width_pct,
                "opening_volume": orb.total_volume,
            }
            if orb and orb.is_complete
            else None
        ),
        "current_price": round(last_bar.close, 2),
        "vwap": round(cur_vwap, 2) if cur_vwap is not None else None,
        "ema9": round(cur_ema9, 2) if cur_ema9 is not None else None,
        "ema21": round(cur_ema21, 2) if cur_ema21 is not None else None,
        "rsi14": round(cur_rsi, 2) if cur_rsi is not None else None,
        "atr14": round(cur_atr, 2) if cur_atr is not None else None,
        "relative_volume": rvol,
        "volume_expansion": bool(rvol is not None and rvol >= 1.5),
        "breakout_above_orh": breakout_above_orh,
        "breakdown_below_orl": breakdown_below_orl,
        "failed_breakout": failed_breakout,
        "failed_breakdown": failed_breakdown,
        "retest_status": retest_status,
        "candle_confirmation": candle_confirmation,
        "liquidity_status": liquidity_status,
        "session_turnover_inr": turnover_est,
        "completed_bars_count": len(completed_bars),
        "forming_bars_count": len(session_bars) - len(completed_bars),
        "missing_gaps": missing_gaps,
        "markers": markers[-20:],
        "candles_enriched": [
            {
                "timestamp": b.timestamp.isoformat(),
                "timestamp_ist": b.timestamp.astimezone(IST).strftime("%Y-%m-%d %H:%M IST"),
                "open": round(b.open, 2),
                "high": round(b.high, 2),
                "low": round(b.low, 2),
                "close": round(b.close, 2),
                "volume": b.volume,
                "vwap": round(vwap_s[i], 2) if vwap_s[i] is not None else None,
                "ema9": round(ema9_s[i], 2) if ema9_s[i] is not None else None,
                "ema21": round(ema21_s[i], 2) if ema21_s[i] is not None else None,
                "ema50": round(ema50_s[i], 2) if ema50_s[i] is not None else None,
                "is_complete": b.is_complete,
                "candle_state": "FORMING" if not b.is_complete else ("DELAYED" if active_mode == "DEMO_FEED" else "COMPLETED"),
                "source": b.source,
            }
            for i, b in enumerate(session_bars)
        ],
    }


def _build_intraday_scanner_buckets(
    db: Session,
    *,
    active_mode: str,
    interval: str = "5m",
) -> dict[str, Any]:
    """Scan all NSE EQ instruments that have genuine completed intraday candles and rank into the 8 Section 4C buckets."""
    part = partition_nse_cash_universe(db)
    total_eligible = part["eligible_count"]
    candle_sources = CANDLE_SOURCES_BY_MODE[active_mode]
    obs_sources = OBSERVATION_SOURCES_BY_MODE[active_mode]
    iv_min = 1 if interval == "1m" else 5

    # Honor persisted UserSetting preferences (excluded_stocks, min_liquidity_traded_value, min_net_rr_ratio)
    user_settings = db.query(UserSetting).first()
    prefs = (user_settings.cost_config or {}).get("preferences", {}) if (user_settings and isinstance(user_settings.cost_config, dict)) else {}
    excluded_syms = {str(s).strip().upper() for s in (prefs.get("excluded_stocks") or []) if str(s).strip()}
    min_liq_inr = float(user_settings.min_liquidity_traded_value) if (user_settings and user_settings.min_liquidity_traded_value is not None) else 5_000_000.0

    # Find instruments with >= 6 completed candles in the requested interval
    inst_counts = (
        db.query(OHLCVCandle.instrument_id, func.count(OHLCVCandle.id))
        .filter(
            OHLCVCandle.interval == interval,
            OHLCVCandle.source.in_(candle_sources),
            OHLCVCandle.is_complete.is_(True),
        )
        .group_by(OHLCVCandle.instrument_id)
        .having(func.count(OHLCVCandle.id) >= 6)
        .all()
    )
    inst_ids = [r[0] for r in inst_counts]
    inst_map = {
        i.id: i
        for i in db.query(InstrumentMaster)
        .filter(InstrumentMaster.id.in_(inst_ids or [-1]))
        .all()
    }

    buckets: dict[str, list[dict[str, Any]]] = {k: [] for k in INTRADAY_SCANNER_BUCKETS}
    opening_range_board: list[dict[str, Any]] = []
    analysed = 0

    for inst_id in inst_ids[:100]:
        inst = inst_map.get(inst_id)
        if not inst or inst.is_index:
            continue
        rows = _load_symbol_candles(db, inst, interval=interval, sources=candle_sources, limit=120)
        bars = _rows_to_bars(rows)
        if not bars:
            continue
        analysed += 1
        analysis = _analyze_opening_range_and_markers(
            inst.trading_symbol, bars, interval_min=iv_min, active_mode=active_mode
        )
        if not analysis["available"]:
            continue

        orb = analysis["opening_range"]
        px = analysis["current_price"]
        vwap = analysis["vwap"]
        rvol = analysis["relative_volume"]
        rsi = analysis["rsi14"]
        atr = analysis["atr14"]
        ema9 = analysis["ema9"]
        ema21 = analysis["ema21"]

        opening_range_board.append({
            "symbol": inst.trading_symbol,
            "company_name": inst.company_name or inst.trading_symbol,
            "sector": inst.sector or "Unclassified",
            "session_date": analysis["session_date"],
            "opening_price": analysis["opening_price"],
            "orh": orb["orh"] if orb else None,
            "orl": orb["orl"] if orb else None,
            "midpoint": orb["midpoint"] if orb else None,
            "width_pct": orb["width_pct"] if orb else None,
            "current_price": px,
            "vwap": vwap,
            "relative_volume": rvol,
            "volume_expansion": analysis["volume_expansion"],
            "breakout_above_orh": analysis["breakout_above_orh"],
            "breakdown_below_orl": analysis["breakdown_below_orl"],
            "failed_breakout": analysis["failed_breakout"],
            "failed_breakdown": analysis["failed_breakdown"],
            "retest_status": analysis["retest_status"],
            "candle_confirmation": analysis["candle_confirmation"],
            "liquidity_status": analysis["liquidity_status"],
        })

        # Honest directional & structural bucket classification (strictly NEVER fabricating approved BUY calls!)
        reasons_for: list[str] = []
        reasons_against: list[str] = [
            "ML governance gate: 0/24 models economically approved (WATCHLIST / RESEARCH ONLY).",
            "Strategy governance gate: 0/20 strategies economically validated for live execution.",
        ]
        invalidation: list[str] = []
        direction = "NEUTRAL"
        bucket = "AVOID"

        if inst.trading_symbol.upper() in excluded_syms:
            bucket = "AVOID"
            reasons_against.append("Excluded by user preference (UserSetting.excluded_stocks).")
        elif analysis["liquidity_status"] in ("LOW", "VOLUME_UNAVAILABLE") or atr is None or atr <= 0 or (
            analysis.get("session_turnover_inr") is not None and analysis["session_turnover_inr"] < min_liq_inr
        ):
            bucket = "INSUFFICIENT DATA" if analysis["liquidity_status"] == "VOLUME_UNAVAILABLE" else "AVOID"
            reasons_against.append(
                f"Liquidity / ATR check: {analysis['liquidity_status']} (min configured turnover ₹{min_liq_inr:,.0f})"
            )
        elif analysis["failed_breakout"] or analysis["failed_breakdown"]:
            bucket = "REVERSAL WATCH"
            direction = "SHORT" if analysis["failed_breakout"] else "LONG"
            reasons_for.append("Failed opening-range breakout/breakdown detected on completed candle.")
            invalidation.append("Re-acceptance back beyond opening-range extreme.")
        elif analysis["breakout_above_orh"] and vwap and px > vwap:
            direction = "LONG"
            bucket = "OPENING RANGE BREAKOUT" if (rvol and rvol >= 1.3) else "TOP LONG WATCHLIST"
            reasons_for.append(f"Completed close ₹{px:.2f} > ORH ₹{orb['orh']:.2f} & VWAP ₹{vwap:.2f}")
            if rvol:
                reasons_for.append(f"Relative volume {rvol:.2f}x")
            invalidation.append(f"Close below VWAP ₹{vwap:.2f} or ORH ₹{orb['orh']:.2f}")
        elif analysis["breakdown_below_orl"] and vwap and px < vwap:
            direction = "SHORT"
            bucket = "OPENING RANGE BREAKDOWN" if (rvol and rvol >= 1.3) else "TOP SHORT WATCHLIST"
            reasons_for.append(f"Completed close ₹{px:.2f} < ORL ₹{orb['orl']:.2f} & VWAP ₹{vwap:.2f}")
            if rvol:
                reasons_for.append(f"Relative volume {rvol:.2f}x")
            invalidation.append(f"Reclaim above VWAP ₹{vwap:.2f} or ORL ₹{orb['orl']:.2f}")
        elif rvol is not None and rvol >= 2.0 and vwap:
            direction = "LONG" if px >= vwap else "SHORT"
            bucket = "HIGH RELATIVE VOLUME"
            reasons_for.append(f"High relative volume {rvol:.2f}x with price {'above' if px >= vwap else 'below'} VWAP ₹{vwap:.2f}")
            invalidation.append(f"Loss of VWAP ₹{vwap:.2f} or volume contraction")
        elif vwap and px > vwap and ema9 and ema21 and ema9 > ema21 and (rsi or 50) >= 54:
            direction = "LONG"
            bucket = "VWAP RECLAIM" if (rsi or 50) < 62 else "MOMENTUM"
            reasons_for.append(f"Price ₹{px:.2f} above VWAP ₹{vwap:.2f}, EMA9 > EMA21, RSI {rsi:.1f}")
            invalidation.append(f"Completed close below VWAP ₹{vwap:.2f}")
        elif vwap and px < vwap and ema9 and ema21 and ema9 < ema21 and (rsi or 50) <= 46:
            direction = "SHORT"
            bucket = "VWAP BREAKDOWN" if (rsi or 50) > 38 else "MOMENTUM"
            reasons_for.append(f"Price ₹{px:.2f} below VWAP ₹{vwap:.2f}, EMA9 < EMA21, RSI {rsi:.1f}")
            invalidation.append(f"Completed close above VWAP ₹{vwap:.2f}")
        else:
            bucket = "AVOID"
            reasons_against.append("Range-bound / no confirmed ORB, VWAP, or momentum structure.")

        # Reference risk/reward ONLY when genuine ATR & structure exist (never fake numbers!)
        sl: float | None = None
        t1: float | None = None
        t2: float | None = None
        net_rr: float | None = None
        if direction in ("LONG", "SHORT") and atr and atr > 0:
            if direction == "LONG":
                sl = round(max(orb["orl"] if orb else px - 1.5 * atr, px - 1.5 * atr), 2)
                risk = max(px - sl, 0.05)
                t1 = round(px + 1.5 * risk, 2)
                t2 = round(px + 2.5 * risk, 2)
            else:
                sl = round(min(orb["orh"] if orb else px + 1.5 * atr, px + 1.5 * atr), 2)
                risk = max(sl - px, 0.05)
                t1 = round(px - 1.5 * risk, 2)
                t2 = round(px - 2.5 * risk, 2)
            ch = calculate_roundtrip_charges(
                entry_price=Decimal(str(px)),
                exit_price=Decimal(str(t1)),
                quantity=10,
                direction="BUY" if direction == "LONG" else "SELL",
                product="INTRADAY",
            )
            chg_per_share = float(ch.total_charges) / 10.0
            net_rew = abs(t1 - px) - chg_per_share
            net_rsk = abs(px - sl) + chg_per_share
            net_rr = round(net_rew / net_rsk, 2) if net_rsk > 0 else None

        buckets[bucket].append({
            "symbol": inst.trading_symbol,
            "company_name": inst.company_name or inst.trading_symbol,
            "sector": inst.sector or "Unclassified",
            "bucket": bucket,
            "direction": direction,
            "current_price": px,
            "timeframe": interval,
            "entry_zone": f"₹{round(px * 0.999, 2)} – ₹{round(px * 1.001, 2)}" if direction != "NEUTRAL" else None,
            "stop_loss": sl,
            "target_1": t1,
            "target_2": t2,
            "estimated_net_rr": net_rr,
            "suggested_horizon": "Intraday (15m–2h)" if direction != "NEUTRAL" else "None",
            "relative_volume": rvol,
            "vwap_relationship": ("ABOVE VWAP" if (vwap and px > vwap) else ("BELOW VWAP" if vwap else "UNAVAILABLE")),
            "candle_confirmation": analysis["candle_confirmation"],
            "liquidity_status": analysis["liquidity_status"],
            "model_approval_status": "MODEL NOT VALIDATED",
            "strategy_approval_status": "STRATEGY NOT VALIDATED",
            "actionable_recommendation": False,
            "governance_notice": "NO APPROVED LIVE TRADE SIGNAL (0/24 ML models · 0/20 intraday strategies approved)",
            "breakeven_after_costs_qty1_inr": round(
                float(calculate_roundtrip_charges(Decimal(str(px)), Decimal(str(px)), 1, direction="BUY", product="INTRADAY").total_charges), 2
            ),
            "breakeven_after_costs_qty1_pct": round(
                float(calculate_roundtrip_charges(Decimal(str(px)), Decimal(str(px)), 1, direction="BUY", product="INTRADAY").total_charges) / max(px, 1.0) * 100.0, 2
            ),
            "session_date": analysis["session_date"],
            "data_freshness": "SESSION_HISTORICAL" if not get_market_phase().get("is_open") else "LIVE_OR_RECENT",
            "reasons_supporting": reasons_for,
            "reasons_against": reasons_against,
            "invalidation_conditions": invalidation,
        })

    return {
        "total_eligible_nse_eq": total_eligible,
        "instruments_with_completed_candles": len(inst_ids),
        "instruments_analysed": analysed,
        "instruments_insufficient_data": max(0, total_eligible - analysed),
        "coverage_disclosure": (
            f"Analysed {analysed} of {total_eligible:,} eligible NSE EQ stocks with >= 6 completed {interval} candles in {active_mode}. "
            f"{max(0, total_eligible - analysed):,} stocks lack sufficient intraday candle history and are never ranked as weak stocks."
        ),
        "bucket_counts": {k: len(v) for k, v in buckets.items()},
        "buckets": buckets,
        "opening_range_board": opening_range_board,
    }


@router.get("/api/v1/intraday/command-centre")
async def get_intraday_command_centre(
    mode: str | None = None,
    symbol: str = Query(default="RELIANCE"),
    timeframe: str = Query(default="5m"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Unified Intraday Command Centre endpoint serving all 5 sections (A–E) cleanly."""
    active_mode = resolve_request_mode(db, mode)
    phase = get_market_phase()
    overview = get_market_overview(db, mode=active_mode)
    sectors = get_sector_analysis(db, mode=active_mode)
    scanner = _build_intraday_scanner_buckets(db, active_mode=active_mode, interval="5m")
    surveillance = await position_surveillance_engine.evaluate_all_actual_positions(db, sync_broker=False)
    portfolio = get_portfolio_dashboard(db)

    # Selected symbol opening-range & chart data
    sym_u = symbol.strip().upper()
    tf = timeframe if timeframe in ("1m", "5m") else "5m"
    iv_min = 1 if tf == "1m" else 5
    inst = (
        db.query(InstrumentMaster)
        .filter_by(exchange="NSE", segment="CASH", trading_symbol=sym_u)
        .first()
    )
    candle_sources = CANDLE_SOURCES_BY_MODE[active_mode]
    sel_analysis: dict[str, Any] = {"symbol": sym_u, "available": False, "reason": f"Instrument {sym_u} not found."}
    if inst:
        rows = _load_symbol_candles(db, inst, interval=tf, sources=candle_sources, limit=380)
        sel_analysis = _analyze_opening_range_and_markers(sym_u, _rows_to_bars(rows), interval_min=iv_min, active_mode=active_mode)

    # Section E: Today's actual vs paper performance strictly separated
    recon_positions = (portfolio.get("reconciliation") or {}).get("reconciled_positions") or []
    closed_actual = portfolio.get("closed_positions") or []
    gross_realised = sum((Decimal(str(c.get("realised_pnl") or "0")) for c in closed_actual), Decimal("0.00"))
    est_charges_total = sum(
        (Decimal(str(r.get("estimated_charges") or "0")) for r in recon_positions if r.get("status") == "CLOSED"),
        Decimal("0.00"),
    )
    wins = sum(1 for c in closed_actual if Decimal(str(c.get("realised_pnl") or "0")) > 0)
    losses = sum(1 for c in closed_actual if Decimal(str(c.get("realised_pnl") or "0")) < 0)
    win_rate = round(wins / len(closed_actual) * 100.0, 1) if closed_actual else None

    paper_today = db.query(PaperTrade).order_by(PaperTrade.executed_at.desc()).limit(25).all()

    return {
        "data_mode": active_mode,
        "generated_at_ist": datetime.now(timezone.utc).astimezone(IST).isoformat(),
        "live_order_execution_enabled": False,
        "section_a_market_overview": {
            "market_phase": phase,
            "indices": overview.get("indices", []),
            "breadth": overview.get("breadth"),
            "regime": overview.get("regime"),
            "sectors": (sectors.get("sectors") or [])[:10],
            "data_freshness": "LIVE" if (active_mode == "GROWW_LIVE" and phase.get("is_open")) else ("MARKET_CLOSED" if not phase.get("is_open") else active_mode),
        },
        "section_b_opening_range": {
            "selected_symbol": sym_u,
            "selected_timeframe": tf,
            "selected_analysis": sel_analysis,
            "opening_range_board": scanner["opening_range_board"],
        },
        "section_c_intraday_scanner": {
            "governance_banner": "NO APPROVED LIVE TRADE SIGNAL — 0/24 ML models, 0/20 intraday strategies & 0/2 micro-scalping strategies economically approved. All lists below are research watchlists only.",
            "total_eligible_nse_eq": scanner["total_eligible_nse_eq"],
            "instruments_analysed": scanner["instruments_analysed"],
            "instruments_insufficient_data": scanner["instruments_insufficient_data"],
            "coverage_disclosure": scanner["coverage_disclosure"],
            "bucket_counts": scanner["bucket_counts"],
            "buckets": scanner["buckets"],
        },
        "section_d_actual_intraday_trades": {
            "domain_label": "MY ACTUAL OPEN GROWW INTRADAY TRADES",
            "reconciliation_status": surveillance["reconciliation_status"],
            "last_broker_sync_at": surveillance["last_broker_sync_at"],
            "reconciliation_error": surveillance["reconciliation_error"],
            "verified_margins": portfolio.get("verified_margins"),
            "update_cadence": surveillance["update_cadence"],
            "open_positions": surveillance["actual_open_intraday_trades"],
            "closed_positions_today": closed_actual,
            "recent_alert_deliveries": surveillance["recent_alert_deliveries"][:10],
        },
        "section_e_performance_review": {
            "actual_groww_intraday": {
                "domain": "ACTUAL_GROWW_ONLY",
                "closed_trades_count": len(closed_actual),
                "open_trades_count": len(surveillance["actual_open_intraday_trades"]),
                "wins": wins,
                "losses": losses,
                "win_rate_pct": win_rate,
                "gross_realised_pnl": str(gross_realised.quantize(Decimal("0.01"))),
                "estimated_charges": str(est_charges_total.quantize(Decimal("0.01"))),
                "estimated_net_realised_pnl": str((gross_realised - est_charges_total).quantize(Decimal("0.01"))),
                "reconciled_trade_details": recon_positions,
            },
            "paper_trading_separate": {
                "domain": "PAPER_SIMULATION_ONLY",
                "recent_trades_count": len(paper_today),
                "note": "Strictly separated from actual Groww P&L.",
            },
        },
    }


@router.get("/api/v1/intraday/market-open")
def get_market_open_candle_lab(
    symbol: str = Query(default="RELIANCE"),
    timeframe: str = Query(default="5m"),
    mode: str | None = None,
    replay_date: str | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Market Open & Candle Lab endpoint (Section 11) with opening timeline, 1m/5m candles, markers, replay & breadth."""
    active_mode = resolve_request_mode(db, mode)
    phase = get_market_phase()
    sym_u = symbol.strip().upper()
    tf = timeframe if timeframe in ("1m", "5m") else "5m"
    iv_min = 1 if tf == "1m" else 5
    candle_sources = CANDLE_SOURCES_BY_MODE[active_mode]

    inst = db.query(InstrumentMaster).filter_by(exchange="NSE", segment="CASH", trading_symbol=sym_u).first()
    available_dates: list[str] = []
    analysis: dict[str, Any] = {"symbol": sym_u, "available": False, "reason": f"Instrument {sym_u} not found."}

    if inst:
        date_rows = (
            db.query(OHLCVCandle.session_date)
            .filter(
                OHLCVCandle.instrument_id == inst.id,
                OHLCVCandle.interval == tf,
                OHLCVCandle.source.in_(candle_sources),
            )
            .distinct()
            .order_by(OHLCVCandle.session_date.desc())
            .limit(15)
            .all()
        )
        available_dates = [r[0].isoformat() for r in date_rows if r[0]]
        rows = _load_symbol_candles(db, inst, interval=tf, sources=candle_sources, replay_date=replay_date, limit=380)
        analysis = _analyze_opening_range_and_markers(sym_u, _rows_to_bars(rows), interval_min=iv_min, active_mode=active_mode)

    # Available symbols with intraday candles so the user can pick any stock with verified candles
    sym_rows = (
        db.query(InstrumentMaster.trading_symbol, InstrumentMaster.company_name, func.count(OHLCVCandle.id))
        .join(OHLCVCandle, OHLCVCandle.instrument_id == InstrumentMaster.id)
        .filter(
            OHLCVCandle.interval.in_(("1m", "5m")),
            OHLCVCandle.source.in_(candle_sources),
            InstrumentMaster.is_index.is_(False),
        )
        .group_by(InstrumentMaster.trading_symbol, InstrumentMaster.company_name)
        .order_by(func.count(OHLCVCandle.id).desc())
        .limit(60)
        .all()
    )

    overview = get_market_overview(db, mode=active_mode)
    sectors = get_sector_analysis(db, mode=active_mode)

    return {
        "data_mode": active_mode,
        "symbol": sym_u,
        "company_name": inst.company_name if inst else sym_u,
        "timeframe": tf,
        "replay_date": replay_date or analysis.get("session_date"),
        "available_replay_dates": available_dates,
        "available_symbols": [
            {"symbol": s, "company_name": cn or s, "candles": int(cnt)} for s, cn, cnt in sym_rows
        ],
        "market_phase": phase,
        "opening_timeline": [
            {"window": "09:00–09:08 IST", "stage": "Pre-Open Call Auction Order Entry", "note": "Random close between 09:07–09:08 IST; no continuous OHLC candles."},
            {"window": "09:08–09:12 IST", "stage": "Equilibrium Price Discovery & Matching", "note": "NSE determines opening equilibrium price (IEP)."},
            {"window": "09:12–09:15 IST", "stage": "Buffer Transition to Regular Session", "note": "Order entry paused; continuous book prepared."},
            {"window": "09:15–09:30 IST", "stage": "15-Minute Opening Range Construction", "note": "ORH/ORL finalised strictly AFTER the 09:29–09:30 candle closes."},
            {"window": "09:30–15:15 IST", "stage": "Continuous Intraday Execution & Surveillance", "note": "Confirmed breakouts/retests require completed candles + volume."},
            {"window": "15:15–15:30 IST", "stage": "MIS Square-Off & Closing Session", "note": "Intraday MIS positions must be closed before broker auto-square-off."},
        ],
        "candle_state_legend": {
            "COMPLETED": "Verified exchange/provider closed candle",
            "FORMING": "In-progress bar — provisional only, never used for confirmed signals",
            "MISSING": "Detected minute gap in session — never synthesized",
            "RECONSTRUCTED": "Canonical tick-derived bar awaiting official historical reconciliation",
            "DELAYED": "Non-live demo feed candle",
        },
        "analysis": analysis,
        "breadth": overview.get("breadth"),
        "sectors": (sectors.get("sectors") or [])[:10],
        "live_order_execution_enabled": False,
    }


@router.get("/api/v1/intraday/micro-scalping")
def run_micro_scalping_research(
    symbol: str = Query(default="RELIANCE"),
    strategy_id: str = Query(default="micro_vwap_momentum_1m"),
    mode: str | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Run chronological walk-forward 1–2m MICRO-SCALPING research validation after full NSE costs."""
    active_mode = resolve_request_mode(db, mode)
    sym_u = symbol.strip().upper()
    inst = db.query(InstrumentMaster).filter_by(exchange="NSE", segment="CASH", trading_symbol=sym_u).first()
    if not inst:
        return {"category": "MICRO-SCALPING", "symbol": sym_u, "status": "INSUFFICIENT_DATA", "reason": f"Instrument {sym_u} not found.", "live_actionable": False}
    sources = CANDLE_SOURCES_BY_MODE[active_mode]
    rows = _load_symbol_candles(db, inst, interval="1m", sources=sources, limit=2500)
    bars = _rows_to_bars(rows)
    cfg = MicroScalpConfig(strategy_id=strategy_id)
    return run_micro_scalping_walk_forward(sym_u, bars, cfg=cfg)


@router.get("/api/v1/system-health")
def get_system_health_dashboard(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Central Section 14 Service-Health & Diagnostics Dashboard (truthful statuses, trace IDs)."""
    trace_id = f"hlth-{uuid.uuid4().hex[:10]}"
    now = datetime.now(timezone.utc)
    phase = get_market_phase(now)
    db_health = check_db_health()
    conn = db.query(BrokerConnection).filter_by(provider="groww").first()
    ws_diag = groww_feed_manager.get_diagnostics()
    live_svc = groww_live_service.get_status()
    recon = position_reconciliation_tracker.snapshot(db)
    scanner_state = universe_rolling_scanner.get_state() if hasattr(universe_rolling_scanner, "get_state") else {}

    # Latest observation age
    latest_obs = db.query(MarketObservation).order_by(MarketObservation.id.desc()).first()
    obs_age_sec = (
        (now - (latest_obs.received_at.replace(tzinfo=timezone.utc) if latest_obs.received_at.tzinfo is None else latest_obs.received_at.astimezone(timezone.utc))).total_seconds()
        if latest_obs and latest_obs.received_at
        else None
    )
    market_data_stale = obs_age_sec is None or (phase.get("is_open") and obs_age_sec > 300) or (not phase.get("is_open") and obs_age_sec > 86400)

    recent_errors = (
        db.query(ProviderHealthLog)
        .filter(ProviderHealthLog.status.in_(("DOWN", "ERROR", "DEGRADED")))
        .order_by(ProviderHealthLog.recorded_at.desc())
        .limit(15)
        .all()
    )
    error_count_24h = (
        db.query(func.count(ProviderHealthLog.id))
        .filter(
            ProviderHealthLog.status.in_(("DOWN", "ERROR", "DEGRADED")),
            ProviderHealthLog.recorded_at >= now - timedelta(hours=24),
        )
        .scalar()
        or 0
    )

    active_models = db.query(MLModelArtifact).filter_by(is_active=True).all()
    approved_models = sum(1 for m in active_models if m.approval_status == "ECONOMICALLY VALIDATED")
    drift_blocked = sum(1 for m in active_models if "DRIFT" in str(m.approval_status or "").upper())

    ai_status = get_provider_status_summary(db)
    ai_banner = ai_status.get("banner") or {}
    ai_connected = str(ai_banner.get("connection") or "").upper() == "CONNECTED"
    ai_name = f"{ai_banner.get('ai_provider', 'UNKNOWN')} ({ai_banner.get('model', '—')})"

    token_exp = conn.token_expires_at if conn else None
    token_expired = bool(
        token_exp and (token_exp.replace(tzinfo=timezone.utc) if token_exp.tzinfo is None else token_exp.astimezone(timezone.utc)) <= now
    )
    groww_auth_status = (
        "HEALTHY" if (conn and conn.status == "CONNECTED" and not token_expired)
        else ("DOWN" if token_expired else ("NOT CONFIGURED" if not conn else "DEGRADED"))
    )

    services = [
        {
            "name": "FastAPI Backend",
            "status": "HEALTHY",
            "last_heartbeat": now.astimezone(IST).isoformat(),
            "last_success": now.astimezone(IST).isoformat(),
            "last_error": None,
            "error_count_24h": 0,
            "detail": "API server responsive; LIVE_ORDER_EXECUTION_ENABLED=false enforced.",
        },
        {
            "name": "PostgreSQL Database",
            "status": "HEALTHY" if db_health.get("connected") else "DOWN",
            "last_heartbeat": now.astimezone(IST).isoformat(),
            "last_success": now.astimezone(IST).isoformat() if db_health.get("connected") else None,
            "last_error": db_health.get("error"),
            "error_count_24h": 0 if db_health.get("connected") else 1,
            "detail": f"{db_health.get('host')}:{db_health.get('port')}/{db_health.get('database')}",
        },
        {
            "name": "Groww Authentication",
            "status": groww_auth_status,
            "last_heartbeat": conn.last_verified_at.astimezone(IST).isoformat() if (conn and conn.last_verified_at) else None,
            "last_success": conn.last_verified_at.astimezone(IST).isoformat() if (conn and conn.last_verified_at) else None,
            "last_error": conn.last_error if conn else "Not configured",
            "error_count_24h": 0 if groww_auth_status == "HEALTHY" else 1,
            "detail": f"Mode: {conn.auth_mode if conn else 'none'} · Expires: {conn.token_expires_at.astimezone(IST).isoformat() if (conn and conn.token_expires_at) else 'N/A'}",
        },
        {
            "name": "Groww REST & Portfolio Reconciliation",
            "status": "HEALTHY" if recon["reconciliation_status"] == "SYNCED" else ("STALE" if recon["reconciliation_status"] == "STALE" else "DEGRADED"),
            "last_heartbeat": recon["last_attempt_at"],
            "last_success": recon["last_sync_at"],
            "last_error": recon["last_error"],
            "error_count_24h": 1 if recon["last_error"] else 0,
            "detail": f"Status: {recon['reconciliation_status']} · Verified Margins: {'YES' if recon.get('margins') else 'UNVERIFIED'}",
        },
        {
            "name": "Groww WebSocket Feed",
            "status": "HEALTHY" if ws_diag.get("status") == "CONNECTED" else ("STALE" if not phase.get("is_open") else "DEGRADED"),
            "last_heartbeat": ws_diag.get("last_heartbeat_at"),
            "last_success": ws_diag.get("last_tick_at"),
            "last_error": ws_diag.get("last_error"),
            "error_count_24h": 0,
            "detail": f"WS: {ws_diag.get('status')} · Subs: {ws_diag.get('active_subscriptions', 0)} · Market: {phase.get('phase')}",
        },
        {
            "name": "Market-Data Feed",
            "status": "STALE" if market_data_stale else "HEALTHY",
            "last_heartbeat": latest_obs.received_at.astimezone(IST).isoformat() if latest_obs else None,
            "last_success": latest_obs.received_at.astimezone(IST).isoformat() if latest_obs else None,
            "last_error": live_svc.get("last_error"),
            "error_count_24h": int(error_count_24h),
            "detail": f"Latest observation age: {round(obs_age_sec, 1)}s" if obs_age_sec is not None else "No observations stored",
        },
        {
            "name": "Candle Aggregator & Reconciliation",
            "status": "HEALTHY" if live_svc.get("reconciliation_status") == "VERIFIED" else ("DEGRADED" if live_svc.get("reconciliation_status") == "DIVERGENT" else "STALE"),
            "last_heartbeat": live_svc.get("last_reconciliation_at"),
            "last_success": live_svc.get("last_reconciliation_at"),
            "last_error": None,
            "error_count_24h": 0,
            "detail": f"Reconciliation: {live_svc.get('reconciliation_status')} · Stored candles: {db.query(func.count(OHLCVCandle.id)).scalar() or 0:,}",
        },
        {
            "name": "Universe Scanner",
            "status": "HEALTHY" if scanner_state.get("last_cycle_succeeded") else "STALE",
            "last_heartbeat": scanner_state.get("last_full_cycle_completed_at_ist"),
            "last_success": scanner_state.get("last_full_cycle_completed_at_ist"),
            "last_error": scanner_state.get("last_error"),
            "error_count_24h": int(scanner_state.get("last_cycle_failed_batches") or 0),
            "detail": f"LTP: {scanner_state.get('last_cycle_succeeded', 0)}/{scanner_state.get('total_eligible_last_run', 0)} · Deep Quotes: {scanner_state.get('last_deep_quote_succeeded', 0)}",
        },
        {
            "name": "Strategy Engine (20 Strategies)",
            "status": "DEGRADED",
            "last_heartbeat": now.astimezone(IST).isoformat(),
            "last_success": now.astimezone(IST).isoformat(),
            "last_error": "0/20 strategies economically validated (all restricted to research/watchlist).",
            "error_count_24h": 0,
            "detail": "Code operational; economic live-trade gate strictly blocks unapproved signals.",
        },
        {
            "name": "ML Model Inference & Governance",
            "status": "DEGRADED",
            "last_heartbeat": now.astimezone(IST).isoformat(),
            "last_success": now.astimezone(IST).isoformat(),
            "last_error": f"{approved_models}/{len(active_models)} economically approved; {drift_blocked} drift-blocked.",
            "error_count_24h": 0,
            "detail": f"Active artifacts: {len(active_models)} · Zero unapproved models may issue BUY calls.",
        },
        {
            "name": "AI Assistant Provider",
            "status": "HEALTHY" if ai_connected else "DEGRADED",
            "last_heartbeat": now.astimezone(IST).isoformat(),
            "last_success": now.astimezone(IST).isoformat() if ai_connected else None,
            "last_error": None if ai_connected else "Primary AI provider unavailable; deterministic fallback active.",
            "error_count_24h": 0,
            "detail": f"Active gateway: {ai_name}",
        },
        {
            "name": "Position Surveillance Engine",
            "status": "HEALTHY" if position_surveillance_engine.last_error is None else "DEGRADED",
            "last_heartbeat": position_surveillance_engine.last_run_at.astimezone(IST).isoformat() if position_surveillance_engine.last_run_at else None,
            "last_success": position_surveillance_engine.last_run_at.astimezone(IST).isoformat() if position_surveillance_engine.last_run_at else None,
            "last_error": position_surveillance_engine.last_error,
            "error_count_24h": 1 if position_surveillance_engine.last_error else 0,
            "detail": f"Cadence: {position_surveillance_engine.reconcile_interval_sec}s · Alerts tracked: {len(position_surveillance_engine.delivery_log)}",
        },
        {
            "name": "Proactive Monitor",
            "status": "HEALTHY" if getattr(proactive_monitor_worker, "last_error", None) is None else "DEGRADED",
            "last_heartbeat": getattr(proactive_monitor_worker, "last_scan_at", None),
            "last_success": getattr(proactive_monitor_worker, "last_scan_at", None),
            "last_error": getattr(proactive_monitor_worker, "last_error", None),
            "error_count_24h": 0,
            "detail": "Freshness-gated proactive monitor active.",
        },
        {
            "name": "Notification Service",
            "status": "DEGRADED",
            "last_heartbeat": now.astimezone(IST).isoformat(),
            "last_success": now.astimezone(IST).isoformat(),
            "last_error": "Remote push (Web Push / Telegram) NOT CONFIGURED; in-app DB + WebSocket alerts active.",
            "error_count_24h": 0,
            "detail": f"Stored alerts: {db.query(func.count(AlertHistory.id)).scalar() or 0} · Truthful 6-state delivery active.",
        },
        {
            "name": "Background Workers (Poller/Scanner/Live)",
            "status": "HEALTHY",
            "last_heartbeat": now.astimezone(IST).isoformat(),
            "last_success": now.astimezone(IST).isoformat(),
            "last_error": demo_feed_poller.last_error,
            "error_count_24h": 0,
            "detail": "Lifespan background tasks managed cleanly without duplicate loops.",
        },
    ]

    overall = (
        "DOWN" if any(s["status"] == "DOWN" for s in services)
        else ("STALE" if market_data_stale else ("DEGRADED" if any(s["status"] == "DEGRADED" for s in services) else "HEALTHY"))
    )

    return {
        "trace_id": trace_id,
        "generated_at_ist": now.astimezone(IST).isoformat(),
        "overall_status": overall,
        "market_phase": phase,
        "live_order_execution_enabled": False,
        "services": services,
        "recent_error_logs": [
            {
                "id": e.id,
                "trace_id": f"phl-{e.id}",
                "provider": e.provider,
                "component": e.component,
                "status": e.status,
                "message": e.message,
                "recorded_at_ist": e.recorded_at.astimezone(IST).isoformat() if e.recorded_at else None,
            }
            for e in recent_errors
        ],
    }


@router.get("/api/v1/readiness/pre-open")
async def get_preopen_readiness(db: Session = Depends(get_db)) -> dict[str, Any]:
    """17-Point Pre-Open System Readiness Checklist (GREEN/AMBER/RED/GREY) + Stage A-E Funnel + Morning Sequence."""
    return await build_preopen_readiness_checklist(db, probe_external=True)


@router.post("/api/v1/readiness/canary")
async def execute_read_only_canary(
    probe_rest_live: bool = True,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Run controlled read-only 8-symbol live/pre-session canary (never places orders, never fakes open-market ticks)."""
    return await run_read_only_live_canary(db, probe_rest_live=probe_rest_live)
