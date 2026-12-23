"""ML Model Laboratory, Position Protection Centre & Data Validation / Strategy Workbench API Routes (v0.6.0)."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import IST
from app.database import get_db
from app.models.tables import InstrumentMaster, MLModelArtifact, OHLCVCandle, ProviderHealthLog
from app.providers.demo.lab_ingest import ingest_verified_lab_datasets
from app.providers.verifier import LAB_REFERENCE_SYMBOLS
from app.quant.data_quality import CandleBar, filter_continuous_session_bars
from app.quant.ml.features import extract_entry_features_series
from app.quant.ml.inference import (
    evaluate_pending_forward_predictions,
    log_forward_prediction,
    predict_calibrated,
)
from app.quant.ml.trainer import train_and_validate_task
from app.quant.ml.validation_audit import run_full_oos_validation_audit
from app.quant.position_intel import evaluate_all_open_paper_positions
from app.quant.siemens_case_study import run_point_in_time_case_study
from app.quant.universe_eligibility import evaluate_daily_universe_eligibility
from app.services.daily_ops import (
    dispatch_operational_alert,
    get_complete_strategy_registry,
    get_daily_startup_checklist,
    get_governance_readiness_status,
    get_multi_timeframe_chart_data,
    get_notification_delivery_status,
    run_eod_reconciliation,
)
from app.services.data_mode import CANDLE_SOURCES_BY_MODE, resolve_request_mode

router = APIRouter(tags=["ML Laboratory, Position Protection & Strategy Workbench"])


class TrainMLRequest(BaseModel):
    task_type: str = "ALL"  # ALL | ENTRY_LONG | ENTRY_SHORT | EXIT_REVERSAL
    symbols: list[str] | None = None
    interval: str = "5m"
    horizon_bars: int = 6
    families: list[str] | None = None


class ForwardLogRequest(BaseModel):
    symbol: str
    exchange: str = "NSE"
    task_type: str = "ENTRY_LONG"
    mode: str | None = None
    horizon_minutes: int = 30
    strategy_code: str = "ml_calibrated"


class LabIngestRequest(BaseModel):
    symbols: list[str] | None = None


@router.get("/api/v1/ml/models")
def list_ml_models(
    db: Session = Depends(get_db),
    active_only: bool = Query(default=True),
) -> dict[str, Any]:
    from app.quant.ml.registry import evaluate_model_registry_entry

    q = db.query(MLModelArtifact)
    if active_only:
        q = q.filter_by(is_active=True)
    rows = q.order_by(MLModelArtifact.task_type.asc(), MLModelArtifact.trained_at.desc()).all()
    models_out = []
    for r in rows:
        reg = evaluate_model_registry_entry(r)
        models_out.append(
            {
                "id": r.id,
                "model_version": r.model_version,
                "model_family": r.model_family,
                "task_type": r.task_type,
                "horizon_bars": r.horizon_bars,
                "interval": r.interval,
                "calibration_method": r.calibration_method,
                "approval_status": r.approval_status,
                "lifecycle_statuses": reg["lifecycle_statuses"],
                "statistical_status": reg["statistical_status"],
                "calibration_status": reg["calibration_status"],
                "drift_status": reg["drift_status"],
                "economic_status": reg["economic_status"],
                "live_approval_allowed": reg["live_approval_allowed"],
                "blocking_reasons": reg["blocking_reasons"],
                "majority_class_warning": reg["majority_class_warning"],
                "permitted_provider": reg["permitted_provider"],
                "is_active": r.is_active,
                "feature_count": len(r.feature_names or []),
                "dataset_summary": r.dataset_summary,
                "oos_metrics": {**(r.oos_metrics or {}), "balanced_accuracy": reg["oos_summary"]["balanced_accuracy"], "majority_class_baseline": reg["oos_summary"]["majority_class_baseline"]},
                "calibration_report": r.calibration_report,
                "backtest_comparison": r.backtest_comparison,
                "drift_report": r.drift_report,
                "trained_at_ist": r.trained_at.astimezone(IST).isoformat(),
            }
        )
    return {
        "total_models": len(models_out),
        "economically_approved_count": sum(1 for x in models_out if x["live_approval_allowed"]),
        "drift_blocked_count": sum(1 for x in models_out if x["drift_status"] == "DRIFT_BLOCKED"),
        "models": models_out,
    }


@router.post("/api/v1/ml/train")
def train_ml_models(req: TrainMLRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    tasks = ["ENTRY_LONG", "ENTRY_SHORT", "EXIT_REVERSAL"] if req.task_type.upper() == "ALL" else [req.task_type.upper()]
    results = {}
    for t in tasks:
        results[t] = train_and_validate_task(
            db,
            task_type=t,
            symbols=req.symbols,
            interval=req.interval,
            horizon_bars=req.horizon_bars,
            families=req.families,
            persist_artifacts=True,
        )
    return {"status": "completed", "tasks": results}


@router.get("/api/v1/ml/predict/{symbol}")
def predict_symbol_ml(
    symbol: str,
    db: Session = Depends(get_db),
    mode: str | None = Query(default=None),
    interval: str = Query(default="5m"),
) -> dict[str, Any]:
    active_mode = resolve_request_mode(db, mode)
    candle_sources = CANDLE_SOURCES_BY_MODE[active_mode]
    sym = symbol.upper().strip()
    inst = db.query(InstrumentMaster).filter_by(exchange="NSE", segment="CASH", trading_symbol=sym).first()
    if not inst:
        raise HTTPException(status_code=404, detail=f"Instrument {sym} not found.")
    rows = (
        db.query(OHLCVCandle)
        .filter(
            OHLCVCandle.instrument_id == inst.id,
            OHLCVCandle.interval == interval,
            OHLCVCandle.source.in_(candle_sources),
            OHLCVCandle.is_complete.is_(True),
            OHLCVCandle.quality_status == "VALID",
        )
        .order_by(OHLCVCandle.timestamp.desc())
        .limit(120)
        .all()
    )
    rows.reverse()
    bars, _ = filter_continuous_session_bars(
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
            for r in rows
        ]
    )
    if len(bars) < 26:
        return {
            "symbol": sym,
            "data_mode": active_mode,
            "available": False,
            "message": f"Need at least 26 verified continuous {interval} bars for ML inference (found {len(bars)}).",
        }
    f_series = extract_entry_features_series(bars)
    last_f = f_series[-1]
    if not last_f:
        return {"symbol": sym, "data_mode": active_mode, "available": False, "message": "Features unavailable on latest bar."}

    pred_long = predict_calibrated(db, task_type="ENTRY_LONG", features=last_f, data_mode=active_mode)
    pred_short = predict_calibrated(db, task_type="ENTRY_SHORT", features=last_f, data_mode=active_mode)
    any_blocked = bool(pred_long.get("live_trade_blocked", True) and pred_short.get("live_trade_blocked", True))
    notice = (
        "MODEL NOT VALIDATED ON GROWW DATA: Groww live charts & monitoring are active, but unapproved live trade recommendations are blocked until Groww-trained OOS validation passes."
        if active_mode == "GROWW_LIVE" and any_blocked
        else (
            "ML probabilities on DEMO/HISTORICAL data are strictly non-actionable for live orders."
            if active_mode != "GROWW_LIVE"
            else "Advisory probability only — LIVE_ORDER_EXECUTION_ENABLED=false."
        )
    )
    return {
        "available": True,
        "symbol": sym,
        "exchange": "NSE",
        "data_mode": active_mode,
        "candle_source": bars[-1].source,
        "live_actionable": False,
        "model_validated_for_mode": not any_blocked,
        "non_actionable_notice": notice,
        "observation_timestamp_ist": bars[-1].timestamp.astimezone(IST).isoformat(),
        "reference_price": bars[-1].close,
        "entry_long": pred_long,
        "entry_short": pred_short,
        "features_snapshot": {k: round(float(v), 4) for k, v in last_f.items() if not k.startswith("_")},
    }


@router.post("/api/v1/ml/forward/log")
def log_live_forward_prediction(req: ForwardLogRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Record an immutable point-in-time forward prediction BEFORE its outcome is known (Part 13)."""
    pred_pack = predict_symbol_ml(req.symbol, db=db, mode=req.mode, interval="5m")
    if not pred_pack.get("available"):
        raise HTTPException(status_code=400, detail=pred_pack.get("message", "Prediction unavailable"))

    task = req.task_type.upper()
    branch = pred_pack["entry_long"] if task == "ENTRY_LONG" else pred_pack["entry_short"]
    if not branch.get("available"):
        raise HTTPException(status_code=400, detail=branch.get("uncertainty_warning", "No trained model"))

    ref_px = float(pred_pack["reference_price"])
    atr_pct = max(0.3, float(pred_pack["features_snapshot"].get("atr_pct", 0.5)))
    atr_abs = ref_px * (atr_pct / 100.0)
    is_long = task == "ENTRY_LONG"
    sl = round(ref_px - atr_abs, 2) if is_long else round(ref_px + atr_abs, 2)
    tgt = round(ref_px + 1.5 * atr_abs, 2) if is_long else round(ref_px - 1.5 * atr_abs, 2)
    cal_p = float(branch["calibrated_probability"])
    if branch.get("approval_status") == "MODEL NOT VALIDATED" or branch.get("provenance_mismatch"):
        action = "WAIT / NO TRADE"
    else:
        action = ("BUY_OPEN_LONG" if is_long else "OPEN_SHORT") if cal_p >= 0.52 else "WAIT / NO TRADE"

    obs_dt = datetime.fromisoformat(pred_pack["observation_timestamp_ist"])
    row = log_forward_prediction(
        db,
        model_version=branch["model_version"],
        task_type=task,
        symbol=req.symbol,
        exchange=req.exchange,
        data_mode=pred_pack["data_mode"],
        observation_timestamp=obs_dt.astimezone(timezone.utc),
        features_snapshot=pred_pack["features_snapshot"],
        strategy_code=req.strategy_code,
        raw_probability=float(branch["raw_probability"]),
        calibrated_probability=cal_p,
        uncertainty_note=branch.get("uncertainty_warning"),
        proposed_action=action,
        entry_price=ref_px,
        stop_loss=sl,
        target_price=tgt,
        horizon_minutes=req.horizon_minutes,
    )
    return {
        "prediction_id": row.id,
        "model_version": row.model_version,
        "symbol": row.trading_symbol,
        "task_type": row.task_type,
        "calibrated_probability": row.calibrated_probability,
        "proposed_action": row.proposed_action,
        "entry_price": str(row.entry_price),
        "stop_loss": str(row.stop_loss),
        "target_price": str(row.target_price),
        "outcome_status": row.outcome_status,
        "logged_at_ist": row.prediction_timestamp.astimezone(IST).isoformat(),
    }


