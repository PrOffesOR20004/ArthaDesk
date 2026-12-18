"""Comprehensive audit tests for Groww Connection, Auth Modes, Error Classification, CORS, Secrets & CSV Sync."""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, patch

import httpx
import pyotp
import pytest
from fastapi.testclient import TestClient

from app import database
from app.config import SecretRedactingFilter, Settings, reload_settings
from app.main import app, bootstrap_database
from app.models.tables import BrokerConnection, InstrumentMaster
from app.providers.base import ProviderError
from app.providers.groww.client import GrowwAPIClient
from app.providers.groww.instruments import parse_and_sync_groww_instruments_csv


@pytest.fixture(scope="module")
def audit_db(tmp_path_factory):
    db_file = tmp_path_factory.mktemp("audit_db") / "audit.sqlite"
    eng = database.reconfigure_engine(f"sqlite:///{db_file}")
    database.Base.metadata.drop_all(bind=eng)
    bootstrap_database()
    yield
    eng.dispose()


@pytest.fixture
def client(audit_db, monkeypatch):
    # Isolate unit tests from any real host GROWW_* environment variables
    for var in ("GROWW_ACCESS_TOKEN", "GROWW_API_KEY", "GROWW_API_SECRET", "GROWW_TOTP_SECRET"):
        monkeypatch.setenv(var, "")
    reload_settings()

    # Reset broker_connections between tests cleanly
    db = database.SessionLocal()
    try:
        db.query(BrokerConnection).delete()
        db.commit()
    finally:
        db.close()
    yield TestClient(app, raise_server_exceptions=False)
    reload_settings()


def _mock_response(status_code: int, json_body: dict, headers: dict | None = None) -> httpx.Response:
    req = httpx.Request("POST", "https://api.groww.in/v1/token/api/access")
    return httpx.Response(status_code=status_code, json=json_body, headers=headers or {}, request=req)


def test_groww_error_classification_categories():
    gc = GrowwAPIClient(access_token="tok_1234567890")

    with pytest.raises(ProviderError) as e401:
        gc._handle_http_error(_mock_response(401, {"message": "Token expired"}))
    assert e401.value.category == "INVALID_OR_EXPIRED_TOKEN"
    assert e401.value.http_status == 401

    with pytest.raises(ProviderError) as e403:
        gc._handle_http_error(_mock_response(403, {"message": "Active API subscription required"}))
    assert e403.value.category == "MISSING_ENTITLEMENT"
    assert e403.value.http_status == 403

    with pytest.raises(ProviderError) as e429:
        gc._handle_http_error(_mock_response(429, {"message": "Too many requests"}, headers={"Retry-After": "12"}))
    assert e429.value.category == "RATE_LIMITED"
    assert "Retry-After: 12s" in e429.value.message

    with pytest.raises(ProviderError) as e400:
        gc._handle_http_error(_mock_response(400, {"error": {"code": "GA400", "message": "Invalid trading_symbol"}}))
    assert e400.value.category == "GROWW_API_REJECTED"

    with pytest.raises(ProviderError) as e503:
        gc._handle_http_error(_mock_response(503, {"message": "Upstream maintenance"}))
    assert e503.value.category == "PROVIDER_OUTAGE"


