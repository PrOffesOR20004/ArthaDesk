"""Full System Audit Regression Tests: PUT /api/v1/settings validation & persistence + P1 dashboard/home AlertHistory fix."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models.tables import AlertHistory, UserSetting


@pytest.fixture()
def isolated_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)

    def _override_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    try:
        yield TestClient(app), Session
    finally:
        app.dependency_overrides.clear()


def test_settings_put_valid_partial_update_and_invalid_rejection(isolated_client):
    client, _Session = isolated_client

    # 1. Valid comprehensive update across all 20 settings fields
    valid_payload = {
        "theme": "dark",
        "total_trading_capital": 150000,
        "available_capital": 75000,
        "max_risk_per_trade_amount": 1500,
        "max_risk_per_trade_pct": 1.0,
        "max_daily_loss": 4500,
        "max_trades_per_day": 5,
        "max_simultaneous_positions": 3,
        "max_capital_exposure_pct": 50.0,
        "max_sector_exposure_pct": 30.0,
        "min_net_rr_ratio": 2.0,
        "max_consecutive_losses": 3,
        "loss_cooldown_minutes": 30,
        "min_liquidity_traded_value": 10000000,
        "max_spread_pct": 0.25,
        "intraday_squareoff_time_ist": "15:15",
        "preferred_sectors": ["Banking", "IT"],
        "excluded_stocks": ["idea", "yesbank"],
        "trading_horizon": "INTRADAY",
        "max_portfolio_concentration_pct": 25.0,
    }
    r1 = client.put("/api/v1/settings", json=valid_payload)
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["total_trading_capital"] == 150000.0
    assert d1["available_capital"] == 75000.0
    assert d1["excluded_stocks"] == ["IDEA", "YESBANK"]
    assert d1["capital_configured"] is True

    # 2. Partial update of ONE field must NEVER reset untouched fields!
    r2 = client.put("/api/v1/settings", json={"max_trades_per_day": 4})
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["max_trades_per_day"] == 4
    assert d2["total_trading_capital"] == 150000.0
    assert d2["excluded_stocks"] == ["IDEA", "YESBANK"]
    assert d2["intraday_squareoff_time_ist"] == "15:15"

    # 3. Reload (GET) confirms persistence
    r_get = client.get("/api/v1/settings")
    assert r_get.status_code == 200
    assert r_get.json()["max_trades_per_day"] == 4
    assert r_get.json()["total_trading_capital"] == 150000.0

    # 4. Invalid settings MUST be rejected with HTTP 422 (never 500 or silent corruption!)
    invalid_cases = [
        {"theme": "neon"},
        {"total_trading_capital": -500},
        {"available_capital": 200000},  # exceeds persisted total_trading_capital=150000!
        {"max_risk_per_trade_pct": 150.0},
        {"max_risk_per_trade_amount": 10000, "max_daily_loss": 2000},
        {"intraday_squareoff_time_ist": "string"},
        {"intraday_squareoff_time_ist": "23:59"},
        {"trading_horizon": "CRYPTO_LEVERAGE"},
        {"min_net_rr_ratio": None},  # non-nullable DB column
        {"max_trades_per_day": 0},
    ]
    for bad in invalid_cases:
        rb = client.put("/api/v1/settings", json=bad)
        assert rb.status_code == 422, f"Expected 422 for {bad}, got {rb.status_code}: {rb.text}"


def test_dashboard_home_survives_non_empty_alert_history_p1_regression(isolated_client):
    client, Session = isolated_client
    db = Session()
    try:
        db.add(
            AlertHistory(
                dedup_key="test:reliance:stop_loss_approaching",
                trading_symbol="RELIANCE",
                event_type="STOP_LOSS_APPROACHING",
                priority="HIGH",
                trigger_condition="MIS BUY @ 1228",
                message="Price approaching stop",
                source="groww_ws_ltp",
                data_freshness="LIVE",
                acknowledged=False,
                triggered_at=datetime.now(timezone.utc),
            )
        )
        db.commit()
    finally:
        db.close()

    r = client.get("/api/v1/dashboard/home")
    assert r.status_code == 200, r.text
    alerts = r.json().get("alerts") or []
    assert len(alerts) == 1
    assert alerts[0]["acknowledged"] is False
    assert alerts[0]["is_read"] is False