@router.get("/api/v1/ml/forward/performance")
def get_forward_performance(db: Session = Depends(get_db)) -> dict[str, Any]:
    return evaluate_pending_forward_predictions(db)


@router.get("/api/v1/ml/position-protection")
def get_position_protection_centre(
    db: Session = Depends(get_db),
    mode: str | None = Query(default=None),
) -> dict[str, Any]:
    return evaluate_all_open_paper_positions(db, mode=mode)


@router.get("/api/v1/lab/siemens-case-study")
def get_siemens_case_study(
    db: Session = Depends(get_db),
    symbol: str = Query(default="SIEMENS"),
    session_date: date | None = Query(default=None),
    interval: str = Query(default="5m"),
    side: str = Query(default="LONG"),
    quantity: int = Query(default=5, ge=1, le=5000),
    entry_bar_offset: int = Query(default=2, ge=1, le=60),
    exit_bar_offset: int | None = Query(default=None),
    strategy_code: str = Query(default="orb_breakout_v1"),
    scenario: str = Query(default="partial_50pct_and_trailing_stop"),
) -> dict[str, Any]:
    return run_point_in_time_case_study(
        db,
        symbol=symbol,
        session_date=session_date,
        interval=interval,
        side=side,
        quantity=quantity,
        entry_bar_offset=entry_bar_offset,
        exit_bar_offset=exit_bar_offset,
        strategy_code=strategy_code,
        scenario=scenario,
    )


