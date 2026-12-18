"""Strategy 3: VWAP Pullback (`vwap_pullback_v1`, Spec §24)."""

from __future__ import annotations

from dataclasses import asdict

from app.quant.data_quality import CandleBar, validate_candle
from app.quant.indicators import compute_atr, compute_ema, compute_relative_volume, compute_vwap
from app.quant.strategies.base import StrategyResult


def evaluate_vwap_pullback(
    symbol: str,
    candles_5m: list[CandleBar],
    exchange: str = "NSE",
    regime: str = "UNCERTAIN",
    proximity_pct: float = 0.35,
    rr_preference: float = 2.0,
) -> StrategyResult:
    valid = [c for c in candles_5m if not validate_candle(c) and c.is_complete]
    source = valid[-1].source if valid else "none"
    freshness = valid[-1].quality_status if valid else "UNAVAILABLE"

    if len(valid) < 22:
        return StrategyResult(
            instrument=symbol,
            exchange=exchange,
            strategy_code="vwap_pullback_v1",
            strategy_version="1.0.0",
            direction="NEUTRAL",
            state="NO TRADE",
            timeframe="5m",
            signal_timestamp=valid[-1].timestamp.isoformat() if valid else None,
            confirmations_pending=["At least 22 completed 5m bars"],
            regime=regime,
            data_source=source,
            data_freshness=freshness,
            invalidation_reason="Insufficient completed candles for EMA/VWAP pullback.",
        )

    vwaps = compute_vwap(valid)
    closes = [c.close for c in valid]
    ema9 = compute_ema(closes, 9)[-1]
    ema21 = compute_ema(closes, 21)[-1]
    atr = compute_atr(valid, 14)[-1]
    latest = valid[-1]
    vwap = vwaps[-1]

    if vwap is None or ema9 is None or ema21 is None:
        return StrategyResult(
            instrument=symbol,
            exchange=exchange,
            strategy_code="vwap_pullback_v1",
            strategy_version="1.0.0",
            direction="NEUTRAL",
            state="NO TRADE",
            timeframe="5m",
            signal_timestamp=latest.timestamp.isoformat(),
            confirmations_failed=["Session VWAP unavailable (requires verified volume)"],
            regime=regime,
            data_source=source,
            data_freshness=freshness,
            invalidation_reason="VWAP cannot be computed without valid volume.",
        )

    rvol = compute_relative_volume(latest, valid)
    tol = vwap * (proximity_pct / 100.0)

    # Bullish VWAP pullback: EMA9 > EMA21, bar low tested VWAP zone, close bounced back above VWAP & green candle
    if ema9 > ema21 and latest.low <= (vwap + tol) and latest.close > vwap and latest.close > latest.open:
        passed = [
            f"Uptrend active (EMA9 {ema9:.2f} > EMA21 {ema21:.2f})",
            f"Low ({latest.low:.2f}) pulled back to VWAP ({vwap:.2f})",
            f"Bullish rejection close ({latest.close:.2f}) above VWAP",
        ]
        failed = []
        if not rvol.available or (rvol.relative_volume is not None and rvol.relative_volume < 1.0):
            failed.append("Volume expansion below 1.0x baseline or unavailable")
        else:
            passed.append(f"Volume verified ({rvol.relative_volume:.2f}x)")

        stop = round(min(latest.low, vwap) - (atr * 0.3 if atr else 0.0), 2)
        risk = max(0.05, latest.close - stop)
        return StrategyResult(
            instrument=symbol,
            exchange=exchange,
            strategy_code="vwap_pullback_v1",
            strategy_version="1.0.0",
            direction="BUY",
            state="CONFIRMED BY RULES" if not failed else "POTENTIAL BUY",
            timeframe="5m",
            signal_timestamp=latest.timestamp.isoformat(),
            entry_reference=round(latest.close, 2),
            stop_loss=stop,
            stop_method="Below VWAP / Pullback Bar Low",
            target_1=round(latest.close + risk * 1.5, 2),
            target_2=round(latest.close + risk * rr_preference, 2),
            confirmations_passed=passed,
            confirmations_failed=failed,
            regime=regime,
            supporting_evidence=["Pullback respected session VWAP in bullish trend"],
            data_source=source,
            data_freshness=freshness,
            invalidation_reason=f"5m close below VWAP ({vwap:.2f}) or stop ({stop:.2f})",
            metadata={"vwap": round(vwap, 2), "rvol": asdict(rvol)},
        )

    # Bearish VWAP pullback: EMA9 < EMA21, bar high tested VWAP zone, close rejected below VWAP & red candle
    if ema9 < ema21 and latest.high >= (vwap - tol) and latest.close < vwap and latest.close < latest.open:
        passed = [
            f"Downtrend active (EMA9 {ema9:.2f} < EMA21 {ema21:.2f})",
            f"High ({latest.high:.2f}) pulled back to VWAP ({vwap:.2f})",
            f"Bearish rejection close ({latest.close:.2f}) below VWAP",
        ]
        failed = []
        if not rvol.available or (rvol.relative_volume is not None and rvol.relative_volume < 1.0):
            failed.append("Volume expansion below 1.0x baseline or unavailable")
        else:
            passed.append(f"Volume verified ({rvol.relative_volume:.2f}x)")

        stop = round(max(latest.high, vwap) + (atr * 0.3 if atr else 0.0), 2)
        risk = max(0.05, stop - latest.close)
        return StrategyResult(
            instrument=symbol,
            exchange=exchange,
            strategy_code="vwap_pullback_v1",
            strategy_version="1.0.0",
            direction="SELL",
            state="CONFIRMED BY RULES" if not failed else "POTENTIAL SELL",
            timeframe="5m",
            signal_timestamp=latest.timestamp.isoformat(),
            entry_reference=round(latest.close, 2),
            stop_loss=stop,
            stop_method="Above VWAP / Pullback Bar High",
            target_1=round(latest.close - risk * 1.5, 2),
            target_2=round(latest.close - risk * rr_preference, 2),
            confirmations_passed=passed,
            confirmations_failed=failed,
            regime=regime,
            supporting_evidence=["Pullback rejected at session VWAP in bearish trend"],
            data_source=source,
            data_freshness=freshness,
            invalidation_reason=f"5m close above VWAP ({vwap:.2f}) or stop ({stop:.2f})",
            metadata={"vwap": round(vwap, 2), "rvol": asdict(rvol)},
        )

    return StrategyResult(
        instrument=symbol,
        exchange=exchange,
        strategy_code="vwap_pullback_v1",
        strategy_version="1.0.0",
        direction="NEUTRAL",
        state="WATCH",
        timeframe="5m",
        signal_timestamp=latest.timestamp.isoformat(),
        confirmations_pending=["Trend-aligned pullback and rejection at VWAP"],
        regime=regime,
        data_source=source,
        data_freshness=freshness,
        metadata={"vwap": round(vwap, 2)},
    )
