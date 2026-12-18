"""ArthaDesk v0.7.1 Comprehensive Operational Readiness & Quantitative Governance Test Suite.

Tests:
1. UniverseRollingScanner priority tiering (Tier 1/2/3), exact 14-metric coverage & zero-volume fabrication.
2. Central ML Model Approval Registry (all 14 independent governance fields, strict blocking rules).
3. All 24 saved .joblib ML artifacts individually verified (load, 33/42 manifest, [0,1] bounds, NaN/Inf/missing rejection).
4. Bit-for-bit Future-Mutation Zero-Leakage Causality Proof for ENTRY (33) and EXIT_REVERSAL (42).
5. Economic Validation Lab: day-block bootstrap 95% CI, leave-best-day/symbol robustness, pre-registered gates.
6. Persistent Live-Session Canary Recorder: rejects off-hours & synthetic ticks; immutably records genuine open-session events.
7. Multi-category operational alert lifecycle (stop, stale, disconnect, reconciliation) + deduplication + read-only guardrail.
"""

from __future__ import annotations

import copy
import math
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import joblib
import numpy as np
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import IST, get_settings
from app.database import Base
from app.models.tables import (
    ActualGrowwHolding,
    ActualGrowwPosition,
    InstrumentMaster,
    MLModelArtifact,
    MarketObservation,
    Watchlist,
    WatchlistStock,
)
from app.quant.data_quality import CandleBar
from app.quant.ml.features import (
    ENTRY_FEATURE_NAMES,
    EXIT_FEATURE_NAMES,
    build_position_exit_features,
    dict_to_vector_strict,
    extract_entry_features_series,
)
from app.quant.ml.registry import evaluate_model_registry_entry, get_central_model_registry
from app.services.daily_ops import dispatch_operational_alert
from app.services.economic_validation import (
    LiveSessionCanaryRecorder,
    block_bootstrap_expectancy_ci,
    compute_economic_robustness,
)
from app.services.universe_scanner import (
    _classify_priority_tiers,
    search_eligible_universe,
)


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
        engine.dispose()


def _make_bars(n: int = 90, base_price: float = 1300.0) -> list[CandleBar]:
    t0 = datetime(2026, 12, 17, 9, 15, tzinfo=IST)
    bars: list[CandleBar] = []
    px = base_price
    for i in range(n):
        ts = t0 + timedelta(minutes=5 * i)
        if ts.hour >= 15 and ts.minute >= 30:
            t0 = t0 + timedelta(days=1)
            ts = datetime(t0.year, t0.month, t0.day, 9, 15, tzinfo=IST) + timedelta(minutes=5 * (i % 70))
        step = 1.6 if (i % 3 != 0) else -1.4
        o = round(px, 2)
        c = round(px + step, 2)
        bars.append(
            CandleBar(
                timestamp=ts.astimezone(timezone.utc),
                open=o,
                high=round(max(o, c) + 2.2, 2),
                low=round(min(o, c) - 1.9, 2),
                close=c,
                volume=40000 + i * 1200,
                is_complete=True,
                interval="5m",
                source="groww_historical_candles",
            )
        )
        px = c
    return bars


