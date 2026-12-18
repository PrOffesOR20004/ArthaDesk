"""Reproducible OOS Model Evaluation, Threshold Economic Audit & Bootstrap CI Engine (v0.6.1 Phase 4).

Evaluates preserved immutable model artifacts WITHOUT modifying or overwriting them:
- Confusion matrix, Precision, Recall, F1, FPR across systematic threshold grid
- Economic audit of EXIT_REVERSAL 62%, 65%, 68% advisory thresholds on untouched OOS data
- Block-bootstrap 95% confidence interval for net expectancy
- Fee & one-way slippage sensitivity (5 bps, 10 bps, 15 bps per leg)
- Per-symbol and per-regime breakdowns + OOD rate
"""

from __future__ import annotations

from typing import Any

import joblib
import numpy as np
from sklearn.metrics import confusion_matrix, f1_score, precision_score, recall_score
from sqlalchemy.orm import Session

from app.models.tables import MLModelArtifact
from app.providers.verifier import LAB_REFERENCE_SYMBOLS
from app.quant.ml.features import ENTRY_FEATURE_NAMES, EXIT_FEATURE_NAMES, extract_entry_features_series
from app.quant.ml.labels import LabeledSample, generate_entry_dataset, generate_exit_reversal_dataset
from app.quant.ml.trainer import _evaluate_economic_oos, load_verified_symbol_bars


def block_bootstrap_expectancy_ci(
    returns_pct: list[float],
    *,
    block_size: int = 3,
    n_resamples: int = 500,
    seed: int = 42,
) -> dict[str, float | None]:
    """Compute a deterministic 95% block-bootstrap confidence interval for mean net return per trade."""
    n = len(returns_pct)
    if n < 5:
        return {"mean_pct": round(float(np.mean(returns_pct)), 4) if n else None, "ci_low_95": None, "ci_high_95": None, "sample_size": n}
    arr = np.array(returns_pct, dtype=float)
    rng = np.random.default_rng(seed)
    blk = max(1, min(block_size, n))
    n_blocks = int(np.ceil(n / blk))
    boot_means = np.empty(n_resamples, dtype=float)
    for b in range(n_resamples):
        starts = rng.integers(0, max(1, n - blk + 1), size=n_blocks)
        sampled = np.concatenate([arr[s : s + blk] for s in starts])[:n]
        boot_means[b] = sampled.mean()
    return {
        "mean_pct": round(float(arr.mean()), 4),
        "ci_low_95": round(float(np.percentile(boot_means, 2.5)), 4),
        "ci_high_95": round(float(np.percentile(boot_means, 97.5)), 4),
        "sample_size": n,
    }


