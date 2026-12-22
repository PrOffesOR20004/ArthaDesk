"""Real-Time Position Surveillance & Deduplicated Alert Delivery Tests (v0.7.5 Section 18)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.tables import ActualGrowwPosition, BrokerConnection, InstrumentMaster, MarketObservation
from app.services.position_surveillance import (
    PositionSurveillanceEngine,
    SurveillanceInput,
    evaluate_single_position_surveillance,
)


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    db.add(BrokerConnection(provider="groww", status="CONNECTED"))
    inst = InstrumentMaster(
        exchange="NSE", segment="CASH", trading_symbol="DRREDDY",
        groww_symbol="NSE-DRREDDY", company_name="Dr. Reddy's Labs.",
        exchange_token="881", is_active=True,
    )
    db.add(inst)
    db.commit()
    try:
        yield db
    finally:
        db.close()


def test_surveillance_hold_stop_approaching_stop_crossed_target_and_vwap():
    now = datetime(2026, 12, 21, 5, 0, tzinfo=timezone.utc)  # 10:30 IST

    # 1. Healthy HOLD above VWAP and stop intact
    res_hold = evaluate_single_position_surveillance(
        SurveillanceInput(
            symbol="RELIANCE", exchange="NSE", product="MIS", side="BUY",
            net_quantity=10, average_price=1300.0, current_ltp=1308.0,
            price_source="groww_ws_ltp", price_timestamp=now - timedelta(seconds=5),
            broker_sync_timestamp=now - timedelta(seconds=10),
            broker_connected=True, reconciliation_status="SYNCED",
            stop_loss=1290.0, target_price=1320.0, vwap=1302.0,
            latest_completed_close=1307.5, ist_hhmm="10:30", now_utc=now,
        )
    )
    assert res_hold["suggested_action"] == "HOLD"
    assert res_hold["unrealised_pnl"] == 80.0
    assert res_hold["data_is_stale"] is False

    # 2. Stop-loss approaching (within 0.35%)
    res_near = evaluate_single_position_surveillance(
        SurveillanceInput(
            symbol="RELIANCE", exchange="NSE", product="MIS", side="BUY",
            net_quantity=10, average_price=1300.0, current_ltp=1293.0,
            price_source="groww_ws_ltp", price_timestamp=now - timedelta(seconds=5),
            broker_sync_timestamp=now - timedelta(seconds=10),
            broker_connected=True, reconciliation_status="SYNCED",
            stop_loss=1290.0, target_price=1320.0, vwap=1302.0,
            latest_completed_close=1293.5, ist_hhmm="10:35", now_utc=now,
        )
    )
    assert res_near["suggested_action"] == "EXIT REVIEW"
    assert res_near["severity"] == "WARNING"
    assert any(a["event_type"] == "STOP_LOSS_APPROACHING" for a in res_near["triggered_alerts"])

    # 3. Stop-loss crossed -> URGENT EXIT REVIEW
    res_sl = evaluate_single_position_surveillance(
        SurveillanceInput(
            symbol="RELIANCE", exchange="NSE", product="MIS", side="BUY",
            net_quantity=10, average_price=1300.0, current_ltp=1288.5,
            price_source="groww_ws_ltp", price_timestamp=now - timedelta(seconds=5),
            broker_sync_timestamp=now - timedelta(seconds=10),
            broker_connected=True, reconciliation_status="SYNCED",
            stop_loss=1290.0, target_price=1320.0, vwap=1302.0,
            latest_completed_close=1289.0, ist_hhmm="10:40", now_utc=now,
        )
    )
    assert res_sl["suggested_action"] == "URGENT EXIT REVIEW"
    assert res_sl["severity"] == "URGENT"
    assert any(a["event_type"] == "STOP_LOSS_CROSSED" for a in res_sl["triggered_alerts"])

    # 4. Target reached -> TARGET REACHED
    res_tgt = evaluate_single_position_surveillance(
        SurveillanceInput(
            symbol="RELIANCE", exchange="NSE", product="MIS", side="BUY",
            net_quantity=10, average_price=1300.0, current_ltp=1321.0,
            price_source="groww_ws_ltp", price_timestamp=now - timedelta(seconds=5),
            broker_sync_timestamp=now - timedelta(seconds=10),
            broker_connected=True, reconciliation_status="SYNCED",
            stop_loss=1290.0, target_price=1320.0, vwap=1305.0,
            latest_completed_close=1320.5, ist_hhmm="10:45", now_utc=now,
        )
    )
    assert res_tgt["suggested_action"] == "TARGET REACHED"
    assert any(a["event_type"] == "TARGET_REACHED" for a in res_tgt["triggered_alerts"])


def test_stale_price_prevents_false_stop_alerts_and_broker_disconnect_requires_reconciliation():
    now = datetime(2026, 12, 21, 5, 0, tzinfo=timezone.utc)

    # Stale price (10 minutes old) below stop-loss MUST NOT trigger STOP_LOSS_CROSSED!
    res_stale = evaluate_single_position_surveillance(
        SurveillanceInput(
            symbol="DRREDDY", exchange="NSE", product="MIS", side="BUY",
            net_quantity=1, average_price=1344.7, current_ltp=1300.0,
            price_source="groww_ws_ltp", price_timestamp=now - timedelta(minutes=10),
            broker_sync_timestamp=now - timedelta(seconds=20),
            broker_connected=True, reconciliation_status="SYNCED",
            stop_loss=1335.0, target_price=1365.0, market_is_open=True, now_utc=now,
        )
    )
    assert res_stale["suggested_action"] == "DATA STALE"
    assert res_stale["data_is_stale"] is True
    assert not any(a["event_type"] == "STOP_LOSS_CROSSED" for a in res_stale["triggered_alerts"])
    assert any(a["event_type"] == "STALE_MARKET_DATA" for a in res_stale["triggered_alerts"])

    # Broker disconnected -> BROKER RECONCILIATION REQUIRED
    res_disc = evaluate_single_position_surveillance(
        SurveillanceInput(
            symbol="DRREDDY", exchange="NSE", product="MIS", side="BUY",
            net_quantity=1, average_price=1344.7, current_ltp=1342.0,
            price_source="groww_ws_ltp", price_timestamp=now,
            broker_sync_timestamp=now,
            broker_connected=False, reconciliation_status="ERROR",
            stop_loss=1335.0, market_is_open=True, now_utc=now,
        )
    )
    assert res_disc["suggested_action"] == "BROKER RECONCILIATION REQUIRED"
    assert any(a["event_type"] == "BROKER_DISCONNECTED" for a in res_disc["triggered_alerts"])


@pytest.mark.asyncio
async def test_duplicate_alerts_prevented_and_six_state_delivery_tracked(db_session):
    eng = PositionSurveillanceEngine()
    now = datetime(2026, 12, 21, 5, 0, tzinfo=timezone.utc)

    first = await eng.dispatch_alert(
        db_session,
        symbol="DRREDDY", position_label="MIS BUY (1)", event_type="STOP_LOSS_CROSSED",
        price=1334.0, source="groww_ws_ltp", severity="CRITICAL",
        reason="Stop crossed", recommended_action="EXIT REVIEW", now=now,
    )
    assert first["deduplicated"] is False
    assert first["delivery_states"]["event_created"] is True
    assert first["delivery_states"]["event_persisted"] is True
    assert first["delivery_states"]["websocket_delivered"] is False  # No WS clients connected in unit test
    assert first["delivery_states"]["remote_push_delivered"] is False

    # Same event 30 seconds later MUST be deduplicated!
    dup = await eng.dispatch_alert(
        db_session,
        symbol="DRREDDY", position_label="MIS BUY (1)", event_type="STOP_LOSS_CROSSED",
        price=1333.5, source="groww_ws_ltp", severity="CRITICAL",
        reason="Stop crossed", recommended_action="EXIT REVIEW", now=now + timedelta(seconds=30),
    )
    assert dup["deduplicated"] is True

    # After 5+ minutes dedup window expires, new alert can fire
    later = await eng.dispatch_alert(
        db_session,
        symbol="DRREDDY", position_label="MIS BUY (1)", event_type="STOP_LOSS_CROSSED",
        price=1330.0, source="groww_ws_ltp", severity="CRITICAL",
        reason="Stop crossed", recommended_action="EXIT REVIEW", now=now + timedelta(minutes=6),
    )
    assert later["deduplicated"] is False