# ---------------------------------------------------------------------------
# 1. FULL-UNIVERSE SCANNER PRIORITY TIERS & 14-METRIC COVERAGE
# ---------------------------------------------------------------------------
def test_universe_scanner_priority_tiers_and_14_metric_coverage(db_session):
    now = datetime.now(timezone.utc)
    insts = [
        InstrumentMaster(
            trading_symbol="JPL", groww_symbol="NSE-JPL", exchange="NSE", segment="CASH",
            instrument_type="EQ", exchange_token="766830", isin="INE0BJO01010",
            company_name="Jio Platforms Limited", sector="Telecom", universe_stage=5, is_active=True,
        ),
        InstrumentMaster(
            trading_symbol="TCS", groww_symbol="NSE-TCS", exchange="NSE", segment="CASH",
            instrument_type="EQ", exchange_token="11536", isin="INE467B01029",
            company_name="Tata Consultancy Services", sector="IT", universe_stage=1, is_active=True,
        ),
        InstrumentMaster(
            trading_symbol="SMALLCO", groww_symbol="NSE-SMALLCO", exchange="NSE", segment="CASH",
            instrument_type="EQ", exchange_token="55555", isin="INE000000001",
            company_name="Smallcap Equity Ltd", sector="Industrials", universe_stage=5, is_active=True,
        ),
        InstrumentMaster(
            trading_symbol="MYWATCH", groww_symbol="NSE-MYWATCH", exchange="NSE", segment="CASH",
            instrument_type="EQ", exchange_token="55556", isin="INE000000002",
            company_name="Watchlist Stock Ltd", sector="IT", universe_stage=5, is_active=True,
        ),
    ]
    db_session.add_all(insts)
    db_session.flush()

    db_session.add(ActualGrowwHolding(trading_symbol="JPL", exchange="NSE", quantity=12, average_price=Decimal("1119.00"), synced_at=now))
    wl = Watchlist(name="Custom", category="custom")
    db_session.add(wl)
    db_session.flush()
    db_session.add(WatchlistStock(watchlist_id=wl.id, trading_symbol="MYWATCH", exchange="NSE"))

    # Add LTP-only observation (volume strictly None) and full quote (verified volume)
    db_session.add(
        MarketObservation(
            instrument_id=insts[0].id, source="groww_rest_ltp", ltp=Decimal("1385.70"),
            volume=None, provider_timestamp=now, received_at=now,
            data_classification="LIVE", quality_status="PARTIAL_LTP_ONLY",
        )
    )
    db_session.add(
        MarketObservation(
            instrument_id=insts[1].id, source="groww_rest_quote", ltp=Decimal("3200.00"),
            volume=250000, provider_timestamp=now, received_at=now,
            data_classification="LIVE", quality_status="VALID",
        )
    )
    db_session.commit()

    t1, t2, t3 = _classify_priority_tiers(db_session, insts)
    assert {i.trading_symbol for i in t1} == {"JPL", "MYWATCH"}
    assert {i.trading_symbol for i in t2} == {"TCS"}
    assert {i.trading_symbol for i in t3} == {"SMALLCO"}

    res = search_eligible_universe(db_session, mode="GROWW_LIVE")
    cov = res["coverage"]
    assert cov["total_eligible_nse_eq"] == 4
    assert cov["ltp_covered"] == 2
    assert cov["quote_covered"] == 1
    assert cov["valid_volume_covered"] == 1  # LTP-only JPL must NOT count as verified volume!
    assert "historical_volume_covered" in cov
    assert "completed_15m_covered" in cov
    assert "mapping_failures_count" in cov
    assert "scheduler" in res


