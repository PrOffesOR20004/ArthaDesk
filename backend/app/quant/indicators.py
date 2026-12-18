"""Deterministic, auditable technical indicators engine.

All formulas are pure, transparent, and fail cleanly to None when inputs or volume are missing.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from app.config import IST
from app.quant.data_quality import CandleBar


def compute_ema(values: list[float], period: int) -> list[float | None]:
    """Standard Exponential Moving Average seeded with initial SMA(period)."""
    n = len(values)
    result: list[float | None] = [None] * n
    if period <= 0 or n < period:
        return result
    sma = sum(values[:period]) / period
    result[period - 1] = sma
    k = 2.0 / (period + 1.0)
    ema = sma
    for i in range(period, n):
        ema = (values[i] - ema) * k + ema
        result[i] = ema
    return result


def compute_sma(values: list[float], period: int) -> list[float | None]:
    n = len(values)
    result: list[float | None] = [None] * n
    if period <= 0 or n < period:
        return result
    window_sum = sum(values[:period])
    result[period - 1] = window_sum / period
    for i in range(period, n):
        window_sum += values[i] - values[i - period]
        result[i] = window_sum / period
    return result


def compute_vwap(candles: list[CandleBar]) -> list[float | None]:
    """Intraday Session VWAP resetting on each IST trading date.

    Returns None when volume is unavailable or zero (never fabricates VWAP without volume).
    """
    result: list[float | None] = []
    current_date = None
    cum_pv = 0.0
    cum_vol = 0.0
    broken_day = False

    for bar in candles:
        bar_date = bar.timestamp.astimezone(IST).date()
        if bar_date != current_date:
            current_date = bar_date
            cum_pv = 0.0
            cum_vol = 0.0
            broken_day = False

        if bar.volume is None or bar.volume_source == "unavailable":
            broken_day = True

        if broken_day:
            result.append(None)
            continue

        typical_price = (bar.high + bar.low + bar.close) / 3.0
        cum_pv += typical_price * bar.volume
        cum_vol += bar.volume
        result.append(cum_pv / cum_vol if cum_vol > 0 else None)

    return result


def compute_rsi(closes: list[float], period: int = 14) -> list[float | None]:
    """Wilder's Relative Strength Index (RSI)."""
    n = len(closes)
    result: list[float | None] = [None] * n
    if n <= period:
        return result

    gains: list[float] = []
    losses: list[float] = []
    for i in range(1, period + 1):
        delta = closes[i] - closes[i - 1]
        gains.append(max(delta, 0.0))
        losses.append(max(-delta, 0.0))

    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period

    def _rsi(ag: float, al: float) -> float:
        if al == 0.0:
            return 100.0 if ag > 0 else 50.0
        rs = ag / al
        return 100.0 - (100.0 / (1.0 + rs))

    result[period] = _rsi(avg_gain, avg_loss)
    for i in range(period + 1, n):
        delta = closes[i] - closes[i - 1]
        gain = max(delta, 0.0)
        loss = max(-delta, 0.0)
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        result[i] = _rsi(avg_gain, avg_loss)
    return result


def compute_atr(candles: list[CandleBar], period: int = 14) -> list[float | None]:
    """Wilder's Average True Range (ATR)."""
    n = len(candles)
    result: list[float | None] = [None] * n
    if n < period + 1:
        return result

    trs: list[float] = []
    for i in range(1, n):
        c = candles[i]
        prev_close = candles[i - 1].close
        tr = max(c.high - c.low, abs(c.high - prev_close), abs(c.low - prev_close))
        trs.append(tr)

    atr = sum(trs[:period]) / period
    result[period] = atr
    for i in range(period, len(trs)):
        atr = (atr * (period - 1) + trs[i]) / period
        result[i + 1] = atr
    return result


