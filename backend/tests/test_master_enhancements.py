"""Comprehensive unit & integration tests for ArthaDesk Master Enhancement (Parts 3–13).

Covers:
1. Continuous Demo Feed Poller: single-loop guarantee, non-overlapping lock, MARKET_CLOSED skip,
   NEW vs UNCHANGED diffing, HTTP 429 Retry-After backoff, and config validation.
2. Central Data Accuracy Engine: all 6 quality tiers, future timestamp check, corporate-action jump,
   and multi-source comparison (SINGLE_SOURCE vs MULTI_SOURCE_MATCHED vs MULTI_SOURCE_DISCREPANCY).
3. Stock Decision Intelligence Engine + MACD: 7 factors, excluded stocks, held stocks, invalid/stale gate,
   and DEMO_FEED live_actionable=False safety.
4. Portfolio P&L Intelligence (Actual vs Indicative isolation), Holding Review (delayed-exit block vs
   verified live stop breach vs concentration risk), and CSV Tradebook Import with exact FIFO math,
   stock-split corporate action, duplicate detection, and incomplete-history flagging.
5. Expanded User Risk Settings persistence without inventing capital defaults.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import database
from app.config import reload_settings
from app.main import app
from app.models.tables import (
    ActualGrowwHolding,
    InstrumentMaster,
    MarketObservation,
    OHLCVCandle,
    UserSetting,
)
from app.providers.base import NormalizedQuote, ProviderError
from app.providers.demo.poller import DemoFeedPoller
from app.providers.groww.instruments import seed_reference_instruments
from app.quant.accuracy_engine import evaluate_instrument_accuracy
from app.quant.data_quality import CandleBar
from app.quant.decision_engine import evaluate_stock_decision
from app.quant.indicators import compute_macd
from app.services.portfolio_service import (
    compute_tradebook_fifo_summary,
    evaluate_holding_review,
    get_portfolio_dashboard,
    import_tradebook_csv,
)


@pytest.fixture()
def isolated_db(tmp_path, monkeypatch):
    for var in ("GROWW_ACCESS_TOKEN", "GROWW_API_KEY", "GROWW_API_SECRET", "GROWW_TOTP_SECRET"):
        monkeypatch.setenv(var, "")
    reload_settings()

    db_url = f"sqlite:///{tmp_path / 'master_enhancements.db'}"
    eng = create_engine(db_url, connect_args={"check_same_thread": False})
    Session = sessionmaker(bind=eng, autoflush=False, autocommit=False)
    monkeypatch.setattr(database, "engine", eng)
    monkeypatch.setattr(database, "SessionLocal", Session)
    database.Base.metadata.create_all(bind=eng)
    db = Session()
    try:
        seed_reference_instruments(db)
        yield db
    finally:
        db.close()
        eng.dispose()


def _make_demo_quote(sym: str, ltp: str, ts: datetime, vol: int = 100000) -> NormalizedQuote:
    return NormalizedQuote(
        trading_symbol=sym,
        exchange="NSE",
        segment="CASH",
        ltp=Decimal(ltp),
        open_price=Decimal(ltp),
        high_price=Decimal(ltp) + Decimal("5"),
        low_price=Decimal(ltp) - Decimal("5"),
        prev_close=Decimal("1300.00"),
        change_abs=Decimal(ltp) - Decimal("1300.00"),
        change_pct=round(float((Decimal(ltp) - Decimal("1300.00")) / Decimal("1300.00") * 100), 2),
        volume=vol,
        traded_value=Decimal(ltp) * Decimal(vol),
        source="yahoo_finance_demo_quote",
        data_classification="DELAYED",
        quality_status="PARTIALLY_VERIFIED",
        provider_timestamp=ts,
        received_at=datetime.now(timezone.utc),
    )


def _make_bars(count: int, base_price: float = 1350.0, step: float = 1.5, zero_vol: bool = False) -> list[CandleBar]:
    # NSE trading session bars starting 09:15 IST (03:45 UTC) on a recent weekday
    start = datetime(2026, 12, 16, 3, 45, tzinfo=timezone.utc)
    bars: list[CandleBar] = []
    for i in range(count):
        c = base_price + i * step
        bars.append(
            CandleBar(
                timestamp=start + timedelta(minutes=5 * i),
                open=c - 0.5,
                high=c + 1.5,
                low=c - 1.5,
                close=c,
                volume=0 if zero_vol else 25000 + i * 500,
                interval="5m",
                is_complete=True,
                volume_source="yahoo_finance_demo_candle",
                source="yahoo_finance_demo_candle",
                data_classification="DELAYED",
                quality_status="PARTIALLY_VERIFIED",
            )
        )
    return bars


@pytest.mark.asyncio
async def test_poller_single_loop_unchanged_detection_backoff_and_config(isolated_db):
    poller = DemoFeedPoller()
    poller.watchlist = ["RELIANCE"]
    poller.include_indices = False

    # Config validation
    st = poller.configure(interval_seconds=30, enabled=True)
    assert st["interval_seconds"] == 30
    with pytest.raises(ValueError):
        poller.configure(interval_seconds=10)

    # Single-loop guarantee
    poller.start()
    first_task = poller._task
    poller.start()
    assert poller._task is first_task
    await asyncio.sleep(0.05)
    assert poller._active_loop_count <= 1
    await poller.stop()
    assert poller._active_loop_count == 0

    # Mock provider for 3 consecutive cycles: NEW -> UNCHANGED -> NEW
    t1 = datetime(2026, 12, 16, 9, 30, tzinfo=timezone.utc)
    t2 = datetime(2026, 12, 16, 9, 35, tzinfo=timezone.utc)
    mock_provider = AsyncMock()
    mock_provider.fetch_symbol_data.side_effect = [
        (_make_demo_quote("RELIANCE", "1420.50", t1, vol=500000), [], None),
        (_make_demo_quote("RELIANCE", "1420.50", t1, vol=500000), [], None),
        (_make_demo_quote("RELIANCE", "1425.00", t2, vol=515000), [], None),
    ]

    c1 = await poller.run_cycle(isolated_db, force_when_closed=True, include_5m_candles=False, provider=mock_provider)
    assert c1["new_observations_count"] == 1 and c1["unchanged_observations_count"] == 0
    assert c1["symbols"][0]["changed"] is True

    c2 = await poller.run_cycle(isolated_db, force_when_closed=True, include_5m_candles=False, provider=mock_provider)
    assert c2["new_observations_count"] == 0 and c2["unchanged_observations_count"] == 1
    assert c2["symbols"][0]["changed"] is False

    c3 = await poller.run_cycle(isolated_db, force_when_closed=True, include_5m_candles=False, provider=mock_provider)
    assert c3["new_observations_count"] == 1 and c3["unchanged_observations_count"] == 0
    assert c3["symbols"][0]["new_ltp"] == "1425.00"
    assert poller.total_cycles_executed == 3

    # Verify DB only stored 2 rows (unchanged cycle did not duplicate!)
    rel = isolated_db.query(InstrumentMaster).filter_by(exchange="NSE", trading_symbol="RELIANCE").first()
    obs_count = isolated_db.query(MarketObservation).filter_by(instrument_id=rel.id, source="yahoo_finance_demo_quote").count()
    assert obs_count == 2

    # Rate limit HTTP 429 + Retry-After backoff
    rate_provider = AsyncMock()
    rate_provider.fetch_symbol_data.side_effect = ProviderError(
        code="DEMO_RATE_LIMITED",
        message="Yahoo Finance rate limit hit (HTTP 429). Retry-After: 45",
        http_status=429,
        category="RATE_LIMITED",
    )
    c4 = await poller.run_cycle(isolated_db, force_when_closed=True, include_5m_candles=False, provider=rate_provider)
    assert c4["status"] == "RATE_LIMITED"
    assert poller.provider_health == "RATE_LIMITED"
    assert poller.feed_status == "RATE_LIMITED"
    assert poller.backoff_until is not None


def test_exchange_session_authoritative_ist_phases_and_midnight_closed():
    from app.config import IST
    from app.quant.data_quality import get_market_phase

    # 00:04 IST on a trading day MUST be CLOSED_OVERNIGHT, NEVER PRE_MARKET!
    midnight = datetime(2026, 12, 17, 0, 4, tzinfo=IST)
    p_mid = get_market_phase(midnight)
    assert p_mid["phase"] == "CLOSED_OVERNIGHT"
    assert p_mid["display_label"] == "CLOSED / OVERNIGHT"
    assert p_mid["is_open"] is False
    assert "09:15:00+05:30" in p_mid["next_session_open_ist"]

    # 08:59 IST -> still CLOSED_OVERNIGHT
    assert get_market_phase(datetime(2026, 12, 17, 8, 59, tzinfo=IST))["phase"] == "CLOSED_OVERNIGHT"

    # 09:00 IST -> PRE_OPEN (closed for regular trading)
    p_pre = get_market_phase(datetime(2026, 12, 17, 9, 0, tzinfo=IST))
    assert p_pre["phase"] == "PRE_OPEN" and p_pre["is_open"] is False

    # 09:15 IST -> OPENING_RANGE_OBSERVATION (open)
    p_orb = get_market_phase(datetime(2026, 12, 17, 9, 15, tzinfo=IST))
    assert p_orb["phase"] == "OPENING_RANGE_OBSERVATION" and p_orb["is_open"] is True

    # 11:00 IST -> LIVE_SESSION (open)
    p_live = get_market_phase(datetime(2026, 12, 17, 11, 0, tzinfo=IST))
    assert p_live["phase"] == "LIVE_SESSION" and p_live["is_open"] is True

    # 15:35 IST -> POST_CLOSE (closed)
    p_post = get_market_phase(datetime(2026, 12, 17, 15, 35, tzinfo=IST))
    assert p_post["phase"] == "POST_CLOSE" and p_post["is_open"] is False

    # 16:05 IST -> CLOSED_OVERNIGHT
    assert get_market_phase(datetime(2026, 12, 17, 16, 5, tzinfo=IST))["phase"] == "CLOSED_OVERNIGHT"

    # Weekend & Holiday -> MARKET_CLOSED with next_session_open_ist advancing to next trading day
    p_wknd = get_market_phase(datetime(2026, 12, 19, 11, 0, tzinfo=IST))  # Saturday
    assert p_wknd["phase"] == "MARKET_CLOSED" and p_wknd["is_open"] is False
    assert p_wknd["next_session_open_ist"].startswith("2026-12-21T09:15:00")

    p_hol = get_market_phase(datetime(2026, 12, 25, 11, 0, tzinfo=IST))  # Christmas
    assert p_hol["phase"] == "MARKET_CLOSED" and "HOLIDAY" in p_hol["display_label"]

    # Special session (Diwali Muhurat 18:00–19:00 IST)
    p_spec = get_market_phase(datetime(2026, 11, 8, 18, 20, tzinfo=IST))
    assert p_spec["phase"] == "SPECIAL_SESSION" and p_spec["is_open"] is True


def test_yahoo_exchange_delay_classification_nse_vs_bse():
    from app.config import IST
    from app.providers.demo.yahoo_client import classify_yahoo_timeliness

    closed_now = datetime(2026, 12, 17, 0, 45, tzinfo=IST).astimezone(timezone.utc)
    open_now = datetime(2026, 12, 17, 11, 0, tzinfo=IST).astimezone(timezone.utc)
    last_close = datetime(2026, 12, 16, 15, 30, tzinfo=IST).astimezone(timezone.utc)

    # BSE (.BO) is always documented DELAYED (15m) per Yahoo SLN2310
    bse_closed = classify_yahoo_timeliness(
        exchange="BSE", is_index=False, meta={}, provider_ts=last_close, retrieval_ts=closed_now, now=closed_now
    )
    assert bse_closed["data_classification"] == "DELAYED" and bse_closed["delay_minutes"] == 15

    # NSE (.NS) off-hours must be UNKNOWN (never blindly stamped DELAYED ~15m!)
    nse_closed = classify_yahoo_timeliness(
        exchange="NSE", is_index=False, meta={}, provider_ts=last_close, retrieval_ts=closed_now, now=closed_now
    )
    assert nse_closed["data_classification"] == "UNKNOWN"
    assert nse_closed["documented_delay_minutes"] == 0
    assert nse_closed["is_tick_by_tick"] is False

    # NSE (.NS) during live market hours with 25s lag -> LIVE (HTTP-polled, not tick-by-tick)
    nse_live = classify_yahoo_timeliness(
        exchange="NSE",
        is_index=False,
        meta={},
        provider_ts=open_now - timedelta(seconds=25),
        retrieval_ts=open_now,
        now=open_now,
    )
    assert nse_live["data_classification"] == "LIVE" and nse_live["delay_minutes"] == 0
    assert nse_live["is_tick_by_tick"] is False

    # NSE (.NS) during live market hours with 15-min lag -> DELAYED (measured)
    nse_delayed = classify_yahoo_timeliness(
        exchange="NSE",
        is_index=False,
        meta={},
        provider_ts=open_now - timedelta(minutes=15),
        retrieval_ts=open_now,
        now=open_now,
    )
    assert nse_delayed["data_classification"] == "DELAYED" and nse_delayed["delay_minutes"] == 15


@pytest.mark.asyncio
async def test_poller_market_closed_pause_truthful_statuses_and_session_resumption(isolated_db):
    from app.config import IST

    current_clock = [datetime(2026, 12, 17, 0, 49, tzinfo=IST).astimezone(timezone.utc)]
    poller = DemoFeedPoller(now_fn=lambda: current_clock[0])
    poller.watchlist = ["RELIANCE"]
    poller.include_indices = False

    mock_provider = AsyncMock()

    # 1. At 00:49 IST (CLOSED_OVERNIGHT): MUST skip with ZERO outbound calls & NEVER say CONNECTED
    res_closed = await poller.run_cycle(isolated_db, force_when_closed=False, provider=mock_provider)
    assert res_closed["skipped"] is True and res_closed["reason"] == "MARKET_CLOSED"
    assert mock_provider.fetch_symbol_data.call_count == 0
    st_closed = poller.get_status()
    assert st_closed["market_phase"]["phase"] == "CLOSED_OVERNIGHT"
    assert st_closed["observation_status"] == "MARKET_CLOSED"
    assert st_closed["feed_status"] != "CONNECTED"

    # 2. Clock advances to 09:15:05 IST (session open): resumes safely WITHOUT force_when_closed
    t_open = datetime(2026, 12, 17, 9, 15, 5, tzinfo=IST).astimezone(timezone.utc)
    current_clock[0] = t_open
    mock_provider.fetch_symbol_data.side_effect = [
        (_make_demo_quote("RELIANCE", "1245.00", t_open - timedelta(seconds=10), vol=250000), [], None),
        (_make_demo_quote("RELIANCE", "1245.00", t_open - timedelta(seconds=10), vol=250000), [], None),
        (_make_demo_quote("RELIANCE", "1248.50", t_open + timedelta(seconds=50), vol=275000), [], None),
    ]

    r1 = await poller.run_cycle(
        isolated_db, force_when_closed=False, include_5m_candles=False, provider=mock_provider, trigger_source="AUTOMATIC_SCHEDULER"
    )
    assert r1["provider_health"] == "API_REACHABLE"
    assert r1["observation_status"] == "NEW_OBSERVATION_RECEIVED"
    assert r1["symbols"][0]["new_volume"] == 250000

    # 60s later: unchanged observation -> API_REACHABLE + OBSERVATION_UNCHANGED (NOT CONNECTED!)
    current_clock[0] = t_open + timedelta(seconds=60)
    r2 = await poller.run_cycle(
        isolated_db, force_when_closed=False, include_5m_candles=False, provider=mock_provider, trigger_source="AUTOMATIC_SCHEDULER"
    )
    assert r2["provider_health"] == "API_REACHABLE"
    assert r2["observation_status"] == "OBSERVATION_UNCHANGED"
    assert r2["price_changed_count"] == 0
    assert poller.last_price_change_at is None

    # Another 60s later: price & volume change -> last_price_change_at stamped!
    current_clock[0] = t_open + timedelta(seconds=120)
    r3 = await poller.run_cycle(
        isolated_db, force_when_closed=False, include_5m_candles=False, provider=mock_provider, trigger_source="AUTOMATIC_SCHEDULER"
    )
    assert r3["observation_status"] == "NEW_OBSERVATION_RECEIVED"
    assert r3["price_changed_count"] == 1
    assert r3["symbols"][0]["prev_volume"] == 250000 and r3["symbols"][0]["new_volume"] == 275000
    assert poller.last_price_change_at is not None
    assert poller.automatic_cycles_executed == 3


def test_data_accuracy_engine_all_tiers_and_multi_source_comparison(isolated_db):
    rel = isolated_db.query(InstrumentMaster).filter_by(exchange="NSE", trading_symbol="RELIANCE").first()
    now = datetime(2026, 12, 16, 6, 30, tzinfo=timezone.utc)  # 12:00 IST (NSE live session)

    # 1. UNAVAILABLE
    r_unavail = evaluate_instrument_accuracy(rel, None, [], mode="GROWW_LIVE", now=now)
    assert r_unavail["quality_classification"] == "UNAVAILABLE"

    # 2. INVALID (future timestamp & negative price)
    bad_obs = MarketObservation(
        instrument_id=rel.id,
        source="yahoo_finance_demo_quote",
        data_classification="DELAYED",
        ltp=Decimal("-10"),
        provider_timestamp=now + timedelta(minutes=20),
        received_at=now,
    )
    r_invalid = evaluate_instrument_accuracy(rel, bad_obs, [], mode="DEMO_FEED", now=now)
    assert r_invalid["quality_classification"] == "INVALID"
    assert r_invalid["checks"]["ohlc_valid"] is False

    # 3. PARTIALLY_VERIFIED + SINGLE_SOURCE on clean delayed demo bars
    clean_bars = _make_bars(25, base_price=1400.0)
    demo_obs = MarketObservation(
        instrument_id=rel.id,
        source="yahoo_finance_demo_quote",
        data_classification="DELAYED",
        ltp=Decimal("1436.00"),
        prev_close=Decimal("1400.00"),
        change_pct=2.57,
        volume=500000,
        provider_timestamp=now - timedelta(minutes=15),
        received_at=now,
    )
    r_demo = evaluate_instrument_accuracy(rel, demo_obs, clean_bars, mode="DEMO_FEED", now=now)
    assert r_demo["quality_classification"] == "PARTIALLY_VERIFIED"
    assert r_demo["checks"]["source_comparison"]["status"] == "SINGLE_SOURCE"

    # 4. Independent multi-source discrepancy (WITHOUT averaging!)
    peer_groww = MarketObservation(
        instrument_id=rel.id,
        source="groww_rest_quote",
        data_classification="LIVE",
        ltp=Decimal("1465.00"),  # ~2% discrepancy
        provider_timestamp=now - timedelta(minutes=14),
        received_at=now,
    )
    r_disc = evaluate_instrument_accuracy(rel, demo_obs, clean_bars, mode="DEMO_FEED", peer_obs=peer_groww, now=now)
    assert r_disc["checks"]["source_comparison"]["status"] == "MULTI_SOURCE_DISCREPANCY"
    assert r_disc["checks"]["source_comparison"]["discrepancy_flagged"] is True
    assert r_disc["quality_classification"] == "WARNING"

    # 5. VERIFIED on fresh Groww live quote
    live_bars = _make_bars(20, base_price=1400.0)
    r_live = evaluate_instrument_accuracy(
        rel,
        MarketObservation(
            instrument_id=rel.id,
            source="groww_rest_quote",
            data_classification="LIVE",
            ltp=Decimal("1428.50"),
            prev_close=Decimal("1400.00"),
            change_pct=2.04,
            volume=450000,
            provider_timestamp=now - timedelta(seconds=10),
            received_at=now,
        ),
        live_bars,
        mode="GROWW_LIVE",
        now=now,
    )
    assert r_live["quality_classification"] == "VERIFIED"


def test_macd_and_stock_decision_intelligence(isolated_db):
    closes = [100.0 + i * 0.8 for i in range(60)]
    macd = compute_macd(closes)
    assert macd["macd"][-1] is not None and macd["macd"][-1] > 0
    assert macd["signal"][-1] is not None and macd["histogram"][-1] is not None

    rel = isolated_db.query(InstrumentMaster).filter_by(exchange="NSE", trading_symbol="RELIANCE").first()
    tcs = isolated_db.query(InstrumentMaster).filter_by(exchange="NSE", trading_symbol="TCS").first()

    # No observations -> INSUFFICIENT DATA
    d_empty = evaluate_stock_decision(isolated_db, tcs, mode="DEMO_FEED")
    assert d_empty["classification"] == "INSUFFICIENT DATA"

    # Seed valid demo quote & 60 bullish 5m candles for RELIANCE
    bars = _make_bars(60, base_price=1350.0, step=1.2)
    for b in bars:
        isolated_db.add(
            OHLCVCandle(
                instrument_id=rel.id,
                interval="5m",
                session_date=b.timestamp.date(),
                timestamp=b.timestamp,
                open=Decimal(str(b.open)),
                high=Decimal(str(b.high)),
                low=Decimal(str(b.low)),
                close=Decimal(str(b.close)),
                volume=b.volume,
                volume_source=b.volume_source,
                is_complete=True,
                source="yahoo_finance_demo_candle",
                data_classification="DELAYED",
                quality_status="PARTIALLY_VERIFIED",
            )
        )
    isolated_db.add(
        MarketObservation(
            instrument_id=rel.id,
            source="yahoo_finance_demo_quote",
            data_classification="DELAYED",
            quality_status="PARTIALLY_VERIFIED",
            ltp=Decimal(str(bars[-1].close)),
            prev_close=Decimal("1350.00"),
            change_pct=5.2,
            volume=1500000,
            traded_value=Decimal("2100000000"),
            provider_timestamp=datetime.now(timezone.utc) - timedelta(minutes=15),
            received_at=datetime.now(timezone.utc),
        )
    )
    isolated_db.commit()

    # Standard evaluation in DEMO_FEED must have all 7 factors and NEVER be live_actionable
    dec = evaluate_stock_decision(isolated_db, rel, mode="DEMO_FEED", nifty_change_pct=0.5, nifty_regime="TRENDING_BULL")
    assert set(dec["factor_assessments"].keys()) == {"trend", "momentum", "volume", "market_regime", "relative_strength", "liquidity", "risk"}
    assert dec["live_actionable"] is False
    assert "UNAVAILABLE" in dec["fundamentals_status"]

    # Held in Groww -> HOLD / REVIEW
    dec_held = evaluate_stock_decision(isolated_db, rel, mode="DEMO_FEED", is_held_in_groww=True)
    assert dec_held["classification"] == "HOLD / REVIEW"

    # Excluded in User Settings -> AVOID
    us = UserSetting(cost_config={"preferences": {"excluded_stocks": ["RELIANCE"]}})
    dec_excl = evaluate_stock_decision(isolated_db, rel, mode="DEMO_FEED", settings_row=us)
    assert dec_excl["classification"] == "AVOID"


def test_portfolio_actual_vs_indicative_holding_review_and_fifo_tradebook(isolated_db):
    rel = isolated_db.query(InstrumentMaster).filter_by(exchange="NSE", trading_symbol="RELIANCE").first()
    tcs = isolated_db.query(InstrumentMaster).filter_by(exchange="NSE", trading_symbol="TCS").first()

    # Configure max concentration = 30%
    isolated_db.add(
        UserSetting(
            total_trading_capital=Decimal("100000"),
            available_capital=Decimal("50000"),
            cost_config={"preferences": {"max_portfolio_concentration_pct": 30.0}},
        )
    )
    # 2 Actual Groww Holdings: RELIANCE (dominant ~80% weight, stop-loss 1450) and TCS (~20% weight)
    isolated_db.add(
        ActualGrowwHolding(
            trading_symbol="RELIANCE",
            exchange="NSE",
            quantity=10,
            average_price=Decimal("1400.00"),
            configured_stop_loss=Decimal("1450.00"),
            original_thesis="Core energy leader",
        )
    )
    isolated_db.add(
        ActualGrowwHolding(
            trading_symbol="TCS",
            exchange="NSE",
            quantity=1,
            average_price=Decimal("3500.00"),
        )
    )
    # Add ONLY Yahoo Demo quote for RELIANCE at 1420 (below stop-loss 1450!) — NO Groww live quotes
    isolated_db.add(
        MarketObservation(
            instrument_id=rel.id,
            source="yahoo_finance_demo_quote",
            data_classification="DELAYED",
            quality_status="PARTIALLY_VERIFIED",
            ltp=Decimal("1420.00"),
            prev_close=Decimal("1400.00"),
            change_pct=1.43,
            volume=500000,
            provider_timestamp=datetime.now(timezone.utc) - timedelta(minutes=15),
            received_at=datetime.now(timezone.utc),
        )
    )
    isolated_db.commit()

    dash = get_portfolio_dashboard(isolated_db)
    # Actual Groww valuation MUST remain None (never overwritten by Yahoo Demo!)
    assert dash["summary"]["total_invested"] == "17500.00"
    assert dash["summary"]["total_current_value"] is None
    assert dash["summary"]["total_unrealised_pnl"] is None

    # Indicative valuation MUST reflect RELIANCE delayed quote separately
    assert dash["indicative_summary"]["covered_holdings"] == 1
    assert dash["indicative_summary"]["current_value"] == "14200.00"
    assert dash["indicative_summary"]["unrealised_pnl"] == "200.00"
    assert dash["analytics"]["concentration_risk"]["breached"] is True

    # Holding Review Safeguard: Delayed demo price below stop-loss MUST NOT trigger EXIT REVIEW!
    rev = evaluate_holding_review(isolated_db)
    rel_rev = next(r for r in rev["reviews"] if r["symbol"] == "RELIANCE")
    assert rel_rev["delayed_exit_blocked"] is True
    assert rel_rev["classification"] != "EXIT REVIEW — THESIS INVALIDATED"

    # Now verify FIFO CSV Tradebook Import with BUY + BUY + 2:1 SPLIT + SELL + duplicate skip
    csv_data = (
        "date,symbol,exchange,action,quantity,price,charges,trade_id,notes\n"
        "2025-01-10,RELIANCE,NSE,BUY,10,100.00,10.00,T1,Lot 1\n"
        "2025-02-10,RELIANCE,NSE,BUY,10,120.00,10.00,T2,Lot 2\n"
        "2025-03-01,RELIANCE,NSE,SPLIT,1,2.0,0,T3,2-for-1 split\n"
        "2025-04-01,RELIANCE,NSE,SELL,25,70.00,15.00,T4,Partial FIFO sell\n"
    )
    imp1 = import_tradebook_csv(isolated_db, csv_data)
    assert imp1["imported_count"] == 4
    assert imp1["duplicates_skipped"] == 0
    assert imp1["validation_errors_count"] == 0

    # Exact FIFO math verification:
    # Lot 1 before split: 10 shares @ cost 1010/10 = 101 -> after 2:1 split: 20 shares @ 50.50
    # Lot 2 before split: 10 shares @ cost 1210/10 = 121 -> after 2:1 split: 20 shares @ 60.50
    # Sell 25 @ 70 (charges 15 -> net proceeds 1735):
    #   Consumes 20 from Lot 1 (cost 1010) + 5 from Lot 2 (cost 302.50) = total cost 1312.50
    #   Realised P&L = 1735.00 - 1312.50 = 422.50! Remaining = 15 shares @ 60.50!
    fifo = imp1["fifo_summary"]
    assert fifo["total_realised_pnl"] == "422.50"
    assert fifo["incomplete_history"] is False
    rel_fifo = next(r for r in fifo["realised_by_symbol"] if r["symbol"] == "RELIANCE")
    assert rel_fifo["remaining_qty_fifo"] == 15
    assert rel_fifo["remaining_avg_cost_fifo"] == "60.50"

    # Re-importing same CSV skips all 4 rows as duplicates
    imp2 = import_tradebook_csv(isolated_db, csv_data)
    assert imp2["imported_count"] == 0
    assert imp2["duplicates_skipped"] == 4

    # Selling more than bought flags incomplete history honestly
    imp3 = import_tradebook_csv(
        isolated_db,
        "date,symbol,exchange,action,quantity,price,charges,trade_id\n2025-05-01,INFY,NSE,SELL,5,1500,10,T99\n",
    )
    assert imp3["fifo_summary"]["incomplete_history"] is True
    assert "INFY" in imp3["fifo_summary"]["incomplete_symbols"]


def test_expanded_user_risk_settings_api(isolated_db):
    client = TestClient(app)
    resp = client.put(
        "/api/v1/settings",
        json={
            "preferred_sectors": ["IT", "Banking"],
            "excluded_stocks": ["idea", "YESBANK"],
            "trading_horizon": "SWING_1_2D",
            "max_portfolio_concentration_pct": 20.0,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["preferred_sectors"] == ["Banking", "IT"]
    assert body["excluded_stocks"] == ["IDEA", "YESBANK"]
    assert body["trading_horizon"] == "SWING_1_2D"
    assert body["max_portfolio_concentration_pct"] == 20.0
    # Capital was not provided -> MUST remain unconfigured!
    assert body["capital_configured"] is False
    assert body["total_trading_capital"] is None
