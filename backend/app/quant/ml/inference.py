"""Calibrated ML Model Inference, Out-of-Distribution Check & Immutable Forward Prediction Logger (v0.6.0 Parts 6E & 13)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import joblib
import numpy as np
from sqlalchemy.orm import Session

from app.config import IST
from app.models.tables import InstrumentMaster, MLForwardPrediction, MLModelArtifact, OHLCVCandle
from app.quant.costs import calculate_roundtrip_charges
from app.quant.ml.features import (
    ENTRY_FEATURE_NAMES,
    EXIT_FEATURE_NAMES,
    compute_feature_manifest_hash,
    compute_feature_vector_hash,
    dict_to_vector_strict,
)

_BUNDLE_CACHE: dict[str, dict[str, Any]] = {}


def _load_bundle(artifact_path: str) -> dict[str, Any] | None:
    if artifact_path in _BUNDLE_CACHE:
        return _BUNDLE_CACHE[artifact_path]
    p = Path(artifact_path)
    if not p.exists():
        return None
    bundle = joblib.load(p)
    _BUNDLE_CACHE[artifact_path] = bundle
    return bundle


def get_best_active_model(
    db: Session,
    task_type: str,
    preferred_family: str = "xgboost",
    data_mode: str = "DEMO_FEED",
) -> MLModelArtifact | None:
    """Return active model matching provider provenance (Groww models for GROWW_LIVE; Yahoo models for DEMO_FEED)."""
    rows = (
        db.query(MLModelArtifact)
        .filter_by(task_type=task_type, is_active=True)
        .order_by(MLModelArtifact.trained_at.desc())
        .all()
    )
    if not rows:
        return None
    want_groww = str(data_mode).upper() == "GROWW_LIVE"
    matching_provider = [
        r for r in rows
        if str((r.dataset_summary or {}).get("data_source") or "yahoo_finance_demo_candle").startswith("groww_") == want_groww
    ]
    scoped = matching_provider if matching_provider else rows
    validated = [r for r in scoped if r.approval_status == "OUT-OF-SAMPLE VALIDATED"]
    pool = validated if validated else scoped
    pref = next((r for r in pool if r.model_family == preferred_family), None)
    if pref:
        return pref
    return max(pool, key=lambda r: float((r.oos_metrics or {}).get("roc_auc") or 0.0))


def predict_calibrated(
    db: Session,
    *,
    task_type: str,
    features: dict[str, Any],
    preferred_family: str = "xgboost",
    data_mode: str = "DEMO_FEED",
) -> dict[str, Any]:
    """Run calibrated inference with explicit OOD, dataset-provenance & approval-status disclosure.

    v0.6.2 Section 7 & 9 rule: Yahoo-trained models MUST NOT be presented as validated for GROWW_LIVE;
    if data_mode == GROWW_LIVE and the model was not trained on Groww historical candles, force
    approval_status = "MODEL NOT VALIDATED" and live_trade_blocked = True.
    """
    art = get_best_active_model(db, task_type, preferred_family=preferred_family, data_mode=data_mode)
    if not art:
        return {
            "available": False,
            "model_version": None,
            "model_family": None,
            "approval_status": "MODEL NOT VALIDATED",
            "raw_probability": None,
            "calibrated_probability": None,
            "is_out_of_distribution": False,
            "uncertainty_warning": f"No trained {task_type} ML model found. Train models in ML Model Laboratory.",
        }

    bundle = _load_bundle(art.artifact_path)
    if not bundle:
        return {
            "available": False,
            "model_version": art.model_version,
            "model_family": art.model_family,
            "approval_status": "MODEL NOT VALIDATED",
            "raw_probability": None,
            "calibrated_probability": None,
            "is_out_of_distribution": False,
            "uncertainty_warning": "Model artifact file missing on disk.",
        }

    expected_canonical = EXIT_FEATURE_NAMES if task_type == "EXIT_REVERSAL" else ENTRY_FEATURE_NAMES
    f_names = bundle.get("feature_names")
    if not f_names or list(f_names) != list(expected_canonical):
        return {
            "available": False,
            "model_version": art.model_version,
            "model_family": art.model_family,
            "approval_status": "MODEL NOT VALIDATED",
            "raw_probability": None,
            "calibrated_probability": None,
            "is_out_of_distribution": False,
            "uncertainty_warning": (
                f"Feature manifest mismatch: artifact has {len(f_names or [])} features vs canonical {len(expected_canonical)}. "
                "Inference rejected."
            ),
        }

    try:
        vec_list = dict_to_vector_strict(features, expected_canonical)
    except ValueError as exc:
        return {
            "available": False,
            "model_version": art.model_version,
            "model_family": art.model_family,
            "approval_status": "MODEL NOT VALIDATED",
            "raw_probability": None,
            "calibrated_probability": None,
            "is_out_of_distribution": False,
            "uncertainty_warning": str(exc),
        }

    manifest_hash = compute_feature_manifest_hash(expected_canonical)
    vector_hash = compute_feature_vector_hash(vec_list)
    vec = np.array([vec_list], dtype=float)
    raw_p = float(bundle["estimator"].predict_proba(vec)[0, 1])
    cal_p = float(bundle["calibrator"].transform(np.array([raw_p]))[0])

    # Out-of-distribution (OOD) check: flag if >= 3 features exceed 4 standard deviations from training mean
    means = bundle.get("train_means") or {}
    stds = bundle.get("train_stds") or {}
    extreme_feats: list[str] = []
    for k, val in zip(f_names, vec[0]):
        if k in means and k in stds and stds[k] > 0:
            z = abs(float(val) - float(means[k])) / float(stds[k])
            if z > 4.0:
                extreme_feats.append(k)
    is_ood = len(extreme_feats) >= 3

    ds_summary = art.dataset_summary or {}
    oos_meta = art.oos_metrics or {}
    bt_ml = ((art.backtest_comparison or {}).get("ml_calibrated_strategy") or {})
    oos_trades = int(bt_ml.get("trades") or 0)
    oos_net_ret = float(bt_ml.get("net_return_pct") or 0.0)
    oos_pf = float(bt_ml.get("profit_factor") or 0.0)
    economic_validated = (
        task_type != "EXIT_REVERSAL"
        and oos_trades >= 30
        and oos_net_ret > 0.0
        and oos_pf >= 1.15
    )
    economic_status = str(
        oos_meta.get("economic_status")
        or ("ECONOMICALLY VALIDATED" if economic_validated else ("INSUFFICIENT EVIDENCE" if oos_trades < 30 else "NOT ECONOMICALLY VALIDATED"))
    )

    model_source = str(ds_summary.get("data_source") or "yahoo_finance_demo_candle")
    trained_on_groww = model_source.startswith("groww_")
    provenance_mismatch = (str(data_mode).upper() == "GROWW_LIVE") and (not trained_on_groww)

    warnings: list[str] = []
    if provenance_mismatch:
        warnings.append(
            f"MODEL NOT VALIDATED ON GROWW DATA: Active artifact '{art.model_version}' was trained on '{model_source}', "
            "not verified Groww historical candles."
        )
    if not economic_validated:
        warnings.append(
            f"Economic status is {economic_status} (OOS trades={oos_trades}, net={oos_net_ret:+.2f}%, PF={oos_pf:.2f}; requires n>=30, net>0, PF>=1.15) — advisory research only."
        )
    if art.approval_status != "OUT-OF-SAMPLE VALIDATED":
        warnings.append(f"Statistical status is {art.approval_status} — treat probability as experimental research only.")
    if is_ood:
        warnings.append(f"Out-of-distribution feature values detected ({', '.join(extreme_feats[:4])}) — confidence degraded.")

    effective_approval = (
        "MODEL NOT VALIDATED"
        if (is_ood or provenance_mismatch)
        else (
            "ECONOMICALLY VALIDATED"
            if economic_validated and art.approval_status == "OUT-OF-SAMPLE VALIDATED"
            else ("OOS STATISTICALLY VALIDATED" if art.approval_status == "OUT-OF-SAMPLE VALIDATED" else art.approval_status)
        )
    )
    live_trade_blocked = (
        provenance_mismatch
        or is_ood
        or (not economic_validated)
        or art.approval_status != "OUT-OF-SAMPLE VALIDATED"
        or str(data_mode).upper() != "GROWW_LIVE"
    )

    return {
        "available": True,
        "model_version": art.model_version,
        "model_family": art.model_family,
        "calibration_method": art.calibration_method,
        "model_dataset_source": model_source,
        "trained_on_groww": trained_on_groww,
        "provenance_mismatch": provenance_mismatch,
        "statistical_status": "OOS STATISTICALLY VALIDATED" if art.approval_status == "OUT-OF-SAMPLE VALIDATED" else art.approval_status,
        "economic_status": economic_status,
        "live_trade_blocked": live_trade_blocked,
        "approval_status": effective_approval,
        "raw_probability": round(raw_p, 4),
        "calibrated_probability": round(cal_p, 4),
        "feature_count": len(expected_canonical),
        "feature_manifest_hash": manifest_hash,
        "feature_vector_hash": vector_hash,
        "is_out_of_distribution": is_ood,
        "extreme_features": extreme_feats[:5],
        "uncertainty_warning": "; ".join(warnings) if warnings else None,
    }


def log_forward_prediction(
    db: Session,
    *,
    model_version: str,
    task_type: str,
    symbol: str,
    exchange: str,
    data_mode: str,
    observation_timestamp: datetime,
    features_snapshot: dict[str, Any],
    strategy_code: str,
    raw_probability: float,
    calibrated_probability: float,
    uncertainty_note: str | None,
    proposed_action: str,
    entry_price: float,
    stop_loss: float | None,
    target_price: float | None,
    horizon_minutes: int = 30,
) -> MLForwardPrediction:
    """Persist an immutable point-in-time prediction BEFORE its outcome is known (Part 13)."""
    clean_feats = {k: round(float(v), 5) for k, v in features_snapshot.items() if not k.startswith("_") and isinstance(v, (int, float))}
    row = MLForwardPrediction(
        model_version=model_version,
        task_type=task_type,
        trading_symbol=symbol.upper(),
        exchange=exchange.upper(),
        data_mode=data_mode,
        observation_timestamp=observation_timestamp,
        features_snapshot=clean_feats,
        strategy_code=strategy_code,
        raw_probability=raw_probability,
        calibrated_probability=calibrated_probability,
        uncertainty_note=uncertainty_note,
        proposed_action=proposed_action,
        entry_price=Decimal(f"{entry_price:.4f}"),
        stop_loss=Decimal(f"{stop_loss:.4f}") if stop_loss is not None else None,
        target_price=Decimal(f"{target_price:.4f}") if target_price is not None else None,
        horizon_minutes=horizon_minutes,
        outcome_status="PENDING",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def evaluate_pending_forward_predictions(db: Session, *, quantity: int = 10) -> dict[str, Any]:
    """Evaluate PENDING forward predictions whose horizon has elapsed using subsequent genuine bars (never mutates original prediction)."""
    pending = db.query(MLForwardPrediction).filter_by(outcome_status="PENDING").order_by(MLForwardPrediction.prediction_timestamp.asc()).all()
    evaluated_now = 0
    for pred in pending:
        inst = db.query(InstrumentMaster).filter_by(exchange=pred.exchange, segment="CASH", trading_symbol=pred.trading_symbol).first()
        if not inst:
            continue
        obs_ts = pred.observation_timestamp.replace(tzinfo=timezone.utc) if pred.observation_timestamp.tzinfo is None else pred.observation_timestamp.astimezone(timezone.utc)
        horizon_end = obs_ts + timedelta(minutes=pred.horizon_minutes)
        subsequent = (
            db.query(OHLCVCandle)
            .filter(
                OHLCVCandle.instrument_id == inst.id,
                OHLCVCandle.interval == "5m",
                OHLCVCandle.timestamp > obs_ts,
                OHLCVCandle.timestamp <= horizon_end + timedelta(minutes=5),
            )
            .order_by(OHLCVCandle.timestamp.asc())
            .all()
        )
        if not subsequent:
            continue

        entry = float(pred.entry_price)
        sl = float(pred.stop_loss) if pred.stop_loss else None
        tgt = float(pred.target_price) if pred.target_price else None
        is_long = pred.task_type == "ENTRY_LONG"
        exit_p = float(subsequent[-1].close)
        status = "HORIZON_EXPIRED"

        for b in subsequent:
            lo, hi = float(b.low), float(b.high)
            if sl is not None and ((is_long and lo <= sl) or ((not is_long) and hi >= sl)):
                exit_p = sl
                status = "STOP_HIT_FIRST"
                break
            if tgt is not None and ((is_long and hi >= tgt) or ((not is_long) and lo <= tgt)):
                exit_p = tgt
                status = "TARGET_HIT_FIRST"
                break

        # Only finalize if stopped/targeted OR full horizon passed
        latest_bar_ts = subsequent[-1].timestamp.replace(tzinfo=timezone.utc) if subsequent[-1].timestamp.tzinfo is None else subsequent[-1].timestamp.astimezone(timezone.utc)
        if status == "HORIZON_EXPIRED" and latest_bar_ts < horizon_end:
            continue

        gross = (exit_p - entry) * quantity if is_long else (entry - exit_p) * quantity
        chg = calculate_roundtrip_charges(Decimal(f"{entry:.2f}"), Decimal(f"{exit_p:.2f}"), quantity, "BUY" if is_long else "SELL", "INTRADAY")
        net = Decimal(f"{gross:.2f}") - chg.total_charges

        pred.outcome_status = status
        pred.outcome_evaluated_at = datetime.now(timezone.utc)
        pred.subsequent_exit_price = Decimal(f"{exit_p:.4f}")
        pred.estimated_charges = chg.total_charges
        pred.realised_net_pnl = net
        pred.prediction_correct = (status == "TARGET_HIT_FIRST" and net > 0) if pred.calibrated_probability >= 0.50 else (net <= 0)
        evaluated_now += 1

    db.commit()
    all_rows = db.query(MLForwardPrediction).order_by(MLForwardPrediction.prediction_timestamp.desc()).limit(100).all()
    done_rows = [r for r in all_rows if r.outcome_status != "PENDING"]
    correct = sum(1 for r in done_rows if r.prediction_correct)
    net_sum = sum(float(r.realised_net_pnl or 0) for r in done_rows)
    return {
        "evaluated_now": evaluated_now,
        "total_logged": len(all_rows),
        "pending_count": len(all_rows) - len(done_rows),
        "completed_count": len(done_rows),
        "realised_accuracy_pct": round(correct / len(done_rows) * 100.0, 2) if done_rows else None,
        "cumulative_net_pnl": round(net_sum, 2),
        "recent_predictions": [
            {
                "id": r.id,
                "model_version": r.model_version,
                "task_type": r.task_type,
                "symbol": r.trading_symbol,
                "data_mode": r.data_mode,
                "prediction_timestamp": r.prediction_timestamp.astimezone(IST).isoformat(),
                "observation_timestamp": r.observation_timestamp.astimezone(IST).isoformat(),
                "calibrated_probability": r.calibrated_probability,
                "proposed_action": r.proposed_action,
                "entry_price": str(r.entry_price),
                "stop_loss": str(r.stop_loss) if r.stop_loss else None,
                "target_price": str(r.target_price) if r.target_price else None,
                "outcome_status": r.outcome_status,
                "subsequent_exit_price": str(r.subsequent_exit_price) if r.subsequent_exit_price else None,
                "estimated_charges": str(r.estimated_charges) if r.estimated_charges else None,
                "realised_net_pnl": str(r.realised_net_pnl) if r.realised_net_pnl else None,
                "prediction_correct": r.prediction_correct,
            }
            for r in all_rows[:30]
        ],
    }