def compute_adx(
    candles: list[CandleBar], period: int = 14
) -> dict[str, list[float | None]]:
    """Wilder's ADX, +DI, and -DI."""
    n = len(candles)
    adx_list: list[float | None] = [None] * n
    plus_di_list: list[float | None] = [None] * n
    minus_di_list: list[float | None] = [None] * n

    if n < 2 * period + 1:
        return {"adx": adx_list, "plus_di": plus_di_list, "minus_di": minus_di_list}

    tr_vals: list[float] = []
    pdm_vals: list[float] = []
    mdm_vals: list[float] = []

    for i in range(1, n):
        curr, prev = candles[i], candles[i - 1]
        tr = max(curr.high - curr.low, abs(curr.high - prev.close), abs(curr.low - prev.close))
        up_move = curr.high - prev.high
        down_move = prev.low - curr.low
        pdm = up_move if (up_move > down_move and up_move > 0) else 0.0
        mdm = down_move if (down_move > up_move and down_move > 0) else 0.0
        tr_vals.append(tr)
        pdm_vals.append(pdm)
        mdm_vals.append(mdm)

    smooth_tr = sum(tr_vals[:period])
    smooth_pdm = sum(pdm_vals[:period])
    smooth_mdm = sum(mdm_vals[:period])

    dx_vals: list[float] = []
    for i in range(period - 1, len(tr_vals)):
        if i > period - 1:
            smooth_tr = smooth_tr - (smooth_tr / period) + tr_vals[i]
            smooth_pdm = smooth_pdm - (smooth_pdm / period) + pdm_vals[i]
            smooth_mdm = smooth_mdm - (smooth_mdm / period) + mdm_vals[i]

        pdi = (100.0 * smooth_pdm / smooth_tr) if smooth_tr > 0 else 0.0
        mdi = (100.0 * smooth_mdm / smooth_tr) if smooth_tr > 0 else 0.0
        idx = i + 1
        plus_di_list[idx] = pdi
        minus_di_list[idx] = mdi
        denom = pdi + mdi
        dx = (100.0 * abs(pdi - mdi) / denom) if denom > 0 else 0.0
        dx_vals.append(dx)

        if len(dx_vals) == period:
            adx = sum(dx_vals) / period
            adx_list[idx] = adx
        elif len(dx_vals) > period:
            prev_adx = adx_list[idx - 1]
            assert prev_adx is not None
            adx_list[idx] = ((prev_adx * (period - 1)) + dx) / period

    return {"adx": adx_list, "plus_di": plus_di_list, "minus_di": minus_di_list}


def compute_bollinger_bands(
    closes: list[float], period: int = 20, num_std: float = 2.0
) -> dict[str, list[float | None]]:
    n = len(closes)
    mid: list[float | None] = [None] * n
    upper: list[float | None] = [None] * n
    lower: list[float | None] = [None] * n
    width_pct: list[float | None] = [None] * n

    for i in range(period - 1, n):
        window = closes[i - period + 1 : i + 1]
        mean = sum(window) / period
        variance = sum((x - mean) ** 2 for x in window) / period
        std = math.sqrt(variance)
        u = mean + num_std * std
        l = mean - num_std * std
        mid[i] = mean
        upper[i] = u
        lower[i] = l
        width_pct[i] = ((u - l) / mean * 100.0) if mean > 0 else None

    return {"middle": mid, "upper": upper, "lower": lower, "width_pct": width_pct}


def compute_macd(
    closes: list[float],
    fast_period: int = 12,
    slow_period: int = 26,
    signal_period: int = 9,
) -> dict[str, list[float | None]]:
    """Standard MACD (12, 26, 9): macd_line = EMA(12) - EMA(26), signal = EMA(9 of macd), histogram = macd - signal."""
    n = len(closes)
    macd_line: list[float | None] = [None] * n
    signal_line: list[float | None] = [None] * n
    histogram: list[float | None] = [None] * n
    if n < slow_period:
        return {"macd": macd_line, "signal": signal_line, "histogram": histogram}

    ema_fast = compute_ema(closes, fast_period)
    ema_slow = compute_ema(closes, slow_period)
    valid_macd_vals: list[float] = []
    valid_indices: list[int] = []
    for i in range(n):
        if ema_fast[i] is not None and ema_slow[i] is not None:
            val = ema_fast[i] - ema_slow[i]
            macd_line[i] = val
            valid_macd_vals.append(val)
            valid_indices.append(i)

    sig_vals = compute_ema(valid_macd_vals, signal_period)
    for idx_pos, sig in enumerate(sig_vals):
        orig_idx = valid_indices[idx_pos]
        if sig is not None and macd_line[orig_idx] is not None:
            signal_line[orig_idx] = sig
            histogram[orig_idx] = macd_line[orig_idx] - sig

    return {"macd": macd_line, "signal": signal_line, "histogram": histogram}


@dataclass
class RelativeVolumeResult:
    available: bool
    observed_volume: int | None
    baseline_volume: float | None
    relative_volume: float | None
    method: str
    sample_count: int
    timestamp: str | None
    note: str


