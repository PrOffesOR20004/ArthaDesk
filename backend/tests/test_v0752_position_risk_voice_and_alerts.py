"""Comprehensive P0/P1 Regression Suite for Live Position Monitoring, Risk & Exit Engine,
Exchange-Split Reconciliation, Notification Delivery Receipts, and WS Priority Subscriptions.

Strictly isolated in-memory SQLite DB — ZERO broker orders, ZERO live mutations.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.tables import ActualGrowwPosition, BrokerConnection, InstrumentMaster
from app.providers.groww.live_service import GrowwLiveFeedService
from app.services.position_reconciliation import reconcile_raw_groww_positions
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
    db.add(
        InstrumentMaster(
            exchange="NSE", segment="CASH", trading_symbol="KROSS",
            groww_symbol="NSE-KROSS", company_name="Kross Ltd",
            exchange_token="25252", isin="INE0O6601022", is_active=True,
        )
    )
    db.add(
        InstrumentMaster(
            exchange="NSE", segment="CASH", trading_symbol="TONBO",
            groww_symbol="NSE-TONBO", company_name="Tonbo Imaging",
            exchange_token="766788", isin="INE0LDG01026", is_active=True,
        )
    )
    db.add(
        ActualGrowwPosition(
            trading_symbol="KROSS", exchange="NSE", segment="CASH", product="MIS",
            quantity=2, average_price=Decimal("276.95"), realised_pnl=Decimal("0.00"),
        )
    )
    db.add(
        ActualGrowwPosition(
            trading_symbol="TONBO", exchange="BSE/NSE", segment="CASH", product="MIS",
            quantity=2, average_price=Decimal("1868.50"), realised_pnl=Decimal("34.40"),
        )
    )
    db.commit()
    try:
        yield db
    finally:
        db.close()


def _base_inp(**kwargs) -> SurveillanceInput:
    now = datetime(2026, 12, 22, 5, 15, tzinfo=timezone.utc)  # 10:45 IST
    defaults = dict(
        symbol="KROSS", exchange="NSE", product="MIS", side="BUY",
        net_quantity=2, average_price=276.95, current_ltp=277.50,
        price_source="groww_ws_ltp", price_timestamp=now - timedelta(seconds=3),
        broker_sync_timestamp=now - timedelta(seconds=10),
        broker_connected=True, reconciliation_status="SYNCED",
        stop_loss=272.0, stop_loss_source="USER_CONFIGURED",
        target_price=288.0, target_source="USER_CONFIGURED",
        vwap=275.0, support_level=273.5, resistance_level=282.0,
        latest_completed_close=277.2, ist_hhmm="10:45", market_is_open=True, now_utc=now,
    )
    defaults.update(kwargs)
    return SurveillanceInput(**defaults)


def test_scenarios_1_to_5_risk_and_exit_ladder():
    # 1. Profitable position starts losing momentum -> HOLD WITH CAUTION / WATCH
    r1 = evaluate_single_position_surveillance(_base_inp(current_ltp=278.5, momentum_weakening=True))
    assert r1["suggested_action"] == "HOLD WITH CAUTION"
    assert r1["severity"] == "WATCH"
    assert "KROSS" in r1["spoken_update"]
    assert r1["explanation"]["latest_verified_price"] == 278.5

    # 2. Rapid decline + VWAP breakdown -> URGENT EXIT REVIEW / URGENT
    r2 = evaluate_single_position_surveillance(
        _base_inp(current_ltp=272.8, latest_completed_close=272.9, recent_drop_pct_5m=-1.8, vwap=276.0)
    )
    assert r2["suggested_action"] == "URGENT EXIT REVIEW"
    assert r2["severity"] == "URGENT"
    assert "significant downside risk" in r2["spoken_update"]

    # 3. Stop-loss approaching (within 0.35%) -> EXIT REVIEW / WARNING
    r3 = evaluate_single_position_surveillance(_base_inp(current_ltp=272.6, latest_completed_close=272.8))
    assert r3["suggested_action"] == "EXIT REVIEW"
    assert r3["severity"] == "WARNING"
    assert any(a["event_type"] == "STOP_LOSS_APPROACHING" for a in r3["triggered_alerts"])

    # 4. Stop-loss crossed -> URGENT EXIT REVIEW / URGENT
    r4 = evaluate_single_position_surveillance(_base_inp(current_ltp=271.5, latest_completed_close=271.6))
    assert r4["suggested_action"] == "URGENT EXIT REVIEW"
    assert r4["severity"] == "URGENT"
    assert "crossed its configured stop-loss" in r4["spoken_update"]
    assert r4["estimated_net_pnl"] is not None

    # 5. Target reached -> TARGET REACHED / INFO
    r5 = evaluate_single_position_surveillance(_base_inp(current_ltp=288.5, latest_completed_close=288.2))
    assert r5["suggested_action"] == "TARGET REACHED"
    assert r5["severity"] == "INFO"
    assert r5["unrealised_pnl"] > 0


def test_scenarios_6_and_7_partial_exit_and_exchange_split_netting():
    raw_positions = [
        {
            "trading_symbol": "TONBO",
            "exchange": "BSE",
            "isin": "INE0LDG01026",
            "segment": "CASH",
            "product": "MIS",
            "credit_quantity": 3,
            "debit_quantity": 0,
            "credit_price": 1868.50,
            "debit_price": 0,
            "net_quantity": 3,
            "realised_pnl": 34.40,
        },
        {
            "trading_symbol": "TONBO",
            "exchange": "NSE",
            "isin": "INE0LDG01026",
            "segment": "CASH",
            "product": "MIS",
            "credit_quantity": 0,
            "debit_quantity": 1,
            "credit_price": 0,
            "debit_price": 1902.90,
            "net_quantity": -1,
            "realised_pnl": 34.40,  # Repeated cross-exchange value must NOT double-count!
        },
    ]
    reconciled, warnings = reconcile_raw_groww_positions(raw_positions, raw_orders=[])
    assert len(reconciled) == 1
    rp = reconciled[0]
    assert rp.trading_symbol == "TONBO"
    assert rp.cross_exchange_netted is True
    assert rp.net_quantity == 2
    assert rp.status == "OPEN"
    assert rp.realised_pnl_gross == Decimal("34.40")  # Deduplicated!
    assert rp.average_price == Decimal("1868.50")


def test_scenarios_8_to_10_stale_ltp_and_broker_failure_explain_missing_inputs():
    now = datetime(2026, 12, 22, 5, 15, tzinfo=timezone.utc)
    r_stale = evaluate_single_position_surveillance(
        _base_inp(price_timestamp=now - timedelta(minutes=8), current_ltp=270.0, stop_loss=None, vwap=None)
    )
    assert r_stale["suggested_action"] == "DATA STALE"
    assert r_stale["monitoring_state"] == "STALE_DATA"
    assert r_stale["missing_inputs"]  # Explicitly lists what is missing
    assert not any(a["event_type"] == "STOP_LOSS_CROSSED" for a in r_stale["triggered_alerts"])

    r_disc = evaluate_single_position_surveillance(
        _base_inp(broker_connected=False, reconciliation_status="ERROR")
    )
    assert r_disc["suggested_action"] == "BROKER RECONCILIATION REQUIRED"
    assert r_disc["severity"] == "URGENT"


@pytest.mark.asyncio
async def test_scenarios_12_and_14_delivery_receipts_and_hold_anti_spam(db_session):
    eng = PositionSurveillanceEngine()
    # Unchanged HOLD does not spam
    assert eng.has_material_state_changed("KROSS", "HOLD", "2026-12-22T10:40:00+05:30") is True
    assert eng.has_material_state_changed("KROSS", "HOLD", "2026-12-22T10:40:00+05:30") is False
    # Transition to EXIT REVIEW ALWAYS notifies
    assert eng.has_material_state_changed("KROSS", "EXIT REVIEW", "2026-12-22T10:40:00+05:30") is True

    # Browser delivery receipt tracking
    disp = await eng.dispatch_alert(
        db_session,
        symbol="KROSS", position_label="MIS BUY (2)", event_type="STOP_LOSS_CROSSED",
        price=271.5, source="groww_ws_ltp", severity="URGENT",
        reason="Stop breached", recommended_action="URGENT EXIT REVIEW",
    )
    aid = disp["alert_id"]
    assert aid is not None
    assert eng.get_delivery_status()["browser_displayed"] == 0
    assert eng.mark_browser_delivered(aid, displayed=True, client_id="tab-test1") is True
    assert eng.get_delivery_status()["browser_displayed"] == 1


def test_open_positions_have_highest_ws_priority(db_session):
    svc = GrowwLiveFeedService()
    targets = svc._collect_target_instruments(db_session)
    syms = [t.trading_symbol for t in targets]
    assert syms[:2] == ["KROSS", "TONBO"]
