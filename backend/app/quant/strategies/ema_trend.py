"""Strategy 4: EMA 9/21 Trend Alignment & Confirmed Crossover (`ema_trend_v1`, Spec §24)."""

from __future__ import annotations

from app.quant.data_quality import CandleBar, validate_candle
from app.quant.indicators import compute_atr, compute_ema, compute_rsi
from app.quant.strategies.base import StrategyResult


def evaluate_ema_trend(
    symbol: str,
    candles_5m: list[CandleBar],
    exchange: str = "NSE",
    regime: str = "UNCERTAIN",
    rr_preference: float = 2.0,
) -> StrategyResult:
    valid = [c for c in candles_5m if not validate_candle(c) and c.is_complete]
    source = valid[-1].source if valid else "none"
    freshness = valid[-1].quality_status if valid else "UNAVAILABLE"

    if len(valid) < 25:
        return StrategyResult(
            instrument=symbol,
            exchange=exchange,
            strategy_code="ema_trend_v1",
            strategy_version="1.0.0",
            direction="NEUTRAL",
            state="NO TRADE",
            timeframe="5m",
            signal_timestamp=valid[-1].timestamp.isoformat() if valid else None,
            confirmations_pending=["At least 25 completed 5m bars"],
            regime=regime,
            data_source=source,
            data_freshness=freshness,
            invalidation_reason="Insufficient bars for EMA 9/21 trend evaluation.",
        )

    closes = [c.close for c in valid]
    ema9 = compute_ema(closes, 9)
    ema21 = compute_ema(closes, 21)
    rsi = compute_rsi(closes, 14)[-1]
    atr = compute_atr(valid, 14)[-1]

    e9_now, e9_prev = ema9[-1], ema9[-2]
    e21_now, e21_prev = ema21[-1], ema21[-2]
    latest = valid[-1]
    assert e9_now is not None and e9_prev is not None and e21_now is not None and e21_prev is not None

    bull_cross = e9_prev <= e21_prev and e9_now > e21_now
    bear_cross = e9_prev >= e21_prev and e9_now < e21_now
    bull_aligned = e9_now > e21_now and e9_now > e9_prev and latest.close > e9_now
    bear_aligned = e9_now < e21_now and e9_now < e9_prev and latest.close < e9_now

    if bull_cross or bull_aligned:
        passed = [f"EMA9 ({e9_now:.2f}) > EMA21 ({e21_now:.2f}) with upward slope"]
        if bull_cross:
            passed.append("Fresh bullish EMA 9/21 crossover on completed 5m candle")
        failed = []
        if rsi is not None and rsi > 75:
            failed.append(f"Overextended momentum (RSI={rsi:.1f} > 75)")
        elif rsi is not None and rsi >= 52:
            passed.append(f"RSI momentum supportive ({rsi:.1f})")
        else:
            failed.append(f"RSI momentum weak ({rsi:.1f})" if rsi is not None else "RSI unavailable")

        stop = round(e21_now - (atr * 0.5 if atr else 0.0), 2)
        risk = max(0.05, latest.close - stop)
        return StrategyResult(
            instrument=symbol,
            exchange=exchange,
            strategy_code="ema_trend_v1",
            strategy_version="1.0.0",
            direction="BUY",
            state="CONFIRMED BY RULES" if not failed else "POTENTIAL BUY",
            timeframe="5m",
            signal_timestamp=latest.timestamp.isoformat(),
            entry_reference=round(latest.close, 2),
            stop_loss=stop,
            stop_method="EMA 21 - 0.5x ATR",
            target_1=round(latest.close + risk * 1.5, 2),
            target_2=round(latest.close + risk * rr_preference, 2),
            confirmations_passed=passed,
            confirmations_failed=failed,
            regime=regime,
            supporting_evidence=["EMA 9/21 bullish trend alignment"],
            data_source=source,
            data_freshness=freshness,
            invalidation_reason=f"5m close below EMA 21 ({e21_now:.2f})",
            metadata={"ema9": round(e9_now, 2), "ema21": round(e21_now, 2), "rsi14": round(rsi, 2) if rsi else None},
        )

    if bear_cross or bear_aligned:
        passed = [f"EMA9 ({e9_now:.2f}) < EMA21 ({e21_now:.2f}) with downward slope"]
        if bear_cross:
            passed.append("Fresh bearish EMA 9/21 crossover on completed 5m candle")
        failed = []
        if rsi is not None and rsi < 25:
            failed.append(f"Oversold extension (RSI={rsi:.1f} < 25)")
        elif rsi is not None and rsi <= 48:
            passed.append(f"RSI momentum supportive ({rsi:.1f})")
        else:
            failed.append(f"RSI momentum weak ({rsi:.1f})" if rsi is not None else "RSI unavailable")

        stop = round(e21_now + (atr * 0.5 if atr else 0.0), 2)
        risk = max(0.05, stop - latest.close)
        return StrategyResult(
            instrument=symbol,
            exchange=exchange,
            strategy_code="ema_trend_v1",
            strategy_version="1.0.0",
            direction="SELL",
            state="CONFIRMED BY RULES" if not failed else "POTENTIAL SELL",
            timeframe="5m",
            signal_timestamp=latest.timestamp.isoformat(),
            entry_reference=round(latest.close, 2),
            stop_loss=stop,
            stop_method="EMA 21 + 0.5x ATR",
            target_1=round(latest.close - risk * 1.5, 2),
            target_2=round(latest.close - risk * rr_preference, 2),
            confirmations_passed=passed,
            confirmations_failed=failed,
            regime=regime,
            supporting_evidence=["EMA 9/21 bearish trend alignment"],
            data_source=source,
            data_freshness=freshness,
            invalidation_reason=f"5m close above EMA 21 ({e21_now:.2f})",
            metadata={"ema9": round(e9_now, 2), "ema21": round(e21_now, 2), "rsi14": round(rsi, 2) if rsi else None},
        )

    return StrategyResult(
        instrument=symbol,
        exchange=exchange,
        strategy_code="ema_trend_v1",
        strategy_version="1.0.0",
        direction="NEUTRAL",
        state="WATCH",
        timeframe="5m",
        signal_timestamp=latest.timestamp.isoformat(),
        confirmations_pending=["Clear EMA 9/21 separation and slope"],
        regime=regime,
        data_source=source,
        data_freshness=freshness,
        metadata={"ema9": round(e9_now, 2), "ema21": round(e21_now, 2)},
    )
