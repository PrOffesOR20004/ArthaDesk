"""ArthaDesk v0.7.5.1 Live-Session Readiness, 7-State Broker Auth, Dynamic Mover Promotion,
10-State Position Intelligence & 8-Symbol Canary Tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.tables import (
    ActualGrowwHolding,
    BrokerConnection,
    InstrumentMaster,
    MarketObservation,
    OHLCVCandle,
)
from app.security import encrypt_secret
from app.services.position_surveillance import (
    PositionSurveillanceEngine,
    SurveillanceInput,
    VALID_SURVEILLANCE_ACTIONS,
    evaluate_single_position_surveillance,
)
from app.services.preopen_readiness import (
    VALID_GROWW_CONNECTION_STATES,
    build_preopen_readiness_checklist,
    classify_groww_connection_state,
    run_read_only_live_canary,
)
from app.services.universe_scanner import UniverseRollingScanner


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        yield db
    finally:
        db.close()


def test_all_seven_groww_connection_states_classified_truthfully(db_session):
    now = datetime(2026, 12, 22, 3, 0, tzinfo=timezone.utc)  # 08:30 IST

    assert classify_groww_connection_state(None, now_utc=now)["state"] == "DISCONNECTED"

    # Expired token (expired at 06:00 IST = 00:30 UTC)
    c_exp = BrokerConnection(
        provider="groww", status="CONNECTED",
        encrypted_access_token=encrypt_secret("tok"),
        token_expires_at=datetime(2026, 12, 22, 0, 30, tzinfo=timezone.utc),
        entitlement_live_data=True,
    )
    assert classify_groww_connection_state(c_exp, now_utc=now)["state"] == "TOKEN EXPIRED"

    # Daily approval required
    c_app = BrokerConnection(provider="groww", status="DAILY_APPROVAL_REQUIRED")
    assert classify_groww_connection_state(c_app, now_utc=now)["state"] == "DAILY APPROVAL REQUIRED"

    # Entitlement missing
    c_ent = BrokerConnection(
        provider="groww", status="CONNECTED",
        encrypted_access_token=encrypt_secret("tok"),
        token_expires_at=now + timedelta(hours=12),
        entitlement_live_data=False,
    )
    assert classify_groww_connection_state(c_ent, now_utc=now)["state"] == "ENTITLEMENT MISSING"

    # Valid token + live entitlement
    c_ok = BrokerConnection(
        provider="groww", status="CONNECTED",
        encrypted_access_token=encrypt_secret("tok"),
        token_expires_at=now + timedelta(hours=12),
        entitlement_live_data=True,
    )
    res_ok = classify_groww_connection_state(c_ok, now_utc=now)
    assert res_ok["state"] == "TOKEN VALID"
    assert res_ok["token_valid"] is True
    assert res_ok["entitlements"]["live_order_execution"] is False

    # Configured unverified & Auth failed
    c_unv = BrokerConnection(provider="groww", status="CONFIGURED_UNVERIFIED", encrypted_api_key=encrypt_secret("k"), encrypted_api_secret=encrypt_secret("s"))
    assert classify_groww_connection_state(c_unv, now_utc=now)["state"] == "CONFIGURED UNVERIFIED"

    c_err = BrokerConnection(provider="groww", status="ERROR", last_error="401 invalid")
    assert classify_groww_connection_state(c_err, now_utc=now)["state"] == "AUTHENTICATION FAILED"
    assert len(VALID_GROWW_CONNECTION_STATES) == 7


@pytest.mark.asyncio
async def test_17_point_preopen_readiness_never_fakes_green_when_fcc_or_groww_down(db_session):
    res = await build_preopen_readiness_checklist(db_session, probe_external=False)
    assert len(res["checks"]) == 17
    assert res["live_order_execution_enabled"] is False
    # With no Groww connection & FCC probe off, overall MUST be RED (never false GREEN!)
    assert res["overall_readiness"] == "RED"
    by_id = {c["id"]: c for c in res["checks"]}
    assert by_id[6]["status"] == "RED"  # Groww token missing
    assert by_id[14]["status"] == "AMBER"  # Remote push honestly AMBER
    assert len(res["morning_startup_sequence"]) == 5


def test_dynamic_stage_c_d_mover_promotion_elevates_emerging_mover_like_belrise(db_session):
    now = datetime.now(timezone.utc)
    inst_hold = InstrumentMaster(exchange="NSE", segment="CASH", trading_symbol="RELIANCE", company_name="Reliance Industries", groww_symbol="NSE-RELIANCE", exchange_token="2885", is_active=True)
    inst_flat = InstrumentMaster(exchange="NSE", segment="CASH", trading_symbol="FLATCO", company_name="Flat Corp", groww_symbol="NSE-FLATCO", exchange_token="1001", is_active=True)
    inst_mover = InstrumentMaster(exchange="NSE", segment="CASH", trading_symbol="BELRISE", company_name="Belrise Industries", groww_symbol="NSE-BELRISE", exchange_token="757102", is_active=True)
    db_session.add_all([inst_hold, inst_flat, inst_mover])
    db_session.flush()

    db_session.add(ActualGrowwHolding(trading_symbol="RELIANCE", exchange="NSE", quantity=9, average_price=Decimal("1301.20")))
    # FLATCO barely moved (+0.1%); BELRISE surged +8.5% in Stage B LTP observations!
    db_session.add_all([
        MarketObservation(instrument_id=inst_flat.id, source="groww_rest_ltp", data_classification="LIVE", quality_status="PARTIAL_LTP_ONLY", ltp=Decimal("100.0"), received_at=now - timedelta(minutes=30)),
        MarketObservation(instrument_id=inst_flat.id, source="groww_rest_ltp", data_classification="LIVE", quality_status="PARTIAL_LTP_ONLY", ltp=Decimal("100.1"), received_at=now),
        MarketObservation(instrument_id=inst_mover.id, source="groww_rest_ltp", data_classification="LIVE", quality_status="PARTIAL_LTP_ONLY", ltp=Decimal("242.0"), received_at=now - timedelta(minutes=30)),
        MarketObservation(instrument_id=inst_mover.id, source="groww_rest_ltp", data_classification="LIVE", quality_status="PARTIAL_LTP_ONLY", ltp=Decimal("262.6"), received_at=now),
    ])
    db_session.commit()

    scanner = UniverseRollingScanner()
    queue, movers = scanner.build_dynamic_promotion_queue(db_session, [inst_hold, inst_flat, inst_mover], max_symbols=2)
    syms = [i.trading_symbol for i in queue]
    assert syms[0] == "RELIANCE"  # Priority 1: actual holding
    assert syms[1] == "BELRISE"   # Priority 3: dynamically promoted +8.5% mover ahead of FLATCO!
    assert movers[0]["symbol"] == "BELRISE"
    assert movers[0]["move_pct"] >= 8.0


def test_ten_state_position_briefing_natural_voice_and_hold_anti_spam():
    assert len(VALID_SURVEILLANCE_ACTIONS) == 8
    now = datetime(2026, 12, 22, 5, 0, tzinfo=timezone.utc)

    # 1. Stop-loss crossed produces 4-part briefing + natural voice (no raw JSON/tool names)
    sl_res = evaluate_single_position_surveillance(
        SurveillanceInput(
            symbol="RELIANCE", exchange="NSE", product="MIS", side="BUY",
            net_quantity=5, average_price=1300.0, current_ltp=1288.0,
            price_source="groww_ws_ltp", price_timestamp=now - timedelta(seconds=5),
            broker_sync_timestamp=now - timedelta(seconds=10),
            broker_connected=True, reconciliation_status="SYNCED",
            stop_loss=1290.0, target_price=1320.0, vwap=1301.0,
            latest_completed_close=1289.0, ist_hhmm="10:30", now_utc=now,
        )
    )
    assert sl_res["suggested_action"] == "URGENT EXIT REVIEW"
    assert sl_res["severity"] == "URGENT"
    assert set(sl_res["briefing"].keys()) == {"what_happened", "why_it_matters", "what_to_monitor_next", "action"}
    assert "{" not in sl_res["spoken_update"] and "tool" not in sl_res["spoken_update"].lower()
    assert sl_res["estimated_charges"] is not None and sl_res["estimated_charges"] > 0

    # 2. VWAP breakdown state -> EXIT REVIEW (WARNING)
    vwap_res = evaluate_single_position_surveillance(
        SurveillanceInput(
            symbol="RELIANCE", exchange="NSE", product="MIS", side="BUY",
            net_quantity=5, average_price=1300.0, current_ltp=1292.0,
            price_source="groww_ws_ltp", price_timestamp=now - timedelta(seconds=5),
            broker_sync_timestamp=now - timedelta(seconds=10),
            broker_connected=True, reconciliation_status="SYNCED",
            stop_loss=1280.0, target_price=1320.0, vwap=1299.0,
            latest_completed_close=1293.0, ist_hhmm="10:35", now_utc=now,
        )
    )
    assert vwap_res["suggested_action"] == "EXIT REVIEW"
    assert vwap_res["severity"] == "WARNING"

    # 3. Unchanged HOLD ticks MUST NOT spam updates
    eng = PositionSurveillanceEngine()
    assert eng.has_material_state_changed("RELIANCE", "HOLD", "2026-12-22T10:30:00+05:30") is True
    assert eng.has_material_state_changed("RELIANCE", "HOLD", "2026-12-22T10:30:00+05:30") is False  # suppressed!
    assert eng.has_material_state_changed("RELIANCE", "HOLD", "2026-12-22T10:31:00+05:30") is True   # new completed bar!
    assert eng.has_material_state_changed("RELIANCE", "VWAP BREAKDOWN", "2026-12-22T10:31:00+05:30") is True


@pytest.mark.asyncio
async def test_canary_exercises_isolated_fixture_when_zero_open_groww_positions(db_session):
    db_session.add(InstrumentMaster(exchange="NSE", segment="CASH", trading_symbol="RELIANCE", company_name="Reliance Industries", groww_symbol="NSE-RELIANCE", exchange_token="2885", is_active=True))
    db_session.commit()
    res = await run_read_only_live_canary(db_session, symbols=("RELIANCE",), probe_rest_live=False)
    assert res["live_order_execution_enabled"] is False
    fix = res["position_surveillance_fixture_verification"]
    assert fix is not None
    assert "SEPARATE_TEST_FIXTURE_ONLY" in fix["domain"]
    assert fix["hold_scenario_passed"] is True
    assert fix["stop_breach_scenario_passed"] is True
