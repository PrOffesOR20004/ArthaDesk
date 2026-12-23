"""Automated Verification Suite for Isolated TrueData Live Paper Trading & Zero-Lookahead Historical Replay.

Covers Section 17:
A. Provider isolation (Groww primary, Yahoo backup, TrueData strictly isolated from production)
B. Historical replay (chronological order, zero look-ahead proof, pause/resume/stop, duplicates, session bounds)
C. Live paper testing (interruption, stale feed, invalid prices, duplicate ticks, risk rejection, execution)
D. Risk & execution (hard SL, target, ₹10,000 capital sizing, statutory charges, slippage/spread, drawdown)
E. Security (zero credential exposure, LIVE_ORDER_EXECUTION_ENABLED=False permanently enforced)
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import IST, SecretRedactingFilter
from app.database import Base
from app.models.tables import TestingPaperTrade, TestingSession, TestingSignal
from app.quant.data_quality import CandleBar
from app.services.truedata_testing_service import (
    DATA_FEED_ROUTES,
    IsolatedTestingEngine,
    ReplayEvent,
    compute_session_results,
    resolve_testing_feed_route,
)


@pytest.fixture
def mem_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        yield db
    finally:
        db.close()
        engine.dispose()


def _build_synthetic_nse_session_events(
    symbol: str = "RELIANCE",
    *,
    mutate_future_after_idx: int | None = None,
) -> list[ReplayEvent]:
    """Build deterministic 5m NSE regular-session bars (09:15..12:00 IST) with a clean ORB breakout."""
    # 09:15 IST = 03:45 UTC
    start_utc = datetime(2026, 12, 18, 3, 45, 0, tzinfo=timezone.utc)
    events: list[ReplayEvent] = []
    for i in range(30):
        ts = start_utc + timedelta(minutes=5 * i)
        if i < 3:
            # 15m Opening Range: 500..504
            o, h, l, c, v = 501.0, 504.0, 500.0, 502.5, 15000
        elif i == 3:
            # Breakout bar at 09:30 IST closing cleanly above ORH 504 with high volume
            o, h, l, c, v = 502.5, 507.5, 502.2, 507.0, 55000
        else:
            base = 507.0 + (i - 3) * 0.9
            if mutate_future_after_idx is not None and i > mutate_future_after_idx:
                # Violently crash future prices to test zero-lookahead invariance before cutoff
                base = 420.0
            o, h, l, c, v = base - 0.3, base + 0.8, base - 0.5, base + 0.4, 22000
        events.append(
            ReplayEvent(
                symbol=symbol,
                timestamp=ts,
                open=o,
                high=h,
                low=l,
                close=c,
                volume=v,
                interval="5m",
                source="TRUEDATA_REPLAY",
            )
        )
    return events


# ----------------------------------------------------------------------
# A. Provider Isolation Tests
# ----------------------------------------------------------------------
def test_provider_isolation_and_routing_rules():
    prod = resolve_testing_feed_route("PRODUCTION_LIVE")
    assert prod["primary_source"] == "GROWW"
    assert prod["backup_source"] == "YAHOO_FINANCE"
    assert prod["truedata_allowed"] is False
    assert prod["live_order_execution_enabled"] is False

    live_p = resolve_testing_feed_route("TRUEDATA_LIVE_PAPER")
    assert live_p["primary_source"] == "TRUEDATA"
    assert live_p["backup_source"] is None
    assert live_p["live_order_execution_enabled"] is False

    rep = resolve_testing_feed_route("TRUEDATA_HISTORICAL_REPLAY")
    assert rep["primary_source"] == "TRUEDATA_REPLAY"
    assert rep["backup_source"] is None
    assert rep["live_order_execution_enabled"] is False

    assert "PRODUCTION_LIVE" in DATA_FEED_ROUTES


@pytest.mark.asyncio
async def test_replay_and_live_paper_sessions_are_strictly_isolated(mem_db):
    eng = IsolatedTestingEngine()
    # Start isolated live paper session (mock feed)
    live_res = await eng.start_live_paper_session(
        mem_db, symbols=["RELIANCE"], initial_capital=10000.0, allow_mock_feed=True
    )
    assert live_res["ok"] is True
    assert live_res["data_mode"] == "TRUEDATA_LIVE_PAPER"

    # Start isolated replay session
    events = _build_synthetic_nse_session_events("TCS")
    rep_res = await eng.start_replay_session(
        mem_db, trading_date_str="2026-12-18", symbols=["TCS"], speed="max",
        initial_capital=10000.0, injected_events=events,
    )
    assert rep_res["ok"] is True
    assert rep_res["session_id"] != live_res["session_id"]

    # Live session state & symbols remain completely untouched by replay
    assert eng.live_symbols == ["RELIANCE"]
    assert eng.live_session_id == live_res["session_id"]


# ----------------------------------------------------------------------
# B. Zero-Lookahead Historical Replay Tests
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_historical_replay_zero_lookahead_and_next_bar_execution(mem_db):
    # Run 1: Normal session
    eng1 = IsolatedTestingEngine()
    ev_normal = _build_synthetic_nse_session_events("RELIANCE", mutate_future_after_idx=None)
    r1 = await eng1.start_replay_session(
        mem_db, trading_date_str="2026-12-18", symbols=["RELIANCE"], speed="max",
        initial_capital=10000.0, strategies=["orb_breakout_v1", "ema_trend_v1"], injected_events=ev_normal,
    )
    assert r1["ok"] is True
    sigs1 = mem_db.query(TestingSignal).filter_by(session_id=r1["session_id"]).order_by(TestingSignal.signal_timestamp.asc()).all()

    # Run 2: Identical up to bar 10, then violently mutated after bar 10
    eng2 = IsolatedTestingEngine()
    ev_mut = _build_synthetic_nse_session_events("RELIANCE", mutate_future_after_idx=10)
    r2 = await eng2.start_replay_session(
        mem_db, trading_date_str="2026-12-18", symbols=["RELIANCE"], speed="max",
        initial_capital=10000.0, strategies=["orb_breakout_v1", "ema_trend_v1"], injected_events=ev_mut,
    )
    assert r2["ok"] is True
    sigs2 = mem_db.query(TestingSignal).filter_by(session_id=r2["session_id"]).order_by(TestingSignal.signal_timestamp.asc()).all()

    cutoff_ts = ev_normal[10].timestamp
    prefix_s1 = [(s.strategy_code, s.direction, s.signal_timestamp, float(s.entry_price or 0)) for s in sigs1 if s.signal_timestamp <= cutoff_ts]
    prefix_s2 = [(s.strategy_code, s.direction, s.signal_timestamp, float(s.entry_price or 0)) for s in sigs2 if s.signal_timestamp <= cutoff_ts]
    # Bit-for-bit invariance proves future candles (> bar 10) NEVER leaked into bars <= 10!
    assert prefix_s1 == prefix_s2

    # Verify signal-time vs execution-time separation: every trade MUST fill strictly AFTER signal_timestamp
    trades = mem_db.query(TestingPaperTrade).filter_by(session_id=r1["session_id"]).all()
    for tr in trades:
        assert tr.entry_timestamp > tr.signal_timestamp
        assert tr.data_mode == "TRUEDATA_HISTORICAL_REPLAY"


@pytest.mark.asyncio
async def test_replay_deduplicates_timestamps_skips_off_hours_and_rejects_missing_data(mem_db):
    eng = IsolatedTestingEngine()
    # Missing data returns clean error without creating a session
    bad = await eng.start_replay_session(
        mem_db, trading_date_str="2026-12-18", symbols=["NONEXISTENT"], speed="max", injected_events=[]
    )
    assert bad["ok"] is False
    assert "No replay data available" in bad["error"]

    # Off-hours (08:30 IST = 03:00 UTC) and duplicate timestamps must be filtered out
    t_off = datetime(2026, 12, 18, 3, 0, 0, tzinfo=timezone.utc)
    t_ok = datetime(2026, 12, 18, 4, 0, 0, tzinfo=timezone.utc)
    evs = [
        ReplayEvent("RELIANCE", t_off, 500, 502, 499, 501, 10000),
        ReplayEvent("RELIANCE", t_ok, 500, 502, 499, 501, 10000),
        ReplayEvent("RELIANCE", t_ok, 500, 505, 499, 504, 20000),  # duplicate ts
    ]
    res = await eng.start_replay_session(
        mem_db, trading_date_str="2026-12-18", symbols=["RELIANCE"], speed="max", injected_events=evs
    )
    assert res["ok"] is True
    assert eng.replay_events_processed == 1


@pytest.mark.asyncio
async def test_replay_pause_resume_and_stop_controls(mem_db):
    eng = IsolatedTestingEngine()
    events = _build_synthetic_nse_session_events("RELIANCE")
    start = await eng.start_replay_session(
        mem_db, trading_date_str="2026-12-18", symbols=["RELIANCE"], speed="1x", injected_events=events
    )
    assert start["ok"] is True
    assert eng.replay_status == "RUNNING"

    # Concurrent second replay must be blocked
    conflict = await eng.start_replay_session(
        mem_db, trading_date_str="2026-12-18", symbols=["TCS"], speed="1x", injected_events=events
    )
    assert conflict["ok"] is False

    p = eng.pause_replay(mem_db)
    assert p["ok"] is True and p["status"] == "PAUSED"

    r = eng.resume_replay(mem_db)
    assert r["ok"] is True and r["status"] == "RUNNING"

    s = await eng.stop_replay(mem_db)
    assert s["ok"] is True and s["status"] == "STOPPED"


# ----------------------------------------------------------------------
# C & D. Live Paper Testing, Risk, Execution & Charges Tests
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_live_paper_stale_duplicate_invalid_interruption_and_charges(mem_db):
    eng = IsolatedTestingEngine()
    st = await eng.start_live_paper_session(
        mem_db, symbols=["RELIANCE"], initial_capital=10000.0, allow_mock_feed=True
    )
    assert st["ok"] is True
    now = datetime(2026, 12, 18, 4, 30, 0, tzinfo=timezone.utc)

    # 1. Invalid price (high < low) rejected
    inv = eng.process_live_bar_event(
        mem_db, symbol="RELIANCE",
        bar=CandleBar(now, 500, 495, 502, 500, 10000, "5m", True, "direct", "TRUEDATA", "LIVE", "VALID"),
        now_utc=now,
    )
    assert inv["accepted"] is False and inv["reason"] == "INVALID_OHLC_PRICE"

    # 2. Valid bar accepted; identical timestamp rejected as duplicate
    ok_bar = CandleBar(now, 500, 503, 499, 502, 15000, "5m", True, "direct", "TRUEDATA", "LIVE", "VALID")
    res1 = eng.process_live_bar_event(mem_db, symbol="RELIANCE", bar=ok_bar, now_utc=now)
    assert res1["accepted"] is True
    dup = eng.process_live_bar_event(mem_db, symbol="RELIANCE", bar=ok_bar, now_utc=now + timedelta(seconds=5))
    assert dup["accepted"] is False and dup["reason"] == "DUPLICATE_OR_OUT_OF_ORDER_TIMESTAMP"

    # 3. Stale feed pauses new entries
    stale_bar = CandleBar(now + timedelta(seconds=10), 502, 504, 501, 503, 12000, "5m", True, "direct", "TRUEDATA", "LIVE", "VALID")
    stale_res = eng.process_live_bar_event(mem_db, symbol="RELIANCE", bar=stale_bar, now_utc=now + timedelta(minutes=10))
    assert stale_res["accepted"] is False and stale_res["reason"] == "STALE_FEED_PAUSED"
    assert eng.live_status == "DATA_STALE"

    # 4. Interruption marks session INTERRUPTED (never fails over to Groww/Yahoo)
    eng.mark_live_interrupted(mem_db, "TrueData WebSocket disconnected")
    assert eng.live_status == "INTERRUPTED"

    # 5. Verify hard stop-loss + statutory charges + results engine
    sess = mem_db.query(TestingSession).filter_by(id=st["session_id"]).first()
    tr = TestingPaperTrade(
        session_id=sess.id, run_id=sess.run_id, data_provider="TRUEDATA", data_mode="TRUEDATA_LIVE_PAPER",
        trading_date=now.astimezone(IST).date(), symbol="RELIANCE", strategy_code="orb_breakout_v1",
        side="LONG", quantity=10, signal_timestamp=now, entry_timestamp=now + timedelta(minutes=5),
        entry_price=Decimal("500.00"), stop_loss=Decimal("495.00"), target_price=Decimal("510.00"),
        market_regime="TRENDING_BULLISH", is_open=True,
    )
    mem_db.add(tr)
    mem_db.commit()

    # Same-bar SL + Target hit -> conservative rule assumes STOP_LOSS_HIT first!
    sl_bar = CandleBar(now + timedelta(minutes=10), 500, 512, 494, 508, 30000, "5m", True, "direct", "TRUEDATA", "LIVE", "VALID")
    closed = eng._check_and_manage_open_trades(
        mem_db, session=sess, bar=sl_bar, symbol="RELIANCE", sim_time=now + timedelta(minutes=10),
        slippage_bps=5.0, spread_bps=3.0,
    )
    assert len(closed) == 1
    assert closed[0]["exit_reason"] == "STOP_LOSS_HIT"
    assert closed[0]["net_pnl"] < 0

    metrics = compute_session_results(mem_db, sess.id)
    assert metrics["ok"] is True
    assert metrics["trading_performance"]["total_trades"] == 1
    assert metrics["trading_performance"]["total_charges"] > 0
    assert metrics["live_order_execution_enabled"] is False


# ----------------------------------------------------------------------
# E. Security & Credential Protection Tests
# ----------------------------------------------------------------------
def test_truedata_credentials_never_exposed_and_logs_redacted():
    eng = IsolatedTestingEngine()
    cfg_st = eng.adapter.get_config_status()
    assert "truedata_username" not in cfg_st
    assert "truedata_password" not in cfg_st
    assert "username" not in cfg_st
    assert "password" not in cfg_st
    assert cfg_st["production_failover_allowed"] is False

    # Verify log filter redacts TrueData credentials
    flt = SecretRedactingFilter()
    rec = logging.LogRecord(
        "test", logging.INFO, "", 0,
        "connecting truedata_username=mysecretuser truedata_password=supersecretpass",
        (), None,
    )
    flt.filter(rec)
    assert "mysecretuser" not in rec.msg
    assert "supersecretpass" not in rec.msg
    assert "[REDACTED]" in rec.msg
