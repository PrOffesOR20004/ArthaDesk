"""Comprehensive v0.6.0 Quantitative, ML, Position Protection, Provider Audit & Replay Tests."""

from __future__ import annotations

import copy
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import IST
from app.database import Base
from app.models.tables import InstrumentMaster, OHLCVCandle
from app.providers.base import NormalizedCandle
from app.providers.verifier import verify_provider_candles
from app.quant.data_quality import CandleBar, filter_continuous_session_bars, get_market_phase, get_pre_open_subphase
from app.quant.ml.features import ENTRY_FEATURE_NAMES, EXIT_FEATURE_NAMES, extract_entry_features_series
from app.quant.ml.inference import evaluate_pending_forward_predictions, log_forward_prediction, predict_calibrated
from app.quant.ml.labels import generate_entry_dataset, generate_exit_reversal_dataset
from app.quant.ml.trainer import train_and_validate_task
from app.quant.position_intel import evaluate_single_position_protection
from app.quant.premarket import PreOpenAuctionSnapshot, evaluate_pre_open_candidate
from app.quant.siemens_case_study import run_point_in_time_case_study
from app.quant.strategies.intraday_suite import (
    INTRADAY_STRATEGY_REGISTRY,
    check_indian_short_eligibility,
    evaluate_any_intraday_strategy,
)
from app.quant.trailing_exit import TrailingExitState, step_trailing_exit
from app.services.paper_trading import place_paper_order, square_off_intraday_paper_positions


def _ist(y: int, m: int, d: int, hh: int, mm: int) -> datetime:
    return datetime(y, m, d, hh, mm, tzinfo=IST)