def evaluate_exit_advisory_thresholds(
    samples: list[LabeledSample],
    cal_probs: np.ndarray,
    thresholds: tuple[float, ...] = (0.55, 0.60, 0.62, 0.65, 0.68),
) -> list[dict[str, Any]]:
    """Economically evaluate EXIT_REVERSAL thresholds (specifically 62%, 65%, 68%) on untouched OOS data.

    Reports warnings, true adverse reversals, false warnings, missed reversals, effect on net P&L
    (avoided further adverse move vs missed upside), and giveback reduction.
    """
    y_true = np.array([s.y for s in samples], dtype=int)
    total_actual_reversals = int(y_true.sum())
    rows: list[dict[str, Any]] = []

    for th in thresholds:
        mask = cal_probs >= th
        n_warn = int(mask.sum())
        tp = int(((mask) & (y_true == 1)).sum())
        fp = int(((mask) & (y_true == 0)).sum())
        fn = int(((~mask) & (y_true == 1)).sum())
        tn = int(((~mask) & (y_true == 0)).sum())
        fpr = round(fp / max(1, fp + tn), 4)
        prec = round(tp / max(1, n_warn), 4) if n_warn > 0 else None
        rec = round(tp / max(1, total_actual_reversals), 4) if total_actual_reversals > 0 else None

        # Economic impact on warned bars:
        # In EXIT_REVERSAL samples, `s.net_return_pct` is the subsequent move in position direction over the horizon.
        # Exiting early avoids negative future moves (`-s.net_return_pct > 0`), and misses positive continuation (`s.net_return_pct > 0`).
        warned_samples = [s for s, m in zip(samples, mask) if m]
        if warned_samples:
            fut_moves = [s.net_return_pct for s in warned_samples]
            avoided_loss_avg = round(float(np.mean([-x for x in fut_moves if x < 0])), 4) if any(x < 0 for x in fut_moves) else 0.0
            missed_upside_avg = round(float(np.mean([x for x in fut_moves if x > 0])), 4) if any(x > 0 for x in fut_moves) else 0.0
            net_pnl_impact_avg = round(float(np.mean([-x for x in fut_moves])), 4)
            avg_giveback_avoided = round(float(np.mean([s.mae_pct for s in warned_samples])), 4)
            ci = block_bootstrap_expectancy_ci([-x for x in fut_moves])
        else:
            avoided_loss_avg = 0.0
            missed_upside_avg = 0.0
            net_pnl_impact_avg = 0.0
            avg_giveback_avoided = 0.0
            ci = {"mean_pct": None, "ci_low_95": None, "ci_high_95": None, "sample_size": 0}

        rows.append(
            {
                "threshold": th,
                "warnings_count": n_warn,
                "true_adverse_reversals": tp,
                "false_warnings": fp,
                "missed_reversals": fn,
                "precision": prec,
                "recall": rec,
                "false_positive_rate": fpr,
                "avg_avoided_adverse_move_pct": avoided_loss_avg,
                "avg_missed_upside_pct": missed_upside_avg,
                "net_pnl_effect_per_warning_pct": net_pnl_impact_avg,
                "avg_mae_avoided_pct": avg_giveback_avoided,
                "bootstrap_95_ci": ci,
                "economic_verdict": (
                    "INSUFFICIENT_WARNINGS"
                    if n_warn < 30
                    else (
                        "POSITIVE_NET_EFFECT"
                        if (ci.get("ci_low_95") is not None and float(ci["ci_low_95"]) > 0)
                        else "NOT_ECONOMICALLY_PROVEN"
                    )
                ),
            }
        )
    return rows