@pytest.mark.asyncio
async def test_groww_three_auth_modes_payloads_and_invalid_totp():
    captured: list[dict] = []

    async def fake_post(self, url, headers=None, json=None, **kwargs):
        captured.append({"url": url, "headers": headers, "json": json})
        return _mock_response(
            200,
            {
                "token": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ0ZXN0In0.sig12345678",
                "expiry": "2026-12-17T06:00:00",
                "isActive": True,
                "sessionName": "test-session",
            },
        )

    gc = GrowwAPIClient()

    # 1. Invalid Base32 TOTP secret must raise clean ProviderError (not unhandled binascii.Error 500)
    with pytest.raises(ProviderError) as bad_totp:
        await gc.exchange_for_access_token(auth_mode="totp", api_key="key123", totp_secret="NOT!VALID@BASE32")
    assert bad_totp.value.code == "INVALID_TOTP_SECRET"
    assert bad_totp.value.category == "INVALID_OR_EXPIRED_TOKEN"
    assert bad_totp.value.http_status == 400

    # 2. Valid TOTP flow -> key_type="totp" + 6-digit code
    valid_b32 = pyotp.random_base32()
    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        res_totp = await gc.exchange_for_access_token(
            auth_mode="totp", api_key="groww_api_key_abc", totp_secret=valid_b32
        )
    assert res_totp["key_type"] == "totp"
    assert captured[-1]["url"].endswith("/v1/token/api/access")
    assert captured[-1]["headers"]["Authorization"] == "Bearer groww_api_key_abc"
    assert captured[-1]["headers"]["X-API-VERSION"] == "1.0"
    assert captured[-1]["json"]["key_type"] == "totp"
    assert len(captured[-1]["json"]["totp"]) == 6

    # 3. API Key + Approval flow -> key_type="approval" + sha256(api_secret + timestamp),
    # even when totp_secret is also passed!
    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        res_app = await gc.exchange_for_access_token(
            auth_mode="api_secret",
            api_key="groww_api_key_xyz",
            api_secret="my_super_secret_999",
            totp_secret=valid_b32,
        )
    assert res_app["key_type"] == "approval"
    sent = captured[-1]["json"]
    assert sent["key_type"] == "approval"
    expected_checksum = hashlib.sha256(f"my_super_secret_999{sent['timestamp']}".encode("utf-8")).hexdigest()
    assert sent["checksum"] == expected_checksum


def test_credentials_encryption_masking_cors_and_no_secret_leak(client):
    raw_token = "super_secret_daily_groww_token_987654321"
    resp = client.post(
        "/api/v1/groww/credentials",
        headers={"Origin": "http://127.0.0.1:3000"},
        json={"auth_mode": "access_token", "access_token": raw_token},
    )
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == "http://127.0.0.1:3000"
    body = resp.json()
    assert raw_token not in str(body)
    assert body["masked_token"].startswith("supe") and body["masked_token"].endswith("4321")
    assert body["status"] == "CONFIGURED_UNVERIFIED"

    # Status must NEVER expose raw token and must include all 6 service health cards & env mapping
    st = client.get("/api/v1/groww/status", headers={"Origin": "http://localhost:3000"})
    assert st.status_code == 200
    assert st.headers.get("access-control-allow-origin") == "http://localhost:3000"
    sdata = st.json()
    assert raw_token not in str(sdata)
    assert set(sdata["services"].keys()) == {
        "authentication",
        "live_quotes",
        "historical_candles",
        "websocket_feed",
        "portfolio_readonly",
        "instrument_sync",
    }
    assert set(sdata["env_credential_mapping"].keys()) == {
        "GROWW_ACCESS_TOKEN",
        "GROWW_API_KEY",
        "GROWW_API_SECRET",
        "GROWW_TOTP_SECRET",
    }
    assert sdata["env_credential_mapping"]["GROWW_ACCESS_TOKEN"]["source"] == "encrypted_db"
    assert sdata["backend_health"]["live_order_execution_enabled"] is False

    # Error responses (e.g. bad TOTP secret) MUST preserve CORS headers and structured error_category
    err_resp = client.post(
        "/api/v1/groww/credentials",
        headers={"Origin": "http://127.0.0.1:3000"},
        json={"auth_mode": "totp", "api_key": "testkey", "totp_secret": "BAD!BASE32"},
    )
    assert err_resp.status_code == 400
    assert err_resp.headers.get("access-control-allow-origin") == "http://127.0.0.1:3000"
    edata = err_resp.json()
    assert edata["error_code"] == "INVALID_TOTP_SECRET"
    assert edata["error_category"] == "INVALID_OR_EXPIRED_TOKEN"


def test_failed_test_connection_does_not_stamp_last_success(client):
    # Disconnect first so no token exists -> test-connection fails cleanly with CREDENTIALS_MISSING
    client.post("/api/v1/groww/disconnect")
    res = client.post("/api/v1/groww/test-connection", headers={"Origin": "http://127.0.0.1:3000"})
    assert res.status_code == 200
    assert res.headers.get("access-control-allow-origin") == "http://127.0.0.1:3000"
    data = res.json()
    assert data["connected"] is False
    assert data["error_category"] == "CREDENTIALS_MISSING"

    st = client.get("/api/v1/groww/status").json()
    assert st["timestamps"]["last_auth_success_at"] is None
    assert st["timestamps"]["last_quote_at"] is None
    assert st["timestamps"]["last_candle_at"] is None
    assert st["timestamps"]["last_portfolio_sync_at"] is None


