"""Authoritative Pre-Market & 09:00–09:15 NSE Call-Auction Intelligence Engine (v0.6.0 Part 4).

Strict rules:
- Never creates ordinary 1m/5m/15m OHLCV candles from 09:00–09:15 pre-open indicative prices.
- Never fabricates IEP, IEQ, order-book imbalance, India VIX, GIFT NIFTY, or corporate filings.
- A gap-up is NOT an automatic BUY; a gap-down is NOT an automatic SHORT.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.config import IST
from app.models.tables import InstrumentMaster, MarketIndexSnapshot, MarketObservation, OHLCVCandle
from app.quant.data_quality import CandleBar, get_market_phase
from app.quant.indicators import compute_support_resistance
from app.services.data_mode import (
    CANDLE_SOURCES_BY_MODE,
    INDEX_SOURCES_BY_MODE,
    OBSERVATION_SOURCES_BY_MODE,
    get_mode_info,
    resolve_request_mode,
)


@dataclass
class PreOpenAuctionSnapshot:
    symbol: str
    exchange: str = "NSE"
    iep: float | None = None
    ieq: int | None = None
    cum_buy_qty: int | None = None
    cum_sell_qty: int | None = None
    prev_adjusted_close: float | None = None
    prev_day_high: float | None = None
    prev_day_low: float | None = None
    corporate_action_adjusted: bool = True
    sector: str = "Unclassified"
    sector_bias: str = "NEUTRAL"  # BULLISH | BEARISH | NEUTRAL
    source: str = "unavailable"
    timestamp: str | None = None
    data_quality: str = "PARTIALLY_VERIFIED"


def evaluate_pre_open_candidate(
    snap: PreOpenAuctionSnapshot,
    *,
    supports: list[float] | None = None,
    resistances: list[float] | None = None,
) -> dict[str, Any]:
    """Screen a stock into POTENTIAL LONG, POTENTIAL SHORT, or AVOID / WAIT with full traceability."""
    missing_info: list[str] = []
    reasons: list[str] = []
    warnings: list[str] = []

    if snap.iep is None:
        missing_info.append("Indicative Equilibrium Price (IEP) unavailable from active provider")
    if snap.ieq is None:
        missing_info.append("Indicative Equilibrium Quantity (IEQ) unavailable from active provider")
    if snap.cum_buy_qty is None or snap.cum_sell_qty is None:
        missing_info.append("Pre-open cumulative buy/sell order-book imbalance unavailable")

    if snap.iep is not None and snap.iep <= 0:
        return {
            "symbol": snap.symbol,
            "exchange": snap.exchange,
            "sector": snap.sector,
            "bucket": "AVOID / WAIT",
            "iep": snap.iep,
            "ieq": snap.ieq,
            "cum_buy_qty": snap.cum_buy_qty,
            "cum_sell_qty": snap.cum_sell_qty,
            "imbalance_ratio": None,
            "prev_adjusted_close": snap.prev_adjusted_close,
            "overnight_gap_pct": None,
            "pdh": snap.prev_day_high,
            "pdl": snap.prev_day_low,
            "supports": supports or [],
            "resistances": resistances or [],
            "source": snap.source,
            "timestamp": snap.timestamp,
            "data_quality": "INVALID",
            "missing_information": missing_info,
            "reasons": ["Invalid pre-open IEP (<= 0) rejected by Data Quality Gate."],
            "warnings": ["Invalid opening price data"],
        }

    if snap.prev_adjusted_close is None or snap.prev_adjusted_close <= 0:
        return {
            "symbol": snap.symbol,
            "exchange": snap.exchange,
            "sector": snap.sector,
            "bucket": "AVOID / WAIT",
            "iep": snap.iep,
            "ieq": snap.ieq,
            "cum_buy_qty": snap.cum_buy_qty,
            "cum_sell_qty": snap.cum_sell_qty,
            "imbalance_ratio": None,
            "prev_adjusted_close": snap.prev_adjusted_close,
            "overnight_gap_pct": None,
            "pdh": snap.prev_day_high,
            "pdl": snap.prev_day_low,
            "supports": supports or [],
            "resistances": resistances or [],
            "source": snap.source,
            "timestamp": snap.timestamp,
            "data_quality": "UNAVAILABLE",
            "missing_information": missing_info + ["Previous adjusted close unavailable"],
            "reasons": ["Previous adjusted close missing — overnight gap cannot be calculated."],
            "warnings": warnings,
        }

    if not snap.corporate_action_adjusted:
        warnings.append("Previous close not verified for split/bonus/dividend corporate action adjustment.")
        return {
            "symbol": snap.symbol,
            "exchange": snap.exchange,
            "sector": snap.sector,
            "bucket": "AVOID / WAIT",
            "iep": snap.iep,
            "ieq": snap.ieq,
            "cum_buy_qty": snap.cum_buy_qty,
            "cum_sell_qty": snap.cum_sell_qty,
            "imbalance_ratio": None,
            "prev_adjusted_close": snap.prev_adjusted_close,
            "overnight_gap_pct": None,
            "pdh": snap.prev_day_high,
            "pdl": snap.prev_day_low,
            "supports": supports or [],
            "resistances": resistances or [],
            "source": snap.source,
            "timestamp": snap.timestamp,
            "data_quality": "WARNING",
            "missing_information": missing_info,
            "reasons": ["Blocked pending corporate-action adjusted previous close verification."],
            "warnings": warnings,
        }

    gap_pct: float | None = None
    if snap.iep is not None:
        gap_pct = round((snap.iep - snap.prev_adjusted_close) / snap.prev_adjusted_close * 100.0, 2)

    imbalance_ratio: float | None = None
    if snap.cum_buy_qty is not None and snap.cum_sell_qty is not None:
        if snap.cum_sell_qty > 0:
            imbalance_ratio = round(snap.cum_buy_qty / snap.cum_sell_qty, 2)
        elif snap.cum_buy_qty > 0:
            imbalance_ratio = 99.0

    bucket = "AVOID / WAIT"
    if snap.iep is None:
        if snap.prev_day_high is not None and snap.prev_day_low is not None:
            reasons.append(
                f"Pre-open IEP unavailable from active feed. Watch regular-session opening vs PDH ₹{snap.prev_day_high:.2f} / PDL ₹{snap.prev_day_low:.2f}."
            )
            if snap.sector_bias == "BULLISH":
                bucket = "POTENTIAL LONG"
                reasons.append(f"Prior-session sector ({snap.sector}) leadership; wait for 09:15–09:30 ORH or PDH confirmation.")
            elif snap.sector_bias == "BEARISH":
                bucket = "POTENTIAL SHORT"
                reasons.append(f"Prior-session sector ({snap.sector}) weakness; wait for 09:15–09:30 ORL or PDL confirmation.")
            else:
                reasons.append("Neutral prior-session sector bias; keep on AVOID / WAIT until 09:30 opening range completes.")
        else:
            reasons.append("Insufficient prior-session structure and pre-open IEP unavailable.")
    else:
        assert gap_pct is not None
        if abs(gap_pct) > 3.5:
            reasons.append(
                f"Excessive overnight gap ({gap_pct:+.2f}% > 3.5%): high chasing/reversion risk — gap-up is NOT an automatic BUY and gap-down is NOT an automatic SHORT."
            )
        elif gap_pct >= 0.4:
            if snap.ieq is not None and snap.ieq < 1000:
                reasons.append(f"Gap-up ({gap_pct:+.2f}%) has thin pre-open IEQ ({snap.ieq} shares) — illiquid opening.")
            elif imbalance_ratio is not None and imbalance_ratio < 0.85:
                reasons.append(f"Gap-up ({gap_pct:+.2f}%) contradicted by supply imbalance ({imbalance_ratio:.2f} < 0.85) — fade risk.")
            elif (imbalance_ratio is not None and imbalance_ratio >= 1.3) or (
                snap.prev_day_high is not None and snap.iep >= snap.prev_day_high and snap.sector_bias != "BEARISH"
            ):
                bucket = "POTENTIAL LONG"
                reasons.append(f"Controlled gap-up ({gap_pct:+.2f}%) with demand/PDH support (IEP ₹{snap.iep:.2f}). Requires post-09:15 candle confirmation.")
            else:
                reasons.append(f"Gap-up ({gap_pct:+.2f}%) lacks confirming demand imbalance or PDH reclaim; wait for 09:15–09:30 range.")
        elif gap_pct <= -0.4:
            if snap.ieq is not None and snap.ieq < 1000:
                reasons.append(f"Gap-down ({gap_pct:+.2f}%) has thin pre-open IEQ ({snap.ieq} shares).")
            elif imbalance_ratio is not None and imbalance_ratio > 1.15:
                reasons.append(f"Gap-down ({gap_pct:+.2f}%) contradicted by demand imbalance ({imbalance_ratio:.2f} > 1.15) — bounce risk.")
            elif (imbalance_ratio is not None and imbalance_ratio <= 0.75) or (
                snap.prev_day_low is not None and snap.iep <= snap.prev_day_low and snap.sector_bias != "BULLISH"
            ):
                bucket = "POTENTIAL SHORT"
                reasons.append(f"Controlled gap-down ({gap_pct:+.2f}%) with supply pressure / PDL breach (IEP ₹{snap.iep:.2f}). Requires post-09:15 confirmation & SEBI short eligibility.")
            else:
                reasons.append(f"Gap-down ({gap_pct:+.2f}%) lacks confirming supply imbalance or PDL break; wait for 09:15–09:30 range.")
        else:
            if imbalance_ratio is not None and imbalance_ratio >= 1.8 and (snap.ieq is None or snap.ieq >= 5000):
                bucket = "POTENTIAL LONG"
                reasons.append(f"Flat opening ({gap_pct:+.2f}%) with strong buy imbalance ({imbalance_ratio:.2f}x); monitor ORH breakout.")
            elif imbalance_ratio is not None and imbalance_ratio <= 0.55 and (snap.ieq is None or snap.ieq >= 5000):
                bucket = "POTENTIAL SHORT"
                reasons.append(f"Flat opening ({gap_pct:+.2f}%) with heavy sell imbalance ({imbalance_ratio:.2f}x); monitor ORL breakdown.")
            else:
                reasons.append(f"Flat opening ({gap_pct:+.2f}%) with balanced order flow; wait for 09:15–09:30 opening range.")

    return {
        "symbol": snap.symbol,
        "exchange": snap.exchange,
        "sector": snap.sector,
        "bucket": bucket,
        "iep": snap.iep,
        "ieq": snap.ieq,
        "cum_buy_qty": snap.cum_buy_qty,
        "cum_sell_qty": snap.cum_sell_qty,
        "imbalance_ratio": imbalance_ratio,
        "prev_adjusted_close": snap.prev_adjusted_close,
        "overnight_gap_pct": gap_pct,
        "pdh": snap.prev_day_high,
        "pdl": snap.prev_day_low,
        "supports": supports or [],
        "resistances": resistances or [],
        "source": snap.source,
        "timestamp": snap.timestamp,
        "data_quality": snap.data_quality,
        "missing_information": missing_info,
        "reasons": reasons,
        "warnings": warnings,
    }


def build_premarket_intelligence_report(
    db: Session,
    *,
    mode: str | None = None,
    stage: int = 1,
) -> dict[str, Any]:
    active_mode = resolve_request_mode(db, mode)
    mode_info = get_mode_info(active_mode)
    market_phase = get_market_phase()
    obs_sources = OBSERVATION_SOURCES_BY_MODE[active_mode]
    candle_sources = CANDLE_SOURCES_BY_MODE[active_mode]
    index_sources = INDEX_SOURCES_BY_MODE[active_mode]

    key_indices: dict[str, Any] = {}
    for sym in ("NIFTY", "BANKNIFTY", "FINNIFTY", "SENSEX"):
        snap = (
            db.query(MarketIndexSnapshot)
            .filter(MarketIndexSnapshot.symbol == sym, MarketIndexSnapshot.source.in_(index_sources))
            .order_by(MarketIndexSnapshot.recorded_at.desc())
            .first()
        )
        key_indices[sym] = (
            {
                "value": float(snap.value),
                "prev_close": float(snap.prev_close) if snap.prev_close else None,
                "change_pct": snap.change_pct,
                "source": snap.source,
                "data_classification": snap.data_classification,
                "timestamp": (snap.provider_timestamp or snap.recorded_at).astimezone(IST).isoformat(),
            }
            if snap
            else {"available": False, "status": "UNAVAILABLE"}
        )

    universe = (
        db.query(InstrumentMaster)
        .filter(
            InstrumentMaster.exchange == "NSE",
            InstrumentMaster.segment == "CASH",
            InstrumentMaster.is_index.is_(False),
            InstrumentMaster.is_active.is_(True),
            InstrumentMaster.universe_stage <= stage,
        )
        .order_by(InstrumentMaster.trading_symbol.asc())
        .all()
    )

    obs_by_inst: dict[int, MarketObservation] = {}
    adv = dec = unch = 0
    sector_changes: dict[str, list[float]] = {}

    for inst in universe:
        obs = (
            db.query(MarketObservation)
            .filter(MarketObservation.instrument_id == inst.id, MarketObservation.source.in_(obs_sources))
            .order_by(MarketObservation.received_at.desc())
            .first()
        )
        if not obs:
            continue
        obs_by_inst[inst.id] = obs
        chg = obs.change_pct or 0.0
        if chg > 0.05:
            adv += 1
        elif chg < -0.05:
            dec += 1
        else:
            unch += 1
        sec = inst.sector or "Unclassified"
        sector_changes.setdefault(sec, []).append(chg)

    sector_summary = sorted(
        [
            {
                "sector": sec,
                "avg_change_pct": round(sum(vals) / len(vals), 2),
                "covered_stocks": len(vals),
                "bias": "BULLISH" if (sum(vals) / len(vals)) >= 0.35 else ("BEARISH" if (sum(vals) / len(vals)) <= -0.35 else "NEUTRAL"),
            }
            for sec, vals in sector_changes.items()
        ],
        key=lambda x: x["avg_change_pct"],
        reverse=True,
    )
    sector_bias_map = {s["sector"]: s["bias"] for s in sector_summary}

    potential_long: list[dict[str, Any]] = []
    potential_short: list[dict[str, Any]] = []
    avoid_wait: list[dict[str, Any]] = []

    for inst in universe:
        obs = obs_by_inst.get(inst.id)
        if not obs:
            continue
        daily_rows = (
            db.query(OHLCVCandle)
            .filter(OHLCVCandle.instrument_id == inst.id, OHLCVCandle.interval == "1d", OHLCVCandle.source.in_(candle_sources))
            .order_by(OHLCVCandle.timestamp.desc())
            .limit(2)
            .all()
        )
        intraday_rows = (
            db.query(OHLCVCandle)
            .filter(OHLCVCandle.instrument_id == inst.id, OHLCVCandle.interval == "5m", OHLCVCandle.source.in_(candle_sources))
            .order_by(OHLCVCandle.timestamp.desc())
            .limit(60)
            .all()
        )
        intraday_rows.reverse()

        pdh = float(daily_rows[0].high) if daily_rows else (float(obs.high_price) if obs.high_price else None)
        pdl = float(daily_rows[0].low) if daily_rows else (float(obs.low_price) if obs.low_price else None)
        prev_close = float(obs.prev_close) if obs.prev_close else (float(daily_rows[0].close) if daily_rows else float(obs.ltp))

        sr_bars = [
            CandleBar(
                timestamp=r.timestamp.replace(tzinfo=timezone.utc) if r.timestamp.tzinfo is None else r.timestamp,
                open=float(r.open),
                high=float(r.high),
                low=float(r.low),
                close=float(r.close),
                volume=r.volume,
            )
            for r in intraday_rows[-60:]
        ]
        sr = compute_support_resistance(sr_bars) if sr_bars else {"supports": [], "resistances": []}

        snap = PreOpenAuctionSnapshot(
            symbol=inst.trading_symbol,
            exchange=inst.exchange,
            iep=None,
            ieq=None,
            cum_buy_qty=None,
            cum_sell_qty=None,
            prev_adjusted_close=prev_close,
            prev_day_high=pdh,
            prev_day_low=pdl,
            corporate_action_adjusted=True,
            sector=inst.sector or "Unclassified",
            sector_bias=sector_bias_map.get(inst.sector or "Unclassified", "NEUTRAL"),
            source=obs.source,
            timestamp=(obs.provider_timestamp or obs.received_at).astimezone(IST).isoformat(),
            data_quality=obs.quality_status or "PARTIALLY_VERIFIED",
        )
        cand = evaluate_pre_open_candidate(snap, supports=sr["supports"], resistances=sr["resistances"])
        if cand["bucket"] == "POTENTIAL LONG":
            potential_long.append(cand)
        elif cand["bucket"] == "POTENTIAL SHORT":
            potential_short.append(cand)
        else:
            avoid_wait.append(cand)

    covered = len(obs_by_inst)
    return {
        "data_mode": active_mode,
        "data_mode_info": mode_info,
        "market_phase": market_phase,
        "pre_open_auction_schedule": [
            {"window_ist": "09:00–09:05", "phase": "Initial Order Collection"},
            {"window_ist": "09:05–09:10", "phase": "Restricted Collection & Random Close (09:07–09:08)"},
            {"window_ist": "09:10–09:12", "phase": "Equilibrium Price Discovery & Matching"},
            {"window_ist": "09:12–09:15", "phase": "Transition to Continuous Session (09:15 Open)"},
        ],
        "candle_integrity_rule": (
            "No ordinary 1m/5m/15m OHLCV candles are ever created from pre-open indicative prices. "
            "Continuous candles start strictly at 09:15:00 IST."
        ),
        "previous_indices": key_indices,
        "previous_breadth": {
            "covered_count": covered,
            "universe_total": len(universe),
            "coverage_pct": round(covered / len(universe) * 100.0, 1) if universe else 0.0,
            "advancing": adv if covered > 0 else None,
            "declining": dec if covered > 0 else None,
            "unchanged": unch if covered > 0 else None,
            "ad_ratio": round(adv / dec, 2) if (covered > 0 and dec > 0) else None,
        },
        "sector_leaders": sector_summary[:3],
        "sector_laggards": list(reversed(sector_summary[-3:])) if sector_summary else [],
        "external_context_honesty": {
            "india_vix": "UNAVAILABLE (no live India VIX feed configured in current provider)",
            "gift_nifty": "UNAVAILABLE (no authorised GIFT NIFTY feed configured)",
            "global_markets": "UNAVAILABLE (no verified global overnight index feed configured)",
            "pre_open_iep_ieq_orderbook": "UNAVAILABLE (NSE 09:00–09:15 call-auction IEP/IEQ order book is not supplied by Yahoo Chart v8 or Groww Free API; never scraped or fabricated)",
            "corporate_announcements_earnings_news": "UNAVAILABLE (no verified exchange filing / corporate news feed connected)",
        },
        "watchlists": {
            "potential_long": potential_long,
            "potential_short": potential_short,
            "avoid_wait": avoid_wait,
        },
        "generated_at": datetime.now(timezone.utc).astimezone(IST).isoformat(),
    }