def _synth_multi_day_bars(days: list[date], base_px: float = 1000.0) -> list[CandleBar]:
    bars: list[CandleBar] = []
    px = base_px
    for d_idx, s_date in enumerate(days):
        t = _ist(s_date.year, s_date.month, s_date.day, 9, 15)
        # Create alternating trending / reversal sessions so both classes (0 & 1) occur naturally
        for b_idx in range(36):
            wave = 14.0 if ((d_idx + b_idx // 6) % 2 == 0) else -13.0
            o = px
            c = max(50.0, px + wave)
            h = max(o, c) + 5.0
            l = min(o, c) - 4.5
            vol = 12000 + (b_idx % 5) * 4000
            bars.append(
                CandleBar(
                    timestamp=t.astimezone(timezone.utc),
                    open=round(o, 2),
                    high=round(h, 2),
                    low=round(l, 2),
                    close=round(c, 2),
                    volume=vol,
                    interval="5m",
                    is_complete=True,
                    volume_source="provider_actual",
                    source="yahoo_finance_demo_candle",
                )
            )
            px = c
            t += timedelta(minutes=5)
    return bars


@pytest.fixture
def mem_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# =============================================================================
# 1. PROVIDER VERIFICATION SERVICE (PART 3)
# =============================================================================


def test_provider_verifier_detects_duplicates_gaps_jumps_invalid_ohlc_and_stale():
    t0 = _ist(2026, 12, 16, 9, 15).astimezone(timezone.utc)
    raw = [
        NormalizedCandle(exchange="NSE", trading_symbol="SIEMENS", interval="5m", timestamp=t0, open=Decimal("5000"), high=Decimal("5020"), low=Decimal("4990"), close=Decimal("5010"), volume=1000, source="yahoo"),
        NormalizedCandle(exchange="NSE", trading_symbol="SIEMENS", interval="5m", timestamp=t0, open=Decimal("5000"), high=Decimal("5020"), low=Decimal("4990"), close=Decimal("5010"), volume=1000, source="yahoo"),  # Duplicate
        NormalizedCandle(exchange="NSE", trading_symbol="SIEMENS", interval="5m", timestamp=t0 + timedelta(minutes=25), open=Decimal("5010"), high=Decimal("5700"), low=Decimal("5005"), close=Decimal("5680"), volume=0, source="yahoo"),  # Gap + >10% jump + zero vol
        NormalizedCandle(exchange="NSE", trading_symbol="SIEMENS", interval="5m", timestamp=t0 + timedelta(minutes=20), open=Decimal("5100"), high=Decimal("5050"), low=Decimal("5090"), close=Decimal("5080"), volume=500, source="yahoo"),  # Out-of-order + invalid OHLC
    ]
    rep = verify_provider_candles(
        raw,
        provider="yahoo_finance_demo_candle",
        symbol="SIEMENS",
        interval="5m",
        check_staleness=True,
        now=t0 + timedelta(hours=3),
    )
    assert rep.status == "INVALID"
    assert rep.duplicate_candles == 1
    assert rep.out_of_order_candles == 1
    assert rep.invalid_ohlc_candles == 1
    assert rep.missing_interval_gaps >= 2
    assert rep.abnormal_price_jumps >= 1
    assert rep.missing_or_zero_volume_candles == 1
    assert rep.is_stale is True


# =============================================================================
# 2. PRE-OPEN SUBPHASES, CONTINUOUS CANDLES & 20-STRATEGY SUITE (PARTS 4-5)
# =============================================================================


def test_preopen_subphases_continuous_guard_and_20_strategy_sebi_rules():
    assert get_pre_open_subphase(_ist(2026, 12, 18, 9, 2))["subphase"] == "PRE_OPEN_ORDER_COLLECTION"
    assert get_pre_open_subphase(_ist(2026, 12, 18, 9, 7))["random_close_risk"] is True
    assert get_pre_open_subphase(_ist(2026, 12, 18, 9, 11))["subphase"] == "PRE_OPEN_PRICE_DISCOVERY"
    assert get_pre_open_subphase(_ist(2026, 12, 18, 9, 13))["subphase"] == "PRE_OPEN_TRANSITION"
    assert get_market_phase(_ist(2026, 12, 18, 0, 5))["phase"] == "CLOSED_OVERNIGHT"

    # Pre-open (<09:15) and post-close (>=15:30) strictly stripped
    bars = [
        CandleBar(timestamp=_ist(2026, 12, 18, 9, 5).astimezone(timezone.utc), open=100, high=102, low=99, close=101, volume=500),
        CandleBar(timestamp=_ist(2026, 12, 18, 9, 15).astimezone(timezone.utc), open=101, high=103, low=100, close=102, volume=5000),
        CandleBar(timestamp=_ist(2026, 12, 18, 15, 30).astimezone(timezone.utc), open=102, high=103, low=101, close=102, volume=100),
    ]
    cleaned, dropped = filter_continuous_session_bars(bars)
    assert len(cleaned) == 1 and dropped["pre_open_excluded"] == 1 and dropped["post_close_excluded"] == 1

    # Gap-up > 3.5% MUST NOT be automatic BUY
    gap_up_hi = evaluate_pre_open_candidate(PreOpenAuctionSnapshot(symbol="SIEMENS", iep=5250.0, ieq=10000, prev_adjusted_close=5000.0))
    assert gap_up_hi["bucket"] == "AVOID / WAIT"

    # Registry has 10 Long + 10 Dedicated Short strategies
    longs = [k for k, v in INTRADAY_STRATEGY_REGISTRY.items() if v["side"] == "LONG"]
    shorts = [k for k, v in INTRADAY_STRATEGY_REGISTRY.items() if v["side"] == "SHORT"]
    assert len(longs) == 10 and len(shorts) == 10

    # SEBI Short rules: overnight DELIVERY short & upper-circuit squeeze blocked
    assert check_indian_short_eligibility(symbol="SIEMENS", product="DELIVERY")["eligible_for_paper_short"] is False
    assert check_indian_short_eligibility(symbol="SIEMENS", ltp=5490.0, upper_circuit=5500.0)["eligible_for_paper_short"] is False


# =============================================================================
# 3. ZERO LOOK-AHEAD PROOF FOR ML FEATURE ENGINEERING (PART 6C)
# =============================================================================


def test_ml_features_strictly_zero_lookahead():
    days = [date(2026, 12, 14), date(2026, 12, 15), date(2026, 12, 16)]
    bars_orig = _synth_multi_day_bars(days)
    bars_mut = copy.deepcopy(bars_orig)

    # Wildly mutate every candle AFTER index 50
    pivot = 50
    for k in range(pivot + 1, len(bars_mut)):
        bars_mut[k].open *= 3.0
        bars_mut[k].high *= 4.0
        bars_mut[k].low *= 0.2
        bars_mut[k].close *= 2.5
        bars_mut[k].volume = (bars_mut[k].volume or 1000) * 50

    f_orig = extract_entry_features_series(bars_orig)
    f_mut = extract_entry_features_series(bars_mut)

    assert f_orig[pivot] is not None and f_mut[pivot] is not None
    for name in ENTRY_FEATURE_NAMES:
        assert f_orig[pivot][name] == f_mut[pivot][name], f"Look-ahead leak detected in feature {name}!"


# =============================================================================
# 4. REAL ML TRAINING (LR, XGBOOST, LIGHTGBM, RF), CALIBRATION & DRIFT (PARTS 6 & 12)
# =============================================================================


def test_ml_training_calibration_walkforward_and_inference(mem_db, tmp_path):
    inst = InstrumentMaster(
        exchange="NSE",
        segment="CASH",
        trading_symbol="SIEMENS",
        groww_symbol="NSE-SIEMENS",
        company_name="Siemens Ltd",
        sector="Infrastructure",
        is_active=True,
    )
    mem_db.add(inst)
    mem_db.flush()

    # Seed 10 chronological trading days (360 genuine-structure 5m bars)
    days = [
        date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3), date(2026, 12, 4),
        date(2026, 12, 7), date(2026, 12, 8), date(2026, 12, 9), date(2026, 12, 10),
        date(2026, 12, 11), date(2026, 12, 14),
    ]
    bars = _synth_multi_day_bars(days, base_px=5000.0)
    for b in bars:
        mem_db.add(
            OHLCVCandle(
                instrument_id=inst.id,
                interval="5m",
                timestamp=b.timestamp,
                session_date=b.timestamp.astimezone(IST).date(),
                open=Decimal(str(b.open)),
                high=Decimal(str(b.high)),
                low=Decimal(str(b.low)),
                close=Decimal(str(b.close)),
                volume=b.volume,
                volume_source="provider_actual",
                source="yahoo_finance_demo_candle",
                data_classification="DEMO",
                is_complete=True,
            )
        )
    mem_db.commit()

    # Train all 4 model families for ENTRY_LONG + EXIT_REVERSAL
    res_long = train_and_validate_task(
        mem_db,
        task_type="ENTRY_LONG",
        symbols=["SIEMENS"],
        interval="5m",
        horizon_bars=4,
        persist_artifacts=True,
        artifacts_dir=tmp_path,
    )
    assert len(res_long["models"]) == 4
    families_trained = {m["model_family"] for m in res_long["models"]}
    assert families_trained == {"logistic_regression", "xgboost", "lightgbm", "random_forest"}
    for m in res_long["models"]:
        assert m["calibration_method"] in ("platt", "isotonic")
        assert m["approval_status"] in ("OUT-OF-SAMPLE VALIDATED", "INSUFFICIENT EVIDENCE", "MODEL NOT VALIDATED")
        assert "oos_reliability_bins" in m["calibration_report"]
        assert "max_psi" in m["drift_report"]

    res_exit = train_and_validate_task(
        mem_db,
        task_type="EXIT_REVERSAL",
        symbols=["SIEMENS"],
        interval="5m",
        horizon_bars=4,
        families=["logistic_regression", "xgboost"],
        persist_artifacts=True,
        artifacts_dir=tmp_path,
    )
    assert len(res_exit["models"]) == 2

    # Run calibrated inference & immutable forward prediction logging
    f_series = extract_entry_features_series(bars)
    pred = predict_calibrated(mem_db, task_type="ENTRY_LONG", features=f_series[100])
    assert pred["available"] is True
    assert 0.0 <= pred["calibrated_probability"] <= 1.0

    fwd = log_forward_prediction(
        mem_db,
        model_version=pred["model_version"],
        task_type="ENTRY_LONG",
        symbol="SIEMENS",
        exchange="NSE",
        data_mode="DEMO_FEED",
        observation_timestamp=bars[100].timestamp,
        features_snapshot=f_series[100],
        strategy_code="ml_calibrated",
        raw_probability=pred["raw_probability"],
        calibrated_probability=pred["calibrated_probability"],
        uncertainty_note=pred.get("uncertainty_warning"),
        proposed_action="BUY_OPEN_LONG",
        entry_price=bars[100].close,
        stop_loss=bars[100].close - 10.0,
        target_price=bars[100].close + 15.0,
        horizon_minutes=20,
    )
    orig_prob = fwd.calibrated_probability
    eval_perf = evaluate_pending_forward_predictions(mem_db)
    assert eval_perf["evaluated_now"] == 1
    assert eval_perf["completed_count"] == 1
    mem_db.refresh(fwd)
    assert fwd.calibrated_probability == orig_prob  # Original prediction immutable!
    assert fwd.outcome_status != "PENDING"

    # Point-in-time SIEMENS historical case study replay
    case = run_point_in_time_case_study(mem_db, symbol="SIEMENS", interval="5m", side="LONG", quantity=5)
    assert case["available"] is True
    assert case["replay_classification"] == "COMPARABLE_HISTORICAL_POINT_IN_TIME_REPLAY"
    assert "user-reported" in case["honesty_disclosure"].lower()
    assert case["summary"]["total_bars_replayed"] >= 10


# =============================================================================
# 5. POSITION PROTECTION ENGINE, MONOTONIC TRAILING & 4 PAPER ACTIONS (PART 7)
# =============================================================================


def test_position_protection_monotonic_trailing_and_paper_squareoff(mem_db):
    days = [date(2026, 12, 16)]
    bars = _synth_multi_day_bars(days, base_px=5000.0)

    # Position in profit with high calibrated ML reversal risk -> BOOK 25% or EXIT FULL POSITION
    prot = evaluate_single_position_protection(
        symbol="SIEMENS",
        side="LONG",
        product="INTRADAY",
        quantity=5,
        entry_price=Decimal("5000.00"),
        current_price=Decimal("5030.00"),
        stop_loss=Decimal("4975.00"),
        target_price=Decimal("5075.00"),
        bars=bars[:10],
        highest_since_entry=5060.0,
        lowest_since_entry=4995.0,
        ist_hhmm="10:30",
        ml_exit_pred={"available": True, "calibrated_probability": 0.72, "approval_status": "OUT-OF-SAMPLE VALIDATED"},
    )
    assert prot["recommended_action"] in ("EXIT FULL POSITION", "BOOK 50%", "BOOK 25%")
    assert Decimal(prot["trailing_stop"]) >= Decimal("4975.00")  # Never widens!
    assert Decimal(prot["estimated_charges"]) > Decimal("0.00")

    # Paper trading 4-action semantics & SEBI overnight short rejection
    rej = place_paper_order(mem_db, "SIEMENS", "SELL", "MARKET", 5, Decimal("5000"), product="DELIVERY")
    assert rej["status"] == "REJECTED" and rej["order_action"] == "OPEN_SHORT"

    o_short = place_paper_order(mem_db, "SIEMENS", "SELL", "MARKET", 5, Decimal("5000"), product="INTRADAY")
    assert o_short["status"] == "FILLED" and o_short["order_action"] == "OPEN_SHORT"

    sq = square_off_intraday_paper_positions(mem_db, mode="DEMO_FEED", only_shorts=True)
    assert sq["squared_off_count"] == 1 and sq["closed"][0]["action"] == "BUY_TO_COVER"