def test_instrument_csv_dedup_idx_and_exclusion_audit(audit_db):
    db = database.SessionLocal()
    try:
        csv_sample = (
            "exchange,exchange_token,trading_symbol,groww_symbol,name,instrument_type,segment,series,isin,lot_size,tick_size,internal_trading_symbol\n"
            "NSE,2885,RELIANCE,NSE-RELIANCE,Reliance Industries Ltd,EQ,CASH,EQ,INE002A01018,1,0.05,RELIANCE-EQ\n"
            "NSE,NIFTY,NIFTY,NSE-NIFTY,NIFTY 50,IDX,CASH,, ,1,0.05,NIFTY\n"
            "BSE,93,, ,BSE FOCUSED IT,IDX,CASH,, , , , \n"
            "NSE,14224,IMC1,NSE-IMC1,Indore Municipal Corp Feb'30,EQ,CASH,N2,INE00QS24027,1,0.01,IMC1-N2\n"
            "NSE,14219,IMC1,NSE-IMC1,Indore Municipal Corp Feb'28,EQ,CASH,N1,INE00QS24043,1,0.01,IMC1-N1\n"
            "NSE,14228,IMC1,NSE-IMC1,Indore Municipal Corp Feb'32,EQ,CASH,N3,INE00QS24035,1,0.01,IMC1-N3\n"
            "NSE,99999,NIFTY26DEC25000CE,NSE-NIFTY-CE,NIFTY OPT,CE,FNO,, ,75,0.05,NIFTYCE\n"
            "MCX,88888,GOLD,MCX-GOLD,Gold Futures,FUT,COMMODITY,, ,1,1.0,GOLD\n"
        )
        res = parse_and_sync_groww_instruments_csv(db, csv_sample)
        assert res["total_csv_rows_scanned"] == 8
        assert res["imported_cash_total"] == 3  # RELIANCE, NIFTY, IMC1 (deduped)
        assert res["excluded_total"] == 5
        assert res["excluded_by_reason"]["non_cash_segment"] == 2
        assert res["excluded_by_reason"]["missing_trading_symbol"] == 1
        assert res["excluded_by_reason"]["duplicate_symbol_key"] == 2
        assert res["excluded_by_segment"] == {"NSE:FNO": 1, "MCX:COMMODITY": 1}
        assert res["excluded_cash_records_total"] == 3

        nifty = db.query(InstrumentMaster).filter_by(exchange="NSE", segment="CASH", trading_symbol="NIFTY").first()
        assert nifty is not None and nifty.is_index is True and nifty.exchange_token == "NIFTY"

        rel = db.query(InstrumentMaster).filter_by(exchange="NSE", segment="CASH", trading_symbol="RELIANCE").first()
        assert rel is not None and rel.exchange_token == "2885"
    finally:
        db.close()


def test_feed_subscribe_resolves_symbol_and_live_execution_guardrail(client):
    # RELIANCE now has exchange_token="2885" from previous CSV sync test
    sub = client.post(
        "/api/v1/groww/feed/subscribe",
        json={"instruments": [{"trading_symbol": "RELIANCE", "exchange": "NSE", "segment": "CASH"}]},
    )
    assert sub.status_code == 200
    assert sub.json()["added"] == 1
    assert sub.json()["unresolved_symbols"] == []

    # Verify LIVE_ORDER_EXECUTION_ENABLED cannot be enabled
    with pytest.raises(ValueError):
        Settings(live_order_execution_enabled=True)

    # Verify enhanced secret redaction in logs (JWT + DB URI + totp/checksum)
    filt = SecretRedactingFilter()
    rec = logging.LogRecord(
        "test",
        logging.INFO,
        "",
        0,
        "jwt=eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1c2VyIn0.abcdef123456 "
        "db=postgresql+psycopg://postgres:mysecretpass@127.0.0.1:5432/stockpredic "
        "totp=123456 checksum=deadbeef99",
        (),
        None,
    )
    filt.filter(rec)
    assert "abcdef123456" not in rec.msg
    assert "mysecretpass" not in rec.msg
    assert "123456" not in rec.msg
    assert "deadbeef99" not in rec.msg