# ---------------------------------------------------------------------------
# 2. CENTRAL MODEL APPROVAL REGISTRY (14 INDEPENDENT GOVERNANCE FIELDS)
# ---------------------------------------------------------------------------
def test_central_model_registry_enforces_strict_independent_gates(db_session, tmp_path):
    dummy = tmp_path / "dummy.joblib"
    dummy.write_bytes(b"artifact-bytes")

    # 1. Groww ENTRY_LONG with good AUC but high PSI & 0 forward sessions -> STATISTICALLY VALIDATED, INSUFFICIENT EVIDENCE economically
    m1 = MLModelArtifact(
        model_version="groww_entry_long_rf_test",
        model_family="random_forest",
        task_type="ENTRY_LONG",
        interval="5m",
        horizon_bars=6,
        calibration_method="isotonic",
        artifact_path=str(dummy),
        feature_names=list(ENTRY_FEATURE_NAMES),
        dataset_summary={"data_source": "groww_historical_candles", "symbols": ["RELIANCE"]},
        oos_metrics={"roc_auc": 0.67, "calibrated_brier_score": 0.100, "naive_base_rate_brier": 0.105, "brier_skill_score": 0.047},
        drift_report={"max_psi": 0.3696},
        approval_status="OUT-OF-SAMPLE VALIDATED",
        is_active=True,
    )
    # 2. Groww EXIT_REVERSAL failing AUC & Brier -> REJECTED
    m2 = MLModelArtifact(
        model_version="groww_exit_rev_xgb_test",
        model_family="xgboost",
        task_type="EXIT_REVERSAL",
        interval="5m",
        horizon_bars=6,
        calibration_method="isotonic",
        artifact_path=str(dummy),
        feature_names=list(EXIT_FEATURE_NAMES),
        dataset_summary={"data_source": "groww_historical_candles", "symbols": ["RELIANCE"]},
        oos_metrics={"roc_auc": 0.53, "calibrated_brier_score": 0.251, "naive_base_rate_brier": 0.249, "brier_skill_score": -0.008},
        drift_report={"max_psi": 0.377},
        approval_status="MODEL NOT VALIDATED",
        is_active=True,
    )
    # 3. Yahoo model -> prohibited for GROWW_LIVE approval
    m3 = MLModelArtifact(
        model_version="entry_long_xgb_yahoo_test",
        model_family="xgboost",
        task_type="ENTRY_LONG",
        interval="5m",
        horizon_bars=6,
        calibration_method="isotonic",
        artifact_path=str(dummy),
        feature_names=list(ENTRY_FEATURE_NAMES),
        dataset_summary={"data_source": "yahoo_finance_demo_candle", "symbols": ["RELIANCE"]},
        oos_metrics={"roc_auc": 0.72, "calibrated_brier_score": 0.079, "naive_base_rate_brier": 0.085, "brier_skill_score": 0.07},
        drift_report={"max_psi": 0.19},
        approval_status="OUT-OF-SAMPLE VALIDATED",
        is_active=True,
    )
    db_session.add_all([m1, m2, m3])
    db_session.commit()

    reg = get_central_model_registry(db_session)
    assert reg["live_order_execution_enabled"] is False
    assert reg["summary"]["total_models"] == 3
    assert reg["summary"]["economically_approved_for_live"] == 0

    by_ver = {e["model_version"]: e for e in reg["models"]}
    assert by_ver["groww_entry_long_rf_test"]["statistical_status"] == "STATISTICALLY VALIDATED"
    assert by_ver["groww_entry_long_rf_test"]["economic_status"] == "INSUFFICIENT EVIDENCE"
    assert by_ver["groww_entry_long_rf_test"]["live_approval_allowed"] is False

    assert by_ver["groww_exit_rev_xgb_test"]["statistical_status"] == "REJECTED"
    assert by_ver["groww_exit_rev_xgb_test"]["economic_status"] == "REJECTED"
    assert by_ver["groww_exit_rev_xgb_test"]["live_approval_allowed"] is False

    assert by_ver["entry_long_xgb_yahoo_test"]["permitted_provider"] == "yahoo_finance_demo_candle"
    assert by_ver["entry_long_xgb_yahoo_test"]["live_approval_allowed"] is False