def compute_relative_volume(
    current_bar: CandleBar,
    historical_bars: list[CandleBar],
    rolling_fallback_bars: int = 20,
) -> RelativeVolumeResult:
    """Time-of-day matched Relative Volume (Spec §22).

    Prefers matching the exact IST HH:MM slot across prior trading sessions.
    Falls back to prior same-session/rolling completed bars ONLY when disclosed.
    Returns available=False whenever current volume or valid baseline is missing.
    """
    ts_iso = current_bar.timestamp.isoformat()
    if current_bar.volume is None or current_bar.volume_source == "unavailable":
        return RelativeVolumeResult(
            available=False,
            observed_volume=None,
            baseline_volume=None,
            relative_volume=None,
            method="unavailable",
            sample_count=0,
            timestamp=ts_iso,
            note="Observed bar volume is unavailable; volume confirmation cannot pass.",
        )

    curr_ist = current_bar.timestamp.astimezone(IST)
    curr_date = curr_ist.date()
    curr_hm = (curr_ist.hour, curr_ist.minute)

    tod_samples = [
        b.volume
        for b in historical_bars
        if b.timestamp < current_bar.timestamp
        and b.is_complete
        and b.volume is not None
        and b.volume > 0
        and b.volume_source != "unavailable"
        and b.timestamp.astimezone(IST).date() < curr_date
        and (b.timestamp.astimezone(IST).hour, b.timestamp.astimezone(IST).minute) == curr_hm
    ]

    if len(tod_samples) >= 3:
        baseline = sum(tod_samples) / len(tod_samples)
        rvol = current_bar.volume / baseline if baseline > 0 else None
        return RelativeVolumeResult(
            available=rvol is not None,
            observed_volume=current_bar.volume,
            baseline_volume=round(baseline, 2),
            relative_volume=round(rvol, 3) if rvol is not None else None,
            method="time_of_day_matched_historical",
            sample_count=len(tod_samples),
            timestamp=ts_iso,
            note=f"Compared against {len(tod_samples)} prior sessions at {curr_hm[0]:02d}:{curr_hm[1]:02d} IST.",
        )

    prior_vols = [
        b.volume
        for b in historical_bars
        if b.timestamp < current_bar.timestamp
        and b.is_complete
        and b.volume is not None
        and b.volume > 0
        and b.volume_source != "unavailable"
    ][-rolling_fallback_bars:]

    if len(prior_vols) >= 5:
        baseline = sum(prior_vols) / len(prior_vols)
        rvol = current_bar.volume / baseline if baseline > 0 else None
        return RelativeVolumeResult(
            available=rvol is not None,
            observed_volume=current_bar.volume,
            baseline_volume=round(baseline, 2),
            relative_volume=round(rvol, 3) if rvol is not None else None,
            method=f"rolling_prior_{len(prior_vols)}_bars_fallback",
            sample_count=len(prior_vols),
            timestamp=ts_iso,
            note="Insufficient multi-day time-of-day baseline; using prior completed bars rolling average (disclosed fallback).",
        )

    return RelativeVolumeResult(
        available=False,
        observed_volume=current_bar.volume,
        baseline_volume=None,
        relative_volume=None,
        method="insufficient_baseline",
        sample_count=len(prior_vols),
        timestamp=ts_iso,
        note="Insufficient historical volume baseline to calculate reliable Relative Volume.",
    )


def compute_support_resistance(candles: list[CandleBar], lookback: int = 30) -> dict[str, Any]:
    """Identify transparent swing highs/lows and previous session H/L/C."""
    if not candles:
        return {"supports": [], "resistances": [], "prev_day_high": None, "prev_day_low": None, "prev_day_close": None}

    by_date: dict[Any, list[CandleBar]] = {}
    for b in candles:
        d = b.timestamp.astimezone(IST).date()
        by_date.setdefault(d, []).append(b)
    dates = sorted(by_date.keys())
    pdh = pdl = pdc = None
    if len(dates) >= 2:
        prev_bars = by_date[dates[-2]]
        pdh = max(b.high for b in prev_bars)
        pdl = min(b.low for b in prev_bars)
        pdc = prev_bars[-1].close

    recent = candles[-lookback:]
    supports: list[float] = []
    resistances: list[float] = []
    for i in range(2, len(recent) - 2):
        if (
            recent[i].low < recent[i - 1].low
            and recent[i].low < recent[i - 2].low
            and recent[i].low < recent[i + 1].low
            and recent[i].low < recent[i + 2].low
        ):
            supports.append(round(recent[i].low, 2))
        if (
            recent[i].high > recent[i - 1].high
            and recent[i].high > recent[i - 2].high
            and recent[i].high > recent[i + 1].high
            and recent[i].high > recent[i + 2].high
        ):
            resistances.append(round(recent[i].high, 2))

    return {
        "supports": sorted(set(supports))[-3:],
        "resistances": sorted(set(resistances))[:3],
        "prev_day_high": round(pdh, 2) if pdh is not None else None,
        "prev_day_low": round(pdl, 2) if pdl is not None else None,
        "prev_day_close": round(pdc, 2) if pdc is not None else None,
    }


def compute_operators_vs_retailers_research_proxy(candles: list[CandleBar]) -> dict[str, Any]:
    """Spec §23 isolated research placeholder.

    Ordinary OHLCV CANNOT identify actual exchange operators, institutions, or retail traders.
    Strictly excluded from live recommendations and combined scoring.
    """
    return {
        "label": "CUSTOM MARKET-PARTICIPATION PROXY — METHODOLOGY UNVERIFIED",
        "excluded_from_live_signals": True,
        "verified": False,
        "reason": (
            "NSE cash OHLCV data does not carry participant identity tags (FII/DII/Operator vs Retail). "
            "Do not use volume-price heuristics as proof of operator activity without verified order-book/delivery research."
        ),
        "sample_bars": len(candles),
    }
