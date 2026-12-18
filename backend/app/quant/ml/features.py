"""Strictly Point-in-Time Intraday Feature Engineering (v0.6.0 Part 6C).

Zero look-ahead guarantee:
- Feature vector at index `t` depends ONLY on completed candles `bars[0..t]` and
  NIFTY context at timestamps `<= bars[t].timestamp`.
- Opening Range (ORH/ORL) is NaN/0 until `09:30 IST` (after the 3rd completed 5m bar).
- Previous-Day High/Low/Close (PDH/PDL/prev_close) strictly use earlier `session_date`s.
- Session VWAP resets cleanly each trading day and uses strictly causal cumulative sums.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, time
from typing import Any

import numpy as np

from app.config import IST
from app.quant.data_quality import CandleBar
from app.quant.indicators import (
    compute_adx,
    compute_atr,
    compute_bollinger_bands,
    compute_ema,
    compute_macd,
    compute_rsi,
)

ENTRY_FEATURE_NAMES: list[str] = [
    # Price & structure (13)
    "ret_1",
    "ret_3",
    "ret_6",
    "ret_12",
    "body_pct",
    "upper_wick_ratio",
    "lower_wick_ratio",
    "gap_pct",
    "dist_vwap_pct",
    "dist_orh_pct",
    "dist_orl_pct",
    "dist_pdh_pct",
    "dist_pdl_pct",
    # Trend (7)
    "ema9_vs_21_pct",
    "ema21_vs_50_pct",
    "ema9_slope_pct",
    "ema21_slope_pct",
    "macd_hist_pct",
    "adx_14",
    "hh_hl_score",
    # Momentum (4)
    "rsi_14",
    "roc_5",
    "mom_accel",
    "consec_dir",
    # Volume (3)
    "rvol_20",
    "vol_accel",
    "price_vol_div",
    # Volatility (3)
    "atr_pct",
    "bb_width_pct",
    "intraday_range_pct",
    # Market context (3)
    "nifty_ret_3",
    "rel_strength_vs_nifty",
    "minutes_since_open",
]

POSITION_EXTRA_FEATURE_NAMES: list[str] = [
    "pos_side_sign",
    "pos_unrealised_pnl_pct",
    "pos_mfe_pct",
    "pos_mae_pct",
    "pos_giveback_from_mfe_pct",
    "pos_dist_to_stop_pct",
    "pos_time_in_bars",
    "pos_vwap_aligned",
    "pos_ema_aligned",
]

EXIT_FEATURE_NAMES: list[str] = ENTRY_FEATURE_NAMES + POSITION_EXTRA_FEATURE_NAMES


def _safe(val: float | None, default: float = 0.0, clip: float = 25.0) -> float:
    if val is None or np.isnan(val) or np.isinf(val):
        return default
    return float(max(-clip, min(clip, val)))


def extract_entry_features_series(
    bars: list[CandleBar],
    nifty_ret3_by_ts: dict[datetime, float] | None = None,
) -> list[dict[str, Any] | None]:
    """Return a list aligned with `bars`, where element `i` is a strictly causal feature dict or None during warmup."""
    n = len(bars)
    if n == 0:
        return []

    closes = [b.close for b in bars]
    ema9 = compute_ema(closes, 9)
    ema21 = compute_ema(closes, 21)
    ema50 = compute_ema(closes, 50)
    rsi14 = compute_rsi(closes, 14)
    atr14 = compute_atr(bars, 14)
    adx_pack = compute_adx(bars, 14)
    adx14 = adx_pack["adx"]
    macd = compute_macd(closes)
    macd_hist = macd["histogram"]
    bb = compute_bollinger_bands(closes, 20, 2.0)
    bb_width = bb["width_pct"]

    nifty_map = nifty_ret3_by_ts or {}
    out: list[dict[str, Any] | None] = [None] * n

    # Strictly causal session state
    cur_date: date | None = None
    prev_day_high: float | None = None
    prev_day_low: float | None = None
    prev_day_close: float | None = None

    day_open: float | None = None
    day_high: float = 0.0
    day_low: float = float("inf")
    day_pv_sum: float = 0.0
    day_vol_sum: float = 0.0
    day_vwap_valid: bool = True

    or_high: float | None = None
    or_low: float | None = None
    or_complete: bool = False
    consec_dir: int = 0

    for i, b in enumerate(bars):
        ts_ist = b.timestamp.astimezone(IST)
        s_date = ts_ist.date()
        t_ist = ts_ist.time()

        # Roll day strictly on date change (previous day values finalized from past bars only)
        if cur_date != s_date:
            if cur_date is not None and day_high > 0 and day_low < float("inf"):
                prev_day_high = day_high
                prev_day_low = day_low
                prev_day_close = bars[i - 1].close
            cur_date = s_date
            day_open = b.open
            day_high = b.high
            day_low = b.low
            day_pv_sum = 0.0
            day_vol_sum = 0.0
            day_vwap_valid = True
            or_high = None
            or_low = None
            or_complete = False
            consec_dir = 0
        else:
            day_high = max(day_high, b.high)
            day_low = min(day_low, b.low)

        # Update causal session VWAP
        if b.volume is not None and b.volume > 0 and b.volume_source != "unavailable":
            tp = (b.high + b.low + b.close) / 3.0
            day_pv_sum += tp * b.volume
            day_vol_sum += b.volume
        elif i > 0 and bars[i - 1].timestamp.astimezone(IST).date() == s_date and day_vol_sum == 0:
            day_vwap_valid = False
        vwap = (day_pv_sum / day_vol_sum) if (day_vol_sum > 0 and day_vwap_valid) else None

        # Update 15-minute Opening Range (09:15..09:29:59 IST)
        if time(9, 15) <= t_ist < time(9, 30):
            or_high = b.high if or_high is None else max(or_high, b.high)
            or_low = b.low if or_low is None else min(or_low, b.low)
        if t_ist >= time(9, 30) and or_high is not None and or_low is not None:
            or_complete = True

        # Consecutive candle direction
        if b.close > b.open:
            consec_dir = consec_dir + 1 if consec_dir > 0 else 1
        elif b.close < b.open:
            consec_dir = consec_dir - 1 if consec_dir < 0 else -1
        else:
            consec_dir = 0

        # Warmup gate: require at least 25 prior completed bars & valid EMA21/ATR/RSI
        if i < 25 or not b.is_complete or ema21[i] is None or atr14[i] is None or rsi14[i] is None:
            continue

        c = b.close
        if c <= 0:
            continue

        rng = max(1e-6, b.high - b.low)
        body_pct = (b.close - b.open) / rng * 100.0
        upper_wick = (b.high - max(b.open, b.close)) / rng
        lower_wick = (min(b.open, b.close) - b.low) / rng

        ret_1 = (c - bars[i - 1].close) / bars[i - 1].close * 100.0 if bars[i - 1].close > 0 else 0.0
        ret_3 = (c - bars[i - 3].close) / bars[i - 3].close * 100.0 if bars[i - 3].close > 0 else 0.0
        ret_6 = (c - bars[i - 6].close) / bars[i - 6].close * 100.0 if bars[i - 6].close > 0 else 0.0
        ret_12 = (c - bars[i - 12].close) / bars[i - 12].close * 100.0 if bars[i - 12].close > 0 else 0.0
        roc_5 = (c - bars[i - 5].close) / bars[i - 5].close * 100.0 if bars[i - 5].close > 0 else 0.0
        prev_roc_5 = (bars[i - 1].close - bars[i - 6].close) / bars[i - 6].close * 100.0 if bars[i - 6].close > 0 else 0.0
        mom_accel = roc_5 - prev_roc_5

        gap_pct = ((day_open - prev_day_close) / prev_day_close * 100.0) if (day_open and prev_day_close and prev_day_close > 0) else 0.0
        dist_vwap_pct = ((c - vwap) / vwap * 100.0) if (vwap and vwap > 0) else 0.0
        dist_orh_pct = ((c - or_high) / or_high * 100.0) if (or_complete and or_high and or_high > 0) else 0.0
        dist_orl_pct = ((c - or_low) / or_low * 100.0) if (or_complete and or_low and or_low > 0) else 0.0
        dist_pdh_pct = ((c - prev_day_high) / prev_day_high * 100.0) if (prev_day_high and prev_day_high > 0) else 0.0
        dist_pdl_pct = ((c - prev_day_low) / prev_day_low * 100.0) if (prev_day_low and prev_day_low > 0) else 0.0

        e9 = ema9[i] or c
        e21 = ema21[i] or c
        e50 = ema50[i] if ema50[i] is not None else e21
        e9_prev = ema9[i - 3] if ema9[i - 3] is not None else e9
        e21_prev = ema21[i - 3] if ema21[i - 3] is not None else e21

        ema9_vs_21 = (e9 - e21) / e21 * 100.0 if e21 > 0 else 0.0
        ema21_vs_50 = (e21 - e50) / e50 * 100.0 if e50 > 0 else 0.0
        ema9_slope = (e9 - e9_prev) / e9_prev * 100.0 if e9_prev > 0 else 0.0
        ema21_slope = (e21 - e21_prev) / e21_prev * 100.0 if e21_prev > 0 else 0.0
        mh_pct = ((macd_hist[i] or 0.0) / c * 100.0) if macd_hist[i] is not None else 0.0

        # Higher-High / Higher-Low vs Lower-High / Lower-Low structure score (-2..+2)
        hh_hl = 0.0
        if bars[i].high > bars[i - 1].high and bars[i - 1].high > bars[i - 2].high:
            hh_hl += 1.0
        if bars[i].low > bars[i - 1].low and bars[i - 1].low > bars[i - 2].low:
            hh_hl += 1.0
        if bars[i].high < bars[i - 1].high and bars[i - 1].high < bars[i - 2].high:
            hh_hl -= 1.0
        if bars[i].low < bars[i - 1].low and bars[i - 1].low < bars[i - 2].low:
            hh_hl -= 1.0

        # Strictly causal volume ratios (using bars[i-20 : i], never future!)
        past_vols = [x.volume for x in bars[max(0, i - 20) : i] if x.volume is not None and x.volume > 0]
        cur_vol = b.volume if (b.volume is not None and b.volume > 0) else 0
        avg_vol20 = (sum(past_vols) / len(past_vols)) if past_vols else 0.0
        rvol_20 = (cur_vol / avg_vol20) if (avg_vol20 > 0 and cur_vol > 0) else 0.0
        recent3 = [x.volume for x in bars[max(0, i - 3) : i + 1] if x.volume is not None and x.volume > 0]
        vol_accel = ((sum(recent3) / len(recent3)) / avg_vol20) if (recent3 and avg_vol20 > 0) else 0.0
        price_vol_div = ret_3 * (1.0 - min(2.0, rvol_20))

        atr_pct = (atr14[i] / c * 100.0) if atr14[i] is not None else 0.0
        bb_w = bb_width[i] if bb_width[i] is not None else 0.0
        intraday_rng_pct = ((day_high - day_low) / day_open * 100.0) if (day_open and day_open > 0) else 0.0

        ts_utc = b.timestamp.astimezone(IST).astimezone(b.timestamp.tzinfo)
        nifty_r3 = nifty_map.get(ts_utc, nifty_map.get(b.timestamp, 0.0))
        rel_str = ret_3 - nifty_r3
        mins_open = max(0.0, (t_ist.hour * 60 + t_ist.minute) - (9 * 60 + 15))

        out[i] = {
            "ret_1": _safe(ret_1, clip=10.0),
            "ret_3": _safe(ret_3, clip=15.0),
            "ret_6": _safe(ret_6, clip=20.0),
            "ret_12": _safe(ret_12, clip=25.0),
            "body_pct": _safe(body_pct, clip=100.0),
            "upper_wick_ratio": _safe(upper_wick, clip=1.0),
            "lower_wick_ratio": _safe(lower_wick, clip=1.0),
            "gap_pct": _safe(gap_pct, clip=15.0),
            "dist_vwap_pct": _safe(dist_vwap_pct, clip=10.0),
            "dist_orh_pct": _safe(dist_orh_pct, clip=10.0),
            "dist_orl_pct": _safe(dist_orl_pct, clip=10.0),
            "dist_pdh_pct": _safe(dist_pdh_pct, clip=15.0),
            "dist_pdl_pct": _safe(dist_pdl_pct, clip=15.0),
            "ema9_vs_21_pct": _safe(ema9_vs_21, clip=10.0),
            "ema21_vs_50_pct": _safe(ema21_vs_50, clip=10.0),
            "ema9_slope_pct": _safe(ema9_slope, clip=5.0),
            "ema21_slope_pct": _safe(ema21_slope, clip=5.0),
            "macd_hist_pct": _safe(mh_pct, clip=5.0),
            "adx_14": _safe(adx14[i], default=20.0, clip=100.0),
            "hh_hl_score": hh_hl,
            "rsi_14": _safe(rsi14[i], default=50.0, clip=100.0),
            "roc_5": _safe(roc_5, clip=15.0),
            "mom_accel": _safe(mom_accel, clip=15.0),
            "consec_dir": float(max(-6, min(6, consec_dir))),
            "rvol_20": _safe(rvol_20, clip=10.0),
            "vol_accel": _safe(vol_accel, clip=10.0),
            "price_vol_div": _safe(price_vol_div, clip=20.0),
            "atr_pct": _safe(atr_pct, clip=10.0),
            "bb_width_pct": _safe(bb_w, clip=20.0),
            "intraday_range_pct": _safe(intraday_rng_pct, clip=20.0),
            "nifty_ret_3": _safe(nifty_r3, clip=10.0),
            "rel_strength_vs_nifty": _safe(rel_str, clip=15.0),
            "minutes_since_open": float(mins_open),
            # Auxiliary metadata (NOT fed directly as raw price to model; used by labeling/position context)
            "_meta_atr14": float(atr14[i]),
            "_meta_vwap": vwap,
            "_meta_ema9": e9,
            "_meta_ema21": e21,
            "_meta_close": c,
            "_meta_or_complete": or_complete,
            "_meta_orh": or_high,
            "_meta_orl": or_low,
        }
    return out


def build_position_exit_features(
    base_features: dict[str, Any],
    *,
    side: str,
    entry_price: float,
    current_price: float,
    highest_since_entry: float,
    lowest_since_entry: float,
    current_stop_loss: float,
    bars_in_position: int,
) -> dict[str, float]:
    """Combine market features with position-aware state for Model 2 (Exit & Reversal Prediction)."""
    is_long = side.upper() == "LONG"
    sign = 1.0 if is_long else -1.0
    if entry_price <= 0:
        entry_price = max(1.0, current_price)

    unr_pct = ((current_price - entry_price) / entry_price * 100.0) * sign
    if is_long:
        mfe_pct = max(0.0, (highest_since_entry - entry_price) / entry_price * 100.0)
        mae_pct = max(0.0, (entry_price - lowest_since_entry) / entry_price * 100.0)
        dist_sl_pct = (current_price - current_stop_loss) / current_price * 100.0 if current_price > 0 else 0.0
    else:
        mfe_pct = max(0.0, (entry_price - lowest_since_entry) / entry_price * 100.0)
        mae_pct = max(0.0, (highest_since_entry - entry_price) / entry_price * 100.0)
        dist_sl_pct = (current_stop_loss - current_price) / current_price * 100.0 if current_price > 0 else 0.0

    giveback = max(0.0, mfe_pct - unr_pct)
    vwap = base_features.get("_meta_vwap")
    e9 = base_features.get("_meta_ema9")
    e21 = base_features.get("_meta_ema21")
    vwap_aligned = 0.0
    if vwap:
        vwap_aligned = 1.0 if ((is_long and current_price >= vwap) or ((not is_long) and current_price <= vwap)) else -1.0
    ema_aligned = 0.0
    if e9 and e21:
        ema_aligned = 1.0 if ((is_long and e9 >= e21) or ((not is_long) and e9 <= e21)) else -1.0

    vec = {k: float(base_features[k]) for k in ENTRY_FEATURE_NAMES}
    vec.update(
        {
            "pos_side_sign": sign,
            "pos_unrealised_pnl_pct": _safe(unr_pct, clip=20.0),
            "pos_mfe_pct": _safe(mfe_pct, clip=20.0),
            "pos_mae_pct": _safe(mae_pct, clip=20.0),
            "pos_giveback_from_mfe_pct": _safe(giveback, clip=20.0),
            "pos_dist_to_stop_pct": _safe(dist_sl_pct, clip=20.0),
            "pos_time_in_bars": float(min(75, max(0, bars_in_position))),
            "pos_vwap_aligned": vwap_aligned,
            "pos_ema_aligned": ema_aligned,
        }
    )
    return vec


def compute_feature_manifest_hash(names: list[str]) -> str:
    """Deterministic SHA-256 prefix over the exact ordered feature manifest."""
    raw = json.dumps(list(names), separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def compute_feature_vector_hash(vector: list[float]) -> str:
    """Deterministic SHA-256 prefix over the exact numeric feature vector sent to inference."""
    rounded = [round(float(v), 6) for v in vector]
    raw = json.dumps(rounded, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def dict_to_vector_strict(feat: dict[str, Any], expected_names: list[str]) -> list[float]:
    """Strictly convert feature dict into ordered vector; rejects missing or non-finite required features."""
    missing = [k for k in expected_names if k not in feat]
    if missing:
        raise ValueError(
            f"Strict inference schema violation: missing {len(missing)} required feature(s): {missing[:6]}"
        )
    vec: list[float] = []
    for k in expected_names:
        val = feat[k]
        if val is None:
            raise ValueError(f"Strict inference schema violation: required feature '{k}' is None.")
        fval = float(val)
        if np.isnan(fval) or np.isinf(fval):
            raise ValueError(f"Strict inference schema violation: required feature '{k}' is NaN/Inf.")
        vec.append(fval)
    return vec


def dict_to_vector(feat: dict[str, Any], names: list[str]) -> list[float]:
    return dict_to_vector_strict(feat, names)
