"""Primary Strategy: 15-Minute Opening Range Breakout (ORB) & ORB Retest (Spec §22).

Strict rules enforced:
- Opening Range is derived from the official NSE exchange session window (09:15-09:30 IST on normal days, or special session open + 15m).
- NEVER uses an incomplete opening range (requires all 3 completed 5-minute bars: 09:15, 09:20, 09:25).
- Breakout/breakdown requires a subsequent COMPLETED 5-minute candle CLOSE above ORH / below ORL (rejects mere intrabar wicks).
- Volume confirmation uses time-of-day matched Relative Volume; if volume is unavailable, NEVER issues CONFIRMED BY RULES.
- Distinguishes selling an existing long vs initiating an intraday paper short.
- Keeps direct ORB (`orb_breakout_v1`) and ORB Retest (`orb_retest_v1`) strictly separate.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, timedelta
from typing import Any

from app.config import IST
from app.quant.data_quality import CandleBar, get_nse_session_window, validate_candle
from app.quant.indicators import compute_atr, compute_relative_volume, compute_vwap
from app.quant.strategies.base import StrategyResult


@dataclass
class OpeningRangeBox:
    session_date: str
    is_complete: bool
    orh: float | None
    orl: float | None
    midpoint: float | None
    width: float | None
    width_pct: float | None
    total_volume: int | None
    volume_available: bool
    constituent_timestamps: list[str]
    session_label: str
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compute_opening_range_15m(
    candles_5m: list[CandleBar],
    target_date: date | None = None,
    or_minutes: int = 15,
) -> OpeningRangeBox:
    """Compute completed 15-minute Opening Range from completed 5-minute candles."""
    valid_bars = [c for c in candles_5m if not validate_candle(c)]
    if not valid_bars:
        return OpeningRangeBox(
            session_date=str(target_date or ""),
            is_complete=False,
            orh=None,
            orl=None,
            midpoint=None,
            width=None,
            width_pct=None,
            total_volume=None,
            volume_available=False,
            constituent_timestamps=[],
            session_label="Unknown",
            reason="No valid 5-minute candles available.",
        )

    session_date = target_date or valid_bars[-1].timestamp.astimezone(IST).date()
    window = get_nse_session_window(session_date, or_minutes=or_minutes)
    if not window.is_trading_day or not window.open_ist or not window.or_end_ist:
        return OpeningRangeBox(
            session_date=session_date.isoformat(),
            is_complete=False,
            orh=None,
            orl=None,
            midpoint=None,
            width=None,
            width_pct=None,
            total_volume=None,
            volume_available=False,
            constituent_timestamps=[],
            session_label=window.label,
            reason=f"Not a trading session: {window.label}.",
        )

    expected_bars = or_minutes // 5
    or_bars = [
        b
        for b in valid_bars
        if b.timestamp.astimezone(IST).date() == session_date
        and window.open_ist <= b.timestamp.astimezone(IST) < window.or_end_ist
    ]
    or_bars.sort(key=lambda x: x.timestamp)

    if len(or_bars) < expected_bars or not all(b.is_complete for b in or_bars[:expected_bars]):
        return OpeningRangeBox(
            session_date=session_date.isoformat(),
            is_complete=False,
            orh=None,
            orl=None,
            midpoint=None,
            width=None,
            width_pct=None,
            total_volume=None,
            volume_available=False,
            constituent_timestamps=[b.timestamp.isoformat() for b in or_bars],
            session_label=window.label,
            reason=f"Opening range incomplete ({len(or_bars)}/{expected_bars} completed 5m candles).",
        )

    selected = or_bars[:expected_bars]
    orh = max(b.high for b in selected)
    orl = min(b.low for b in selected)
    mid = (orh + orl) / 2.0
    width = orh - orl
    width_pct = (width / mid * 100.0) if mid > 0 else None
    has_vol = all(b.volume is not None and b.volume_source != "unavailable" for b in selected)
    total_vol = sum(b.volume for b in selected if b.volume is not None) if has_vol else None

    return OpeningRangeBox(
        session_date=session_date.isoformat(),
        is_complete=True,
        orh=round(orh, 4),
        orl=round(orl, 4),
        midpoint=round(mid, 4),
        width=round(width, 4),
        width_pct=round(width_pct, 3) if width_pct is not None else None,
        total_volume=total_vol,
        volume_available=has_vol,
        constituent_timestamps=[b.timestamp.isoformat() for b in selected],
        session_label=window.label,
        reason="Completed 15-minute opening range verified.",
    )


def evaluate_orb_breakout(
    symbol: str,
    candles_5m: list[CandleBar],
    exchange: str = "NSE",
    regime: str = "UNCERTAIN",
    rvol_threshold: float = 1.5,
    rr_preference: float = 2.0,
    max_extension_pct: float = 1.2,
    stop_mode: str = "or_midpoint",  # or_opposite / or_midpoint / atr
    target_date: date | None = None,
) -> StrategyResult:
    """Evaluate 15-minute ORB direct breakout/breakdown on completed 5-minute candles."""
    valid_bars = [c for c in candles_5m if not validate_candle(c)]
    source = valid_bars[-1].source if valid_bars else "none"
    freshness = valid_bars[-1].quality_status if valid_bars else "UNAVAILABLE"

    orb = compute_opening_range_15m(valid_bars, target_date=target_date)
    if not orb.is_complete or orb.orh is None or orb.orl is None or orb.midpoint is None:
        return StrategyResult(
            instrument=symbol,
            exchange=exchange,
            strategy_code="orb_breakout_v1",
            strategy_version="1.0.0",
            direction="NEUTRAL",
            state="WATCH",
            timeframe="5m",
            signal_timestamp=valid_bars[-1].timestamp.isoformat() if valid_bars else None,
            confirmations_pending=["Complete 15-minute opening range (09:15–09:30 IST)"],
            regime=regime,
            data_source=source,
            data_freshness=freshness,
            invalidation_reason=orb.reason,
            status_banner="WAITING FOR COMPLETED 15-MINUTE OPENING RANGE",
            metadata={"opening_range": orb.to_dict()},
        )

    session_date = date.fromisoformat(orb.session_date)
    window = get_nse_session_window(session_date)
    assert window.or_end_ist is not None

    post_or_bars = [
        b
        for b in valid_bars
        if b.timestamp.astimezone(IST).date() == session_date
        and b.timestamp.astimezone(IST) >= window.or_end_ist
    ]

    if not post_or_bars:
        return StrategyResult(
            instrument=symbol,
            exchange=exchange,
            strategy_code="orb_breakout_v1",
            strategy_version="1.0.0",
            direction="NEUTRAL",
            state="WATCH",
            timeframe="5m",
            signal_timestamp=valid_bars[-1].timestamp.isoformat(),
            confirmations_passed=["15-minute opening range complete"],
            confirmations_pending=["Subsequent completed 5-minute candle after OR"],
            regime=regime,
            data_source=source,
            data_freshness=freshness,
            status_banner="OPENING RANGE CAPTURED — MONITORING 5M CLOSES",
            metadata={"opening_range": orb.to_dict()},
        )

    latest = post_or_bars[-1]
    if not latest.is_complete:
        return StrategyResult(
            instrument=symbol,
            exchange=exchange,
            strategy_code="orb_breakout_v1",
            strategy_version="1.0.0",
            direction="NEUTRAL",
            state="DEVELOPING",
            timeframe="5m",
            signal_timestamp=latest.timestamp.isoformat(),
            confirmations_passed=["15-minute opening range complete"],
            confirmations_pending=["Current 5-minute candle must close before ORB confirmation"],
            regime=regime,
            data_source=source,
            data_freshness=freshness,
            status_banner="5-MINUTE CANDLE INCOMPLETE — DO NOT CONFIRM YET",
            metadata={"opening_range": orb.to_dict()},
        )

    vwap_series = compute_vwap(valid_bars)
    latest_vwap = vwap_series[-1]
    atr_series = compute_atr(valid_bars, 14)
    latest_atr = atr_series[-1]
    rvol = compute_relative_volume(latest, valid_bars)

    passed: list[str] = ["15-minute opening range complete", "Completed 5-minute candle verified"]
    failed: list[str] = []
    pending: list[str] = []
    supporting: list[str] = []
    contradictory: list[str] = []

    # Detect wick-only probe vs real close breakout
    bullish_close = latest.close > orb.orh
    bearish_close = latest.close < orb.orl
    bullish_wick_only = (not bullish_close) and latest.high > orb.orh
    bearish_wick_only = (not bearish_close) and latest.low < orb.orl

    if bullish_wick_only or bearish_wick_only:
        wick_side = "ORH" if bullish_wick_only else "ORL"
        return StrategyResult(
            instrument=symbol,
            exchange=exchange,
            strategy_code="orb_breakout_v1",
            strategy_version="1.0.0",
            direction="NEUTRAL",
            state="INVALIDATED",
            timeframe="5m",
            signal_timestamp=latest.timestamp.isoformat(),
            confirmations_passed=passed,
            confirmations_failed=[f"Intrabar wick pierced {wick_side}, but 5m close remained inside Opening Range"],
            regime=regime,
            contradictory_evidence=[f"Rejected false wick above/below {wick_side}"],
            data_source=source,
            data_freshness=freshness,
            invalidation_reason=f"Wick-only breakout rejected at {wick_side}; requires completed 5m close beyond range.",
            status_banner="FALSE WICK REJECTED — REMAINS INSIDE OPENING RANGE",
            metadata={"opening_range": orb.to_dict(), "rvol": asdict(rvol)},
        )

    if not bullish_close and not bearish_close:
        return StrategyResult(
            instrument=symbol,
            exchange=exchange,
            strategy_code="orb_breakout_v1",
            strategy_version="1.0.0",
            direction="NEUTRAL",
            state="WATCH",
            timeframe="5m",
            signal_timestamp=latest.timestamp.isoformat(),
            confirmations_passed=passed,
            confirmations_pending=["5-minute close above ORH or below ORL"],
            regime=regime,
            data_source=source,
            data_freshness=freshness,
            status_banner="PRICE INSIDE OPENING RANGE",
            metadata={"opening_range": orb.to_dict(), "rvol": asdict(rvol)},
        )

    direction = "BUY" if bullish_close else "SELL"
    boundary = orb.orh if direction == "BUY" else orb.orl
    extension_pct = abs(latest.close - boundary) / boundary * 100.0 if boundary > 0 else 0.0

    if direction == "BUY":
        passed.append(f"5m close ({latest.close:.2f}) > ORH ({orb.orh:.2f})")
        supporting.append(f"Bullish ORB close +{extension_pct:.2f}% above ORH")
        if latest_vwap is not None:
            if latest.close > latest_vwap:
                passed.append(f"Price above VWAP ({latest_vwap:.2f})")
                supporting.append("VWAP confirms bullish intraday control")
            else:
                contradictory.append(f"Price ({latest.close:.2f}) still below VWAP ({latest_vwap:.2f})")
    else:
        passed.append(f"5m close ({latest.close:.2f}) < ORL ({orb.orl:.2f})")
        supporting.append(
            f"Bearish ORB close -{extension_pct:.2f}% below ORL (distinguish long exit vs eligible intraday paper short)"
        )
        if latest_vwap is not None:
            if latest.close < latest_vwap:
                passed.append(f"Price below VWAP ({latest_vwap:.2f})")
                supporting.append("VWAP confirms bearish intraday control")
            else:
                contradictory.append(f"Price ({latest.close:.2f}) still above VWAP ({latest_vwap:.2f})")

    # Extension check
    if extension_pct > max_extension_pct:
        failed.append(f"Entry extended ({extension_pct:.2f}% > {max_extension_pct:.2f}% max extension from trigger)")
        contradictory.append("Chasing risk: breakout candle closed too far from OR boundary")
    else:
        passed.append(f"Extension within limit ({extension_pct:.2f}% <= {max_extension_pct:.2f}%)")

    # Volume confirmation (strictly mandatory!)
    if not rvol.available or rvol.relative_volume is None:
        failed.append(f"Volume confirmation unavailable: {rvol.note}")
    elif rvol.relative_volume < rvol_threshold:
        failed.append(f"Relative volume {rvol.relative_volume:.2f}x < {rvol_threshold:.2f}x threshold")
        contradictory.append("Weak breakout volume participation")
    else:
        passed.append(f"Relative volume confirmed ({rvol.relative_volume:.2f}x >= {rvol_threshold:.2f}x via {rvol.method})")
        supporting.append(f"Strong volume ({rvol.observed_volume:,} vs baseline {rvol.baseline_volume:,.0f})")

    # Stop & Target calculation (transparent method)
    entry_ref = round(latest.close, 2)
    if stop_mode == "or_opposite":
        stop_loss = orb.orl if direction == "BUY" else orb.orh
        stop_method = "Opposite OR Boundary"
    elif stop_mode == "atr" and latest_atr is not None:
        stop_loss = (entry_ref - 1.5 * latest_atr) if direction == "BUY" else (entry_ref + 1.5 * latest_atr)
        stop_method = "1.5x ATR(14)"
    else:
        stop_loss = orb.midpoint
        stop_method = "Opening Range Midpoint"

    stop_loss = round(stop_loss, 2)
    risk = abs(entry_ref - stop_loss)
    if risk <= 0:
        failed.append("Invalid zero risk distance between entry and stop-loss")
        target_1 = target_2 = None
    else:
        if direction == "BUY":
            target_1 = round(entry_ref + risk * 1.5, 2)
            target_2 = round(entry_ref + risk * rr_preference, 2)
        else:
            target_1 = round(entry_ref - risk * 1.5, 2)
            target_2 = round(entry_ref - risk * rr_preference, 2)

    if failed:
        state = "PENDING" if any("unavailable" in f.lower() or "volume" in f.lower() for f in failed) else "INVALIDATED"
        banner = (
            "BULLISH BREAKOUT DETECTED — VALIDATION REQUIRED"
            if direction == "BUY"
            else "BEARISH BREAKDOWN DETECTED — VALIDATION REQUIRED"
        )
        invalidation = "; ".join(failed)
    else:
        state = "CONFIRMED BY RULES"
        banner = (
            "ORB BULLISH BREAKOUT — CONFIRMED BY RULES (AWAITING RISK VETO)"
            if direction == "BUY"
            else "ORB BEARISH BREAKDOWN — CONFIRMED BY RULES (AWAITING RISK VETO)"
        )
        invalidation = (
            f"Close back inside ORH ({orb.orh:.2f}) or breach of stop ({stop_loss:.2f})"
            if direction == "BUY"
            else f"Close back inside ORL ({orb.orl:.2f}) or breach of stop ({stop_loss:.2f})"
        )

    return StrategyResult(
        instrument=symbol,
        exchange=exchange,
        strategy_code="orb_breakout_v1",
        strategy_version="1.0.0",
        direction=direction,
        state=state,
        timeframe="5m",
        signal_timestamp=latest.timestamp.isoformat(),
        entry_reference=entry_ref,
        stop_loss=stop_loss,
        stop_method=stop_method,
        target_1=target_1,
        target_2=target_2,
        confirmations_passed=passed,
        confirmations_failed=failed,
        confirmations_pending=pending,
        regime=regime,
        supporting_evidence=supporting,
        contradictory_evidence=contradictory,
        data_source=source,
        data_freshness=freshness,
        invalidation_reason=invalidation,
        status_banner=banner,
        metadata={
            "opening_range": orb.to_dict(),
            "rvol": asdict(rvol),
            "vwap": round(latest_vwap, 2) if latest_vwap is not None else None,
            "extension_pct": round(extension_pct, 3),
            "short_eligibility_note": (
                "Verify broker/exchange MIS short-sell eligibility; paper simulator supports eligible intraday shorts only."
                if direction == "SELL"
                else None
            ),
        },
    )


def evaluate_orb_retest(
    symbol: str,
    candles_5m: list[CandleBar],
    exchange: str = "NSE",
    regime: str = "UNCERTAIN",
    tolerance_pct: float = 0.25,
    rvol_threshold: float = 1.2,
    max_wait_bars: int = 12,
    rr_preference: float = 2.0,
    target_date: date | None = None,
) -> StrategyResult:
    """Strategy 2: Separate ORB Breakout + Retest Confirmation (`orb_retest_v1`).

    Sequence required:
    1. Completed 15-minute Opening Range.
    2. Prior completed 5m candle broke out above ORH (or below ORL).
    3. Subsequent bar(s) revisited the ORH/ORL tolerance zone within `max_wait_bars`.
    4. Latest completed 5m candle rejects the zone in the breakout direction with valid volume.
    """
    valid_bars = [c for c in candles_5m if not validate_candle(c)]
    source = valid_bars[-1].source if valid_bars else "none"
    freshness = valid_bars[-1].quality_status if valid_bars else "UNAVAILABLE"
    orb = compute_opening_range_15m(valid_bars, target_date=target_date)

    if not orb.is_complete or orb.orh is None or orb.orl is None:
        return StrategyResult(
            instrument=symbol,
            exchange=exchange,
            strategy_code="orb_retest_v1",
            strategy_version="1.0.0",
            direction="NEUTRAL",
            state="WATCH",
            timeframe="5m",
            signal_timestamp=valid_bars[-1].timestamp.isoformat() if valid_bars else None,
            confirmations_pending=["Completed 15-minute opening range"],
            regime=regime,
            data_source=source,
            data_freshness=freshness,
            invalidation_reason=orb.reason,
            metadata={"opening_range": orb.to_dict()},
        )

    session_date = date.fromisoformat(orb.session_date)
    window = get_nse_session_window(session_date)
    assert window.or_end_ist is not None

    post_or = [
        b
        for b in valid_bars
        if b.timestamp.astimezone(IST).date() == session_date
        and b.timestamp.astimezone(IST) >= window.or_end_ist
        and b.is_complete
    ]
    if len(post_or) < 3:
        return StrategyResult(
            instrument=symbol,
            exchange=exchange,
            strategy_code="orb_retest_v1",
            strategy_version="1.0.0",
            direction="NEUTRAL",
            state="WATCH",
            timeframe="5m",
            signal_timestamp=valid_bars[-1].timestamp.isoformat(),
            confirmations_pending=["Breakout candle, retest pullback, and confirmation candle"],
            regime=regime,
            data_source=source,
            data_freshness=freshness,
            metadata={"opening_range": orb.to_dict()},
        )

    atr = compute_atr(valid_bars, 14)[-1]
    orh_tol = max(orb.orh * (tolerance_pct / 100.0), (atr * 0.25) if atr else 0.0)
    orl_tol = max(orb.orl * (tolerance_pct / 100.0), (atr * 0.25) if atr else 0.0)

    # Scan for first breakout bar
    breakout_idx: int | None = None
    breakout_dir: str | None = None
    for idx, bar in enumerate(post_or[:-1]):
        if bar.close > orb.orh:
            breakout_idx, breakout_dir = idx, "BUY"
            break
        if bar.close < orb.orl:
            breakout_idx, breakout_dir = idx, "SELL"
            break

    latest = post_or[-1]
    if breakout_idx is None or breakout_dir is None:
        return StrategyResult(
            instrument=symbol,
            exchange=exchange,
            strategy_code="orb_retest_v1",
            strategy_version="1.0.0",
            direction="NEUTRAL",
            state="WATCH",
            timeframe="5m",
            signal_timestamp=latest.timestamp.isoformat(),
            confirmations_pending=["Initial ORB breakout before retest can occur"],
            regime=regime,
            data_source=source,
            data_freshness=freshness,
            metadata={"opening_range": orb.to_dict()},
        )

    bars_since = len(post_or) - 1 - breakout_idx
    if bars_since > max_wait_bars:
        return StrategyResult(
            instrument=symbol,
            exchange=exchange,
            strategy_code="orb_retest_v1",
            strategy_version="1.0.0",
            direction="NEUTRAL",
            state="INVALIDATED",
            timeframe="5m",
            signal_timestamp=latest.timestamp.isoformat(),
            confirmations_failed=[f"Exceeded max retest wait window ({bars_since} > {max_wait_bars} bars)"],
            regime=regime,
            data_source=source,
            data_freshness=freshness,
            invalidation_reason="Retest window expired.",
            metadata={"opening_range": orb.to_dict()},
        )

    retest_window = post_or[breakout_idx + 1 :]
    rvol = compute_relative_volume(latest, valid_bars)

    if breakout_dir == "BUY":
        retest_zone_low = orb.orh - orh_tol
        retest_zone_high = orb.orh + orh_tol
        touched = any(b.low <= retest_zone_high and b.low >= orb.orl for b in retest_window)
        failed_deep = any(b.close < retest_zone_low for b in retest_window)
        bullish_confirm = latest.close > orb.orh and latest.close > latest.open
        retest_swing_low = min(b.low for b in retest_window)

        if failed_deep:
            return StrategyResult(
                instrument=symbol,
                exchange=exchange,
                strategy_code="orb_retest_v1",
                strategy_version="1.0.0",
                direction="NEUTRAL",
                state="INVALIDATED",
                timeframe="5m",
                signal_timestamp=latest.timestamp.isoformat(),
                confirmations_failed=[f"Failed retest: candle closed below ORH support zone ({retest_zone_low:.2f})"],
                regime=regime,
                data_source=source,
                data_freshness=freshness,
                invalidation_reason="ORH failed to hold as support on retest.",
                metadata={"opening_range": orb.to_dict(), "retest_zone": [round(retest_zone_low, 2), round(retest_zone_high, 2)]},
            )
        if not touched:
            return StrategyResult(
                instrument=symbol,
                exchange=exchange,
                strategy_code="orb_retest_v1",
                strategy_version="1.0.0",
                direction="BUY",
                state="PENDING",
                timeframe="5m",
                signal_timestamp=latest.timestamp.isoformat(),
                confirmations_passed=["Initial bullish ORB breakout occurred"],
                confirmations_pending=[f"Pullback into ORH retest zone ({retest_zone_low:.2f}–{retest_zone_high:.2f})"],
                regime=regime,
                data_source=source,
                data_freshness=freshness,
                metadata={"opening_range": orb.to_dict(), "retest_zone": [round(retest_zone_low, 2), round(retest_zone_high, 2)]},
            )

        passed = ["Initial bullish ORB breakout", "Price revisited ORH support zone"]
        failed: list[str] = []
        if bullish_confirm:
            passed.append("Bullish confirmation candle closed above ORH")
        else:
            failed.append("Awaiting bullish green confirmation candle closing above ORH")

        if not rvol.available or rvol.relative_volume is None:
            failed.append(f"Volume unavailable: {rvol.note}")
        elif rvol.relative_volume < rvol_threshold:
            failed.append(f"Retest confirmation volume {rvol.relative_volume:.2f}x < {rvol_threshold:.2f}x")
        else:
            passed.append(f"Retest confirmation RVOL {rvol.relative_volume:.2f}x >= {rvol_threshold:.2f}x")

        entry_ref = round(latest.close, 2)
        stop_loss = round(min(retest_swing_low, orb.orh - orh_tol), 2)
        risk = max(0.05, entry_ref - stop_loss)
        return StrategyResult(
            instrument=symbol,
            exchange=exchange,
            strategy_code="orb_retest_v1",
            strategy_version="1.0.0",
            direction="BUY",
            state="CONFIRMED BY RULES" if not failed else "POTENTIAL BUY",
            timeframe="5m",
            signal_timestamp=latest.timestamp.isoformat(),
            entry_reference=entry_ref,
            stop_loss=stop_loss,
            stop_method="Retest Swing Low",
            target_1=round(entry_ref + risk * 1.5, 2),
            target_2=round(entry_ref + risk * rr_preference, 2),
            confirmations_passed=passed,
            confirmations_failed=failed,
            regime=regime,
            supporting_evidence=["ORH acted as support on pullback"],
            data_source=source,
            data_freshness=freshness,
            invalidation_reason=f"Close below retest swing low ({stop_loss:.2f})",
            status_banner="ORB BULLISH RETEST CONFIRMED BY RULES" if not failed else "ORB BULLISH RETEST — VALIDATION REQUIRED",
            metadata={"opening_range": orb.to_dict(), "retest_zone": [round(retest_zone_low, 2), round(retest_zone_high, 2)], "rvol": asdict(rvol)},
        )

    # Bearish retest
    retest_zone_low = orb.orl - orl_tol
    retest_zone_high = orb.orl + orl_tol
    touched = any(b.high >= retest_zone_low and b.high <= orb.orh for b in retest_window)
    failed_deep = any(b.close > retest_zone_high for b in retest_window)
    bearish_confirm = latest.close < orb.orl and latest.close < latest.open
    retest_swing_high = max(b.high for b in retest_window)

    if failed_deep:
        return StrategyResult(
            instrument=symbol,
            exchange=exchange,
            strategy_code="orb_retest_v1",
            strategy_version="1.0.0",
            direction="NEUTRAL",
            state="INVALIDATED",
            timeframe="5m",
            signal_timestamp=latest.timestamp.isoformat(),
            confirmations_failed=[f"Failed bearish retest: candle closed above ORL zone ({retest_zone_high:.2f})"],
            regime=regime,
            data_source=source,
            data_freshness=freshness,
            invalidation_reason="ORL failed to hold as resistance on retest.",
            metadata={"opening_range": orb.to_dict(), "retest_zone": [round(retest_zone_low, 2), round(retest_zone_high, 2)]},
        )
    if not touched:
        return StrategyResult(
            instrument=symbol,
            exchange=exchange,
            strategy_code="orb_retest_v1",
            strategy_version="1.0.0",
            direction="SELL",
            state="PENDING",
            timeframe="5m",
            signal_timestamp=latest.timestamp.isoformat(),
            confirmations_passed=["Initial bearish ORB breakdown occurred"],
            confirmations_pending=[f"Retest bounce into ORL resistance zone ({retest_zone_low:.2f}–{retest_zone_high:.2f})"],
            regime=regime,
            data_source=source,
            data_freshness=freshness,
            metadata={"opening_range": orb.to_dict(), "retest_zone": [round(retest_zone_low, 2), round(retest_zone_high, 2)]},
        )

    passed = ["Initial bearish ORB breakdown", "Price retested ORL resistance zone from below"]
    failed = []
    if bearish_confirm:
        passed.append("Bearish confirmation candle closed below ORL")
    else:
        failed.append("Awaiting bearish red confirmation candle closing below ORL")

    if not rvol.available or rvol.relative_volume is None:
        failed.append(f"Volume unavailable: {rvol.note}")
    elif rvol.relative_volume < rvol_threshold:
        failed.append(f"Retest confirmation volume {rvol.relative_volume:.2f}x < {rvol_threshold:.2f}x")
    else:
        passed.append(f"Retest confirmation RVOL {rvol.relative_volume:.2f}x >= {rvol_threshold:.2f}x")

    entry_ref = round(latest.close, 2)
    stop_loss = round(max(retest_swing_high, orb.orl + orl_tol), 2)
    risk = max(0.05, stop_loss - entry_ref)
    return StrategyResult(
        instrument=symbol,
        exchange=exchange,
        strategy_code="orb_retest_v1",
        strategy_version="1.0.0",
        direction="SELL",
        state="CONFIRMED BY RULES" if not failed else "POTENTIAL SELL",
        timeframe="5m",
        signal_timestamp=latest.timestamp.isoformat(),
        entry_reference=entry_ref,
        stop_loss=stop_loss,
        stop_method="Retest Swing High",
        target_1=round(entry_ref - risk * 1.5, 2),
        target_2=round(entry_ref - risk * rr_preference, 2),
        confirmations_passed=passed,
        confirmations_failed=failed,
        regime=regime,
        supporting_evidence=["ORL acted as resistance on pullback"],
        data_source=source,
        data_freshness=freshness,
        invalidation_reason=f"Close above retest swing high ({stop_loss:.2f})",
        status_banner="ORB BEARISH RETEST CONFIRMED BY RULES" if not failed else "ORB BEARISH RETEST — VALIDATION REQUIRED",
        metadata={"opening_range": orb.to_dict(), "retest_zone": [round(retest_zone_low, 2), round(retest_zone_high, 2)], "rvol": asdict(rvol)},
    )
