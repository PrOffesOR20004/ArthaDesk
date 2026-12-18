"""Comprehensive tests for DemoMarketDataProvider, Data-Mode Isolation, Freshness, Signal Safety & Paper Trading."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from app import database
from app.config import IST, reload_settings
from app.main import app, bootstrap_database
from app.models.tables import ActualGrowwHolding, InstrumentMaster, MarketObservation, OHLCVCandle
from app.providers.base import ProviderError
from app.providers.demo import DemoMarketDataProvider, map_to_yahoo_ticker
from app.providers.simulation import SimulationDataProvider
from app.services.data_mode import apply_signal_mode_safety, compute_freshness_status


@pytest.fixture(scope="module")
def mode_db(tmp_path_factory):
    db_file = tmp_path_factory.mktemp("mode_db") / "mode_test.sqlite"
    eng = database.reconfigure_engine(f"sqlite:///{db_file}")
    database.Base.metadata.drop_all(bind=eng)
    bootstrap_database()
    yield
    eng.dispose()


@pytest.fixture
def client(mode_db, monkeypatch):
    for var in ("GROWW_ACCESS_TOKEN", "GROWW_API_KEY", "GROWW_API_SECRET", "GROWW_TOTP_SECRET"):
        monkeypatch.setenv(var, "")
    reload_settings()
    yield TestClient(app, raise_server_exceptions=False)
    reload_settings()


def test_yahoo_ticker_mapping_nse_bse_and_indices():
    assert map_to_yahoo_ticker("RELIANCE", "NSE") == "RELIANCE.NS"
    assert map_to_yahoo_ticker("RELIANCE", "BSE") == "RELIANCE.BO"
    assert map_to_yahoo_ticker("NIFTY", "NSE", is_index=True) == "^NSEI"
    assert map_to_yahoo_ticker("BANKNIFTY", "NSE", is_index=True) == "^NSEBANK"
    assert map_to_yahoo_ticker("SENSEX", "BSE", is_index=True) == "^BSESN"
    assert map_to_yahoo_ticker("FINNIFTY", "NSE", is_index=True) == "^CNXFIN"
    assert map_to_yahoo_ticker("MIDCPNIFTY", "NSE", is_index=True) == "^NSEMDCP50"


def test_demo_provider_candle_validation_dedup_gap_and_settlement_filter():
    provider = DemoMarketDataProvider(pace_seconds=0.0)
    t_base = datetime(2026, 12, 16, 9, 15, tzinfo=IST)
    t0 = int(t_base.timestamp())
    t1 = int((t_base + timedelta(minutes=5)).timestamp())
    t_gap = int((t_base + timedelta(minutes=25)).timestamp())  # 20-min gap!
    t_close = int(datetime(2026, 12, 16, 15, 30, tzinfo=IST).timestamp())

    payload = {
        "meta": {
            "symbol": "RELIANCE.NS",
            "currency": "INR",
            "exchangeTimezoneName": "Asia/Kolkata",
            "regularMarketPrice": 1240.0,
            "previousClose": 1271.0,
            "chartPreviousClose": 1278.8,  # Must NOT be used when previousClose exists
            "regularMarketDayHigh": 1273.5,
            "regularMarketDayLow": 1238.0,
            "regularMarketVolume": 11739149,
            "regularMarketTime": t_close,
        },
        "timestamp": [t0, t0, t1, t_gap, t_gap + 300, t_gap + 600, t_close],
        "indicators": {
            "quote": [
                {
                    # bar 0: valid; bar 1: dup ts; bar 2: valid; bar 3: valid (gap);
                    # bar 4: invalid OHLC (high < low); bar 5: non-positive price; bar 6: 15:30 zero-vol settlement
                    "open": [1260.0, 1260.0, 1262.0, 1250.0, 1250.0, -5.0, 1240.0],
                    "high": [1265.0, 1265.0, 1266.0, 1255.0, 1240.0, 10.0, 1240.0],
                    "low": [1258.0, 1258.0, 1260.0, 1248.0, 1255.0, -10.0, 1240.0],
                    "close": [1262.0, 1262.0, 1264.0, 1252.0, 1252.0, 5.0, 1240.0],
                    "volume": [100000, 100000, 120000, 95000, 50000, 1000, 0],
                }
            ]
        },
    }

    quote, candles, report = provider.parse_chart_payload(payload, "RELIANCE", "NSE", "5m")
    assert quote.ltp == Decimal("1240.0")
    assert quote.prev_close == Decimal("1271.0")
    assert quote.change_pct == round((1240.0 - 1271.0) / 1271.0 * 100.0, 2)
    assert quote.source == "yahoo_finance_demo_quote"
    assert quote.data_classification in ("LIVE", "DELAYED", "UNKNOWN")
    assert quote.raw_metadata["provider_label"] == "DEMO"
    assert report.valid_bars == 3
    assert report.dropped_duplicates == 1
    assert report.dropped_invalid_ohlc == 1
    assert report.dropped_non_positive == 1
    assert report.dropped_post_close_settlement == 1
    assert report.gap_count == 1
    assert report.chronological_ok is True
    assert all(c.high >= c.low and c.high >= max(c.open, c.close) and c.low <= min(c.open, c.close) for c in candles)


@pytest.mark.asyncio
async def test_demo_provider_rate_limit_and_outage_handling():
    provider = DemoMarketDataProvider(pace_seconds=0.0)
    req = httpx.Request("GET", "https://query1.finance.yahoo.com/v8/finance/chart/RELIANCE.NS")

    async def fake_429(self, *args, **kwargs):
        return httpx.Response(429, text="Too Many Requests", headers={"Retry-After": "30"}, request=req)

    with patch.object(httpx.AsyncClient, "get", new=fake_429):
        with pytest.raises(ProviderError) as exc_429:
            await provider.fetch_symbol_data("RELIANCE", "NSE", "5m")
    assert exc_429.value.category == "RATE_LIMITED"
    assert exc_429.value.http_status == 429

    async def fake_503(self, *args, **kwargs):
        return httpx.Response(503, text="Service Unavailable", request=req)

    with patch.object(httpx.AsyncClient, "get", new=fake_503):
        with pytest.raises(ProviderError) as exc_503:
            await provider.fetch_symbol_data("RELIANCE", "NSE", "5m")
    assert exc_503.value.category == "PROVIDER_OUTAGE"
    assert exc_503.value.http_status == 503


def test_freshness_status_and_signal_safety_enforcement():
    now = datetime(2026, 12, 16, 10, 30, tzinfo=IST).astimezone(timezone.utc)
    assert compute_freshness_status(now - timedelta(seconds=30), "GROWW_LIVE", market_is_open=True, now=now) == "FRESH_LIVE"
    assert compute_freshness_status(now - timedelta(minutes=16), "DEMO_FEED", market_is_open=True, now=now) == "DELAYED"
    assert compute_freshness_status(now - timedelta(days=6), "DEMO_FEED", market_is_open=False, now=now) == "STALE"
    assert compute_freshness_status(now, "SIMULATION", market_is_open=True, now=now) == "SIMULATED_FIXTURE"
    assert compute_freshness_status(None, "GROWW_LIVE", market_is_open=True, now=now) == "UNAVAILABLE"

    # Even if rule state is CONFIRMED BY RULES, DEMO_FEED and SIMULATION MUST block live actionability
    demo_safe = apply_signal_mode_safety({"state": "CONFIRMED BY RULES", "direction": "BUY"}, "DEMO_FEED")
    assert demo_safe["live_actionable"] is False
    assert demo_safe["live_action_status"] == "WAIT / NO TRADE"
    assert demo_safe["signal_badge"] == "DEMO DATA"
    assert demo_safe["evaluated_rule_state"] == "CONFIRMED BY RULES"

    sim_safe = apply_signal_mode_safety({"state": "CONFIRMED BY RULES", "direction": "BUY"}, "SIMULATION")
    assert sim_safe["live_actionable"] is False
    assert sim_safe["live_action_status"] == "WAIT / NO TRADE"
    assert sim_safe["signal_badge"] == "SIMULATED"


def test_market_overview_na_empty_state_and_strict_mode_isolation(client):
    # 1. Seed deterministic SIMULATION fixtures AND insert one DEMO_FEED observation
    sim_resp = client.post("/api/v1/simulation/seed-fixture")
    assert sim_resp.status_code == 200
    assert sim_resp.json()["data_classification"] == "SIMULATED"

    db = database.SessionLocal()
    try:
        rel = db.query(InstrumentMaster).filter_by(exchange="NSE", segment="CASH", trading_symbol="RELIANCE").first()
        assert rel is not None
        db.add(
            MarketObservation(
                instrument_id=rel.id,
                source="yahoo_finance_demo_quote",
                data_classification="DELAYED",
                quality_status="VALID",
                ltp=Decimal("1240.00"),
                prev_close=Decimal("1271.00"),
                change_abs=Decimal("-31.00"),
                change_pct=-2.44,
                volume=11739149,
                traded_value=Decimal("14556544760.00"),
                provider_timestamp=datetime.now(timezone.utc),
                received_at=datetime.now(timezone.utc),
                raw_metadata={"data_mode": "DEMO_FEED"},
            )
        )
        # Also add an Actual Groww Holding for RELIANCE to verify Demo/Sim LTP NEVER leaks into Actual Groww Portfolio!
        db.query(ActualGrowwHolding).delete()
        db.add(
            ActualGrowwHolding(
                trading_symbol="RELIANCE",
                exchange="NSE",
                quantity=5,
                t1_quantity=0,
                average_price=Decimal("1300.00"),
                source="groww_readonly_sync",
                synced_at=datetime.now(timezone.utc),
            )
        )
        db.commit()
    finally:
        db.close()

    # 2. GROWW_LIVE must see 0 covered, N/A (None) breadth, UNCERTAIN regime, WAIT / NO TRADE
    ov_live = client.get("/api/v1/market/overview?universe_stage=1&mode=GROWW_LIVE").json()
    assert ov_live["breadth"]["covered_count"] == 0
    assert ov_live["breadth"]["data_available"] is False
    assert ov_live["breadth"]["advancing"] is None
    assert ov_live["breadth"]["declining"] is None
    assert ov_live["breadth"]["unchanged"] is None
    assert ov_live["breadth"]["ad_ratio"] is None
    assert ov_live["regime"]["regime"] == "UNCERTAIN"
    assert ov_live["regime"]["action_guidance"] == "WAIT / NO TRADE"

    # 3. DEMO_FEED must see ONLY the 1 Yahoo Finance demo quote (not the 3 simulation equities!)
    ov_demo = client.get("/api/v1/market/overview?universe_stage=1&mode=DEMO_FEED").json()
    assert ov_demo["breadth"]["covered_count"] == 1
    assert ov_demo["breadth"]["declining"] == 1
    assert ov_demo["breadth"]["data_classification"] == "DEMO"

    # 4. SIMULATION must see ONLY the 3 simulated equities (RELIANCE, TCS, HDFCBANK)
    ov_sim = client.get("/api/v1/market/overview?universe_stage=1&mode=SIMULATION").json()
    assert ov_sim["breadth"]["covered_count"] == 3
    assert ov_sim["breadth"]["data_classification"] == "SIMULATED"

    # 5. Strategy scan in SIMULATION confirms ORB breakout rule BUT blocks live actionability!
    scan_sim = client.get("/api/v1/strategies/scan?mode=SIMULATION").json()
    assert scan_sim["live_signals_blocked"] is True
    assert scan_sim["symbols_with_5m_candles"] == 3
    assert all(c["live_actionable"] is False for c in scan_sim["candidates"])

    # 6. Actual Groww Portfolio MUST NOT leak Demo or Simulation LTP into holdings!
    port = client.get("/api/v1/portfolio").json()
    assert len(port["holdings"]) == 1
    assert port["holdings"][0]["current_price"] is None  # Groww live LTP unavailable -> must stay None!


def test_paper_trading_full_lifecycle_and_db_persistence(client):
    # Reset cleanly
    r_rst = client.post("/api/v1/paper/account/reset", json={"starting_capital": 100000, "confirm_reset": True})
    assert r_rst.status_code == 200

    # Market BUY long using Demo price mode
    r_buy = client.post(
        "/api/v1/paper/orders",
        json={
            "trading_symbol": "RELIANCE",
            "side": "BUY",
            "order_type": "MARKET",
            "product": "INTRADAY",
            "quantity": 10,
            "price_mode": "DEMO_FEED",
            "stop_loss": 1220,
            "target_price": 1280,
        },
    )
    assert r_buy.status_code == 200
    assert r_buy.json()["status"] == "FILLED"
    assert "yahoo_finance_demo_quote" in r_buy.json()["price_source"]

    # Manual exit closing position at higher price -> positive realised P&L after statutory charges
    r_sell = client.post(
        "/api/v1/paper/orders",
        json={
            "trading_symbol": "RELIANCE",
            "side": "SELL",
            "order_type": "MARKET",
            "product": "INTRADAY",
            "quantity": 10,
            "observed_price": 1270,
        },
    )
    assert r_sell.status_code == 200
    assert r_sell.json()["status"] == "FILLED"

    # Intraday short permitted, Delivery short rejected
    r_short_ok = client.post(
        "/api/v1/paper/orders",
        json={"trading_symbol": "TCS", "side": "SELL", "order_type": "MARKET", "product": "INTRADAY", "quantity": 5, "observed_price": 2560},
    )
    assert r_short_ok.status_code == 200 and r_short_ok.json()["status"] == "FILLED"

    r_short_del = client.post(
        "/api/v1/paper/orders",
        json={"trading_symbol": "TCS", "side": "SELL", "order_type": "MARKET", "product": "DELIVERY", "quantity": 5, "observed_price": 2560},
    )
    assert r_short_del.status_code == 200 and r_short_del.json()["status"] == "REJECTED"

    # Verify persistence via fresh dashboard read
    dash = client.get("/api/v1/paper/dashboard?mode=DEMO_FEED").json()
    assert len(dash["positions"]) == 1 and dash["positions"][0]["side"] == "SHORT"
    assert Decimal(dash["account"]["total_charges_paid"]) > Decimal("0")
    assert Decimal(dash["account"]["realised_pnl"]) > Decimal("0")