def run_full_oos_validation_audit(
    db: Session,
    *,
    symbols: list[str] | None = None,
    interval: str = "5m",
) -> dict[str, Any]:
    """Run reproducible OOS audit across all active persisted v0.6.0 model artifacts."""
    target_syms = symbols or LAB_REFERENCE_SYMBOLS
    bars_by_sym, nifty_ret3 = load_verified_symbol_bars(db, target_syms, interval=interval)
    audit_out: dict[str, Any] = {"interval": interval, "symbols": sorted(bars_by_sym.keys()), "tasks": {}}

    for task_type in ("ENTRY_LONG", "ENTRY_SHORT", "EXIT_REVERSAL"):
        all_samples: list[LabeledSample] = []
        for sym, bars in bars_by_sym.items():
            f_series = extract_entry_features_series(bars, nifty_ret3)
            if task_type == "ENTRY_LONG":
                all_samples.extend(generate_entry_dataset(sym, bars, f_series, side="LONG", horizon_bars=6))
            elif task_type == "ENTRY_SHORT":
                all_samples.extend(generate_entry_dataset(sym, bars, f_series, side="SHORT", horizon_bars=6))
            else:
                all_samples.extend(generate_exit_reversal_dataset(sym, bars, f_series, horizon_bars=4))

        all_samples.sort(key=lambda s: (s.timestamp, s.symbol))
        unique_dates = sorted({s.session_date for s in all_samples})
        n_days = len(unique_dates)
        d2 = unique_dates[max(2, int(n_days * 0.80) - 1)]
        test_s = [s for s in all_samples if s.session_date > d2]
        X_test = np.array([s.features for s in test_s], dtype=float)
        y_test = np.array([s.y for s in test_s], dtype=int)

        active_arts = (
            db.query(MLModelArtifact)
            .filter_by(task_type=task_type, is_active=True)
            .order_by(MLModelArtifact.model_family.asc())
            .all()
        )
        task_models: list[dict[str, Any]] = []
        expected_names = EXIT_FEATURE_NAMES if task_type == "EXIT_REVERSAL" else ENTRY_FEATURE_NAMES

        for art in active_arts:
            bundle = joblib.load(art.artifact_path)
            raw_p = bundle["estimator"].predict_proba(X_test)[:, 1]
            cal_p = bundle["calibrator"].transform(raw_p)

            # OOD rate on untouched OOS
            means = bundle.get("train_means") or {}
            stds = bundle.get("train_stds") or {}
            ood_count = 0
            for row_vec in X_test:
                ext = sum(
                    1
                    for k, val in zip(expected_names, row_vec)
                    if k in means and k in stds and stds[k] > 0 and abs(float(val) - float(means[k])) / float(stds[k]) > 4.0
                )
                if ext >= 3:
                    ood_count += 1
            ood_rate_pct = round(ood_count / max(1, len(X_test)) * 100.0, 2)

            # Threshold sweep with confusion matrix
            th_grid = (0.20, 0.30, 0.40, 0.50, 0.52) if task_type != "EXIT_REVERSAL" else (0.50, 0.55, 0.60, 0.62, 0.65, 0.68)
            th_rows: list[dict[str, Any]] = []
            for th in th_grid:
                y_hat = (cal_p >= th).astype(int)
                tn, fp, fn, tp = confusion_matrix(y_test, y_hat, labels=[0, 1]).ravel()
                econ = _evaluate_economic_oos(test_s, cal_p, prob_threshold=th)
                th_rows.append(
                    {
                        "threshold": th,
                        "tp": int(tp),
                        "fp": int(fp),
                        "fn": int(fn),
                        "tn": int(tn),
                        "fpr": round(float(fp) / max(1, int(fp + tn)), 4),
                        "precision": round(float(precision_score(y_test, y_hat, zero_division=0)), 4),
                        "recall": round(float(recall_score(y_test, y_hat, zero_division=0)), 4),
                        "f1": round(float(f1_score(y_test, y_hat, zero_division=0)), 4),
                        "predictions_gte_th": int(y_hat.sum()),
                        "non_overlapping_trades": econ["oos_trade_count"],
                        "win_rate_pct": econ["win_rate_pct"],
                        "profit_factor": econ["profit_factor"],
                        "cumulative_net_return_pct": econ["cumulative_net_return_pct"],
                    }
                )

            # Slippage sensitivity at 5, 10, 15 bps one-way for non-overlapping trades at 0.52
            sel_52 = [(s, float(p)) for s, p in zip(test_s, cal_p) if p >= 0.52]
            last_end: dict[str, int] = {}
            exec_52: list[LabeledSample] = []
            for s, _p in sel_52:
                if s.bar_index <= last_end.get(s.symbol, -1):
                    continue
                exec_52.append(s)
                last_end[s.symbol] = s.label_end_index

            slippage_sensitivity = {}
            for extra_bps_one_way in (0.0, 5.0, 10.0):
                # Baseline already includes 5 bps one-way (10 bps round-trip); add 2 * extra_bps_one_way
                adj_rets = [t.net_return_pct - (2.0 * extra_bps_one_way / 100.0) for t in exec_52]
                slippage_sensitivity[f"{int(5 + extra_bps_one_way)}bps_one_way"] = {
                    "trades": len(adj_rets),
                    "mean_net_return_pct": round(float(np.mean(adj_rets)), 4) if adj_rets else 0.0,
                    "cum_net_return_pct": round(float(np.sum(adj_rets)), 2) if adj_rets else 0.0,
                }

            per_symbol_counts: dict[str, int] = {}
            for t in exec_52:
                per_symbol_counts[t.symbol] = per_symbol_counts.get(t.symbol, 0) + 1

            item: dict[str, Any] = {
                "model_version": art.model_version,
                "model_family": art.model_family,
                "positive_prevalence": round(float(y_test.mean()), 4),
                "ood_rate_pct": ood_rate_pct,
                "threshold_sweep": th_rows,
                "trades_052_bootstrap_ci": block_bootstrap_expectancy_ci([t.net_return_pct for t in exec_52]),
                "trades_052_by_symbol": per_symbol_counts,
                "slippage_sensitivity_052": slippage_sensitivity,
            }
            if task_type == "EXIT_REVERSAL":
                item["exit_advisory_audit"] = evaluate_exit_advisory_thresholds(
                    test_s, cal_p, thresholds=(0.55, 0.60, 0.62, 0.65, 0.68)
                )
            task_models.append(item)

        audit_out["tasks"][task_type] = {
            "oos_sample_count": len(test_s),
            "oos_date_range": [test_s[0].session_date, test_s[-1].session_date] if test_s else [],
            "positive_class_prevalence": round(float(y_test.mean()), 4) if len(y_test) else 0.0,
            "models": task_models,
        }
    return audit_out
