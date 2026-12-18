"""Genuine ML Model Training, Calibration, Walk-Forward OOS Validation & Drift Engine (v0.6.0 Parts 6 & 12).

Trains four real scikit-learn / gradient-boosting model families:
  1. logistic_regression (baseline)
  2. xgboost (primary candidate)
  3. lightgbm (comparative candidate)
  4. random_forest (benchmark)

Across two distinct quantitative tasks:
  - Model 1A / 1B: ENTRY_LONG and ENTRY_SHORT (target-before-stop net-of-costs probability)
  - Model 2: EXIT_REVERSAL (position-aware adverse reversal probability)

Strict leakage prevention:
  - Chronological Train (60%) / Validation (20%) / Out-Of-Sample Test (20%) splits
  - Purging & embargo across split boundaries
  - Platt & Isotonic calibration fitted ONLY on Validation split
  - Untouched OOS Test evaluation + 3-fold walk-forward rolling validation
  - Feature drift PSI (Train vs OOS Test)
  - Honest approval gates (`OUT-OF-SAMPLE VALIDATED` | `INSUFFICIENT EVIDENCE` | `MODEL NOT VALIDATED`)
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
from lightgbm import LGBMClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    brier_score_loss,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sqlalchemy.orm import Session
from xgboost import XGBClassifier

from app.config import IST
from app.models.tables import InstrumentMaster, MLModelArtifact, OHLCVCandle
from app.providers.verifier import LAB_REFERENCE_SYMBOLS
from app.quant.data_quality import CandleBar, filter_continuous_session_bars
from app.quant.ml.features import (
    ENTRY_FEATURE_NAMES,
    EXIT_FEATURE_NAMES,
    compute_feature_manifest_hash,
    extract_entry_features_series,
)
from app.quant.ml.labels import LabeledSample, generate_entry_dataset, generate_exit_reversal_dataset

logger = logging.getLogger(__name__)

ARTIFACTS_DIR = Path(__file__).resolve().parents[3] / "artifacts" / "models"
ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)


class ProbabilityCalibrator:
    """Explicit post-hoc probability calibrator fitted strictly on out-of-training validation set."""

    def __init__(self, method: str = "platt") -> None:
        self.method = method
        self._platt: LogisticRegression | None = None
        self._iso: IsotonicRegression | None = None

    def fit(self, raw_probs: np.ndarray, y_val: np.ndarray) -> "ProbabilityCalibrator":
        p = np.clip(raw_probs.astype(float), 1e-6, 1.0 - 1e-6)
        if len(np.unique(y_val)) < 2:
            return self
        if self.method == "isotonic":
            iso = IsotonicRegression(y_min=0.01, y_max=0.99, out_of_bounds="clip")
            iso.fit(p, y_val)
            self._iso = iso
        else:
            logits = np.log(p / (1.0 - p)).reshape(-1, 1)
            lr = LogisticRegression(C=1.0, max_iter=300)
            lr.fit(logits, y_val)
            self._platt = lr
        return self

    def transform(self, raw_probs: np.ndarray) -> np.ndarray:
        p = np.clip(raw_probs.astype(float), 1e-6, 1.0 - 1e-6)
        if self.method == "isotonic" and self._iso is not None:
            return np.clip(self._iso.predict(p), 0.01, 0.99)
        if self._platt is not None:
            logits = np.log(p / (1.0 - p)).reshape(-1, 1)
            return np.clip(self._platt.predict_proba(logits)[:, 1], 0.01, 0.99)
        return p


def _build_estimator(family: str):
    if family == "logistic_regression":
        return Pipeline(
            [
                ("scaler", StandardScaler()),
                ("clf", LogisticRegression(C=0.5, max_iter=500, class_weight="balanced", random_state=42)),
            ]
        )
    if family == "xgboost":
        return XGBClassifier(
            n_estimators=100,
            max_depth=4,
            learning_rate=0.05,
            subsample=0.8,
            colsample_bytree=0.8,
            reg_lambda=2.0,
            eval_metric="logloss",
            random_state=42,
            n_jobs=2,
        )
    if family == "lightgbm":
        return LGBMClassifier(
            n_estimators=100,
            max_depth=4,
            num_leaves=15,
            learning_rate=0.05,
            subsample=0.8,
            colsample_bytree=0.8,
            reg_lambda=2.0,
            verbose=-1,
            random_state=42,
            n_jobs=2,
        )
    if family == "random_forest":
        return RandomForestClassifier(
            n_estimators=100,
            max_depth=6,
            min_samples_leaf=15,
            class_weight="balanced_subsample",
            random_state=42,
            n_jobs=2,
        )
    raise ValueError(f"Unsupported model family: {family}")


def _compute_calibration_bins(y_true: np.ndarray, probs: np.ndarray, n_bins: int = 5) -> list[dict[str, Any]]:
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    bins: list[dict[str, Any]] = []
    for k in range(n_bins):
        lo, hi = edges[k], edges[k + 1]
        mask = (probs >= lo) & (probs <= hi if k == n_bins - 1 else probs < hi)
        cnt = int(mask.sum())
        bins.append(
            {
                "bin": f"{int(lo*100)}-{int(hi*100)}%",
                "count": cnt,
                "mean_predicted_prob": round(float(probs[mask].mean()), 4) if cnt > 0 else None,
                "actual_positive_rate": round(float(y_true[mask].mean()), 4) if cnt > 0 else None,
            }
        )
    return bins


def _compute_psi(train_col: np.ndarray, test_col: np.ndarray, n_bins: int = 5) -> float:
    quantiles = np.quantile(train_col, np.linspace(0.0, 1.0, n_bins + 1))
    quantiles[0] = -np.inf
    quantiles[-1] = np.inf
    tr_hist, _ = np.histogram(train_col, bins=quantiles)
    te_hist, _ = np.histogram(test_col, bins=quantiles)
    tr_p = np.clip(tr_hist / max(1, len(train_col)), 1e-4, 1.0)
    te_p = np.clip(te_hist / max(1, len(test_col)), 1e-4, 1.0)
    return float(np.sum((te_p - tr_p) * np.log(te_p / tr_p)))


def _evaluate_economic_oos(
    samples: list[LabeledSample],
    cal_probs: np.ndarray,
    *,
    prob_threshold: float = 0.52,
    starting_capital: float = 100000.0,
) -> dict[str, Any]:
    """Evaluate cost-adjusted OOS economic performance vs Buy&Hold and No-Trade baselines."""
    selected = [(s, float(p)) for s, p in zip(samples, cal_probs) if p >= prob_threshold]
    # Enforce non-overlapping per-symbol execution (cannot take 2 simultaneous trades in same symbol)
    last_end_by_sym: dict[str, int] = {}
    exec_trades: list[LabeledSample] = []
    for s, _p in selected:
        if s.bar_index <= last_end_by_sym.get(s.symbol, -1):
            continue
        exec_trades.append(s)
        last_end_by_sym[s.symbol] = s.label_end_index

    if not exec_trades:
        return {
            "prob_threshold": prob_threshold,
            "oos_trade_count": 0,
            "win_rate_pct": None,
            "profit_factor": None,
            "net_expectancy_pct": 0.0,
            "avg_win_pct": None,
            "avg_loss_pct": None,
            "cumulative_net_return_pct": 0.0,
            "max_drawdown_pct": 0.0,
            "avg_charges_pct": 0.0,
            "avg_mae_pct": None,
            "avg_mfe_pct": None,
            "turnover_trades": 0,
            "regime_breakdown": {},
        }

    wins = [t.net_return_pct for t in exec_trades if t.net_return_pct > 0]
    losses = [t.net_return_pct for t in exec_trades if t.net_return_pct <= 0]
    gross_w = sum(wins)
    gross_l = abs(sum(losses))
    pf = round(gross_w / gross_l, 2) if gross_l > 0 else (9.99 if gross_w > 0 else 0.0)

    eq = 100.0
    peak = 100.0
    max_dd = 0.0
    for t in exec_trades:
        eq *= 1.0 + t.net_return_pct / 100.0
        peak = max(peak, eq)
        max_dd = max(max_dd, (peak - eq) / peak * 100.0)

    by_reg: dict[str, list[LabeledSample]] = {}
    for t in exec_trades:
        by_reg.setdefault(t.regime_hint, []).append(t)
    reg_out = {
        k: {
            "trades": len(v),
            "win_rate_pct": round(sum(1 for x in v if x.net_return_pct > 0) / len(v) * 100.0, 2),
            "avg_net_return_pct": round(sum(x.net_return_pct for x in v) / len(v), 4),
        }
        for k, v in by_reg.items()
    }

    return {
        "prob_threshold": prob_threshold,
        "oos_trade_count": len(exec_trades),
        "win_rate_pct": round(len(wins) / len(exec_trades) * 100.0, 2),
        "profit_factor": pf,
        "net_expectancy_pct": round(sum(t.net_return_pct for t in exec_trades) / len(exec_trades), 4),
        "avg_win_pct": round(sum(wins) / len(wins), 4) if wins else None,
        "avg_loss_pct": round(sum(losses) / len(losses), 4) if losses else None,
        "cumulative_net_return_pct": round(eq - 100.0, 2),
        "max_drawdown_pct": round(max_dd, 2),
        "avg_charges_pct": round(sum(t.charges_pct for t in exec_trades) / len(exec_trades), 4),
        "avg_mae_pct": round(sum(t.mae_pct for t in exec_trades) / len(exec_trades), 4),
        "avg_mfe_pct": round(sum(t.mfe_pct for t in exec_trades) / len(exec_trades), 4),
        "turnover_trades": len(exec_trades),
        "regime_breakdown": reg_out,
    }


def load_verified_symbol_bars(
    db: Session,
    symbols: list[str],
    interval: str = "5m",
    candle_source: str | None = None,
) -> tuple[dict[str, list[CandleBar]], dict[datetime, float]]:
    """Load verified continuous-session completed candles from PostgreSQL strictly filtered by candle_source."""
    nifty_ret3: dict[datetime, float] = {}
    nifty_inst = db.query(InstrumentMaster).filter_by(exchange="NSE", segment="CASH", trading_symbol="NIFTY").first()
    if nifty_inst:
        nq = db.query(OHLCVCandle).filter(
            OHLCVCandle.instrument_id == nifty_inst.id,
            OHLCVCandle.interval == interval,
            OHLCVCandle.is_complete.is_(True),
            OHLCVCandle.quality_status == "VALID",
        )
        if candle_source:
            nq = nq.filter(OHLCVCandle.source == candle_source)
        n_rows = nq.order_by(OHLCVCandle.timestamp.asc()).all()
        n_bars, _ = filter_continuous_session_bars(
            [
                CandleBar(
                    timestamp=r.timestamp.replace(tzinfo=timezone.utc) if r.timestamp.tzinfo is None else r.timestamp,
                    open=float(r.open),
                    high=float(r.high),
                    low=float(r.low),
                    close=float(r.close),
                    volume=r.volume,
                    interval=r.interval,
                    is_complete=r.is_complete,
                    volume_source=r.volume_source,
                    source=r.source,
                )
                for r in n_rows
            ]
        )
        for i in range(3, len(n_bars)):
            if n_bars[i - 3].close > 0:
                nifty_ret3[n_bars[i].timestamp] = (n_bars[i].close - n_bars[i - 3].close) / n_bars[i - 3].close * 100.0

    bars_by_sym: dict[str, list[CandleBar]] = {}
    for sym in symbols:
        inst = db.query(InstrumentMaster).filter_by(exchange="NSE", segment="CASH", trading_symbol=sym).first()
        if not inst:
            continue
        sq = db.query(OHLCVCandle).filter(
            OHLCVCandle.instrument_id == inst.id,
            OHLCVCandle.interval == interval,
            OHLCVCandle.is_complete.is_(True),
            OHLCVCandle.quality_status == "VALID",
        )
        if candle_source:
            sq = sq.filter(OHLCVCandle.source == candle_source)
        rows = sq.order_by(OHLCVCandle.timestamp.asc()).all()
        if not rows:
            continue
        raw = [
            CandleBar(
                timestamp=r.timestamp.replace(tzinfo=timezone.utc) if r.timestamp.tzinfo is None else r.timestamp,
                open=float(r.open),
                high=float(r.high),
                low=float(r.low),
                close=float(r.close),
                volume=r.volume,
                interval=r.interval,
                is_complete=r.is_complete,
                volume_source=r.volume_source,
                source=r.source,
            )
            for r in rows
        ]
        cleaned, _ = filter_continuous_session_bars(raw)
        if len(cleaned) >= 40:
            bars_by_sym[sym] = cleaned
    return bars_by_sym, nifty_ret3


def train_and_validate_task(
    db: Session,
    *,
    task_type: str = "ENTRY_LONG",  # ENTRY_LONG | ENTRY_SHORT | EXIT_REVERSAL
    symbols: list[str] | None = None,
    interval: str = "5m",
    horizon_bars: int = 6,
    families: list[str] | None = None,
    persist_artifacts: bool = True,
    artifacts_dir: Path | None = None,
    provider_dataset_version: str = "yahoo_historical_research_v1",
    candle_source: str | None = None,
    slippage_bps_one_way: float = 5.0,
) -> dict[str, Any]:
    """Build chronological purged dataset, train & calibrate all 4 model families, and validate strictly OOS."""
    target_syms = symbols or LAB_REFERENCE_SYMBOLS
    target_families = families or ["logistic_regression", "xgboost", "lightgbm", "random_forest"]
    feat_names = EXIT_FEATURE_NAMES if task_type == "EXIT_REVERSAL" else ENTRY_FEATURE_NAMES
    feat_manifest_hash = compute_feature_manifest_hash(feat_names)
    out_artifacts_dir = artifacts_dir or ARTIFACTS_DIR
    out_artifacts_dir.mkdir(parents=True, exist_ok=True)

    bars_by_sym, nifty_ret3 = load_verified_symbol_bars(db, target_syms, interval=interval, candle_source=candle_source)
    all_samples: list[LabeledSample] = []
    for sym, bars in bars_by_sym.items():
        f_series = extract_entry_features_series(bars, nifty_ret3)
        if task_type == "ENTRY_LONG":
            all_samples.extend(generate_entry_dataset(sym, bars, f_series, side="LONG", horizon_bars=horizon_bars))
        elif task_type == "ENTRY_SHORT":
            all_samples.extend(generate_entry_dataset(sym, bars, f_series, side="SHORT", horizon_bars=horizon_bars))
        elif task_type == "EXIT_REVERSAL":
            all_samples.extend(generate_exit_reversal_dataset(sym, bars, f_series, horizon_bars=min(horizon_bars, 4)))
        else:
            raise ValueError(f"Unknown task_type: {task_type}")

    if len(all_samples) < 60:
        return {
            "task_type": task_type,
            "status": "INSUFFICIENT EVIDENCE",
            "message": f"Only {len(all_samples)} labeled samples available (minimum 60 required). Ingest 60-day historical candles first.",
            "models": [],
        }

    # Strict chronological ordering across all symbols by decision timestamp
    all_samples.sort(key=lambda s: (s.timestamp, s.symbol))
    unique_dates = sorted({s.session_date for s in all_samples})

    # Chronological 60% / 20% / 20% split by session date (eliminates same-session cross-symbol leakage!)
    n_days = len(unique_dates)
    if n_days >= 5:
        d1 = unique_dates[max(1, int(n_days * 0.60) - 1)]
        d2 = unique_dates[max(2, int(n_days * 0.80) - 1)]
        train_raw = [s for s in all_samples if s.session_date <= d1]
        val_raw = [s for s in all_samples if d1 < s.session_date <= d2]
        test_raw = [s for s in all_samples if s.session_date > d2]
    else:
        n = len(all_samples)
        i1, i2 = int(n * 0.60), int(n * 0.80)
        train_raw, val_raw, test_raw = all_samples[:i1], all_samples[i1:i2], all_samples[i2:]

    # Purging & embargo: remove final `embargo` bars per symbol right before each boundary
    embargo = horizon_bars + 2
    val_start_ts = val_raw[0].timestamp if val_raw else ""
    test_start_ts = test_raw[0].timestamp if test_raw else ""

    def _purge(split_s: list[LabeledSample], next_ts: str) -> tuple[list[LabeledSample], int]:
        if not next_ts or not split_s:
            return split_s, 0
        # Drop last `embargo` samples per symbol at boundary
        by_sym: dict[str, list[LabeledSample]] = {}
        for s in split_s:
            by_sym.setdefault(s.symbol, []).append(s)
        kept: list[LabeledSample] = []
        purged = 0
        for sym_list in by_sym.values():
            if len(sym_list) > embargo + 5:
                kept.extend(sym_list[:-embargo])
                purged += embargo
            else:
                kept.extend(sym_list)
        kept.sort(key=lambda s: (s.timestamp, s.symbol))
        return kept, purged

    train_s, purged_train = _purge(train_raw, val_start_ts)
    val_s, purged_val = _purge(val_raw, test_start_ts)
    test_s = test_raw

    X_train = np.array([s.features for s in train_s], dtype=float)
    y_train = np.array([s.y for s in train_s], dtype=int)
    X_val = np.array([s.features for s in val_s], dtype=float)
    y_val = np.array([s.y for s in val_s], dtype=int)
    X_test = np.array([s.features for s in test_s], dtype=float)
    y_test = np.array([s.y for s in test_s], dtype=int)

    # Feature drift (PSI across top 10 features between Train & OOS Test)
    psi_by_feat: dict[str, float] = {}
    for idx in range(min(10, len(feat_names))):
        psi_by_feat[feat_names[idx]] = round(_compute_psi(X_train[:, idx], X_test[:, idx]), 4)
    max_psi = max(psi_by_feat.values()) if psi_by_feat else 0.0
    drift_status = "STABLE" if max_psi < 0.10 else ("MODERATE_DRIFT" if max_psi < 0.25 else "SIGNIFICANT_DRIFT")

    # Buy & Hold + Rule-Based reference over OOS test window
    bh_rets: list[float] = []
    if test_s:
        test_start_date = test_s[0].session_date
        for bars in bars_by_sym.values():
            tb = [b for b in bars if b.timestamp.astimezone(IST).date().isoformat() >= test_start_date]
            if len(tb) >= 2 and tb[0].open > 0:
                bh_rets.append((tb[-1].close - tb[0].open) / tb[0].open * 100.0)
    bh_oos_pct = round(sum(bh_rets) / len(bh_rets), 2) if bh_rets else None

    # Simple rule-based benchmark on OOS samples (EMA9 > EMA21 & RVOL >= 1.2 for LONG, inverted for SHORT)
    ema_idx = feat_names.index("ema9_vs_21_pct")
    rvol_idx = feat_names.index("rvol_20")
    if task_type == "ENTRY_SHORT":
        rule_mask = (X_test[:, ema_idx] < 0) & (X_test[:, rvol_idx] >= 1.2)
    else:
        rule_mask = (X_test[:, ema_idx] > 0) & (X_test[:, rvol_idx] >= 1.2)
    rule_bench = _evaluate_economic_oos(test_s, rule_mask.astype(float), prob_threshold=0.5)

    dataset_summary = {
        "symbols_used": sorted(bars_by_sym.keys()),
        "symbol_count": len(bars_by_sym),
        "interval": interval,
        "horizon_bars": horizon_bars,
        "date_range": [unique_dates[0], unique_dates[-1]] if unique_dates else [],
        "trading_days": n_days,
        "total_samples": len(all_samples),
        "train_samples": len(train_s),
        "validation_samples": len(val_s),
        "oos_test_samples": len(test_s),
        "purged_train_boundary": purged_train,
        "purged_val_boundary": purged_val,
        "embargo_bars": embargo,
        "train_positive_rate": round(float(y_train.mean()), 4) if len(y_train) else 0.0,
        "oos_positive_rate": round(float(y_test.mean()), 4) if len(y_test) else 0.0,
        "data_source": "yahoo_finance_demo_candle (verified continuous NSE sessions)",
        "provider_dataset_version": provider_dataset_version,
        "feature_count": len(feat_names),
        "feature_manifest_hash": feat_manifest_hash,
        "slippage_bps_one_way": slippage_bps_one_way,
        "slippage_bps_round_trip": slippage_bps_one_way * 2.0,
    }

    ts_tag = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    model_results: list[dict[str, Any]] = []

    for family in target_families:
        est = _build_estimator(family)
        if len(np.unique(y_train)) < 2:
            continue
        est.fit(X_train, y_train)

        val_raw_p = est.predict_proba(X_val)[:, 1]
        test_raw_p = est.predict_proba(X_test)[:, 1]

        # Fit BOTH Platt & Isotonic strictly on Validation split; choose lower Validation Brier
        platt = ProbabilityCalibrator("platt").fit(val_raw_p, y_val)
        iso = ProbabilityCalibrator("isotonic").fit(val_raw_p, y_val)
        brier_platt_val = float(brier_score_loss(y_val, platt.transform(val_raw_p))) if len(y_val) else 1.0
        brier_iso_val = float(brier_score_loss(y_val, iso.transform(val_raw_p))) if len(y_val) else 1.0
        best_cal = platt if brier_platt_val <= brier_iso_val else iso

        test_cal_p = best_cal.transform(test_raw_p)
        y_pred = (test_cal_p >= 0.50).astype(int)

        has_both_classes = len(np.unique(y_test)) >= 2
        roc_auc = round(float(roc_auc_score(y_test, test_cal_p)), 4) if has_both_classes else None
        pr_auc = round(float(average_precision_score(y_test, test_cal_p)), 4) if has_both_classes else None
        raw_brier = round(float(brier_score_loss(y_test, test_raw_p)), 4)
        cal_brier = round(float(brier_score_loss(y_test, test_cal_p)), 4)
        base_rate = float(y_train.mean())
        naive_brier = round(float(brier_score_loss(y_test, np.full_like(test_cal_p, base_rate))), 4)

        # 3-fold expanding walk-forward validation on Train+Val chronological slices
        wf_aucs: list[float] = []
        tv_X = np.vstack([X_train, X_val])
        tv_y = np.concatenate([y_train, y_val])
        fold_size = max(30, len(tv_X) // 4)
        for f_idx in range(1, 4):
            tr_end = f_idx * fold_size
            va_end = min(len(tv_X), tr_end + fold_size)
            if va_end - tr_end < 15 or len(np.unique(tv_y[:tr_end])) < 2 or len(np.unique(tv_y[tr_end:va_end])) < 2:
                continue
            wf_est = _build_estimator(family)
            wf_est.fit(tv_X[:tr_end], tv_y[:tr_end])
            wf_p = wf_est.predict_proba(tv_X[tr_end:va_end])[:, 1]
            wf_aucs.append(round(float(roc_auc_score(tv_y[tr_end:va_end], wf_p)), 4))

        oos_metrics = {
            "accuracy": round(float(accuracy_score(y_test, y_pred)), 4),
            "precision": round(float(precision_score(y_test, y_pred, zero_division=0)), 4),
            "recall": round(float(recall_score(y_test, y_pred, zero_division=0)), 4),
            "f1": round(float(f1_score(y_test, y_pred, zero_division=0)), 4),
            "pr_auc": pr_auc,
            "roc_auc": roc_auc,
            "raw_brier_score": raw_brier,
            "calibrated_brier_score": cal_brier,
            "naive_base_rate_brier": naive_brier,
            "brier_skill_score": round(1.0 - (cal_brier / naive_brier), 4) if naive_brier > 0 else 0.0,
            "walk_forward_fold_aucs": wf_aucs,
            "walk_forward_mean_auc": round(sum(wf_aucs) / len(wf_aucs), 4) if wf_aucs else None,
        }

        cal_report = {
            "selected_method": best_cal.method,
            "val_brier_platt": round(brier_platt_val, 4),
            "val_brier_isotonic": round(brier_iso_val, 4),
            "oos_reliability_bins": _compute_calibration_bins(y_test, test_cal_p, n_bins=5),
        }

        econ_oos = _evaluate_economic_oos(test_s, test_cal_p, prob_threshold=0.52)
        bt_comparison = {
            "no_trade_baseline_pct": 0.0,
            "buy_and_hold_oos_pct": bh_oos_pct,
            "rule_based_oos": rule_bench,
            "ml_calibrated_oos": econ_oos,
        }

        drift_report = {
            "status": drift_status,
            "max_psi": round(max_psi, 4),
            "top_feature_psi": psi_by_feat,
        }

        # Strict honest approval gates separating statistical vs economic validation (v0.7.0 Section 0.2 & 7.8)
        ml_bt = (bt_comparison or {}).get("ml_calibrated_strategy") or {}
        oos_trades = int(ml_bt.get("trades") or 0)
        oos_net_ret = float(ml_bt.get("net_return_pct") or 0.0)
        oos_pf = float(ml_bt.get("profit_factor") or 0.0)
        economic_approved = (
            task_type != "EXIT_REVERSAL"
            and oos_trades >= 30
            and oos_net_ret > 0.0
            and oos_pf >= 1.15
        )
        oos_metrics["economic_status"] = (
            "ECONOMICALLY VALIDATED"
            if economic_approved
            else ("INSUFFICIENT EVIDENCE" if oos_trades < 30 else "NOT ECONOMICALLY VALIDATED")
        )
        oos_metrics["statistical_status"] = (
            "OOS STATISTICALLY VALIDATED"
            if (len(test_s) >= 100 and roc_auc is not None and roc_auc >= 0.54 and cal_brier < naive_brier)
            else ("INSUFFICIENT EVIDENCE" if len(test_s) < 100 else "REJECTED")
        )
        if len(test_s) < 100:
            approval = "INSUFFICIENT EVIDENCE"
        elif roc_auc is not None and roc_auc >= 0.54 and cal_brier < naive_brier:
            approval = "OUT-OF-SAMPLE VALIDATED"
        else:
            approval = "MODEL NOT VALIDATED"

        # Tag Groww-sourced versions distinctly so Yahoo research artifacts are NEVER overwritten!
        is_groww_ds = bool(candle_source and candle_source.startswith("groww_"))
        prefix = "groww_" if is_groww_ds else ""
        dataset_summary["data_source"] = candle_source or dataset_summary.get("data_source", "yahoo_finance_demo_candle")
        version_id = f"{prefix}{task_type.lower()}_{family}_{ts_tag}"
        artifact_file = out_artifacts_dir / f"{version_id}.joblib"
        if persist_artifacts:
            train_means = {feat_names[k]: float(np.mean(X_train[:, k])) for k in range(len(feat_names))}
            train_stds = {feat_names[k]: float(max(1e-6, np.std(X_train[:, k]))) for k in range(len(feat_names))}
            joblib.dump(
                {
                    "model_version": version_id,
                    "model_family": family,
                    "task_type": task_type,
                    "provider_dataset_version": provider_dataset_version,
                    "data_source": dataset_summary["data_source"],
                    "feature_names": feat_names,
                    "feature_manifest_hash": feat_manifest_hash,
                    "slippage_bps_one_way": slippage_bps_one_way,
                    "estimator": est,
                    "calibrator": best_cal,
                    "train_means": train_means,
                    "train_stds": train_stds,
                    "approval_status": approval,
                    "economic_status": oos_metrics["economic_status"],
                    "oos_metrics": oos_metrics,
                    "trained_at": datetime.now(timezone.utc).isoformat(),
                },
                artifact_file,
            )
            # Only deactivate prior active artifacts from the SAME provider namespace (NEVER deactivate Yahoo when training Groww!)
            prior_rows = (
                db.query(MLModelArtifact)
                .filter_by(task_type=task_type, model_family=family, is_active=True)
                .all()
            )
            for pr in prior_rows:
                pr_src = str((pr.dataset_summary or {}).get("data_source") or "yahoo_finance_demo_candle")
                if pr_src.startswith("groww_") == is_groww_ds:
                    pr.is_active = False
            db.add(
                MLModelArtifact(
                    model_version=version_id,
                    model_family=family,
                    task_type=task_type,
                    horizon_bars=horizon_bars,
                    interval=interval,
                    calibration_method=best_cal.method,
                    artifact_path=str(artifact_file),
                    feature_names=feat_names,
                    dataset_summary=dataset_summary,
                    oos_metrics=oos_metrics,
                    calibration_report=cal_report,
                    backtest_comparison=bt_comparison,
                    drift_report=drift_report,
                    approval_status=approval,
                    is_active=True,
                )
            )
            db.flush()

        model_results.append(
            {
                "model_version": version_id,
                "model_family": family,
                "task_type": task_type,
                "calibration_method": best_cal.method,
                "approval_status": approval,
                "oos_metrics": oos_metrics,
                "calibration_report": cal_report,
                "backtest_comparison": bt_comparison,
                "drift_report": drift_report,
                "artifact_path": str(artifact_file),
            }
        )

    if persist_artifacts:
        db.commit()

    return {
        "task_type": task_type,
        "dataset_summary": dataset_summary,
        "models": model_results,
        "trained_at_ist": datetime.now(timezone.utc).astimezone(IST).isoformat(),
    }
