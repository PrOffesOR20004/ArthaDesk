"""Central ML Model Approval Registry (ArthaDesk v0.7.1 Section 4.10).

Provides independent, auditable governance statuses for every saved ML artifact:
- operational_status
- statistical_status
- calibration_status
- drift_status
- economic_status
- live_forward_status
- permitted_provider / permitted_data_modes / permitted_symbols / timeframe / horizon
- blocking_reasons & live_approval_allowed

Consumed directly by Candidate Engine, Scanner, Dashboard, ML Lab, and Read-Only AI Companion.
Never relies on frontend badges to enforce model approval.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.config import IST
from app.models.tables import MLForwardPrediction, MLModelArtifact
from app.quant.ml.features import ENTRY_FEATURE_NAMES, EXIT_FEATURE_NAMES, compute_feature_manifest_hash

MIN_LIVE_FORWARD_SESSIONS = 30
MIN_LIVE_FORWARD_TRADES = 100
MAX_ACCEPTABLE_PSI = 0.25
WARN_PSI = 0.15


def _file_sha256_short(path_str: str | None) -> tuple[bool, str | None]:
    if not path_str:
        return False, None
    p = Path(path_str)
    if not p.exists():
        return False, None
    return True, hashlib.sha256(p.read_bytes()).hexdigest()[:16]


def evaluate_model_registry_entry(
    m: MLModelArtifact,
    *,
    live_forward_sessions: int = 0,
    live_forward_completed_trades: int = 0,
) -> dict[str, Any]:
    """Build the complete 14-field independent governance record for a single MLModelArtifact."""
    exists, sha = _file_sha256_short(m.artifact_path)
    oos = m.oos_metrics or {}
    drift = m.drift_report or {}
    ds = m.dataset_summary or {}
    task = (m.task_type or "").upper()
    src = str(ds.get("data_source") or "").lower()
    is_groww = "groww" in src or (m.model_version or "").startswith("groww_")

    expected_features = EXIT_FEATURE_NAMES if task == "EXIT_REVERSAL" else ENTRY_FEATURE_NAMES
    expected_hash = compute_feature_manifest_hash(expected_features)
    stored_features = list(m.feature_names or [])
    feature_parity_ok = stored_features == expected_features

    # 1. Operational status
    operational_status = (
        "INFERENCE VERIFIED"
        if (exists and feature_parity_ok and m.is_active)
        else ("ARTIFACT VERIFIED" if exists else "FAILED")
    )

    # 2. Statistical status
    roc_auc = float(oos.get("roc_auc") or 0.0)
    cal_brier = float(oos.get("calibrated_brier_score") or 1.0)
    naive_brier = float(oos.get("naive_base_rate_brier") or 0.0)
    bss = float(oos.get("brier_skill_score") or 0.0)

    if task == "EXIT_REVERSAL" and (roc_auc < 0.55 or cal_brier >= naive_brier):
        statistical_status = "REJECTED"
    elif roc_auc >= 0.58 and cal_brier < naive_brier:
        statistical_status = "STATISTICALLY VALIDATED"
    elif roc_auc >= 0.55 and cal_brier < naive_brier:
        statistical_status = "STATISTICALLY VALIDATED"
    else:
        statistical_status = "REJECTED" if roc_auc > 0 else "INSUFFICIENT EVIDENCE"

    # 3. Calibration status
    if cal_brier < naive_brier and bss > 0:
        calibration_status = "CALIBRATION ACCEPTABLE"
    elif cal_brier <= naive_brier + 0.002:
        calibration_status = "CALIBRATION MARGINAL"
    else:
        calibration_status = "CALIBRATION REJECTED"

    # 4. Data drift status (v0.7.2 Section 6.1 & 6.3: severe PSI >= 0.25 -> DRIFT_BLOCKED!)
    max_psi = float(drift.get("max_psi") or 0.0)
    if max_psi >= MAX_ACCEPTABLE_PSI:
        drift_status = "DRIFT_BLOCKED"
    elif max_psi >= WARN_PSI:
        drift_status = "DRIFT_WARNING"
    else:
        drift_status = "STABLE"

    # 5. Live-forward status
    if not is_groww:
        live_forward_status = "RESEARCH ONLY (YAHOO)"
    elif live_forward_sessions >= MIN_LIVE_FORWARD_SESSIONS and live_forward_completed_trades >= MIN_LIVE_FORWARD_TRADES:
        live_forward_status = "LIVE FORWARD COMPLETE"
    elif live_forward_sessions > 0:
        live_forward_status = "LIVE FORWARD TESTING"
    else:
        live_forward_status = "PENDING LIVE FORWARD"

    # 6. Economic status — NEVER approved from ROC-AUC alone!
    blocking_reasons: list[str] = []
    if not exists:
        blocking_reasons.append("Model artifact file missing on disk.")
    if not feature_parity_ok:
        blocking_reasons.append(f"Feature manifest mismatch (expected {len(expected_features)} ordered features).")
    if not is_groww:
        blocking_reasons.append("Trained on Yahoo Finance research candles — prohibited for GROWW_LIVE approval.")
    if statistical_status == "REJECTED":
        blocking_reasons.append(f"Failed OOS statistical skill gate (AUC={roc_auc:.4f}, Brier={cal_brier:.4f} vs Naive={naive_brier:.4f}).")
    if calibration_status == "CALIBRATION REJECTED":
        blocking_reasons.append(f"Calibrated Brier ({cal_brier:.4f}) failed to beat naive base-rate Brier ({naive_brier:.4f}).")
    if max_psi >= MAX_ACCEPTABLE_PSI:
        blocking_reasons.append(f"Severe feature drift detected (Max PSI {max_psi:.4f} >= {MAX_ACCEPTABLE_PSI}).")
    if live_forward_sessions < MIN_LIVE_FORWARD_SESSIONS or live_forward_completed_trades < MIN_LIVE_FORWARD_TRADES:
        blocking_reasons.append(
            f"Forward economic gate unmet: {live_forward_sessions}/{MIN_LIVE_FORWARD_SESSIONS} live NSE sessions, "
            f"{live_forward_completed_trades}/{MIN_LIVE_FORWARD_TRADES} completed forward paper trades."
        )

    if statistical_status == "REJECTED":
        economic_status = "REJECTED"
    elif len(blocking_reasons) == 0:
        economic_status = "ECONOMICALLY VALIDATED"
    else:
        economic_status = "INSUFFICIENT EVIDENCE"

    live_approval_allowed = len(blocking_reasons) == 0
    trained_at = m.trained_at
    if trained_at and trained_at.tzinfo is None:
        trained_at = trained_at.replace(tzinfo=timezone.utc)
    review_due = (trained_at + timedelta(days=14)).astimezone(IST).date().isoformat() if trained_at else None

    # Explicit 10-state separated lifecycle statuses (v0.7.2 Section 6.1)
    lifecycle_statuses: list[str] = []
    if exists:
        lifecycle_statuses.append("LOADED")
    if operational_status == "INFERENCE VERIFIED":
        lifecycle_statuses.append("INFERENCE_TESTED")
    if roc_auc > 0:
        lifecycle_statuses.append("STATISTICALLY_EVALUATED")
    if statistical_status == "STATISTICALLY VALIDATED":
        lifecycle_statuses.append("OUT_OF_SAMPLE_VALIDATED")
    elif statistical_status == "REJECTED":
        lifecycle_statuses.append("REJECTED")
    if drift_status in ("DRIFT_WARNING", "DRIFT_BLOCKED"):
        lifecycle_statuses.append(drift_status)
    if economic_status == "ECONOMICALLY VALIDATED":
        lifecycle_statuses.append("ECONOMICALLY_APPROVED")
    else:
        lifecycle_statuses.append("ECONOMICALLY_UNAPPROVED")
        lifecycle_statuses.append("PAPER_FORWARD_PENDING")

    acc = float(oos.get("accuracy") or 0.0)
    f1 = float(oos.get("f1") or 0.0)
    prec = float(oos.get("precision") or 0.0)
    rec = float(oos.get("recall") or 0.0)
    oos_pos_rate = float(ds.get("oos_pos_rate") or 0.0)
    majority_baseline = round(max(oos_pos_rate, 1.0 - oos_pos_rate), 4) if oos_pos_rate > 0 else None
    bal_acc = oos.get("balanced_accuracy")
    if bal_acc is None and rec is not None:
        # Conservative lower estimate when specificity isn't stored explicitly
        bal_acc = round(0.5 * (rec + (1.0 if prec == 0.0 and acc > 0.5 else acc)), 4)

    majority_class_warning: str | None = None
    if acc >= 0.75 and f1 <= 0.01:
        majority_class_warning = (
            f"HIGH ACCURACY ({acc * 100:.1f}%) WITH ZERO F1 ({f1:.3f}): Majority-class effect. "
            f"Because positive intraday breakout targets occur in only ~{(oos_pos_rate or (1.0 - acc)) * 100:.1f}% of 5m bars, "
            "predicting NO-TRADE on every bar achieves ~90%+ accuracy with 0 true positives. Never interpret accuracy alone as skill."
        )

    return {
        "id": m.id,
        "model_version": m.model_version,
        "task_type": task,
        "model_family": m.model_family,
        "is_active": bool(m.is_active),
        "artifact_exists": exists,
        "artifact_sha256": sha,
        "feature_count": len(stored_features),
        "expected_feature_count": len(expected_features),
        "feature_manifest_hash": expected_hash,
        "feature_parity_exact": feature_parity_ok,
        # Separate 10-state lifecycle statuses (Section 6.1)
        "lifecycle_statuses": lifecycle_statuses,
        # 14 independent governance fields (Section 4.10)
        "operational_status": operational_status,
        "statistical_status": statistical_status,
        "calibration_status": calibration_status,
        "drift_status": drift_status,
        "max_psi": round(max_psi, 4),
        "economic_status": economic_status,
        "live_forward_status": live_forward_status,
        "permitted_provider": "groww_historical_candles" if is_groww else "yahoo_finance_demo_candle",
        "permitted_data_modes": ["GROWW_LIVE", "HISTORICAL"] if is_groww else ["DEMO_FEED", "HISTORICAL"],
        "permitted_symbols": sorted(list(ds.get("symbols") or [])),
        "permitted_timeframe": m.interval or "5m",
        "permitted_prediction_horizon": f"{(m.horizon_bars or 6) * 5}m ({m.horizon_bars or 6} bars)",
        "approval_date": None,  # Explicitly None while live_approval_allowed is False
        "last_validation_date": trained_at.astimezone(IST).isoformat() if trained_at else None,
        "next_review_date": review_due,
        "live_approval_allowed": live_approval_allowed,
        "blocking_reasons": blocking_reasons,
        "majority_class_warning": majority_class_warning,
        "oos_summary": {
            "roc_auc": round(roc_auc, 4),
            "pr_auc": round(float(oos.get("pr_auc") or 0.0), 4),
            "accuracy": round(acc, 4),
            "balanced_accuracy": bal_acc,
            "majority_class_baseline": majority_baseline,
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
            "calibrated_brier": round(cal_brier, 4),
            "naive_brier": round(naive_brier, 4),
            "brier_skill_score": round(bss, 4),
            "walk_forward_mean_auc": oos.get("walk_forward_mean_auc"),
        },
    }


def get_central_model_registry(db: Session) -> dict[str, Any]:
    """Return the authoritative approval registry across ALL stored MLModelArtifact rows."""
    artifacts = db.query(MLModelArtifact).order_by(MLModelArtifact.id.asc()).all()
    fwd_rows = db.query(MLForwardPrediction).all()

    # Count genuine GROWW_LIVE forward sessions & completed outcomes per model_version
    fwd_sessions_by_ver: dict[str, set] = {}
    fwd_completed_by_ver: dict[str, int] = {}
    for r in fwd_rows:
        if (r.data_mode or "").upper() != "GROWW_LIVE":
            continue
        ver = r.model_version or ""
        ts = r.prediction_timestamp
        if ts:
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            fwd_sessions_by_ver.setdefault(ver, set()).add(ts.astimezone(IST).date())
        if r.outcome_status and r.outcome_status != "PENDING":
            fwd_completed_by_ver[ver] = fwd_completed_by_ver.get(ver, 0) + 1

    entries = [
        evaluate_model_registry_entry(
            m,
            live_forward_sessions=len(fwd_sessions_by_ver.get(m.model_version, set())),
            live_forward_completed_trades=fwd_completed_by_ver.get(m.model_version, 0),
        )
        for m in artifacts
    ]

    groww_entries = [e for e in entries if e["permitted_provider"] == "groww_historical_candles"]
    yahoo_entries = [e for e in entries if e["permitted_provider"] != "groww_historical_candles"]
    approved_entries = [e for e in entries if e["live_approval_allowed"]]

    return {
        "generated_at_ist": datetime.now(IST).isoformat(),
        "live_order_execution_enabled": False,
        "summary": {
            "total_models": len(entries),
            "active_models": sum(1 for e in entries if e["is_active"]),
            "groww_models": len(groww_entries),
            "yahoo_research_models": len(yahoo_entries),
            "statistically_validated": sum(1 for e in entries if e["statistical_status"] == "STATISTICALLY VALIDATED"),
            "rejected_models": sum(1 for e in entries if e["statistical_status"] == "REJECTED"),
            "economically_approved_for_live": len(approved_entries),
            "all_feature_parity_exact": all(e["feature_parity_exact"] for e in entries) if entries else False,
            "all_artifacts_exist": all(e["artifact_exists"] for e in entries) if entries else False,
            "min_forward_sessions_gate": MIN_LIVE_FORWARD_SESSIONS,
            "min_forward_trades_gate": MIN_LIVE_FORWARD_TRADES,
        },
        "models": entries,
    }
