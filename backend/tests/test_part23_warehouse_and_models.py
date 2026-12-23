"""Automated tests for Part 23: 15-Year Historical Warehouse, Causality, Splits, Economic Costs & Safety."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd

from app.config import get_settings
from app.quant.ml.part23_pipeline import (
    FEATURE_COLUMNS,
    build_causal_daily_features,
    compute_chronological_70_15_15_split,
    compute_nse_groww_roundtrip_cost_pct,
    run_economic_backtest,
    verify_feature_causality,
)
from app.services.historical_warehouse import derive_higher_timeframe, validate_ohlcv_dataframe


def _make_synthetic_ohlcv(n: int = 320, start: date = date(2020, 1, 1)) -> pd.DataFrame:
    rng = np.random.default_rng(7)
    prices = 100.0 * np.exp(np.cumsum(rng.normal(0.0005, 0.015, size=n)))
    rows = []
    cur = start
    for i in range(n):
        c = float(prices[i])
        o = c * float(1.0 + rng.normal(0, 0.005))
        h = max(o, c) * float(1.0 + abs(rng.normal(0, 0.008)))
        l = min(o, c) * float(1.0 - abs(rng.normal(0, 0.008)))
        rows.append({
            "timestamp": datetime(cur.year, cur.month, cur.day, 3, 45, tzinfo=timezone.utc),
            "open": o,
            "high": h,
            "low": l,
            "close": c,
            "adj_close": c,
            "volume": int(rng.integers(50000, 500000)),
        })
        cur += timedelta(days=1)
        if cur.weekday() >= 5:
            cur += timedelta(days=2)
    return pd.DataFrame(rows)


def test_ohlcv_quality_validator_removes_duplicates_and_bad_ohlc() -> None:
    df = _make_synthetic_ohlcv(40)
    # Inject 1 duplicate row, 1 invalid OHLC (high < close), 1 negative price
    dup = df.iloc[[5]].copy()
    bad_ohlc = df.iloc[[10]].copy()
    bad_ohlc["high"] = bad_ohlc["low"] * 0.5
    bad_ohlc["timestamp"] = df["timestamp"].max() + timedelta(days=3)
    neg_px = df.iloc[[12]].copy()
    neg_px["close"] = -10.0
    neg_px["timestamp"] = df["timestamp"].max() + timedelta(days=6)

    dirty = pd.concat([df, dup, bad_ohlc, neg_px], ignore_index=True)
    clean, summary = validate_ohlcv_dataframe(dirty, symbol="TESTSYM", interval="1d", provider="test_provider")
    assert summary["duplicates_removed"] == 1
    assert summary["invalid_ohlc_removed"] == 1
    assert summary["non_positive_price_removed"] == 1
    assert len(clean) == 40


def test_higher_timeframe_resampling_preserves_ohlcv_invariants() -> None:
    df = _make_synthetic_ohlcv(90)
    wk = derive_higher_timeframe(df, "W-FRI", symbol="TESTSYM", provider="test_provider")
    mo = derive_higher_timeframe(df, "ME", symbol="TESTSYM", provider="test_provider")
    assert len(wk) > 10 and len(mo) >= 3
    assert (wk["high"] >= wk["low"]).all()
    assert (mo["high"] >= mo["low"]).all()
    assert int(wk["volume"].sum()) == int(df["volume"].sum())


def test_feature_causality_future_mutation_invariance() -> None:
    df = _make_synthetic_ohlcv(320)
    res = verify_feature_causality(df)
    assert res["passed"] is True, f"Lookahead leakage detected: {res}"
    assert res["max_abs_diff"] == 0.0


def test_chronological_70_15_15_split_has_strict_purge_and_embargo() -> None:
    dates = pd.Series([date(2012, 1, 1) + timedelta(days=i) for i in range(1000)])
    sp = compute_chronological_70_15_15_split(dates, purge_days=5, embargo_days=5)
    assert sp["train_start"] < sp["train_end"]
    assert sp["train_end"] < sp["val_start"]
    assert sp["val_start"] < sp["val_end"]
    assert sp["val_end"] < sp["test_start"]
    assert sp["test_start"] < sp["test_end"]
    assert (sp["val_start"] - sp["train_end"]).days >= 10
    assert (sp["test_start"] - sp["val_end"]).days >= 10


def test_nse_groww_cost_model_and_stressed_slippage_monotone() -> None:
    c_normal = compute_nse_groww_roundtrip_cost_pct(5000.0, slippage_bps_per_leg=5.0, is_delivery=True)
    c_stressed = compute_nse_groww_roundtrip_cost_pct(5000.0, slippage_bps_per_leg=15.0, is_delivery=True)
    c_large = compute_nse_groww_roundtrip_cost_pct(50000.0, slippage_bps_per_leg=5.0, is_delivery=True)
    assert c_stressed > c_normal > 0.003
    assert c_large < c_normal  # flat brokerage drag drops at larger notional


def test_economic_backtest_runs_with_deterministic_data() -> None:
    df = _make_synthetic_ohlcv(300)
    feat = build_causal_daily_features(df).iloc[200:-5].dropna(subset=FEATURE_COLUMNS + ["fwd_exec_ret_5d"]).copy()
    feat["symbol"] = "TESTSYM"
    feat["market_regime_label"] = "TRENDING_UP"
    probs = np.full(len(feat), 0.7)
    eb = run_economic_backtest(feat, probs, threshold=0.55, direction="LONG", slippage_bps=5.0)
    assert eb["total_trades"] > 0
    assert eb["cost_pct_per_trade"] > 0.3


def test_live_order_execution_permanently_disabled() -> None:
    assert get_settings().live_order_execution_enabled is False