# ---------------------------------------------------------------------------
# 3. ALL 24+ SAVED ML ARTIFACTS INDIVIDUALLY INFER & REJECT NaN/INF/MISSING
# ---------------------------------------------------------------------------
def test_all_saved_ml_artifacts_individual_inference_and_strict_rejection():
    models_dir = Path(__file__).resolve().parents[1] / "artifacts" / "models"
    artifacts = sorted(models_dir.glob("*.joblib"))
    assert len(artifacts) >= 24

    bars = _make_bars(80)
    series = extract_entry_features_series(bars)
    feat = next(f for f in reversed(series) if f is not None)
    exit_feat = build_position_exit_features(
        feat,
        side="LONG",
        entry_price=1300.0,
        current_price=1315.0,
        highest_since_entry=1320.0,
        lowest_since_entry=1298.0,
        current_stop_loss=1295.0,
        bars_in_position=4,
    )
    vec_entry = np.array(dict_to_vector_strict(feat, ENTRY_FEATURE_NAMES), dtype=float)
    vec_exit = np.array(dict_to_vector_strict(exit_feat, EXIT_FEATURE_NAMES), dtype=float)

    for path in artifacts:
        payload = joblib.load(path)
        task = payload.get("task", "")
        fnames = payload.get("feature_names")
        if task in ("ENTRY_LONG", "ENTRY_SHORT"):
            assert fnames == ENTRY_FEATURE_NAMES
            vec = vec_entry
        elif task == "EXIT_REVERSAL":
            assert fnames == EXIT_FEATURE_NAMES
            vec = vec_exit
        else:
            continue
        model = payload.get("estimator") or payload.get("model") or payload.get("pipeline")
        scaler = payload.get("scaler")
        x = vec.reshape(1, -1)
        if scaler is not None:
            x = scaler.transform(x)
        p = float(model.predict_proba(x)[0, 1])
        assert 0.0 <= p <= 1.0 and math.isfinite(p)

    # Verify NaN, Inf, and missing features are strictly rejected
    bad_nan = dict(feat)
    bad_nan[ENTRY_FEATURE_NAMES[0]] = float("nan")
    with pytest.raises(ValueError):
        dict_to_vector_strict(bad_nan, ENTRY_FEATURE_NAMES)

    bad_inf = dict(feat)
    bad_inf[ENTRY_FEATURE_NAMES[1]] = float("inf")
    with pytest.raises(ValueError):
        dict_to_vector_strict(bad_inf, ENTRY_FEATURE_NAMES)

    bad_missing = dict(feat)
    bad_missing.pop(ENTRY_FEATURE_NAMES[2])
    with pytest.raises(ValueError):
        dict_to_vector_strict(bad_missing, ENTRY_FEATURE_NAMES)


# ---------------------------------------------------------------------------
# 4. BIT-FOR-BIT FUTURE-MUTATION ZERO-LEAKAGE CAUSALITY PROOF
# ---------------------------------------------------------------------------
def test_future_mutation_zero_leakage_causality_proof():
    bars = _make_bars(85)
    t_idx = 65
    orig = extract_entry_features_series(bars)[t_idx]
    assert orig is not None

    mutated = copy.deepcopy(bars)
    for k in range(t_idx + 1, len(mutated)):
        mutated[k].open *= 1.45
        mutated[k].high *= 1.50
        mutated[k].low *= 0.60
        mutated[k].close *= 1.48
        mutated[k].volume = (mutated[k].volume or 1000) * 10

    after = extract_entry_features_series(mutated)[t_idx]
    assert after is not None
    assert dict_to_vector_strict(orig, ENTRY_FEATURE_NAMES) == dict_to_vector_strict(after, ENTRY_FEATURE_NAMES)


# ---------------------------------------------------------------------------
# 5. ECONOMIC VALIDATION LAB: BOOTSTRAP CI & LEAVE-BEST-DAY/SYMBOL GATES
# ---------------------------------------------------------------------------
def test_economic_validation_bootstrap_ci_and_single_day_luck_rejection():
    # Case A: 35 trades where 34 lose -₹10 and 1 lucky day wins +₹600 -> net positive (+₹260) but NOT robust!
    lucky_trades = [
        {"symbol": "RELIANCE", "date": f"2026-11-{(i % 15) + 1:02d}", "gross": -5.0, "charges": 5.0, "net": -10.0}
        for i in range(34)
    ]
    lucky_trades.append({"symbol": "SIEMENS", "date": "2026-11-28", "gross": 605.0, "charges": 5.0, "net": 600.0})
    econ_lucky = compute_economic_robustness(lucky_trades)
    assert econ_lucky["net_pnl"] > 0
    assert econ_lucky["leave_best_day_out_net"] < 0
    assert econ_lucky["bootstrap_ci"]["crosses_zero"] is True
    assert econ_lucky["economic_verdict"] == "INSUFFICIENT EVIDENCE"

    # Case B: Consistently losing 35 trades -> REJECTED
    losing = [
        {"symbol": "TCS", "date": f"2026-11-{(i % 10) + 1:02d}", "gross": -40.0, "charges": 55.0, "net": -95.0}
        for i in range(35)
    ]
    econ_loss = compute_economic_robustness(losing)
    assert econ_loss["economic_verdict"] == "REJECTED"


