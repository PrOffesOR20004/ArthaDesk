"""ArthaDesk v0.7.2 Comprehensive Reliability, Integrity & Hardening Test Suite (Section 14).

Covers:
1. Canonical Instrument Identity (JPL != JIOFIN != RELIANCE) & unmapped holding honest fallback.
2. Authoritative Data Freshness Policy (closed session NEVER FRESH_LIVE).
3. Canonical Coverage Hierarchy separating PROVIDER_NO_LTP_RETURNED vs MAPPING_ISSUE.
4. Daily Plan NSE Trading Calendar (skips weekends & holidays) & unconfigured source disclosures.
5. Market Replay exact session-date agreement + Future-Mutation & Future-Deletion Zero Look-Ahead proofs.
6. ML 10-State Separated Governance, Zero-F1 Majority-Class Warning & Severe PSI DRIFT_BLOCKED.
7. Portfolio-Constrained Backtesting (cash/max-open/no-duplicate constraints) & Strategy Loss Diagnosis.
8. Paper Forward Separated Counters (simulator trades NEVER counted as genuine forward outcomes).
9. Notifications 6-State Lifecycle (EVENT_CREATED / CHANNEL_NOT_CONFIGURED / DEDUP / RECOVERY).
10. Permanent Read-Only Groww Safety (LIVE_ORDER_EXECUTION_ENABLED=false).
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import IST, get_settings
from app.database import Base
from app.models.tables import (
    ActualGrowwHolding,
    InstrumentMaster,
    MLForwardPrediction,
    MLModelArtifact,
    MarketObservation,
    OHLCVCandle,
    PaperTrade,
)
from app.providers.groww.client import GrowwAPIClient, ProviderError
from app.quant.ml.features import ENTRY_FEATURE_NAMES
from app.quant.ml.registry import evaluate_model_registry_entry
from app.services.backtest_service import diagnose_strategy_losses, run_portfolio_constrained_backtest
from app.services.coverage_service import (
    build_canonical_coverage_snapshot,
    classify_data_freshness,
    resolve_canonical_instrument,
)
from app.services.daily_ops import dispatch_operational_alert, get_notification_delivery_status
from app.services.daily_plan_service import (
    UNCONFIGURED_SOURCE_TEXT,
    _next_trading_day,
    build_comprehensive_daily_plan,
)
from app.services.economic_validation import get_economic_validation_dashboard
from app.services.replay_service import create_replay_session, evaluate_replay_frame


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _seed_two_day_candles(db, inst_id: int, day1: date, day2: date, source: str = "groww_historical_candles"):
    """Insert 30 deterministic 5m continuous-session bars on day1 and 30 bars on day2."""
    for d_idx, d in enumerate((day1, day2)):
        base_px = 1000.0 + d_idx * 50.0
        start_ist = datetime(d.year, d.month, d.day, 9, 15, tzinfo=IST)
        for i in range(30):
            ts_ist = start_ist + timedelta(minutes=5 * i)
            o = base_px + i * 1.5
            h = o + 3.0
            l = o - 1.0
            c = o + 2.0
            db.add(
                OHLCVCandle(
                    instrument_id=inst_id,
                    interval="5m",
                    session_date=d,
                    timestamp=ts_ist.astimezone(timezone.utc),
                    open=Decimal(f"{o:.2f}"),
                    high=Decimal(f"{h:.2f}"),
                    low=Decimal(f"{l:.2f}"),
                    close=Decimal(f"{c:.2f}"),
                    volume=10000 + i * 500,
                    volume_source="provider_direct",
                    source=source,
                    data_classification="HISTORICAL",
                    quality_status="VALID",
                    is_complete=True,
                )
            )
    db.commit()


def test_canonical_instrument_mapping_jpl_distinct_and_unmapped_holding_fallback(db_session):
    db = db_session
    jpl = InstrumentMaster(
        exchange="NSE", segment="CASH", trading_symbol="JPL", groww_symbol="NSE-JPL",
        company_name="Jio Platforms Limited", isin="INE0BJO01010", exchange_token="766830",
        instrument_type="EQ", is_active=True, is_index=False,
    )
    jiofin = InstrumentMaster(
        exchange="NSE", segment="CASH", trading_symbol="JIOFIN", groww_symbol="NSE-JIOFIN",
        company_name="Jio Financial Services Limited", isin="INE758E01017", exchange_token="18143",
        instrument_type="EQ", is_active=True, is_index=False,
    )
    db.add_all([jpl, jiofin])
    db.add(
        ActualGrowwHolding(
            trading_symbol="UNMAPPEDCORP", exchange="NSE", isin="INE999Z01099",
            quantity=10, average_price=Decimal("500.00"),
        )
    )
    db.commit()

    r_jpl = resolve_canonical_instrument(db, "JPL")
    r_jiofin = resolve_canonical_instrument(db, "JIOFIN")
    r_unmapped = resolve_canonical_instrument(db, "UNMAPPEDCORP")

    assert r_jpl["mapping_status"] == "VERIFIED"
    assert r_jiofin["mapping_status"] == "VERIFIED"
    assert r_jpl["canonical_identity"]["isin"] != r_jiofin["canonical_identity"]["isin"]
    assert r_jpl["canonical_identity"]["exchange_token"] != r_jiofin["canonical_identity"]["exchange_token"]

    assert r_unmapped["found"] is True
    assert r_unmapped["mapping_status"] == "HOLDING_UNMAPPED"
    assert r_unmapped["instrument"] is None
    assert "HOLDING FOUND — VERIFIED MARKET INSTRUMENT MAPPING UNAVAILABLE" in r_unmapped["unavailable_banner"]


def test_data_freshness_policy_never_labels_closed_session_fresh_live():
    now = datetime(2026, 12, 18, 16, 30, tzinfo=timezone.utc)  # 22:00 IST (Market Closed)
    ts_close = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)  # 15:30 IST close
    ts_old = now - timedelta(days=10)

    # Market closed -> LAST_SESSION_CLOSE (NEVER FRESH_LIVE!)
    assert classify_data_freshness(ts_close, mode="GROWW_LIVE", market_is_open=False, now=now) == "LAST_SESSION_CLOSE"
    assert classify_data_freshness(ts_old, mode="GROWW_LIVE", market_is_open=False, now=now) == "STALE"
    assert classify_data_freshness(None, mode="GROWW_LIVE", market_is_open=False, now=now) == "UNAVAILABLE"

    # Market open -> FRESH_LIVE / DELAYED / STALE strictly by age
    ts_live = now - timedelta(seconds=15)
    ts_delayed = now - timedelta(seconds=300)
    assert classify_data_freshness(ts_live, mode="GROWW_LIVE", market_is_open=True, now=now) == "FRESH_LIVE"
    assert classify_data_freshness(ts_delayed, mode="GROWW_LIVE", market_is_open=True, now=now) == "DELAYED"
    assert classify_data_freshness(ts_live, mode="DEMO_FEED", market_is_open=True, now=now) == "DELAYED"


def test_canonical_coverage_separates_no_ltp_from_mapping_failures(db_session):
    db = db_session
    ok_with_ltp = InstrumentMaster(
        exchange="NSE", segment="CASH", trading_symbol="RELIANCE", groww_symbol="NSE-RELIANCE",
        company_name="Reliance Industries Limited", isin="INE002A01018", exchange_token="2885",
        instrument_type="EQ", is_active=True, is_index=False, sector="Energy",
    )
    ok_no_ltp = InstrumentMaster(
        exchange="NSE", segment="CASH", trading_symbol="SMALLCAPCO", groww_symbol="NSE-SMALLCAPCO",
        company_name="Smallcap Engineering Limited", isin="INE111A01011", exchange_token="99999",
        instrument_type="EQ", is_active=True, is_index=False,
    )
    bad_mapping = InstrumentMaster(
        exchange="NSE", segment="CASH", trading_symbol="TATAMOTORS", groww_symbol="NSE-TATAMOTORS",
        company_name="Tata Motors Ltd", isin=None, exchange_token=None,
        instrument_type="EQ", is_active=True, is_index=False,
    )
    db.add_all([ok_with_ltp, ok_no_ltp, bad_mapping])
    db.flush()
    db.add(
        MarketObservation(
            instrument_id=ok_with_ltp.id,
            ltp=Decimal("1246.00"),
            volume=5000000,
            source="groww_rest_quote",
            data_classification="LIVE",
            quality_status="VALID",
            provider_timestamp=datetime.now(timezone.utc) - timedelta(hours=3),
            received_at=datetime.now(timezone.utc) - timedelta(hours=3),
        )
    )
    db.commit()

    snap = build_canonical_coverage_snapshot(db, mode="GROWW_LIVE", include_items=True)
    assert snap["coverage_hierarchy"]["tier_2_eligible_nse_cash_eq"] == 2
    assert snap["coverage_hierarchy"]["tier_3_ltp_covered"] == 1
    assert snap["exclusions_reconciliation"]["provider_no_ltp_returned_count"] == 1
    assert snap["exclusions_reconciliation"]["verified_mapping_failures_count"] == 1
    assert snap["availability_categories"]["DATA_UNAVAILABLE"] == 1
    assert snap["availability_categories"]["MAPPING_ISSUE"] == 1


def test_daily_plan_calendar_and_unconfigured_sources(db_session):
    # Friday 2026-12-18 -> Next trading day skips Sat/Sun to Monday 2026-12-21
    assert _next_trading_day(date(2026, 12, 18)) == date(2026, 12, 21)
    # Thursday 2026-12-24 -> skips Christmas 2026-12-25 + weekend to Monday 2026-12-28
    assert _next_trading_day(date(2026, 12, 24)) == date(2026, 12, 28)

    dp = build_comprehensive_daily_plan(db_session, mode="GROWW_LIVE")
    vix = next(i for i in dp["market_overview_items"] if i["key"] == "INDIA_VIX")
    gift = next(i for i in dp["market_overview_items"] if i["key"] == "GIFT_NIFTY")
    assert vix["summary"] == UNCONFIGURED_SOURCE_TEXT
    assert gift["summary"] == UNCONFIGURED_SOURCE_TEXT


def test_market_replay_session_date_agreement_and_zero_lookahead_mutation(db_session):
    db = db_session
    inst = InstrumentMaster(
        exchange="NSE", segment="CASH", trading_symbol="RELIANCE", groww_symbol="NSE-RELIANCE",
        company_name="Reliance Industries Limited", isin="INE002A01018", exchange_token="2885",
        instrument_type="EQ", is_active=True, is_index=False,
    )
    db.add(inst)
    db.flush()
    day1, day2 = date(2026, 12, 17), date(2026, 12, 18)
    _seed_two_day_candles(db, inst.id, day1, day2)

    created = create_replay_session(db, "RELIANCE", day2, interval="5m")
    assert "error" not in created
    assert created["session_date"] == "2026-12-18"
    assert created["total_bars"] == 30

    f0 = evaluate_replay_frame(db, created["session_id"], cursor_index=0)
    assert f0["session_date_verified"] is True
    assert f0["cursor_date_ist"] == "2026-12-18"
    assert f0["current_timestamp"].startswith("2026-12-18T09:15:00")
    assert all(c["timestamp"].startswith("2026-12-18") for c in f0["visible_candles"])

    # Capture frame at bar 10 BEFORE mutating future bars 11..29
    f10_before = evaluate_replay_frame(db, created["session_id"], cursor_index=10)

    # Mutate ALL future bars (11..29) violently!
    future_rows = (
        db.query(OHLCVCandle)
        .filter(OHLCVCandle.instrument_id == inst.id, OHLCVCandle.session_date == day2)
        .order_by(OHLCVCandle.timestamp.asc())
        .all()
    )[11:]
    for r in future_rows:
        r.open = Decimal("9999.00")
        r.high = Decimal("10500.00")
        r.low = Decimal("100.00")
        r.close = Decimal("5000.00")
        r.volume = 99999999
    db.commit()

    f10_after_mutation = evaluate_replay_frame(db, created["session_id"], cursor_index=10)
    assert f10_after_mutation["visible_candles"] == f10_before["visible_candles"]
    assert f10_after_mutation["opening_range"] == f10_before["opening_range"]
    assert f10_after_mutation["regime"] == f10_before["regime"]
    assert f10_after_mutation["selected_strategy"] == f10_before["selected_strategy"]

    # Delete future bars completely -> frame 10 must STILL match bit-for-bit
    for r in future_rows:
        db.delete(r)
    db.commit()
    f10_after_delete = evaluate_replay_frame(db, created["session_id"], cursor_index=10)
    assert f10_after_delete["visible_candles"] == f10_before["visible_candles"]
    assert f10_after_delete["selected_strategy"] == f10_before["selected_strategy"]


def test_ml_registry_10_state_drift_blocked_and_majority_class_warning():
    m = MLModelArtifact(
        id=99,
        model_version="groww_entry_long_xgboost_test",
        task_type="ENTRY_LONG",
        model_family="xgboost",
        interval="5m",
        horizon_bars=6,
        artifact_path="nonexistent_for_unit_test.joblib",
        is_active=True,
        feature_names=list(ENTRY_FEATURE_NAMES),
        dataset_summary={"data_source": "groww_historical_candles", "symbols": ["RELIANCE"], "oos_pos_rate": 0.092},
        oos_metrics={
            "roc_auc": 0.651, "pr_auc": 0.17, "accuracy": 0.908, "f1": 0.0, "precision": 0.0, "recall": 0.0,
            "calibrated_brier_score": 0.101, "naive_base_rate_brier": 0.105, "brier_skill_score": 0.038,
        },
        drift_report={"max_psi": 0.3696},
        trained_at=datetime.now(timezone.utc),
    )
    entry = evaluate_model_registry_entry(m)
    assert entry["drift_status"] == "DRIFT_BLOCKED"
    assert "DRIFT_BLOCKED" in entry["lifecycle_statuses"]
    assert "ECONOMICALLY_UNAPPROVED" in entry["lifecycle_statuses"]
    assert entry["live_approval_allowed"] is False
    assert entry["majority_class_warning"] is not None
    assert "ZERO F1" in entry["majority_class_warning"]


def test_portfolio_constrained_backtest_and_loss_diagnosis(db_session):
    db = db_session
    inst = InstrumentMaster(
        exchange="NSE", segment="CASH", trading_symbol="RELIANCE", groww_symbol="NSE-RELIANCE",
        company_name="Reliance Industries Limited", isin="INE002A01018", exchange_token="2885",
        instrument_type="EQ", is_active=True, is_index=False, sector="Energy",
    )
    db.add(inst)
    db.flush()
    _seed_two_day_candles(db, inst.id, date(2026, 12, 17), date(2026, 12, 18))

    res = run_portfolio_constrained_backtest(
        db,
        name="v072_constrained_test",
        strategy_codes=["orb_breakout_v1"],
        symbols=["RELIANCE"],
        start_date=date(2026, 12, 17),
        end_date=date(2026, 12, 18),
        starting_capital=Decimal("100000.00"),
        max_open_positions=2,
        max_concentration_pct=25.0,
    )
    assert res["governance_status"] == "RESEARCH ONLY"
    assert res["portfolio_summary"]["starting_capital"] == 100000.0
    assert "primary_loss_drivers" in res["loss_diagnosis"]

    diag = diagnose_strategy_losses(
        [
            {"gross_pnl": 100.0, "charges": 150.0, "net_pnl": -50.0, "regime": "SIDEWAYS", "exit_reason": "STOP_LOSS", "holding_minutes": 15.0},
            {"gross_pnl": -20.0, "charges": 120.0, "net_pnl": -140.0, "regime": "SIDEWAYS", "exit_reason": "STOP_LOSS", "holding_minutes": 10.0},
        ]
    )
    assert diag["net_pnl"] == -190.0
    assert any("COST_AND_SLIPPAGE_DRAG" in d for d in diag["primary_loss_drivers"])


def test_forward_validation_separates_simulator_trades_from_genuine_outcomes(db_session):
    db = db_session
    # Add 3 simulator trades — MUST NEVER count as genuine forward validation outcomes!
    for i in range(3):
        db.add(
            PaperTrade(
                account_id=1, order_id=i + 1, trading_symbol="RELIANCE", exchange="NSE", product="INTRADAY",
                side="SELL", quantity=5, execution_price=Decimal("1250.00"), gross_pnl=Decimal("50.00"),
                charges=Decimal("15.00"), slippage_cost=Decimal("0.00"), net_pnl=Decimal("35.00"),
                executed_at=datetime.now(timezone.utc),
            )
        )
    db.commit()

    dash = get_economic_validation_dashboard(db)
    sep = dash["forward_programme"]["separated_counters"]
    assert sep["simulator_trades"] == 3
    assert sep["genuine_forward_outcomes_completed"] == 0
    assert sep["genuine_sessions_completed"] == 0
    assert dash["forward_programme"]["programme_status"] == "INSUFFICIENT EVIDENCE"


def test_notifications_6_state_lifecycle_dedup_and_recovery(db_session, monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)

    r1 = asyncio.run(
        dispatch_operational_alert(
            db_session,
            alert_type="CONCENTRATION_BREACH",
            title="JPL exceeds 25% limit",
            message="JPL weight is 59.72%.",
            severity="WARN",
            symbol="JPL",
        )
    )
    assert r1["dispatched"] is True
    assert r1["in_app_status"] == "EVENT_CREATED"
    assert r1["telegram_status"] == "CHANNEL_NOT_CONFIGURED"
    assert "EVENT_CREATED" in r1["delivery_lifecycle"]
    assert "CHANNEL_NOT_CONFIGURED" in r1["delivery_lifecycle"]

    # Immediate duplicate suppressed by cooldown
    r2 = asyncio.run(
        dispatch_operational_alert(
            db_session,
            alert_type="CONCENTRATION_BREACH",
            title="JPL exceeds 25% limit",
            message="Duplicate alert.",
            severity="WARN",
            symbol="JPL",
        )
    )
    assert r2["dispatched"] is False
    assert r2["deduplicated"] is True

    # Recovery alert bypasses cooldown cleanly
    r3 = asyncio.run(
        dispatch_operational_alert(
            db_session,
            alert_type="CONCENTRATION_BREACH",
            title="JPL concentration recovered",
            message="JPL back under 25%.",
            severity="INFO",
            symbol="JPL",
            is_recovery=True,
        )
    )
    assert r3["dispatched"] is True
    assert r3["is_recovery"] is True

    st = get_notification_delivery_status(db_session)
    assert st["channels"]["telegram_webhook"]["status"] == "CHANNEL_NOT_CONFIGURED"
    assert st["delivery_counts"]["event_created_in_app"] == 2
    assert st["delivery_counts"]["telegram_delivered"] == 0


def test_permanent_read_only_groww_enforcement():
    assert get_settings().live_order_execution_enabled is False
    client = GrowwAPIClient()
    with pytest.raises(ProviderError):
        client._assert_read_only_http_request("POST", "/v1/order/create")
    with pytest.raises(ProviderError):
        client._assert_read_only_http_request("POST", "/v1/order/modify")
    with pytest.raises(ProviderError):
        client._assert_read_only_http_request("POST", "/v1/order/cancel")
