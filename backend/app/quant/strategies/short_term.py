"""Separate Short-Term Opportunity Module: Same Day to Two Trading Days (Spec §32).

STRICT RULES:
- Completely separate from intraday ORB signals and performance.
- Delivery holdings (LONG ONLY). NEVER recommends carrying an intraday short overnight.
- Explicitly discloses overnight gap risk, global-market risk, and earnings/event risk.
"""

from __future__ import annotations

from typing import Any

from app.quant.data_quality import CandleBar, validate_candle
from app.quant.indicators import compute_atr, compute_ema, compute_rsi, compute_support_resistance
from app.quant.strategies.base import StrategyResult


def evaluate_short_term_delivery(
    symbol: str,
    daily_candles: list[CandleBar],
    hourly_candles: list[CandleBar] | None = None,
    exchange: str = "NSE",
    sector_strength_pct: float | None = None,
    has_upcoming_earnings_event: bool = False,
) -> StrategyResult:
    valid_d = [c for c in daily_candles if not validate_candle(c) and c.is_complete]
    source = valid_d[-1].source if valid_d else "none"
    freshness = valid_d[-1].quality_status if valid_d else "UNAVAILABLE"

    if len(valid_d) < 25:
        return StrategyResult(
            instrument=symbol,
            exchange=exchange,
            strategy_code="short_term_delivery_2d_v1",
            strategy_version="1.0.0",
            direction="NEUTRAL",
            state="NO TRADE",
            timeframe="1d",
            signal_timestamp=valid_d[-1].timestamp.isoformat() if valid_d else None,
            confirmations_pending=["At least 25 completed daily candles"],
            data_source=source,
            data_freshness=freshness,
            invalidation_reason="Insufficient daily history for 1–2 day delivery setup.",
            metadata={"holding_horizon": "SAME_DAY_TO_2_TRADING_DAYS", "product": "DELIVERY_LONG_ONLY"},
        )

    closes = [c.close for c in valid_d]
    ema9 = compute_ema(closes, 9)[-1]
    ema21 = compute_ema(closes, 21)[-1]
    rsi = compute_rsi(closes, 14)[-1]
    atr = compute_atr(valid_d, 14)[-1]
    sr = compute_support_resistance(valid_d)
    latest = valid_d[-1]
    prev = valid_d[-2]

    assert ema9 is not None and ema21 is not None
    passed: list[str] = []
    failed: list[str] = []
    supporting: list[str] = []
    contradictory: list[str] = []

    # Delivery long-only breakout/continuation evaluation
    if latest.close > ema9 > ema21:
        passed.append(f"Daily trend bullish (Close {latest.close:.2f} > EMA9 {ema9:.2f} > EMA21 {ema21:.2f})")
    else:
        failed.append("Daily EMA 9/21 trend alignment not bullish (overnight shorting is prohibited)")

    if latest.close > prev.high:
        passed.append(f"Closed above previous-day high ({prev.high:.2f})")
        supporting.append("Multi-session breakout momentum")
    else:
        failed.append(f"Did not close above previous-day high ({prev.high:.2f})")

    if latest.volume is None or prev.volume is None or prev.volume <= 0:
        failed.append("Daily volume comparison unavailable")
    else:
        prior_vols = [b.volume for b in valid_d[-11:-1] if b.volume is not None and b.volume > 0]
        avg_vol = sum(prior_vols) / len(prior_vols) if prior_vols else 0
        if avg_vol > 0 and latest.volume >= avg_vol * 1.25:
            passed.append(f"Daily volume expansion ({latest.volume / avg_vol:.2f}x 10-day avg)")
        else:
            failed.append("Daily volume below 1.25x 10-day average")

    if has_upcoming_earnings_event:
        failed.append("Upcoming earnings/corporate event risk flagged")
        contradictory.append("Avoid holding through unhedged earnings gap risk")

    if sector_strength_pct is not None:
        if sector_strength_pct > 0:
            supporting.append(f"Sector positive ({sector_strength_pct:+.2f}%)")
        else:
            contradictory.append(f"Sector lagging ({sector_strength_pct:+.2f}%)")

    overnight_risks = [
        "Overnight global market (US/Asia) and GIFT NIFTY gap-down risk",
        "Delivery STT (0.1% both sides), Stamp Duty (0.015% buy), and DP sell charges apply",
        "Intended holding horizon: Same day up to 2 trading sessions (Delivery LONG only; no overnight shorts)",
    ]

    stop = round(min(prev.low, latest.low) - (atr * 0.25 if atr else 0.0), 2)
    risk = max(0.1, latest.close - stop)
    t1 = round(latest.close + risk * 1.5, 2)
    t2 = round(latest.close + risk * 2.0, 2)

    state = "CONFIRMED BY RULES" if not failed else ("POTENTIAL BUY" if len(passed) >= 2 and not has_upcoming_earnings_event else "NO TRADE")

    return StrategyResult(
        instrument=symbol,
        exchange=exchange,
        strategy_code="short_term_delivery_2d_v1",
        strategy_version="1.0.0",
        direction="BUY" if state != "NO TRADE" else "NEUTRAL",
        state=state,
        timeframe="1d",
        signal_timestamp=latest.timestamp.isoformat(),
        entry_reference=round(latest.close, 2) if state != "NO TRADE" else None,
        stop_loss=stop if state != "NO TRADE" else None,
        stop_method="Previous Session Swing Low - 0.25x Daily ATR",
        target_1=t1 if state != "NO TRADE" else None,
        target_2=t2 if state != "NO TRADE" else None,
        confirmations_passed=passed,
        confirmations_failed=failed,
        supporting_evidence=supporting,
        contradictory_evidence=contradictory,
        data_source=source,
        data_freshness=freshness,
        invalidation_reason=f"Daily close below {stop:.2f} or early exit if gap-down invalidates breakout",
        metadata={
            "holding_horizon": "SAME_DAY_TO_2_TRADING_DAYS",
            "product": "DELIVERY_LONG_ONLY",
            "entry_range": [round(latest.close * 0.997, 2), round(latest.close * 1.005, 2)],
            "early_exit_conditions": [
                "Gap-down open below previous day's midpoint with weak first 15m recovery",
                "Sector turns negative > 1% against position",
                "Exit by end of 2nd trading session if target not reached",
            ],
            "overnight_risks": overnight_risks,
            "support_resistance": sr,
            "rsi14": round(rsi, 2) if rsi is not None else None,
        },
    )
