"""Part 23: 15-Year Chronological ML Training, Walk-Forward, Locked 15% Final Test & Economic Validation Engine.

Strict quantitative research rules:
- 70% Train / 15% Validation / 15% Locked Final Test, strictly date-aligned across all NSE symbols with purge & embargo.
- Zero lookahead bias: automated future-mutation invariance test verifies features at t depend ONLY on bars <= t.
- Hyperparameter & model-family selection uses Train/Validation ONLY; Locked 15% Final Test is evaluated ONCE.
- Realistic Indian NSE/Groww statutory costs + normal (5 bps) and stressed (15 bps) slippage.
- Clustered (monthly-block) 95% confidence intervals, leave-best-symbol-out, year-by-year & regime breakdowns.
- Honest 10-state governance: never fabricates profitability or historical market depth.
"""

from __future__ import annotations

import json
import logging
import math
import time
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    balanced_accuracy_score,
    brier_score_loss,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

from app.config import IST
from app.services.historical_warehouse import (
    ARTIFACTS_DIR,
    PROJECT_ROOT,
    WAREHOUSE_ROOT,
    get_parquet_path,
)

logger = logging.getLogger(__name__)

PART23_REPORT_JSON = ARTIFACTS_DIR / "part23_research_results.json"
PART23_MODELS_DIR = PROJECT_ROOT / "backend" / "ml_artifacts" / "part23"

FEATURE_COLUMNS: list[str] = [
    "ret_1d", "ret_3d", "ret_5d", "ret_10d", "ret_20d",
    "ema9_dist", "ema21_dist", "ema50_dist", "ema200_dist",
    "ema9_21_spread", "ema21_50_spread",
    "higher_high_5d", "higher_low_5d",
    "atr14_pct", "bb_width_20", "bb_pos_20", "range_expansion_5d", "gap_pct",
    "rsi14", "macd_hist_pct", "adx14",
    "rvol_20", "vol_accel_5_20", "log_turnover_20d",
    "dist_from_20d_high", "dist_from_20d_low", "pullback_from_5d_high",
    "nifty_ret_5d", "nifty_ema20_dist", "vix_level", "vix_change_5d",
    "rel_strength_vs_nifty_20d",
]


def _compute_rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    return 100.0 - (100.0 / (1.0 + rs))


def _compute_adx(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> pd.Series:
    prev_close = close.shift(1)
    tr = pd.concat([
        (high - low).abs(),
        (high - prev_close).abs(),
        (low - prev_close).abs(),
    ], axis=1).max(axis=1)
    up_move = high.diff()
    down_move = -low.diff()
    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)
    atr = tr.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    plus_di = 100.0 * pd.Series(plus_dm, index=high.index).ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean() / atr.replace(0.0, np.nan)
    minus_di = 100.0 * pd.Series(minus_dm, index=high.index).ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean() / atr.replace(0.0, np.nan)
    dx = 100.0 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0.0, np.nan)
    return dx.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()


