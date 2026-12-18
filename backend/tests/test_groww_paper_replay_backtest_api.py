"""Integration & edge-case tests for Groww Adapter, Paper Simulator, Zero-Leakage Replay, Backtesting & FastAPI Routes."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app import database
from app.config import IST, SecretRedactingFilter
from app.main import app, bootstrap_database
from app.models.tables import InstrumentMaster, OHLCVCandle
from app.providers.base import LiveExecutionProhibitedError
from app.providers.groww.client import GrowwAPIClient, compute_next_6am_ist
from app.providers.groww.feed import GrowwFeedManager, MarketStreamHub
from app.providers.groww.instruments import parse_and_sync_groww_instruments_csv
from app.security import decrypt_secret, encrypt_secret, mask_secret
from app.services.backtest_service import run_historical_backtest
from app.services.paper_trading import (
    get_or_create_default_paper_account,
    place_paper_order,
    reset_paper_account,
    try_fill_paper_order,
)
from app.services.replay_service import create_replay_session, evaluate_replay_frame


@pytest.fixture(scope="module")
def test_db(tmp_path_factory):
    db_file = tmp_path_factory.mktemp("db") / "test_stockpredic.sqlite"
    eng = database.reconfigure_engine(f"sqlite:///{db_file}")
    database.Base.metadata.drop_all(bind=eng)
    bootstrap_database()
    yield
    eng.dispose()


def test_groww_live_execution_is_hard_blocked():
    client = GrowwAPIClient(access_token="dummy")

    for coro in (client.place_order(), client.modify_order(), client.cancel_order()):
        with pytest.raises(LiveExecutionProhibitedError):
            coro.send(None)


def test_groww_token_6am_ist_expiry_and_secret_encryption():
    # At 10:00 AM IST Dec 16 -> expires 06:00 AM IST Dec 17
    exp = compute_next_6am_ist(datetime(2026, 12, 16, 10, 0, tzinfo=IST)).astimezone(IST)
    assert exp.date() == date(2026, 12, 17) and exp.hour == 6 and exp.minute == 0

    enc = encrypt_secret("super-secret-groww-token")
    assert enc != "super-secret-groww-token"
    assert decrypt_secret(enc) == "super-secret-groww-token"
    assert "super-secret" not in mask_secret("super-secret-groww-token")


def test_groww_feed_manager_dedup_out_of_order_and_subscription_cap():
    mgr = GrowwFeedManager(MarketStreamHub())
    # Cap at 1,000 instruments
    bulk = [{"exchange_token": str(i), "trading_symbol": f"SYM{i}"} for i in range(1005)]
    sub = mgr.subscribe(bulk)
    assert sub["added"] == 1000 and sub["rejected"] == 5

    t1 = datetime(2026, 12, 16, 4, 0, 10, tzinfo=timezone.utc)
    ok, msg = mgr.ingest_tick("2885", "RELIANCE", "NSE", Decimal("2500.00"), t1, received_at=t1)
    assert ok and msg == "ACCEPTED"

    # Duplicate dropped
    ok_dup, msg_dup = mgr.ingest_tick("2885", "RELIANCE", "NSE", Decimal("2500.00"), t1, received_at=t1)
    assert not ok_dup and msg_dup == "DUPLICATE_DROPPED" and mgr.dropped_duplicates == 1

    # Out-of-order dropped
    ok_ooo, msg_ooo = mgr.ingest_tick("2885", "RELIANCE", "NSE", Decimal("2499.00"), t1 - timedelta(seconds=5), received_at=t1)
    assert not ok_ooo and msg_ooo == "OUT_OF_ORDER_DROPPED" and mgr.dropped_out_of_order == 1

    # Freshness check
    assert mgr.is_tick_fresh("2885", now=t1 + timedelta(seconds=5)) is True
    assert mgr.is_tick_fresh("2885", now=t1 + timedelta(seconds=30)) is False


def test_paper_trading_conservative_limit_partial_fill_short_and_reset(test_db):
    db = database.SessionLocal()
    try:
        reset_paper_account(db, Decimal("100000"), confirm_reset=True)
        # 1. Delivery short must be REJECTED
        rej = place_paper_order(db, "RELIANCE", "SELL", "MARKET", 10, Decimal("2500"), product="DELIVERY")
        assert rej["status"] == "REJECTED"

        # 2. Conservative LIMIT BUY @ 2500: touching 2500 does NOT fill!
        lim = place_paper_order(db, "RELIANCE", "BUY", "LIMIT", 10, observed_price=Decimal("2500"), limit_price=Decimal("2500"))
        assert lim["status"] == "PENDING"

        # Strictly crossing below 2500 (2499.50) WITH low volume (50 -> 10% cap = 5 shares) -> PARTIAL fill!
        acc = get_or_create_default_paper_account(db)
        from app.models.tables import PaperOrder
        order = db.query(PaperOrder).filter_by(id=lim["order_id"]).first()
        filled = try_fill_paper_order(db, acc, order, observed_price=Decimal("2499.50"), observed_volume=50)
        db.commit()
        assert filled and order.status == "PARTIAL" and order.filled_quantity == 5

        # Complete remaining 5 shares
        filled2 = try_fill_paper_order(db, acc, order, observed_price=Decimal("2499.00"), observed_volume=100)
        db.commit()
        assert filled2 and order.status == "FILLED" and order.filled_quantity == 10

        # Close LONG @ 2550 -> positive realised net P&L after charges
        close_res = place_paper_order(db, "RELIANCE", "SELL", "MARKET", 10, observed_price=Decimal("2550"))
        assert close_res["status"] == "FILLED"
        db.refresh(acc)
        assert acc.realised_pnl > Decimal("0") and acc.total_charges_paid > Decimal("0")

        # Reset requires explicit confirmation
        with pytest.raises(ValueError):
            reset_paper_account(db, Decimal("100000"), confirm_reset=False)
        rst = reset_paper_account(db, Decimal("250000"), confirm_reset=True)
        assert rst["starting_capital"] == "250000.00"
    finally:
        db.close()


def test_replay_zero_lookahead_and_conservative_backtest(test_db):
    db = database.SessionLocal()
    try:
        # Insert controlled multi-session 5m candles for RELIANCE
        inst = db.query(InstrumentMaster).filter_by(exchange="NSE", trading_symbol="RELIANCE").first()
        assert inst is not None
        db.query(OHLCVCandle).filter_by(instrument_id=inst.id).delete()
        db.commit()

        # 3 prior sessions for time-of-day baseline + 1 target session with ORB breakout & same-bar SL+Target test
        for d in (date(2026, 12, 9), date(2026, 12, 10), date(2026, 12, 11)):
            s = datetime(d.year, d.month, d.day, 9, 15, tzinfo=IST)
            for j in range(10):
                ts = (s + timedelta(minutes=5 * j)).astimezone(timezone.utc)
                db.add(
                    OHLCVCandle(
                        instrument_id=inst.id, interval="5m", session_date=d, timestamp=ts,
                        open=Decimal("1000"), high=Decimal("1004"), low=Decimal("998"), close=Decimal("1002"),
                        volume=10000, volume_source="direct", is_complete=True, source="groww_historical_range",
                    )
                )

        target_d = date(2026, 12, 14)
        s0 = datetime(2026, 12, 14, 9, 15, tzinfo=IST)
        # OR: 1000..1010 (ORH=1010, ORL=1000, Mid=1005)
        day_spec = [
            (1002, 1008, 1000, 1006, 11000),  # 09:15
            (1006, 1010, 1004, 1009, 12000),  # 09:20
            (1009, 1009.5, 1005, 1008, 10500), # 09:25 (OR complete)
            (1008, 1016, 1008, 1015, 25000),  # 09:30 -> Confirmed ORB breakout! SL=1005, T2=1035
            (1015, 1020, 1014, 1018, 15000),  # 09:35 -> Entry on next open (1015)
            (1018, 1040, 1002, 1038, 18000),  # 09:40 -> BOTH stop (1005) and target (1035) inside bar! Must assume STOP hit first!
        ]
        for j, (o, h, l, c, v) in enumerate(day_spec):
            ts = (s0 + timedelta(minutes=5 * j)).astimezone(timezone.utc)
            db.add(
                OHLCVCandle(
                    instrument_id=inst.id, interval="5m", session_date=target_d, timestamp=ts,
                    open=Decimal(str(o)), high=Decimal(str(h)), low=Decimal(str(l)), close=Decimal(str(c)),
                    volume=v, volume_source="direct", is_complete=True, source="groww_historical_range",
                )
            )
        db.commit()

        # 1. Verify Replay Zero Look-Ahead Leakage & Single-Session Cursor Alignment (v0.7.2)
        sess = create_replay_session(db, "RELIANCE", target_d, "5m", "orb_breakout_v1")
        sid = sess["session_id"]
        frame_at_or = evaluate_replay_frame(db, sid, cursor_index=2)  # Right at 09:25 (bar 2 of target_d; prior warmup isolated)
        assert len(frame_at_or["visible_candles"]) == 3
        assert frame_at_or["session_date_verified"] is True
        assert frame_at_or["selected_strategy"]["state"] == "WATCH"  # Future 09:30 breakout MUST NOT leak!

        frame_at_bo = evaluate_replay_frame(db, sid, cursor_index=3)  # At 09:30 breakout bar
        assert frame_at_bo["selected_strategy"]["state"] == "CONFIRMED BY RULES"

        # 2. Verify Backtest Conservative Same-Bar Stop-First Assumption & Cost Deduction
        bt = run_historical_backtest(
            db,
            name="ORB Conservative Verification",
            strategy_code="orb_breakout_v1",
            symbols=["RELIANCE"],
            start_date=date(2026, 12, 9),
            end_date=date(2026, 12, 14),
            interval="5m",
        )
        assert bt["total_trades"] == 1
        assert bt["trades_log"][0]["exit_reason"] == "STOP_LOSS_CONSERVATIVE_SAME_BAR"
        assert Decimal(bt["net_pnl"]) < Decimal(bt["gross_pnl"])
        assert Decimal(bt["total_charges"]) > Decimal("0")
    finally:
        db.close()


from app.api import auth as api_auth
from app.api import groww as api_groww
from app.api import market as api_market
from app.api import paper as api_paper
from app.api import portfolio as api_portfolio
from app.api import replay_backtest as api_rb
from app.api import strategies as api_strat
from app.api import workspace as api_ws


def test_instrument_csv_parser_and_fastapi_endpoints(test_db):
    db = database.SessionLocal()
    try:
        csv_sample = (
            "exchange,segment,trading_symbol,groww_symbol,exchange_token,name,isin,instrument_type,tick_size,lot_size\n"
            "NSE,CASH,RELIANCE,NSE-RELIANCE,2885,Reliance Industries Ltd,INE002A01018,EQ,0.05,1\n"
            "NSE,FNO,NIFTY26DEC25000CE,NSE-NIFTY-26Dec26-25000-CE,99999,NIFTY OPT,,CE,0.05,75\n"
        )
        res = parse_and_sync_groww_instruments_csv(db, csv_sample)
        assert res["updated"] + res["inserted"] == 1 and res["skipped"] == 1  # FNO skipped

        # Verify all major API route handlers end-to-end against DB
        assert api_auth.health_check()["live_order_execution_enabled"] is False
        assert api_auth.get_user_settings(db)["capital_configured"] is False
        assert api_groww.get_groww_status(db)["entitlements"]["live_order_execution"] is False
        assert api_market.market_overview(1, db)["provider_status"] == "DISCONNECTED"
        assert len(api_market.market_sectors(db)["sectors"]) >= 10
        assert api_market.stock_screener(1, None, None, None, None, None, db)["universe_total"] >= 50
        assert "workflow_stages" in api_market.daily_plan(None, db)
        assert api_market.individual_stock_analysis("RELIANCE", "5m", "NSE", db)["instrument"]["symbol"] == "RELIANCE"
        assert len(api_strat.list_strategy_definitions(db)["strategies"]) >= 6
        assert "candidates" in api_strat.run_multi_strategy_scan(1, None, None, db)
        assert api_strat.short_term_opportunities(db)["module"] == "SHORT_TERM_SAME_DAY_TO_2_TRADING_DAYS"
        assert api_portfolio.portfolio_overview(db)["domain_label"] == "ACTUAL_GROWW_PORTFOLIO"
        assert api_paper.paper_dashboard(db)["domain_label"] == "PAPER_SIMULATED"
        assert isinstance(api_rb.list_available_historical_sessions(db), list)
        assert isinstance(api_rb.list_backtests(db), list)
        assert len(api_ws.list_watchlists(db)) >= 8
        assert "history" in api_ws.list_alerts(db)
        assert isinstance(api_ws.list_journal(None, db), list)
        assert "paper_simulated" in api_ws.performance_analytics(db)
    finally:
        db.close()

    # Verify secret redaction in logs
    filt = SecretRedactingFilter()
    import logging
    rec = logging.LogRecord("test", logging.INFO, "", 0, "Header Authorization: Bearer abcdef123456 api_secret=topsecret", (), None)
    filt.filter(rec)
    assert "abcdef123456" not in rec.msg and "topsecret" not in rec.msg