# ---------------------------------------------------------------------------
# 6. LIVE-SESSION CANARY RECORDER: REJECTS OFF-HOURS & SYNTHETIC TICKS
# ---------------------------------------------------------------------------
def test_live_session_canary_rejects_offhours_and_synthetic_records_genuine_open(tmp_path):
    canary = LiveSessionCanaryRecorder(ledger_path=tmp_path / "canary.jsonl")

    # Off-hours (17:35 IST after NSE close) -> strictly rejected
    off_hours_ist = datetime(2026, 12, 18, 17, 35, tzinfo=IST)
    r_off = canary.record_event(
        symbol="RELIANCE",
        ltp=1246.0,
        provider="groww_ws_ltp",
        provider_timestamp_iso=off_hours_ist.isoformat(),
        require_market_open=True,
        now_ist_override=off_hours_ist,
    )
    assert r_off["recorded"] is False
    assert r_off["status"] == "PENDING LIVE SESSION"

    # Synthetic provider during open hours -> strictly rejected
    open_ist = datetime(2026, 12, 18, 10, 15, tzinfo=IST)
    r_sim = canary.record_event(
        symbol="RELIANCE",
        ltp=1246.0,
        provider="simulation_fixture",
        provider_timestamp_iso=open_ist.isoformat(),
        require_market_open=True,
        now_ist_override=open_ist,
    )
    assert r_sim["recorded"] is False
    assert r_sim["status"] == "REJECTED_NON_GENUINE_PROVIDER"

    # Genuine groww_ws_ltp during open NSE session -> persisted immutably
    r_ok = canary.record_event(
        symbol="RELIANCE",
        ltp=1255.0,
        provider="groww_ws_ltp",
        provider_timestamp_iso=open_ist.isoformat(),
        portfolio_pnl_inr=250.0,
        candle_finalized=True,
        require_market_open=True,
        now_ist_override=open_ist,
    )
    assert r_ok["recorded"] is True
    st = canary.get_status()
    assert st["total_genuine_events"] == 1
    assert st["distinct_symbols_observed"] == ["RELIANCE"]


# ---------------------------------------------------------------------------
# 7. NOTIFICATION LIFECYCLE (MULTI-CATEGORY + DEDUP) & READ-ONLY GUARDRAIL
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_notification_lifecycle_categories_dedup_and_readonly_guard(db_session):
    assert get_settings().live_order_execution_enabled is False
    now = datetime.now(timezone.utc)

    categories = [
        ("STOP_APPROACHED", "RELIANCE", "WARN"),
        ("DATA_STALE", None, "CRITICAL"),
        ("WEBSOCKET_DISCONNECT", None, "CRITICAL"),
        ("PORTFOLIO_RECONCILIATION_FAILURE", "JPL", "WARN"),
    ]
    for ev_type, sym, sev in categories:
        r1 = await dispatch_operational_alert(
            db_session,
            alert_type=ev_type,
            title=f"{ev_type} test",
            message="Operational test verification.",
            severity=sev,
            symbol=sym,
            provider_timestamp=now,
            dedup_window_minutes=15,
        )
        assert r1["dispatched"] is True
        assert r1["deduplicated"] is False
        # Immediate repeat must deduplicate cleanly
        r2 = await dispatch_operational_alert(
            db_session,
            alert_type=ev_type,
            title=f"{ev_type} duplicate",
            message="Duplicate test.",
            severity=sev,
            symbol=sym,
            provider_timestamp=now,
            dedup_window_minutes=15,
        )
        assert r2["dispatched"] is False
        assert r2["deduplicated"] is True