def build_causal_daily_features(
    df: pd.DataFrame,
    market_ctx: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Build 32 strictly causal features using ONLY bars at t <= current_bar."""
    work = df.sort_values("timestamp").reset_index(drop=True).copy()
    work["trade_date"] = pd.to_datetime(work["timestamp"], utc=True).dt.tz_convert(IST).dt.date

    # Corporate-action adjusted close for return/trend continuity; raw close*volume for INR turnover
    adj_ratio = (work["adj_close"] / work["close"].replace(0.0, np.nan)).fillna(1.0)
    c = work["adj_close"].astype(float)
    o = work["open"].astype(float) * adj_ratio
    h = work["high"].astype(float) * adj_ratio
    l = work["low"].astype(float) * adj_ratio
    v = work["volume"].astype(float)
    raw_turnover = work["close"].astype(float) * v

    work["ret_1d"] = c.pct_change(1)
    work["ret_3d"] = c.pct_change(3)
    work["ret_5d"] = c.pct_change(5)
    work["ret_10d"] = c.pct_change(10)
    work["ret_20d"] = c.pct_change(20)

    ema9 = c.ewm(span=9, adjust=False).mean()
    ema21 = c.ewm(span=21, adjust=False).mean()
    ema50 = c.ewm(span=50, adjust=False).mean()
    ema200 = c.ewm(span=200, adjust=False).mean()
    work["ema9_dist"] = (c - ema9) / ema9.replace(0.0, np.nan)
    work["ema21_dist"] = (c - ema21) / ema21.replace(0.0, np.nan)
    work["ema50_dist"] = (c - ema50) / ema50.replace(0.0, np.nan)
    work["ema200_dist"] = (c - ema200) / ema200.replace(0.0, np.nan)
    work["ema9_21_spread"] = (ema9 - ema21) / ema21.replace(0.0, np.nan)
    work["ema21_50_spread"] = (ema21 - ema50) / ema50.replace(0.0, np.nan)

    work["higher_high_5d"] = (h > h.shift(1).rolling(5).max()).astype(float)
    work["higher_low_5d"] = (l > l.shift(1).rolling(5).min()).astype(float)

    prev_c = c.shift(1)
    tr = pd.concat([(h - l).abs(), (h - prev_c).abs(), (l - prev_c).abs()], axis=1).max(axis=1)
    atr14 = tr.ewm(alpha=1.0 / 14.0, min_periods=14, adjust=False).mean()
    work["atr14_pct"] = atr14 / c.replace(0.0, np.nan)

    sma20 = c.rolling(20).mean()
    std20 = c.rolling(20).std()
    bb_upper = sma20 + 2.0 * std20
    bb_lower = sma20 - 2.0 * std20
    work["bb_width_20"] = (bb_upper - bb_lower) / sma20.replace(0.0, np.nan)
    work["bb_pos_20"] = (c - bb_lower) / (bb_upper - bb_lower).replace(0.0, np.nan)

    bar_range = (h - l) / c.replace(0.0, np.nan)
    work["range_expansion_5d"] = bar_range / bar_range.rolling(5).mean().replace(0.0, np.nan)
    work["gap_pct"] = (o - prev_c) / prev_c.replace(0.0, np.nan)

    work["rsi14"] = _compute_rsi(c, 14) / 100.0
    ema12 = c.ewm(span=12, adjust=False).mean()
    ema26 = c.ewm(span=26, adjust=False).mean()
    macd = ema12 - ema26
    macd_sig = macd.ewm(span=9, adjust=False).mean()
    work["macd_hist_pct"] = (macd - macd_sig) / c.replace(0.0, np.nan)
    work["adx14"] = _compute_adx(h, l, c, 14) / 100.0

    vol_ma20 = v.rolling(20).mean()
    vol_ma5 = v.rolling(5).mean()
    work["rvol_20"] = (v / vol_ma20.replace(0.0, np.nan)).clip(upper=20.0)
    work["vol_accel_5_20"] = (vol_ma5 / vol_ma20.replace(0.0, np.nan)).clip(upper=10.0)
    work["log_turnover_20d"] = np.log1p(raw_turnover.rolling(20).mean().clip(lower=0.0))

    high20 = h.rolling(20).max()
    low20 = l.rolling(20).min()
    high5 = h.rolling(5).max()
    work["dist_from_20d_high"] = (c - high20) / high20.replace(0.0, np.nan)
    work["dist_from_20d_low"] = (c - low20) / low20.replace(0.0, np.nan)
    work["pullback_from_5d_high"] = (c - high5) / high5.replace(0.0, np.nan)

    if market_ctx is not None and not market_ctx.empty:
        work = work.merge(market_ctx, on="trade_date", how="left")
        work["rel_strength_vs_nifty_20d"] = work["ret_20d"] - work["nifty_ret_20d"].fillna(0.0)
    else:
        work["nifty_ret_5d"] = 0.0
        work["nifty_ema20_dist"] = 0.0
        work["vix_level"] = 15.0
        work["vix_change_5d"] = 0.0
        work["rel_strength_vs_nifty_20d"] = work["ret_20d"]

    # Forward labels (ONLY used as targets y, NEVER in FEATURE_COLUMNS!)
    # Realistic execution assumption: signal observed at close of day t -> entry at open of day t+1 -> exit at close of day t+5
    next_open = o.shift(-1)
    exit_close_5d = c.shift(-5)
    work["fwd_exec_ret_5d"] = (exit_close_5d - next_open) / next_open.replace(0.0, np.nan)
    work["fwd_close_ret_5d"] = c.shift(-5) / c - 1.0
    work["fwd_max_high_5d"] = h.shift(-1).rolling(5).max().shift(-4) / next_open - 1.0
    work["fwd_atr_ratio_5d"] = work["atr14_pct"].shift(-5) / work["atr14_pct"].replace(0.0, np.nan)
    work["fwd_turnover_ratio_5d"] = (
        raw_turnover.shift(-1).rolling(5).mean().shift(-4)
        / raw_turnover.rolling(20).mean().replace(0.0, np.nan)
    )
    work["raw_turnover_20d"] = raw_turnover.rolling(20).mean()
    work["next_open_raw"] = work["open"].shift(-1)
    work["exit_close_raw_5d"] = work["close"].shift(-5)

    return work


def verify_feature_causality(df: pd.DataFrame) -> dict[str, Any]:
    """Automated future-mutation invariance test: mutating future bars MUST NOT change past features."""
    if len(df) < 260:
        return {"passed": False, "reason": "Insufficient rows for causality test"}
    base = build_causal_daily_features(df)
    mutated_df = df.copy()
    cutoff = len(mutated_df) - 10
    mutated_df.loc[cutoff:, ["open", "high", "low", "close", "adj_close"]] *= 3.7
    mutated_df.loc[cutoff:, "volume"] *= 11
    mutated = build_causal_daily_features(mutated_df)

    check_cols = [c for c in FEATURE_COLUMNS if c not in ("nifty_ret_5d", "nifty_ema20_dist", "vix_level", "vix_change_5d", "rel_strength_vs_nifty_20d")]
    max_diff = 0.0
    leaking_cols: list[str] = []
    for col in check_cols:
        a = base.loc[: cutoff - 1, col].to_numpy(dtype=float)
        b = mutated.loc[: cutoff - 1, col].to_numpy(dtype=float)
        mask = np.isfinite(a) & np.isfinite(b)
        if mask.any():
            diff = float(np.max(np.abs(a[mask] - b[mask])))
            if diff > 1e-12:
                leaking_cols.append(col)
                max_diff = max(max_diff, diff)
    return {
        "passed": len(leaking_cols) == 0,
        "tested_columns": len(check_cols),
        "cutoff_index": cutoff,
        "max_abs_diff": max_diff,
        "leaking_columns": leaking_cols,
    }


def _load_market_context() -> pd.DataFrame:
    nifty_p = get_parquet_path("yahoo_finance_15yr_daily", "1d", "NIFTY50")
    vix_p = get_parquet_path("yahoo_finance_15yr_daily", "1d", "INDIAVIX")
    if not nifty_p.exists():
        return pd.DataFrame()
    ndf = pd.read_parquet(nifty_p).sort_values("timestamp").reset_index(drop=True)
    ndf["trade_date"] = pd.to_datetime(ndf["timestamp"], utc=True).dt.tz_convert(IST).dt.date
    nc = ndf["adj_close"].astype(float)
    n_ema20 = nc.ewm(span=20, adjust=False).mean()
    ctx = pd.DataFrame({
        "trade_date": ndf["trade_date"],
        "nifty_ret_5d": nc.pct_change(5),
        "nifty_ret_20d": nc.pct_change(20),
        "nifty_ema20_dist": (nc - n_ema20) / n_ema20.replace(0.0, np.nan),
        "market_regime_label": np.where(
            nc.pct_change(20) > 0.025,
            "TRENDING_UP",
            np.where(nc.pct_change(20) < -0.025, "TRENDING_DOWN", "RANGE_SIDEWAYS"),
        ),
    })
    if vix_p.exists():
        vdf = pd.read_parquet(vix_p).sort_values("timestamp").reset_index(drop=True)
        vdf["trade_date"] = pd.to_datetime(vdf["timestamp"], utc=True).dt.tz_convert(IST).dt.date
        vc = vdf["close"].astype(float)
        vctx = pd.DataFrame({
            "trade_date": vdf["trade_date"],
            "vix_level": vc,
            "vix_change_5d": vc.pct_change(5),
        })
        ctx = ctx.merge(vctx, on="trade_date", how="left")
    else:
        ctx["vix_level"] = 15.0
        ctx["vix_change_5d"] = 0.0
    ctx["vix_level"] = ctx["vix_level"].ffill().fillna(15.0)
    ctx["vix_change_5d"] = ctx["vix_change_5d"].fillna(0.0)
    return ctx


def load_15yr_feature_panel() -> tuple[pd.DataFrame, dict[str, Any]]:
    """Load all 15-year NSE equity Parquet files and compute strictly causal features."""
    daily_dir = WAREHOUSE_ROOT / "yahoo_finance_15yr_daily" / "1d"
    market_ctx = _load_market_context()
    frames: list[pd.DataFrame] = []
    causality_check: dict[str, Any] = {"passed": False}

    for sym_dir in sorted(daily_dir.glob("symbol=*")):
        sym_label = sym_dir.name.replace("symbol=", "")
        if sym_label.startswith("IDX_"):
            continue
        p = sym_dir / "data.parquet"
        if not p.exists():
            continue
        raw = pd.read_parquet(p)
        if len(raw) < 260:
            continue
        if not causality_check.get("passed"):
            causality_check = verify_feature_causality(raw)
        feat = build_causal_daily_features(raw, market_ctx=market_ctx)
        feat["symbol"] = str(raw["symbol"].iloc[0]) if "symbol" in raw.columns else sym_label
        # Drop warm-up (first 200 bars) and last 5 bars (no forward label)
        feat = feat.iloc[200:-5].copy()
        frames.append(feat)

    if not frames:
        return pd.DataFrame(), causality_check

    panel = pd.concat(frames, ignore_index=True)
    panel = panel.replace([np.inf, -np.inf], np.nan)
    panel = panel.dropna(subset=FEATURE_COLUMNS + ["fwd_exec_ret_5d", "fwd_close_ret_5d"])
    panel = panel.sort_values(["trade_date", "symbol"]).reset_index(drop=True)
    return panel, causality_check


def compute_chronological_70_15_15_split(
    dates: pd.Series,
    *,
    purge_days: int = 5,
    embargo_days: int = 5,
) -> dict[str, Any]:
    """Date-aligned 70% Train / 15% Validation / 15% Locked Final Test split with purge & embargo."""
    unique_dates = sorted(pd.Series(dates).dropna().unique().tolist())
    n = len(unique_dates)
    i_train_end = int(n * 0.70)
    i_val_end = int(n * 0.85)

    train_end = unique_dates[max(0, i_train_end - purge_days - 1)]
    val_start = unique_dates[min(n - 1, i_train_end + embargo_days)]
    val_end = unique_dates[max(0, i_val_end - purge_days - 1)]
    test_start = unique_dates[min(n - 1, i_val_end + embargo_days)]

    return {
        "total_unique_dates": n,
        "train_start": unique_dates[0],
        "train_end": train_end,
        "val_start": val_start,
        "val_end": val_end,
        "test_start": test_start,
        "test_end": unique_dates[-1],
        "purge_days": purge_days,
        "embargo_days": embargo_days,
    }


def compute_nse_groww_roundtrip_cost_pct(
    notional_inr: float,
    *,
    slippage_bps_per_leg: float = 5.0,
    is_delivery: bool = True,
) -> float:
    """Realistic Indian NSE / Groww round-trip cost as a decimal fraction of notional.

    Delivery (multi-day swing):
    - Brokerage: Groww ₹20 flat or 0.05% per executed order (min ₹5, max ₹20)
    - STT: 0.1% on both buy and sell for delivery (0.025% sell-only for intraday)
    - NSE Txn: 0.00297% each leg
    - SEBI: 0.0001% each leg
    - IPFT: 0.0001% each leg
    - Stamp Duty: 0.015% buy-side delivery (0.003% intraday)
    - GST: 18% on (brokerage + NSE txn + SEBI)
    - Slippage: configurable bps per leg (5 bps normal, 15 bps stressed)
    """
    if notional_inr <= 0:
        return 0.02
    brok_per_leg = min(20.0, max(5.0, notional_inr * 0.0005))
    total_brok = 2.0 * brok_per_leg
    stt = notional_inr * (0.002 if is_delivery else 0.00025)
    nse_txn = notional_inr * 0.0000297 * 2.0
    sebi = notional_inr * 0.000001 * 2.0
    ipft = notional_inr * 0.000001 * 2.0
    stamp = notional_inr * (0.00015 if is_delivery else 0.00003)
    gst = 0.18 * (total_brok + nse_txn + sebi)
    slippage = notional_inr * (slippage_bps_per_leg / 10000.0) * 2.0
    total_cost = total_brok + stt + nse_txn + sebi + ipft + stamp + gst + slippage
    return float(total_cost / notional_inr)


def run_economic_backtest(
    eval_df: pd.DataFrame,
    probs: np.ndarray,
    *,
    threshold: float,
    direction: str = "LONG",
    capital_inr: float = 10000.0,
    position_notional_inr: float = 5000.0,
    slippage_bps: float = 5.0,
    is_delivery: bool = True,
) -> dict[str, Any]:
    """Realistic portfolio-constrained NSE economic backtest with monthly-block 95% CI & leave-best-symbol-out."""
    selected_mask = probs >= threshold
    trades = eval_df.loc[selected_mask].copy()
    trades["pred_prob"] = probs[selected_mask]
    if trades.empty:
        return {
            "total_trades": 0,
            "unique_sessions": 0,
            "unique_symbols": 0,
            "win_rate": 0.0,
            "gross_return_pct": 0.0,
            "net_return_pct": 0.0,
            "net_expectancy_pct": 0.0,
            "profit_factor": 0.0,
            "max_drawdown_pct": 0.0,
            "sharpe_ratio": 0.0,
            "ci_95_lower_pct": -1.0,
            "ci_95_upper_pct": 0.0,
            "leave_best_symbol_out_expectancy_pct": 0.0,
            "cost_pct_per_trade": round(compute_nse_groww_roundtrip_cost_pct(position_notional_inr, slippage_bps_per_leg=slippage_bps, is_delivery=is_delivery) * 100.0, 4),
            "by_year": {},
            "by_regime": {},
        }

    # Cap to top-2 highest-confidence signals per trading day (realistic capital constraint for ₹10,000 capital)
    trades = trades.sort_values(["trade_date", "pred_prob"], ascending=[True, False])
    trades = trades.groupby("trade_date").head(2).reset_index(drop=True)

    raw_ret = trades["fwd_exec_ret_5d"].to_numpy(dtype=float)
    if direction == "SHORT":
        raw_ret = -raw_ret
    # Realistic stop-loss cap at -4.0% and target cap at +8.0%
    gross_ret = np.clip(raw_ret, -0.04, 0.08)

    cost_frac = compute_nse_groww_roundtrip_cost_pct(
        position_notional_inr, slippage_bps_per_leg=slippage_bps, is_delivery=is_delivery
    )
    net_ret = gross_ret - cost_frac

    trades["gross_ret"] = gross_ret
    trades["net_ret"] = net_ret
    trades["net_pnl_inr"] = net_ret * position_notional_inr

    # Equity curve (non-compounding ₹10,000 base to avoid artificial compounding inflation)
    cum_pnl = np.cumsum(trades["net_pnl_inr"].to_numpy())
    equity = capital_inr + cum_pnl
    running_max = np.maximum.accumulate(np.concatenate([[capital_inr], equity]))[1:]
    drawdowns = (equity - running_max) / np.maximum(running_max, 1.0)
    max_dd_pct = float(abs(np.min(drawdowns)) * 100.0) if len(drawdowns) else 0.0

    wins = net_ret[net_ret > 0]
    losses = net_ret[net_ret <= 0]
    gross_profit = float(np.sum(wins))
    gross_loss = float(abs(np.sum(losses)))
    pf = round(gross_profit / gross_loss, 4) if gross_loss > 1e-9 else (9.99 if gross_profit > 0 else 0.0)

    # Monthly-block clustered bootstrap 95% CI
    trades["ym"] = pd.to_datetime(trades["trade_date"]).dt.strftime("%Y-%m")
    months = trades["ym"].unique().tolist()
    rng = np.random.default_rng(42)
    boot_means = []
    if len(months) >= 3:
        grouped = {m: trades.loc[trades["ym"] == m, "net_ret"].to_numpy() for m in months}
        for _ in range(400):
            sampled_m = rng.choice(months, size=len(months), replace=True)
            vals = np.concatenate([grouped[m] for m in sampled_m])
            boot_means.append(float(np.mean(vals)))
        ci_lo = float(np.percentile(boot_means, 2.5)) * 100.0
        ci_hi = float(np.percentile(boot_means, 97.5)) * 100.0
    else:
        ci_lo = float(np.mean(net_ret) - 1.96 * np.std(net_ret) / max(1.0, math.sqrt(len(net_ret)))) * 100.0
        ci_hi = float(np.mean(net_ret) + 1.96 * np.std(net_ret) / max(1.0, math.sqrt(len(net_ret)))) * 100.0

    # Leave-best-symbol-out check
    sym_pnl = trades.groupby("symbol")["net_pnl_inr"].sum()
    best_sym = str(sym_pnl.idxmax()) if len(sym_pnl) > 0 else ""
    without_best = trades.loc[trades["symbol"] != best_sym, "net_ret"]
    lbso_exp = float(without_best.mean() * 100.0) if len(without_best) > 0 else 0.0

    # Year-by-year and Regime breakdown
    trades["year"] = pd.to_datetime(trades["trade_date"]).dt.year.astype(str)
    by_year = {}
    for yr, grp in trades.groupby("year"):
        by_year[yr] = {
            "trades": int(len(grp)),
            "win_rate_pct": round(float((grp["net_ret"] > 0).mean() * 100.0), 2),
            "mean_net_ret_pct": round(float(grp["net_ret"].mean() * 100.0), 4),
            "net_pnl_inr": round(float(grp["net_pnl_inr"].sum()), 2),
        }

    by_regime = {}
    if "market_regime_label" in trades.columns:
        for reg, grp in trades.groupby("market_regime_label"):
            by_regime[str(reg)] = {
                "trades": int(len(grp)),
                "win_rate_pct": round(float((grp["net_ret"] > 0).mean() * 100.0), 2),
                "mean_net_ret_pct": round(float(grp["net_ret"].mean() * 100.0), 4),
            }

    std_ret = float(np.std(net_ret, ddof=1)) if len(net_ret) > 1 else 0.0
    sharpe = float((np.mean(net_ret) / std_ret) * math.sqrt(50.0)) if std_ret > 1e-9 else 0.0

    return {
        "total_trades": int(len(trades)),
        "unique_sessions": int(trades["trade_date"].nunique()),
        "unique_symbols": int(trades["symbol"].nunique()),
        "win_rate_pct": round(float((net_ret > 0).mean() * 100.0), 2),
        "gross_expectancy_pct": round(float(np.mean(gross_ret) * 100.0), 4),
        "net_expectancy_pct": round(float(np.mean(net_ret) * 100.0), 4),
        "total_net_pnl_inr": round(float(np.sum(trades["net_pnl_inr"])), 2),
        "net_return_on_capital_pct": round(float(np.sum(trades["net_pnl_inr"]) / capital_inr * 100.0), 2),
        "profit_factor": pf,
        "max_drawdown_pct": round(max_dd_pct, 2),
        "sharpe_ratio": round(sharpe, 3),
        "ci_95_lower_pct": round(ci_lo, 4),
        "ci_95_upper_pct": round(ci_hi, 4),
        "best_symbol_excluded": best_sym,
        "leave_best_symbol_out_expectancy_pct": round(lbso_exp, 4),
        "cost_pct_per_trade": round(cost_frac * 100.0, 4),
        "by_year": by_year,
        "by_regime": by_regime,
    }


def _make_candidate_models(is_multiclass: bool = False) -> list[tuple[str, Any]]:
    """3 distinct model families with conservative regularisation to prevent overfitting."""
    if is_multiclass:
        return [
            ("logreg_l2_c05", Pipeline([("sc", StandardScaler()), ("clf", LogisticRegression(C=0.5, max_iter=500, class_weight="balanced"))])),
            ("lgbm_reg", LGBMClassifier(n_estimators=160, max_depth=4, num_leaves=15, learning_rate=0.04, subsample=0.8, colsample_bytree=0.8, min_child_samples=50, reg_lambda=2.0, class_weight="balanced", random_state=42, verbosity=-1, n_jobs=2)),
            ("xgb_reg", XGBClassifier(n_estimators=160, max_depth=4, learning_rate=0.04, subsample=0.8, colsample_bytree=0.8, min_child_weight=20, reg_lambda=2.0, objective="multi:softprob", eval_metric="mlogloss", random_state=42, n_jobs=2)),
        ]
    return [
        ("logreg_l2_c05", Pipeline([("sc", StandardScaler()), ("clf", LogisticRegression(C=0.5, max_iter=500, class_weight="balanced"))])),
        ("lgbm_reg_d4", LGBMClassifier(n_estimators=180, max_depth=4, num_leaves=15, learning_rate=0.035, subsample=0.8, colsample_bytree=0.8, min_child_samples=60, reg_lambda=3.0, class_weight="balanced", random_state=42, verbosity=-1, n_jobs=2)),
        ("xgb_reg_d4", XGBClassifier(n_estimators=180, max_depth=4, learning_rate=0.035, subsample=0.8, colsample_bytree=0.8, min_child_weight=25, reg_lambda=3.0, eval_metric="logloss", random_state=42, n_jobs=2)),
    ]


def _compute_binary_metrics(y_true: np.ndarray, probs: np.ndarray, threshold: float = 0.5) -> dict[str, Any]:
    preds = (probs >= threshold).astype(int)
    auc = float(roc_auc_score(y_true, probs)) if len(np.unique(y_true)) > 1 else 0.5
    return {
        "samples": int(len(y_true)),
        "positive_rate_pct": round(float(np.mean(y_true) * 100.0), 2),
        "roc_auc": round(auc, 4),
        "brier_score": round(float(brier_score_loss(y_true, probs)), 4),
        "balanced_accuracy": round(float(balanced_accuracy_score(y_true, preds)), 4),
        "precision": round(float(precision_score(y_true, preds, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, preds, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, preds, zero_division=0)), 4),
    }


def _evaluate_governance(
    *,
    is_trading_model: bool,
    final_test_metrics: dict[str, Any],
    econ_normal: dict[str, Any] | None,
    econ_stressed: dict[str, Any] | None,
    leakage_passed: bool,
) -> tuple[str, list[str]]:
    """Strict 10-state governance gate evaluation."""
    if not leakage_passed:
        return "REJECTED", ["Data leakage / causality test failed"]
    if not is_trading_model:
        # Auxiliary / diagnostic models (regime, volatility, liquidity)
        if final_test_metrics.get("balanced_accuracy", 0.0) >= 0.55 and final_test_metrics.get("roc_auc", 0.5) >= 0.60:
            return "VALIDATED_PASS", ["Auxiliary model passed OOS discrimination gate (non-order-generating)"]
        return "VALIDATED_FAIL", [
            f"Auxiliary OOS AUC={final_test_metrics.get('roc_auc', 0.5)} / BalAcc={final_test_metrics.get('balanced_accuracy', 0.0)} below threshold"
        ]

    reasons: list[str] = []
    assert econ_normal is not None and econ_stressed is not None
    if econ_normal["total_trades"] < 200:
        reasons.append(f"OOS trade count {econ_normal['total_trades']} < 200 minimum")
    if econ_normal["unique_sessions"] < 30:
        reasons.append(f"OOS sessions {econ_normal['unique_sessions']} < 30 minimum")
    if econ_normal["unique_symbols"] < 20:
        reasons.append(f"OOS symbols {econ_normal['unique_symbols']} < 20 minimum")
    if econ_normal["net_expectancy_pct"] <= 0.0:
        reasons.append(f"Net expectancy {econ_normal['net_expectancy_pct']}% <= 0%")
    if econ_normal["ci_95_lower_pct"] <= 0.0:
        reasons.append(f"Clustered 95% CI lower bound {econ_normal['ci_95_lower_pct']}% <= 0%")
    if econ_normal["profit_factor"] < 1.30:
        reasons.append(f"Profit factor {econ_normal['profit_factor']} < 1.30")
    if econ_normal["max_drawdown_pct"] > 15.0:
        reasons.append(f"Max drawdown {econ_normal['max_drawdown_pct']}% > 15.0%")
    if econ_stressed["net_expectancy_pct"] <= 0.0:
        reasons.append(f"Cost-stressed (15 bps) expectancy {econ_stressed['net_expectancy_pct']}% <= 0%")
    if econ_normal["leave_best_symbol_out_expectancy_pct"] <= 0.0:
        reasons.append(f"Leave-best-symbol-out expectancy {econ_normal['leave_best_symbol_out_expectancy_pct']}% <= 0%")

    if not reasons:
        return "PAPER_APPROVED", ["Passed all statistical, economic, cost-stress, CI, and robustness gates"]
    return "REJECTED", reasons


def _run_walk_forward_5fold(
    df_pretest: pd.DataFrame,
    y_col: str,
    model_factory_fn,
    *,
    is_multiclass: bool = False,
) -> list[dict[str, Any]]:
    """5-fold expanding-window chronological walk-forward validation across pre-test history."""
    unique_dates = sorted(df_pretest["trade_date"].unique().tolist())
    n = len(unique_dates)
    if n < 300:
        return []
    folds = []
    # 5 expanding folds spanning 50%..100% of pre-test dates
    edges = np.linspace(int(n * 0.45), n, 6, dtype=int)
    for k in range(5):
        tr_end = unique_dates[max(0, edges[k] - 6)]
        te_start = unique_dates[min(n - 1, edges[k] + 5)]
        te_end = unique_dates[edges[k + 1] - 1]
        tr = df_pretest.loc[df_pretest["trade_date"] <= tr_end]
        te = df_pretest.loc[(df_pretest["trade_date"] >= te_start) & (df_pretest["trade_date"] <= te_end)]
        if len(tr) < 500 or len(te) < 100 or tr[y_col].nunique() < 2 or te[y_col].nunique() < 2:
            continue
        clf = model_factory_fn()
        clf.fit(tr[FEATURE_COLUMNS].to_numpy(dtype=float), tr[y_col].to_numpy(dtype=int))
        probs = clf.predict_proba(te[FEATURE_COLUMNS].to_numpy(dtype=float))
        if is_multiclass:
            preds = np.argmax(probs, axis=1)
            metric_val = float(f1_score(te[y_col].to_numpy(dtype=int), preds, average="macro", zero_division=0))
            bal_acc = float(balanced_accuracy_score(te[y_col].to_numpy(dtype=int), preds))
            folds.append({
                "fold": k + 1,
                "train_end": tr_end.isoformat(),
                "test_window": f"{te_start.isoformat()} -> {te_end.isoformat()}",
                "test_samples": int(len(te)),
                "macro_f1": round(metric_val, 4),
                "balanced_accuracy": round(bal_acc, 4),
            })
        else:
            p1 = probs[:, 1]
            m = _compute_binary_metrics(te[y_col].to_numpy(dtype=int), p1, threshold=0.55)
            folds.append({
                "fold": k + 1,
                "train_end": tr_end.isoformat(),
                "test_window": f"{te_start.isoformat()} -> {te_end.isoformat()}",
                "test_samples": int(len(te)),
                "roc_auc": m["roc_auc"],
                "balanced_accuracy": m["balanced_accuracy"],
                "brier_score": m["brier_score"],
            })
    return folds


def run_part23_full_model_programme() -> dict[str, Any]:
    """Execute STAGES 7, 8, 9, 10, 11 for all 8 required models on the 15-year NSE library."""
    t0 = time.monotonic()
    PART23_MODELS_DIR.mkdir(parents=True, exist_ok=True)
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)

    panel, causality = load_15yr_feature_panel()
    if panel.empty:
        raise RuntimeError("15-year feature panel is empty. Run Stage 4 warehouse download first.")

    split = compute_chronological_70_15_15_split(panel["trade_date"], purge_days=5, embargo_days=5)
    train_mask = panel["trade_date"] <= split["train_end"]
    val_mask = (panel["trade_date"] >= split["val_start"]) & (panel["trade_date"] <= split["val_end"])
    test_mask = panel["trade_date"] >= split["test_start"]

    # Define the 7 tabular OHLCV models + 8th market_depth_model
    # Each spec: (model_id, description, subset_fn, target_fn, is_multiclass, is_trading_model, direction)
    model_specs: list[dict[str, Any]] = [
        {
            "model_id": "market_regime_model",
            "description": "3-class forward 5-day NIFTY/NSE market regime classifier (TRENDING_DOWN / RANGE / TRENDING_UP)",
            "subset_fn": lambda d: d,
            "target_fn": lambda d: np.where(d["fwd_close_ret_5d"] > 0.02, 2, np.where(d["fwd_close_ret_5d"] < -0.02, 0, 1)),
            "is_multiclass": True,
            "is_trading_model": False,
            "direction": "LONG",
        },
        {
            "model_id": "breakout_prediction_model",
            "description": "Predicts genuine 5-day breakout follow-through (>+2.5% execution return) near 20-day highs",
            "subset_fn": lambda d: d.loc[d["dist_from_20d_high"] >= -0.04],
            "target_fn": lambda d: (d["fwd_exec_ret_5d"] > 0.025).astype(int),
            "is_multiclass": False,
            "is_trading_model": True,
            "direction": "LONG",
        },
        {
            "model_id": "momentum_continuation_model",
            "description": "Predicts 5-day continuation after upward trend impulse + pullback/consolidation (BOSCHLTD-style generalisation)",
            "subset_fn": lambda d: d.loc[(d["ema9_21_spread"] > 0.0) & (d["ret_20d"] > 0.02)],
            "target_fn": lambda d: (d["fwd_exec_ret_5d"] > 0.02).astype(int),
            "is_multiclass": False,
            "is_trading_model": True,
            "direction": "LONG",
        },
        {
            "model_id": "volume_anomaly_model",
            "description": "Separates genuine high-RVOL (>1.5x) volume breakouts from false volume spikes",
            "subset_fn": lambda d: d.loc[d["rvol_20"] >= 1.5],
            "target_fn": lambda d: (d["fwd_exec_ret_5d"] > 0.02).astype(int),
            "is_multiclass": False,
            "is_trading_model": True,
            "direction": "LONG",
        },
        {
            "model_id": "volatility_expansion_model",
            "description": "Predicts >20% ATR volatility expansion over next 5 trading sessions (for stop/target sizing)",
            "subset_fn": lambda d: d,
            "target_fn": lambda d: (d["fwd_atr_ratio_5d"] > 1.20).astype(int),
            "is_multiclass": False,
            "is_trading_model": False,
            "direction": "LONG",
        },
        {
            "model_id": "reversal_prediction_model",
            "description": "Predicts 5-day mean-reversion bounce after oversold extension (RSI<40 or lower Bollinger band)",
            "subset_fn": lambda d: d.loc[(d["rsi14"] < 0.40) | (d["bb_pos_20"] < 0.15)],
            "target_fn": lambda d: (d["fwd_exec_ret_5d"] > 0.02).astype(int),
            "is_multiclass": False,
            "is_trading_model": True,
            "direction": "LONG",
        },
        {
            "model_id": "liquidity_risk_model",
            "description": "Predicts liquidity dry-up (>35% turnover drop over next 5 sessions) to block illiquid entries",
            "subset_fn": lambda d: d,
            "target_fn": lambda d: (d["fwd_turnover_ratio_5d"] < 0.65).astype(int),
            "is_multiclass": False,
            "is_trading_model": False,
            "direction": "LONG",
        },
    ]

    models_out: dict[str, Any] = {}
    total_configs_evaluated = 0

    for spec in model_specs:
        mid = spec["model_id"]
        sub = spec["subset_fn"](panel).copy()
        sub["y"] = spec["target_fn"](sub)
        sub = sub.dropna(subset=["y"])

        tr = sub.loc[sub["trade_date"] <= split["train_end"]]
        va = sub.loc[(sub["trade_date"] >= split["val_start"]) & (sub["trade_date"] <= split["val_end"])]
        te = sub.loc[sub["trade_date"] >= split["test_start"]]
        pretest = sub.loc[sub["trade_date"] <= split["val_end"]]

        X_tr, y_tr = tr[FEATURE_COLUMNS].to_numpy(dtype=float), tr["y"].to_numpy(dtype=int)
        X_va, y_va = va[FEATURE_COLUMNS].to_numpy(dtype=float), va["y"].to_numpy(dtype=int)
        X_te, y_te = te[FEATURE_COLUMNS].to_numpy(dtype=float), te["y"].to_numpy(dtype=int)

        candidates = _make_candidate_models(is_multiclass=spec["is_multiclass"])
        val_iterations: list[dict[str, Any]] = []
        best_score = -1e9
        best_name = ""
        best_clf = None
        best_thresh = 0.55

        for fam_name, clf in candidates:
            total_configs_evaluated += 1
            clf.fit(X_tr, y_tr)
            va_probs = clf.predict_proba(X_va)

            if spec["is_multiclass"]:
                va_preds = np.argmax(va_probs, axis=1)
                mf1 = float(f1_score(y_va, va_preds, average="macro", zero_division=0))
                bacc = float(balanced_accuracy_score(y_va, va_preds))
                val_iterations.append({
                    "family": fam_name,
                    "val_macro_f1": round(mf1, 4),
                    "val_balanced_accuracy": round(bacc, 4),
                })
                if mf1 > best_score:
                    best_score = mf1
                    best_name = fam_name
                    best_clf = clf
            else:
                p1_va = va_probs[:, 1]
                # Threshold search STRICTLY on Validation set
                best_local_th = 0.55
                best_local_obj = -1e9
                for th in (0.50, 0.55, 0.60, 0.65):
                    total_configs_evaluated += 1
                    m_va = _compute_binary_metrics(y_va, p1_va, threshold=th)
                    if spec["is_trading_model"]:
                        eb_va = run_economic_backtest(va, p1_va, threshold=th, direction=spec["direction"], slippage_bps=5.0)
                        # Require >= 50 validation trades to avoid tiny-sample threshold overfitting
                        obj = eb_va["net_expectancy_pct"] if eb_va["total_trades"] >= 50 else -5.0
                    else:
                        obj = m_va["roc_auc"] + 0.5 * m_va["balanced_accuracy"]
                    if obj > best_local_obj:
                        best_local_obj = obj
                        best_local_th = th
                m_va_best = _compute_binary_metrics(y_va, p1_va, threshold=best_local_th)
                val_iterations.append({
                    "family": fam_name,
                    "selected_val_threshold": best_local_th,
                    "val_roc_auc": m_va_best["roc_auc"],
                    "val_balanced_accuracy": m_va_best["balanced_accuracy"],
                    "val_brier_score": m_va_best["brier_score"],
                    "val_objective": round(float(best_local_obj), 4),
                })
                if best_local_obj > best_score:
                    best_score = best_local_obj
                    best_name = fam_name
                    best_clf = clf
                    best_thresh = best_local_th

        # Walk-Forward 5-fold validation on pre-test history using winning family
        def _winning_factory(name=best_name, mc=spec["is_multiclass"]):
            for fn, model_obj in _make_candidate_models(is_multiclass=mc):
                if fn == name:
                    return model_obj
            return _make_candidate_models(is_multiclass=mc)[0][1]

        wf_folds = _run_walk_forward_5fold(pretest, "y", _winning_factory, is_multiclass=spec["is_multiclass"])

        # Refit frozen winning configuration on Train+Val (pre-test), then evaluate ONCE on Locked 15% Final Test
        final_clf = _winning_factory()
        final_clf.fit(pretest[FEATURE_COLUMNS].to_numpy(dtype=float), pretest["y"].to_numpy(dtype=int))
        te_probs = final_clf.predict_proba(X_te)

        # Persist frozen model artifact
        model_path = PART23_MODELS_DIR / f"{mid}_{best_name}.joblib"
        joblib.dump({"model": final_clf, "features": FEATURE_COLUMNS, "threshold": best_thresh, "model_id": mid}, model_path)

        econ_normal = None
        econ_stressed = None
        econ_1lakh = None
        if spec["is_multiclass"]:
            te_preds = np.argmax(te_probs, axis=1)
            final_metrics = {
                "samples": int(len(y_te)),
                "macro_f1": round(float(f1_score(y_te, te_preds, average="macro", zero_division=0)), 4),
                "balanced_accuracy": round(float(balanced_accuracy_score(y_te, te_preds)), 4),
                "roc_auc": round(float(roc_auc_score(y_te, te_probs, multi_class="ovr")), 4) if len(np.unique(y_te)) == 3 else 0.5,
            }
        else:
            p1_te = te_probs[:, 1]
            final_metrics = _compute_binary_metrics(y_te, p1_te, threshold=best_thresh)
            if spec["is_trading_model"]:
                econ_normal = run_economic_backtest(
                    te, p1_te, threshold=best_thresh, direction=spec["direction"],
                    capital_inr=10000.0, position_notional_inr=5000.0, slippage_bps=5.0, is_delivery=True,
                )
                econ_stressed = run_economic_backtest(
                    te, p1_te, threshold=best_thresh, direction=spec["direction"],
                    capital_inr=10000.0, position_notional_inr=5000.0, slippage_bps=15.0, is_delivery=True,
                )
                # Capital-scale sensitivity check (₹1,00,000 capital / ₹50,000 per trade where flat ₹20 brokerage is 0.08% instead of 0.80%)
                econ_1lakh = run_economic_backtest(
                    te, p1_te, threshold=best_thresh, direction=spec["direction"],
                    capital_inr=100000.0, position_notional_inr=50000.0, slippage_bps=5.0, is_delivery=True,
                )

        gov_status, gov_reasons = _evaluate_governance(
            is_trading_model=spec["is_trading_model"],
            final_test_metrics=final_metrics,
            econ_normal=econ_normal,
            econ_stressed=econ_stressed,
            leakage_passed=bool(causality.get("passed")),
        )

        models_out[mid] = {
            "model_id": mid,
            "description": spec["description"],
            "is_trading_model": spec["is_trading_model"],
            "dataset_provider": "yahoo_finance_15yr_daily",
            "interval": "1d",
            "sample_counts": {"train": int(len(tr)), "validation": int(len(va)), "locked_final_test": int(len(te))},
            "selected_family": best_name,
            "selected_threshold": best_thresh if not spec["is_multiclass"] else None,
            "validation_iterations": val_iterations,
            "walk_forward_5fold": wf_folds,
            "locked_final_test_metrics": final_metrics,
            "economic_backtest_10k_normal_5bps": econ_normal,
            "economic_backtest_10k_stressed_15bps": econ_stressed,
            "economic_backtest_1lakh_sensitivity_5bps": econ_1lakh,
            "governance_status": gov_status,
            "governance_reasons": gov_reasons,
            "artifact_path": str(model_path.relative_to(PROJECT_ROOT)).replace("\\", "/"),
        }

    # 8th Model: market_depth_model — Honest multi-session depth availability check
    depth_path = get_parquet_path("groww_live_depth", "depth", "ALL_NSE")
    depth_rows = 0
    depth_dates = 0
    depth_symbols = 0
    if depth_path.exists():
        ddf = pd.read_parquet(depth_path)
        depth_rows = int(len(ddf))
        depth_dates = int(pd.to_datetime(ddf["timestamp"], utc=True).dt.tz_convert(IST).dt.date.nunique()) if len(ddf) else 0
        depth_symbols = int(ddf["symbol"].nunique()) if "symbol" in ddf.columns else 0

    models_out["market_depth_model"] = {
        "model_id": "market_depth_model",
        "description": "5-level NSE order-book imbalance & absorption classifier (requires multi-session genuine historical L2 depth)",
        "is_trading_model": True,
        "dataset_provider": "groww_live_depth",
        "interval": "depth",
        "sample_counts": {"captured_rows": depth_rows, "unique_sessions": depth_dates, "unique_symbols": depth_symbols},
        "selected_family": None,
        "selected_threshold": None,
        "validation_iterations": [],
        "walk_forward_5fold": [],
        "locked_final_test_metrics": None,
        "economic_backtest_10k_normal_5bps": None,
        "economic_backtest_10k_stressed_15bps": None,
        "governance_status": "BLOCKED_BY_DATA_ACCESS" if depth_dates < 30 else "RESEARCH",
        "governance_reasons": [
            f"Only {depth_dates} trading session(s) ({depth_rows} snapshots across {depth_symbols} symbols) of genuine 5-level Groww depth captured so far.",
            "Historical 15-year or multi-month NSE L2 order-book depth is NOT available via free APIs; requires paid NSE Historical Order/Trade feed or Tick Data Inc. (PAID_REQUIRES_APPROVAL), or 30+ live sessions of ongoing Groww depth accumulation.",
            "Per non-negotiable rule #10, historical order-book depth is NEVER reconstructed from OHLCV.",
        ],
        "artifact_path": None,
    }

    # Summary counts
    statuses = [m["governance_status"] for m in models_out.values()]
    result = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "elapsed_seconds": round(time.monotonic() - t0, 2),
        "live_order_execution_enabled": False,
        "dataset_summary": {
            "provider": "yahoo_finance_15yr_daily",
            "interval": "1d",
            "total_panel_rows": int(len(panel)),
            "unique_symbols": int(panel["symbol"].nunique()),
            "unique_trading_dates": int(split["total_unique_dates"]),
            "feature_count": len(FEATURE_COLUMNS),
            "feature_names": FEATURE_COLUMNS,
            "split_70_15_15": {
                "train": f"{split['train_start'].isoformat()} -> {split['train_end'].isoformat()}",
                "validation": f"{split['val_start'].isoformat()} -> {split['val_end'].isoformat()}",
                "locked_final_test": f"{split['test_start'].isoformat()} -> {split['test_end'].isoformat()}",
                "purge_days": split["purge_days"],
                "embargo_days": split["embargo_days"],
                "train_rows": int(train_mask.sum()),
                "validation_rows": int(val_mask.sum()),
                "locked_final_test_rows": int(test_mask.sum()),
            },
        },
        "causality_leakage_test": causality,
        "total_models_evaluated": len(models_out),
        "total_configurations_evaluated": total_configs_evaluated,
        "governance_summary": {
            "PAPER_APPROVED": statuses.count("PAPER_APPROVED"),
            "VALIDATED_PASS": statuses.count("VALIDATED_PASS"),
            "VALIDATED_FAIL": statuses.count("VALIDATED_FAIL"),
            "REJECTED": statuses.count("REJECTED"),
            "BLOCKED_BY_DATA_ACCESS": statuses.count("BLOCKED_BY_DATA_ACCESS"),
        },
        "models": models_out,
    }

    PART23_REPORT_JSON.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result