@router.get("/api/v1/ops/governance")
def get_ops_governance(
    db: Session = Depends(get_db),
    mode: str | None = Query(default=None),
) -> dict[str, Any]:
    return get_governance_readiness_status(db, mode=mode)


@router.get("/api/v1/ops/notifications/status")
def ops_notifications_status(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Return 6-state notification channel & delivery status (v0.7.2 Section 11 & 13)."""
    return get_notification_delivery_status(db)


@router.get("/api/v1/ops/daily-checklist")
def get_ops_daily_checklist(db: Session = Depends(get_db)) -> dict[str, Any]:
    return get_daily_startup_checklist(db)


@router.post("/api/v1/ops/eod-reconciliation")
def post_ops_eod_reconciliation(db: Session = Depends(get_db)) -> dict[str, Any]:
    return run_eod_reconciliation(db)


@router.get("/api/v1/ops/universe-eligibility")
def get_ops_universe_eligibility(
    db: Session = Depends(get_db),
    mode: str | None = Query(default=None),
    min_price_inr: float = Query(default=50.0, ge=1.0),
    min_avg_daily_traded_value_inr: float = Query(default=10_000_000.0, ge=0.0),
) -> dict[str, Any]:
    return evaluate_daily_universe_eligibility(
        db,
        mode=mode,
        min_price_inr=min_price_inr,
        min_avg_daily_traded_value_inr=min_avg_daily_traded_value_inr,
    )


@router.get("/api/v1/ops/strategy-registry")
def get_ops_strategy_registry() -> dict[str, Any]:
    return get_complete_strategy_registry()


_OOS_AUDIT_CACHE: dict[str, Any] = {"ts": 0.0, "data": None}


@router.get("/api/v1/ops/oos-audit")
def get_ops_oos_audit(
    force_refresh: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    import time as _time
    now_t = _time.monotonic()
    if not force_refresh and _OOS_AUDIT_CACHE["data"] is not None and (now_t - _OOS_AUDIT_CACHE["ts"]) < 300.0:
        return _OOS_AUDIT_CACHE["data"]
    res = run_full_oos_validation_audit(db)
    _OOS_AUDIT_CACHE["data"] = res
    _OOS_AUDIT_CACHE["ts"] = now_t
    return res


@router.get("/api/v1/market/canonical-candles/{symbol}")
def get_canonical_multi_tf_candles(
    symbol: str,
    db: Session = Depends(get_db),
    timeframe: str = Query(default="5m"),
    mode: str | None = Query(default=None),
    limit: int = Query(default=200, ge=10, le=1000),
) -> dict[str, Any]:
    return get_multi_timeframe_chart_data(db, symbol=symbol, timeframe=timeframe, mode=mode, limit=limit)


class OperationalAlertRequest(BaseModel):
    alert_type: str
    title: str
    message: str
    severity: str = "WARN"
    symbol: str | None = None


@router.post("/api/v1/ops/alert-test")
async def post_operational_alert(req: OperationalAlertRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    return await dispatch_operational_alert(
        db,
        alert_type=req.alert_type,
        title=req.title,
        message=req.message,
        severity=req.severity,
        symbol=req.symbol,
        provider_timestamp=datetime.now(timezone.utc),
    )


@router.get("/api/v1/lab/provider-audit")
def get_lab_provider_audit(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Return verified multi-interval dataset coverage & recent provider health logs for all lab symbols."""
    coverage: list[dict[str, Any]] = []
    for sym in [*LAB_REFERENCE_SYMBOLS, "NIFTY"]:
        inst = db.query(InstrumentMaster).filter_by(exchange="NSE", segment="CASH", trading_symbol=sym).first()
        if not inst:
            coverage.append({"symbol": sym, "registered": False, "intervals": {}})
            continue
        iv_map: dict[str, Any] = {}
        for iv in ("1m", "5m", "15m", "1d"):
            cnt = db.query(OHLCVCandle.id).filter_by(instrument_id=inst.id, interval=iv).count()
            iv_map[iv] = cnt
        coverage.append({"symbol": sym, "registered": True, "sector": inst.sector, "intervals": iv_map})

    logs = db.query(ProviderHealthLog).order_by(ProviderHealthLog.recorded_at.desc()).limit(30).all()
    return {
        "lab_symbols": LAB_REFERENCE_SYMBOLS,
        "coverage": coverage,
        "recent_verification_logs": [
            {
                "provider": l.provider,
                "component": l.component,
                "status": l.status,
                "message": l.message,
                "recorded_at_ist": l.recorded_at.astimezone(IST).isoformat(),
            }
            for l in logs
        ],
    }


@router.post("/api/v1/lab/ingest")
async def trigger_lab_ingest(req: LabIngestRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    return await ingest_verified_lab_datasets(db, symbols=req.symbols)


@router.get("/api/v1/ml/autonomous-research/report")
def get_latest_autonomous_research_report() -> dict[str, Any]:
    """Return the latest persisted Part 21 Autonomous Iterative Research & Economic Validation Report."""
    from app.quant.ml.autonomous_research import load_latest_research_report

    rep = load_latest_research_report()
    if not rep:
        return {"available": False, "message": "No autonomous research cycle has been run yet."}
    return {"available": True, **rep}


@router.post("/api/v1/ml/autonomous-research/run")
def trigger_autonomous_research_cycle(
    candle_source: str = Query(default="groww_historical_candles"),
    max_symbols: int = Query(default=50, ge=5, le=150),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Execute the Part 21 multi-iteration training, economic validation & governance cycle."""
    from app.quant.ml.autonomous_research import run_autonomous_research_cycle

    return run_autonomous_research_cycle(db, candle_source=candle_source, max_symbols=max_symbols)


@router.get("/api/v1/warehouse/summary")
def get_historical_warehouse_summary(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Return Part 23 15-Year Historical Parquet + PostgreSQL Warehouse coverage & quality gate summary."""
    from app.services.historical_warehouse import get_warehouse_summary_fast

    return get_warehouse_summary_fast(db)


@router.get("/api/v1/ml/part23/report")
def get_part23_model_validation_report() -> dict[str, Any]:
    """Return the persisted Part 23 15-Year 8-Model Walk-Forward, Locked Test & Economic Validation Report."""
    import json
    from app.quant.ml.part23_pipeline import PART23_REPORT_JSON

    if not PART23_REPORT_JSON.exists():
        return {"available": False, "message": "Part 23 model validation pipeline has not been run yet."}
    return {"available": True, **json.loads(PART23_REPORT_JSON.read_text(encoding="utf-8"))}
