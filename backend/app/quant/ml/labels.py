"""Leakage-Free Future-Path Triple-Barrier & Position-Reversal Label Generation (v0.6.0 Part 6D).

Strict integrity rules:
- Labels are evaluated strictly on FUTURE completed bars `bars[idx+1 .. idx+horizon_bars]` within
  the SAME NSE trading session (never overnight!).
- Entry price is the NEXT bar's Open + slippage (zero look-ahead).
- Conservative same-candle rule: whenever both stop and target fall inside the same bar's [low, high],
  assumes STOP_HIT_FIRST (never picks the optimistic ordering).
- Net P&L includes exact verified Groww + NSE intraday statutory charges (`calculate_roundtrip_charges`).
- Returns `label_end_idx` so chronological splits can enforce strict purging & embargo.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from app.config import IST
from app.quant.costs import calculate_roundtrip_charges
from app.quant.data_quality import CandleBar
from app.quant.ml.features import (
    ENTRY_FEATURE_NAMES,
    EXIT_FEATURE_NAMES,
    build_position_exit_features,
    dict_to_vector,
)


@dataclass
class LabeledSample:
    symbol: str
    timestamp: str
    session_date: str
    bar_index: int
    label_end_index: int
    features: list[float]
    y: int  # 1 = favourable (TARGET_HIT_FIRST net>0 for entry; ADVERSE_REVERSAL for exit), 0 otherwise
    label_code: str  # TARGET_HIT_FIRST | STOP_HIT_FIRST | NEITHER_WITHIN_HORIZON | ADVERSE_REVERSAL | CONTINUATION
    net_return_pct: float
    gross_return_pct: float
    charges_pct: float
    mae_pct: float
    mfe_pct: float
    regime_hint: str
    entry_price: float
    stop_loss: float
    target_price: float


def _roundtrip_charge_pct(entry: float, exit_p: float, qty: int = 20, direction: str = "BUY") -> float:
    chg = calculate_roundtrip_charges(
        Decimal(f"{entry:.2f}"),
        Decimal(f"{exit_p:.2f}"),
        qty,
        direction,
        "INTRADAY",
    )
    notional = max(1.0, entry * qty)
    return float(chg.total_charges) / notional * 100.0


def _infer_regime_hint(feat: dict[str, Any]) -> str:
    atr_p = feat.get("atr_pct", 0.0)
    adx = feat.get("adx_14", 20.0)
    e9_21 = feat.get("ema9_vs_21_pct", 0.0)
    bb_w = feat.get("bb_width_pct", 1.0)
    if atr_p >= 0.85 or bb_w >= 4.5:
        return "HIGH_VOLATILITY"
    if atr_p < 0.06 and bb_w < 0.35:
        return "LOW_VOLATILITY"
    if adx < 18.0:
        return "SIDEWAYS"
    if e9_21 > 0.05:
        return "TRENDING_BULLISH"
    if e9_21 < -0.05:
        return "TRENDING_BEARISH"
    return "UNCERTAIN"


def generate_entry_dataset(
    symbol: str,
    bars: list[CandleBar],
    features_series: list[dict[str, Any] | None],
    *,
    side: str = "LONG",
    horizon_bars: int = 6,  # 6 x 5m = 30 minutes
    atr_stop_mult: float = 1.0,
    atr_target_mult: float = 1.5,
    slippage_bps: float = 5.0,
) -> list[LabeledSample]:
    """Generate leakage-free triple-barrier entry samples for LONG or SHORT Model 1."""
    is_long = side.upper() == "LONG"
    slip = slippage_bps / 10000.0
    n = len(bars)
    samples: list[LabeledSample] = []

    for i in range(n - 2):
        feat = features_series[i]
        if feat is None:
            continue
        ts_i = bars[i].timestamp.astimezone(IST)
        s_date = ts_i.date()
        # Require next bar in SAME session (zero overnight carry!)
        if bars[i + 1].timestamp.astimezone(IST).date() != s_date:
            continue
        # Avoid entries past 14:45 IST (insufficient time before 15:10 IST square-off)
        if ts_i.hour == 14 and ts_i.minute >= 45 or ts_i.hour >= 15:
            continue

        atr = feat.get("_meta_atr14", 0.0)
        raw_entry = bars[i + 1].open
        if raw_entry <= 0 or atr <= 0:
            continue

        eff_entry = raw_entry * (1.0 + slip if is_long else 1.0 - slip)
        sl = eff_entry - atr_stop_mult * atr if is_long else eff_entry + atr_stop_mult * atr
        tgt = eff_entry + atr_target_mult * atr if is_long else eff_entry - atr_target_mult * atr

        max_j = min(n - 1, i + horizon_bars)
        label_code = "NEITHER_WITHIN_HORIZON"
        exit_px = bars[i + 1].close
        end_idx = i + 1
        highest = eff_entry
        lowest = eff_entry

        for j in range(i + 1, max_j + 1):
            bj = bars[j]
            if bj.timestamp.astimezone(IST).date() != s_date:
                break
            end_idx = j
            highest = max(highest, bj.high)
            lowest = min(lowest, bj.low)

            stop_hit = (bj.low <= sl) if is_long else (bj.high >= sl)
            tgt_hit = (bj.high >= tgt) if is_long else (bj.low <= tgt)

            # Conservative same-bar rule: stop assumed hit first if both inside bar!
            if stop_hit:
                label_code = "STOP_HIT_FIRST"
                exit_px = sl * (1.0 - slip if is_long else 1.0 + slip)
                break
            if tgt_hit:
                label_code = "TARGET_HIT_FIRST"
                exit_px = tgt * (1.0 - slip if is_long else 1.0 + slip)
                break
            exit_px = bj.close * (1.0 - slip if is_long else 1.0 + slip)

        gross_pct = ((exit_px - eff_entry) / eff_entry * 100.0) if is_long else ((eff_entry - exit_px) / eff_entry * 100.0)
        chg_pct = _roundtrip_charge_pct(eff_entry, exit_px)
        net_pct = gross_pct - chg_pct
        mfe_pct = ((highest - eff_entry) / eff_entry * 100.0) if is_long else ((eff_entry - lowest) / eff_entry * 100.0)
        mae_pct = ((eff_entry - lowest) / eff_entry * 100.0) if is_long else ((highest - eff_entry) / eff_entry * 100.0)

        # Positive class: genuinely hit target first AND remained net-profitable after costs!
        y = 1 if (label_code == "TARGET_HIT_FIRST" and net_pct > 0.0) else 0

        samples.append(
            LabeledSample(
                symbol=symbol,
                timestamp=bars[i].timestamp.isoformat(),
                session_date=s_date.isoformat(),
                bar_index=i,
                label_end_index=end_idx,
                features=dict_to_vector(feat, ENTRY_FEATURE_NAMES),
                y=y,
                label_code=label_code,
                net_return_pct=round(net_pct, 4),
                gross_return_pct=round(gross_pct, 4),
                charges_pct=round(chg_pct, 4),
                mae_pct=round(max(0.0, mae_pct), 4),
                mfe_pct=round(max(0.0, mfe_pct), 4),
                regime_hint=_infer_regime_hint(feat),
                entry_price=round(eff_entry, 2),
                stop_loss=round(sl, 2),
                target_price=round(tgt, 2),
            )
        )
    return samples


def generate_exit_reversal_dataset(
    symbol: str,
    bars: list[CandleBar],
    features_series: list[dict[str, Any] | None],
    *,
    horizon_bars: int = 4,  # 4 x 5m = 20 minutes forward reversal risk
    adverse_atr_mult: float = 0.75,
    lookback_entry_bars: int = 4,
) -> list[LabeledSample]:
    """Generate position-aware Exit & Reversal samples (Model 2) across simulated open LONG & SHORT positions."""
    n = len(bars)
    samples: list[LabeledSample] = []

    for i in range(lookback_entry_bars + 1, n - 2):
        feat = features_series[i]
        if feat is None:
            continue
        ts_i = bars[i].timestamp.astimezone(IST)
        s_date = ts_i.date()
        entry_idx = i - lookback_entry_bars
        if bars[entry_idx].timestamp.astimezone(IST).date() != s_date:
            continue
        if bars[i + 1].timestamp.astimezone(IST).date() != s_date:
            continue

        atr = feat.get("_meta_atr14", 0.0)
        if atr <= 0:
            continue

        entry_px = bars[entry_idx].close
        cur_px = bars[i].close
        if entry_px <= 0 or cur_px <= 0:
            continue
        # Only label open positions aligned with recent move (LONG if price rose since entry, SHORT if fell)
        side = "LONG" if cur_px >= entry_px else "SHORT"
        is_long = side == "LONG"

        in_pos_slice = bars[entry_idx : i + 1]
        hi_since = max(b.high for b in in_pos_slice)
        lo_since = min(b.low for b in in_pos_slice)
        cur_sl = (entry_px - 1.0 * atr) if is_long else (entry_px + 1.0 * atr)

        pos_feat = build_position_exit_features(
            feat,
            side=side,
            entry_price=entry_px,
            current_price=cur_px,
            highest_since_entry=hi_since,
            lowest_since_entry=lo_since,
            current_stop_loss=cur_sl,
            bars_in_position=lookback_entry_bars,
        )

        # Future path over next `horizon_bars` within same session
        max_j = min(n - 1, i + horizon_bars)
        adverse_hit = False
        end_idx = i + 1
        fut_worst = cur_px
        fut_best = cur_px
        for j in range(i + 1, max_j + 1):
            bj = bars[j]
            if bj.timestamp.astimezone(IST).date() != s_date:
                break
            end_idx = j
            if is_long:
                fut_worst = min(fut_worst, bj.low)
                fut_best = max(fut_best, bj.high)
                if (cur_px - bj.low) >= adverse_atr_mult * atr:
                    adverse_hit = True
                    break
            else:
                fut_worst = max(fut_worst, bj.high)
                fut_best = min(fut_best, bj.low)
                if (bj.high - cur_px) >= adverse_atr_mult * atr:
                    adverse_hit = True
                    break

        end_close = bars[end_idx].close
        fut_move_pct = ((end_close - cur_px) / cur_px * 100.0) if is_long else ((cur_px - end_close) / cur_px * 100.0)
        adv_pct = ((cur_px - fut_worst) / cur_px * 100.0) if is_long else ((fut_worst - cur_px) / cur_px * 100.0)
        fav_pct = ((fut_best - cur_px) / cur_px * 100.0) if is_long else ((cur_px - fut_best) / cur_px * 100.0)

        label_code = "ADVERSE_REVERSAL" if adverse_hit else "CONTINUATION"
        samples.append(
            LabeledSample(
                symbol=symbol,
                timestamp=bars[i].timestamp.isoformat(),
                session_date=s_date.isoformat(),
                bar_index=i,
                label_end_index=end_idx,
                features=dict_to_vector(pos_feat, EXIT_FEATURE_NAMES),
                y=1 if adverse_hit else 0,
                label_code=label_code,
                net_return_pct=round(fut_move_pct, 4),
                gross_return_pct=round(fut_move_pct, 4),
                charges_pct=0.0,
                mae_pct=round(max(0.0, adv_pct), 4),
                mfe_pct=round(max(0.0, fav_pct), 4),
                regime_hint=_infer_regime_hint(feat),
                entry_price=round(entry_px, 2),
                stop_loss=round(cur_sl, 2),
                target_price=round(cur_px, 2),
            )
        )
    return samples
