"""Strategy 5: Volume Breakout (`volume_breakout_v1`, Spec §24)."""

from __future__ import annotations

from dataclasses import asdict

from app.quant.data_quality import CandleBar, validate_candle
from app.quant.indicators import compute_atr, compute_relative_volume
from app.quant.strategies.base import StrategyResult


def evaluate_volume_breakout(
    symbol: str,
    candles_5m: list[CandleBar],
    exchange: str = "NSE",
    regime: str = "UNCERTAIN",
    lookback_bars: int = 12,
    rvol_threshold: float = 2.0,
    rr_preference: float = 2.0,
) -> StrategyResult:
    valid = [c for c in candles_5m if not validate_candle(c) and c.is_complete]
    source = valid[-1].source if valid else "none"
    freshness = valid[-1].quality_status if valid else "UNAVAILABLE"

    if len(valid) < lookback_bars + 2:
        return StrategyResult(
            instrument=symbol,
            exchange=exchange,
            strategy_code="volume_breakout_v1",
            strategy_version="1.0.0",
            direction="NEUTRAL",
            state="NO TRADE",
            timeframe="5m",
            signal_timestamp=valid[-1].timestamp.isoformat() if valid else None,
            confirmations_pending=[f"At least {lookback_bars + 2} completed 5m bars"],
            regime=regime,
            data_source=source,
            data_freshness=freshness,
            invalidation_reason="Insufficient bars to establish consolidation range.",
        )

    latest = valid[-1]
    prior = valid[-(lookback_bars + 1) : -1]
    range_high = max(b.high for b in prior)
    range_low = min(b.low for b in prior)
    atr = compute_atr(valid, 14)[-1]
    rvol = compute_relative_volume(latest, valid)

    if not rvol.available or rvol.relative_volume is None:
        return StrategyResult(
            instrument=symbol,
            exchange=exchange,
            strategy_code="volume_breakout_v1",
            strategy_version="1.0.0",
            direction="NEUTRAL",
            state="NO TRADE",
            timeframe="5m",
            signal_timestamp=latest.timestamp.isoformat(),
            confirmations_failed=[f"Volume data unavailable: {rvol.note}"],
            regime=regime,
            data_source=source,
            data_freshness=freshness,
            invalidation_reason="Volume breakout requires verified volume.",
            metadata={"range_high": round(range_high, 2), "range_low": round(range_low, 2), "rvol": asdict(rvol)},
        )

    if latest.close > range_high:
        passed = [f"5m close ({latest.close:.2f}) broke above {lookback_bars}-bar high ({range_high:.2f})"]
        failed = []
        if rvol.relative_volume >= rvol_threshold:
            passed.append(f"Relative volume surge {rvol.relative_volume:.2f}x >= {rvol_threshold:.2f}x")
        else:
            failed.append(f"Relative volume {rvol.relative_volume:.2f}x below {rvol_threshold:.2f}x threshold")
        stop = round(min(latest.low, range_high - (atr * 0.5 if atr else 0.0)), 2)
        risk = max(0.05, latest.close - stop)
        return StrategyResult(
            instrument=symbol,
            exchange=exchange,
            strategy_code="volume_breakout_v1",
            strategy_version="1.0.0",
            direction="BUY",
            state="CONFIRMED BY RULES" if not failed else "POTENTIAL BUY",
            timeframe="5m",
            signal_timestamp=latest.timestamp.isoformat(),
            entry_reference=round(latest.close, 2),
            stop_loss=stop,
            stop_method="Breakout Bar Low / Range Boundary",
            target_1=round(latest.close + risk * 1.5, 2),
            target_2=round(latest.close + risk * rr_preference, 2),
            confirmations_passed=passed,
            confirmations_failed=failed,
            regime=regime,
            supporting_evidence=["High-volume expansion out of multi-bar range"],
            data_source=source,
            data_freshness=freshness,
            invalidation_reason=f"Close back below breakout level ({range_high:.2f})",
            metadata={"range_high": round(range_high, 2), "range_low": round(range_low, 2), "rvol": asdict(rvol)},
        )

    if latest.close < range_low:
        passed = [f"5m close ({latest.close:.2f}) broke below {lookback_bars}-bar low ({range_low:.2f})"]
        failed = []
        if rvol.relative_volume >= rvol_threshold:
            passed.append(f"Relative volume surge {rvol.relative_volume:.2f}x >= {rvol_threshold:.2f}x")
        else:
            failed.append(f"Relative volume {rvol.relative_volume:.2f}x below {rvol_threshold:.2f}x threshold")
        stop = round(max(latest.high, range_low + (atr * 0.5 if atr else 0.0)), 2)
        risk = max(0.05, stop - latest.close)
        return StrategyResult(
            instrument=symbol,
            exchange=exchange,
            strategy_code="volume_breakout_v1",
            strategy_version="1.0.0",
            direction="SELL",
            state="CONFIRMED BY RULES" if not failed else "POTENTIAL SELL",
            timeframe="5m",
            signal_timestamp=latest.timestamp.isoformat(),
            entry_reference=round(latest.close, 2),
            stop_loss=stop,
            stop_method="Breakdown Bar High / Range Boundary",
            target_1=round(latest.close - risk * 1.5, 2),
            target_2=round(latest.close - risk * rr_preference, 2),
            confirmations_passed=passed,
            confirmations_failed=failed,
            regime=regime,
            supporting_evidence=["High-volume breakdown below multi-bar range"],
            data_source=source,
            data_freshness=freshness,
            invalidation_reason=f"Close back above breakdown level ({range_low:.2f})",
            metadata={"range_high": round(range_high, 2), "range_low": round(range_low, 2), "rvol": asdict(rvol)},
        )

    return StrategyResult(
        instrument=symbol,
        exchange=exchange,
        strategy_code="volume_breakout_v1",
        strategy_version="1.0.0",
        direction="NEUTRAL",
        state="WATCH",
        timeframe="5m",
        signal_timestamp=latest.timestamp.isoformat(),
        confirmations_pending=[f"Close beyond {range_low:.2f}–{range_high:.2f} with RVOL >= {rvol_threshold:.1f}x"],
        regime=regime,
        data_source=source,
        data_freshness=freshness,
        metadata={"range_high": round(range_high, 2), "range_low": round(range_low, 2), "rvol": asdict(rvol)},
    )
