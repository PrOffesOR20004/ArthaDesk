"""Central Data Accuracy & Validation Engine (Part 5).

Classifies every instrument into one of 6 explicit quality tiers:
  VERIFIED | PARTIALLY_VERIFIED | WARNING | STALE | INVALID | UNAVAILABLE

Checks:
1. OHLC mathematical integrity + previous-close & % change consistency.
2. Volume integrity (non-negative, missing remains UNAVAILABLE, zero-volume detection, spike flags).
3. Timestamp & Asia/Kolkata NSE/BSE calendar checks (session bounds, chronology, duplicates, gaps, future ts, staleness).
4. Independent multi-source comparison (Groww vs Yahoo Demo) WITHOUT averaging; labels SINGLE_SOURCE when only one exists.
5. Corporate-action jump awareness (splits/bonuses/demergers/symbol changes).
"""

from __future__ import annotations

from datetime import datetime, timezone
from statistics import median
from typing import Any

from sqlalchemy.orm import Session

from app.config import IST
from app.models.tables import InstrumentMaster, MarketObservation, OHLCVCandle
from app.quant.data_quality import CandleBar, get_market_phase, get_nse_session_window, validate_candle
from app.services.data_mode import CANDLE_SOURCES_BY_MODE, OBSERVATION_SOURCES_BY_MODE, resolve_request_mode

KNOWN_SYMBOL_CHANGES: dict[str, str] = {
    "TATAMOTORS": "Symbol changed/demerged vs current Groww CSV; verify active NSE symbol before trading.",
    "MIDCPNIFTY": "Groww instrument.csv uses symbol NIFTYMIDSELECT for Nifty Midcap Select.",
}


def evaluate_instrument_accuracy(
    inst: InstrumentMaster,
    obs: MarketObservation | None,
    candles: list[CandleBar],
    *,
    mode: str,
    interval_minutes: int = 5,
    peer_obs: MarketObservation | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    ref = now or datetime.now(timezone.utc)
    phase = get_market_phase(ref)

    reasons: list[str] = []
    warnings: list[str] = []
    checks: dict[str, Any] = {
        "ohlc_valid": True,
        "pct_change_consistent": True,
        "volume_valid": True,
        "timestamps_valid": True,
        "future_timestamps": 0,
        "duplicate_timestamps": 0,
        "missing_intervals": 0,
        "zero_volume_bars": 0,
        "volume_spike_bars": 0,
        "corporate_action_warning": False,
        "source_comparison": {
            "status": "SINGLE_SOURCE",
            "peer_source": None,
            "abs_diff": None,
            "pct_diff": None,
            "discrepancy_flagged": False,
        },
    }

    if inst.trading_symbol in KNOWN_SYMBOL_CHANGES:
        checks["corporate_action_warning"] = True
        warnings.append(f"Corporate action / symbol mapping note: {KNOWN_SYMBOL_CHANGES[inst.trading_symbol]}")

    if obs is None and not candles:
        return {
            "symbol": inst.trading_symbol,
            "exchange": inst.exchange,
            "company_name": inst.company_name,
            "data_mode": mode,
            "quality_classification": "UNAVAILABLE",
            "actionable_allowed": False,
            "source_verification_label": "UNAVAILABLE",
            "source": "UNAVAILABLE",
            "observation_timestamp": None,
            "retrieval_timestamp": None,
            "reasons": [f"No {mode} observations or candles stored for {inst.exchange}:{inst.trading_symbol}."],
            "warnings": warnings,
            "checks": checks,
        }

    # 1. Observation OHLC & % change verification
    is_invalid = False
    is_stale = False
    if obs is not None:
        if obs.ltp <= 0:
            is_invalid = True
            checks["ohlc_valid"] = False
            reasons.append(f"Non-positive LTP ({obs.ltp}) detected.")
        if obs.high_price is not None and obs.low_price is not None and obs.high_price < obs.low_price:
            is_invalid = True
            checks["ohlc_valid"] = False
            reasons.append(f"Observation High ({obs.high_price}) < Low ({obs.low_price}).")
        if obs.prev_close is not None and obs.prev_close > 0 and obs.change_pct is not None:
            expected_pct = round(float((obs.ltp - obs.prev_close) / obs.prev_close * 100), 2)
            if abs(expected_pct - obs.change_pct) > 0.25:
                checks["pct_change_consistent"] = False
                warnings.append(
                    f"Reported % change ({obs.change_pct}%) differs from computed ({expected_pct}% vs prev_close {obs.prev_close})."
                )
        if obs.volume is not None and obs.volume < 0:
            is_invalid = True
            checks["volume_valid"] = False
            reasons.append("Negative observation volume detected.")
        if obs.provider_timestamp is not None:
            pts = (
                obs.provider_timestamp.replace(tzinfo=timezone.utc)
                if obs.provider_timestamp.tzinfo is None
                else obs.provider_timestamp.astimezone(timezone.utc)
            )
            if pts > ref and (pts - ref).total_seconds() > 120:
                is_invalid = True
                checks["timestamps_valid"] = False
                checks["future_timestamps"] += 1
                reasons.append(f"Future observation timestamp detected ({pts.astimezone(IST).isoformat()}).")
            age_s = (ref - pts).total_seconds()
            if mode != "SIMULATION":
                if phase["is_open"] and ((mode == "GROWW_LIVE" and age_s > 300) or (mode == "DEMO_FEED" and age_s > 2400)):
                    is_stale = True
                    reasons.append(f"Observation is stale during live session ({int(age_s)}s old).")
                elif (not phase["is_open"]) and age_s > 5 * 86400:
                    is_stale = True
                    reasons.append(f"Observation is stale (>5 days old: {pts.astimezone(IST).date().isoformat()}).")

    # 2. Candle OHLC, Volume, Chronology, Gap, Future-ts, Spike & Corporate-Action Jump Validation
    seen_ts: set[datetime] = set()
    prev_bar: CandleBar | None = None
    positive_vols = [b.volume for b in candles if b.volume is not None and b.volume > 0]
    med_vol = median(positive_vols) if len(positive_vols) >= 5 else None

    for idx, bar in enumerate(candles):
        bar_issues = validate_candle(bar)
        if bar_issues:
            is_invalid = True
            checks["ohlc_valid"] = False
            reasons.append(f"Candle {idx}: {'; '.join(bar_issues)}")

        ts_utc = bar.timestamp.astimezone(timezone.utc)
        if ts_utc > ref and (ts_utc - ref).total_seconds() > 120 and mode != "SIMULATION":
            is_invalid = True
            checks["timestamps_valid"] = False
            checks["future_timestamps"] += 1
            reasons.append(f"Future candle timestamp at {ts_utc.astimezone(IST).isoformat()}.")

        if ts_utc in seen_ts:
            checks["duplicate_timestamps"] += 1
            warnings.append(f"Duplicate candle timestamp {ts_utc.astimezone(IST).isoformat()}.")
        seen_ts.add(ts_utc)

        ts_ist = ts_utc.astimezone(IST)
        win = get_nse_session_window(ts_ist.date())
        if not win.is_trading_day and mode != "SIMULATION":
            warnings.append(f"Candle falls on non-trading date ({ts_ist.date().isoformat()}: {win.label}).")

        if prev_bar is not None:
            prev_utc = prev_bar.timestamp.astimezone(timezone.utc)
            if ts_utc < prev_utc:
                is_invalid = True
                checks["timestamps_valid"] = False
                reasons.append(f"Out-of-order candle at {ts_ist.isoformat()}.")
            elif ts_ist.date() == prev_utc.astimezone(IST).date() and interval_minutes < 1440:
                delta_m = (ts_utc - prev_utc).total_seconds() / 60.0
                if delta_m > interval_minutes * 1.5:
                    checks["missing_intervals"] += max(1, int(round(delta_m / interval_minutes)) - 1)
            elif ts_ist.date() > prev_utc.astimezone(IST).date() and prev_bar.close > 0:
                # Overnight jump >= 22% flagged as possible unadjusted corporate action (split/bonus/demerger)
                jump_pct = abs((bar.open - prev_bar.close) / prev_bar.close * 100.0)
                if jump_pct >= 22.0:
                    checks["corporate_action_warning"] = True
                    warnings.append(
                        f"Large overnight price jump ({jump_pct:.1f}%) on {ts_ist.date().isoformat()} — verify corporate action (split/bonus/demerger)."
                    )
        prev_bar = bar

        if bar.volume is None or bar.volume_source == "unavailable" or bar.volume == 0:
            checks["zero_volume_bars"] += 1
        elif med_vol and med_vol > 0 and bar.volume > med_vol * 10.0:
            checks["volume_spike_bars"] += 1

    if checks["zero_volume_bars"] > 0 and not inst.is_index:
        checks["volume_valid"] = False
        warnings.append(
            f"{checks['zero_volume_bars']} candle(s) have missing/zero volume; volume-confirmed signals fail closed."
        )
    if checks["missing_intervals"] > 0:
        warnings.append(f"Detected {checks['missing_intervals']} missing {interval_minutes}m candle interval(s).")
    if checks["volume_spike_bars"] > 0:
        warnings.append(f"{checks['volume_spike_bars']} candle(s) showed >10x median volume spike (verify auction/block prints).")

    # 3. Independent Multi-Source Comparison (never averages!)
    source_label = "SINGLE_SOURCE"
    if obs is not None and peer_obs is not None and obs.ltp > 0 and peer_obs.ltp > 0:
        ts_a = obs.provider_timestamp or obs.received_at
        ts_b = peer_obs.provider_timestamp or peer_obs.received_at
        if ts_a and ts_b:
            a_u = ts_a.replace(tzinfo=timezone.utc) if ts_a.tzinfo is None else ts_a.astimezone(timezone.utc)
            b_u = ts_b.replace(tzinfo=timezone.utc) if ts_b.tzinfo is None else ts_b.astimezone(timezone.utc)
            if abs((a_u - b_u).total_seconds()) <= 3600:
                abs_diff = round(abs(float(obs.ltp - peer_obs.ltp)), 4)
                pct_diff = round(abs_diff / float(peer_obs.ltp) * 100.0, 3)
                discrepancy = pct_diff > 0.5
                checks["source_comparison"] = {
                    "status": "MULTI_SOURCE_DISCREPANCY" if discrepancy else "MULTI_SOURCE_MATCHED",
                    "peer_source": peer_obs.source,
                    "abs_diff": abs_diff,
                    "pct_diff": pct_diff,
                    "discrepancy_flagged": discrepancy,
                }
                source_label = "MULTI_SOURCE_DISCREPANCY" if discrepancy else "MULTI_SOURCE_VERIFIED"
                if discrepancy:
                    warnings.append(
                        f"Cross-source price discrepancy of {pct_diff}% (₹{abs_diff}) vs {peer_obs.source}; original provider price preserved."
                    )

    # 4. Final 6-Tier Quality Classification
    if is_invalid:
        quality = "INVALID"
    elif is_stale:
        quality = "STALE"
    elif checks["source_comparison"]["discrepancy_flagged"] or checks["corporate_action_warning"] or checks["missing_intervals"] > 0:
        quality = "WARNING"
    elif warnings:
        quality = "PARTIALLY_VERIFIED"
    elif source_label == "MULTI_SOURCE_VERIFIED" and mode == "GROWW_LIVE":
        quality = "VERIFIED"
    elif mode == "GROWW_LIVE":
        quality = "VERIFIED"
    else:
        # Single-source delayed demo / historical / simulation cannot claim independent live verification
        quality = "PARTIALLY_VERIFIED"
        warnings.append(
            f"{mode}: single-source external/non-live feed ({source_label}); suitable for evaluation only."
        )

    actionable_allowed = quality in ("VERIFIED",) and mode == "GROWW_LIVE" and not is_invalid and not is_stale

    return {
        "symbol": inst.trading_symbol,
        "exchange": inst.exchange,
        "company_name": inst.company_name,
        "data_mode": mode,
        "quality_classification": quality,
        "actionable_allowed": actionable_allowed,
        "source_verification_label": source_label,
        "source": obs.source if obs else (candles[-1].source if candles else "UNAVAILABLE"),
        "ltp": float(obs.ltp) if obs else (candles[-1].close if candles else None),
        "observation_timestamp": (
            (obs.provider_timestamp or obs.received_at).isoformat()
            if obs
            else (candles[-1].timestamp.isoformat() if candles else None)
        ),
        "retrieval_timestamp": obs.received_at.isoformat() if obs else None,
        "candles_checked": len(candles),
        "reasons": reasons,
        "warnings": warnings,
        "checks": checks,
    }


def build_accuracy_centre_report(
    db: Session, mode: str | None = None, stage: int = 1, interval: str = "5m"
) -> dict[str, Any]:
    active_mode = resolve_request_mode(db, mode)
    obs_sources = OBSERVATION_SOURCES_BY_MODE[active_mode]
    candle_sources = CANDLE_SOURCES_BY_MODE[active_mode]
    peer_sources = (
        OBSERVATION_SOURCES_BY_MODE["GROWW_LIVE"]
        if active_mode == "DEMO_FEED"
        else OBSERVATION_SOURCES_BY_MODE["DEMO_FEED"]
    )
    iv_mins = {"1m": 1, "5m": 5, "15m": 15, "1d": 1440}.get(interval, 5)

    universe = (
        db.query(InstrumentMaster)
        .filter(
            InstrumentMaster.exchange == "NSE",
            InstrumentMaster.segment == "CASH",
            InstrumentMaster.is_active.is_(True),
            InstrumentMaster.universe_stage <= stage,
        )
        .order_by(InstrumentMaster.is_index.desc(), InstrumentMaster.trading_symbol.asc())
        .all()
    )

    counts = {
        "VERIFIED": 0,
        "PARTIALLY_VERIFIED": 0,
        "WARNING": 0,
        "STALE": 0,
        "INVALID": 0,
        "UNAVAILABLE": 0,
    }
    items: list[dict[str, Any]] = []
    for inst in universe:
        obs = (
            db.query(MarketObservation)
            .filter(MarketObservation.instrument_id == inst.id, MarketObservation.source.in_(obs_sources))
            .order_by(MarketObservation.received_at.desc())
            .first()
        )
        peer = (
            db.query(MarketObservation)
            .filter(MarketObservation.instrument_id == inst.id, MarketObservation.source.in_(peer_sources))
            .order_by(MarketObservation.received_at.desc())
            .first()
        )
        c_rows = (
            db.query(OHLCVCandle)
            .filter(
                OHLCVCandle.instrument_id == inst.id,
                OHLCVCandle.interval == interval,
                OHLCVCandle.source.in_(candle_sources),
            )
            .order_by(OHLCVCandle.timestamp.desc())
            .limit(120)
            .all()
        )
        c_rows.reverse()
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
            for r in c_rows
        ]
        rep = evaluate_instrument_accuracy(
            inst, obs, bars, mode=active_mode, interval_minutes=iv_mins, peer_obs=peer
        )
        counts[rep["quality_classification"]] += 1
        # Include all covered instruments plus any known corporate-action/invalid items
        if rep["quality_classification"] != "UNAVAILABLE" or rep["checks"]["corporate_action_warning"]:
            items.append(rep)

    return {
        "data_mode": active_mode,
        "interval": interval,
        "universe_checked": len(universe),
        "summary_counts": counts,
        "single_source_disclosure": (
            "Observations backed by a single provider are explicitly marked SINGLE_SOURCE "
            "and are never claimed as independently price-verified across exchanges."
        ),
        "items": items,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
