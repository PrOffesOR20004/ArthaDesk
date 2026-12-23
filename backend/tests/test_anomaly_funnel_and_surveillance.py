"""Tests for Upgrade 1 (Three-Stage Full-NSE Anomaly Funnel) & Upgrade 2 (Advanced Position Surveillance)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.tables import (
    InstrumentMaster,
    MarketIndexSnapshot,
    MarketObservation,
    OHLCVCandle,
    PaperAccount,
    PaperPosition,
)
from app.providers.groww.client import GrowwCategoryRateLimiter
from app.services.position_surveillance import (
    AdvancedSurveillanceConfig,
    PositionSurveillanceEngine,
    PositionTelemetryTracker,
    SurveillanceInput,
    evaluate_broad_market_weakness,
    evaluate_single_position_surveillance,
)
from app.services.universe_scanner import AnomalyFunnelConfig, UniverseRollingScanner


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


def test_shared_rate_limiter_priority_headroom_and_stats():
    rl = GrowwCategoryRateLimiter()
    assert rl.remaining_minute_budget("live_data") == 300
    assert rl.has_background_headroom("live_data", needed=10) is True
    st = rl.stats()
    assert st["remaining_minute_budget"]["live_data"] == 300
    assert st["requests_last_60s"]["live_data"] == 0
    assert st["high_priority_reserve_pct"] == 0.20


def test_stage1_stage2_anomaly_funnel_catches_smallcap_and_isolates_yahoo_backup(mem_db):
    now = datetime.now(timezone.utc)
    # Small-cap non-NIFTY50 mover (universe_stage=5) with Groww OHLC + velocity spike
    tonbo = InstrumentMaster(
        exchange="NSE",
        segment="CASH",
        trading_symbol="TONBO",
        groww_symbol="NSE-TONBO",
        exchange_token="99001",
        company_name="Tonbo Imaging Limited",
        instrument_type="EQ",
        sector="Defence",
        universe_stage=5,
        is_index=False,
        is_active=True,
    )
    # Approaching breakout stock (within 0.4% of intraday high)
    approacher = InstrumentMaster(
        exchange="NSE",
        segment="CASH",
        trading_symbol="MIDCAPX",
        groww_symbol="NSE-MIDCAPX",
        exchange_token="99002",
        company_name="Midcap X Ltd",
        instrument_type="EQ",
        sector="Capital Goods",
        universe_stage=4,
        is_index=False,
        is_active=True,
    )
    # Yahoo-backup-only stock (no Groww observation)
    yahoo_only = InstrumentMaster(
        exchange="NSE",
        segment="CASH",
        trading_symbol="YBACKUP",
        groww_symbol="NSE-YBACKUP",
        exchange_token="99003",
        company_name="Yahoo Backup Ltd",
        instrument_type="EQ",
        sector="IT",
        universe_stage=3,
        is_index=False,
        is_active=True,
    )
    mem_db.add_all([tonbo, approacher, yahoo_only])
    mem_db.commit()

    # Two Groww observations for TONBO (~90s apart) -> +2.8% from open, +1.5% 2m velocity, breaking day high
    mem_db.add_all([
        MarketObservation(
            instrument_id=tonbo.id,
            source="groww_rest_ohlc",
            data_classification="LIVE",
            quality_status="PARTIAL_LTP_OHLC_NO_VOL",
            ltp=Decimal("506.00"),
            open_price=Decimal("500.00"),
            high_price=Decimal("507.00"),
            low_price=Decimal("498.00"),
            prev_close=Decimal("499.00"),
            volume=None,
            provider_timestamp=now - timedelta(seconds=90),
            received_at=now - timedelta(seconds=90),
        ),
        MarketObservation(
            instrument_id=tonbo.id,
            source="groww_rest_ohlc",
            data_classification="LIVE",
            quality_status="PARTIAL_LTP_OHLC_NO_VOL",
            ltp=Decimal("514.00"),
            open_price=Decimal("500.00"),
            high_price=Decimal("514.20"),
            low_price=Decimal("498.00"),
            prev_close=Decimal("499.00"),
            volume=None,
            provider_timestamp=now,
            received_at=now,
        ),
        # Approacher: +1.1% from open, within 0.3% of day high (500.00 vs 501.50)
        MarketObservation(
            instrument_id=approacher.id,
            source="groww_rest_ohlc",
            data_classification="LIVE",
            quality_status="PARTIAL_LTP_OHLC_NO_VOL",
            ltp=Decimal("500.00"),
            open_price=Decimal("494.50"),
            high_price=Decimal("501.50"),
            low_price=Decimal("492.00"),
            prev_close=Decimal("494.00"),
            volume=None,
            provider_timestamp=now,
            received_at=now,
        ),
        # Yahoo backup only: +3.2% from open
        MarketObservation(
            instrument_id=yahoo_only.id,
            source="yahoo_finance_demo_quote",
            data_classification="DELAYED",
            quality_status="VALID",
            ltp=Decimal("206.40"),
            open_price=Decimal("200.00"),
            high_price=Decimal("206.50"),
            low_price=Decimal("199.50"),
            prev_close=Decimal("200.00"),
            volume=150000,
            provider_timestamp=now,
            received_at=now,
        ),
    ])
    mem_db.commit()

    scanner = UniverseRollingScanner()
    anomalies = scanner.detect_stage1_anomalies(
        mem_db,
        [tonbo, approacher, yahoo_only],
        config=AnomalyFunnelConfig(),
        allow_yahoo_backup=True,
    )
    by_sym = {a["symbol"]: a for a in anomalies}

    assert "TONBO" in by_sym
    assert "MOVE_FROM_OPEN" in by_sym["TONBO"]["anomaly_triggers"]
    assert "PRICE_VELOCITY_2M" in by_sym["TONBO"]["anomaly_triggers"]
    assert "INTRADAY_HIGH_BREAKOUT" in by_sym["TONBO"]["anomaly_triggers"]
    assert by_sym["TONBO"]["source_tier"] == "GROWW_PRIMARY"
    assert by_sym["TONBO"]["confidence_downgraded"] is False

    assert "MIDCAPX" in by_sym
    assert "APPROACHING_BREAKOUT" in by_sym["MIDCAPX"]["anomaly_triggers"]

    assert "YBACKUP" in by_sym
    assert by_sym["YBACKUP"]["source_tier"] == "YAHOO_BACKUP"
    assert by_sym["YBACKUP"]["confidence_downgraded"] is True
    assert by_sym["YBACKUP"]["live_actionable"] is False


def test_stage3_validation_filters_illiquid_and_validates_genuine_breakout(mem_db):
    now = datetime.now(timezone.utc)
    good = InstrumentMaster(
        exchange="NSE", segment="CASH", trading_symbol="GOODBRK", groww_symbol="NSE-GOODBRK",
        exchange_token="88001", company_name="Good Breakout Ltd", instrument_type="EQ",
        sector="IT", universe_stage=5, is_index=False, is_active=True,
    )
    illiquid = InstrumentMaster(
        exchange="NSE", segment="CASH", trading_symbol="THINSPIKE", groww_symbol="NSE-THINSPIKE",
        exchange_token="88002", company_name="Thin Spike Ltd", instrument_type="EQ",
        sector="Metals", universe_stage=5, is_index=False, is_active=True,
    )
    mem_db.add_all([good, illiquid])
    mem_db.commit()

    # Full Groww quote for GOODBRK: high liquidity, tight spread, verified volume
    mem_db.add(
        MarketObservation(
            instrument_id=good.id, source="groww_rest_quote", data_classification="LIVE",
            quality_status="VALID", ltp=Decimal("520.00"), open_price=Decimal("500.00"),
            high_price=Decimal("520.50"), low_price=Decimal("499.00"), prev_close=Decimal("500.00"),
            volume=200000, traded_value=Decimal("102000000.00"),
            bid_price=Decimal("519.90"), ask_price=Decimal("520.10"),
            bid_qty=500, ask_qty=450, provider_timestamp=now, received_at=now,
            raw_metadata={"depth_buy_qty_5": 2500, "depth_sell_qty_5": 2000},
        )
    )
    # 25 rising 5m Groww candles with strong breakout volume on last bar
    base_ts = now - timedelta(minutes=5 * 26)
    for i in range(25):
        px = 500.0 + i * 0.8
        vol = 12000 if i < 24 else 45000  # >3x RVOL on breakout bar
        mem_db.add(
            OHLCVCandle(
                instrument_id=good.id, interval="5m", session_date=date.today(),
                timestamp=base_ts + timedelta(minutes=5 * i),
                open=Decimal(f"{px - 0.5:.2f}"), high=Decimal(f"{px + 0.7:.2f}"),
                low=Decimal(f"{px - 0.6:.2f}"), close=Decimal(f"{px + 0.5:.2f}"),
                volume=vol, volume_source="direct", is_complete=True,
                source="groww_historical_candles", data_classification="HISTORICAL", quality_status="VALID",
            )
        )

    # Illiquid wide-spread spike with no candles
    mem_db.add(
        MarketObservation(
            instrument_id=illiquid.id, source="groww_rest_quote", data_classification="LIVE",
            quality_status="VALID", ltp=Decimal("105.00"), open_price=Decimal("100.00"),
            high_price=Decimal("105.50"), low_price=Decimal("99.50"), prev_close=Decimal("100.00"),
            volume=500, traded_value=Decimal("52500.00"),
            bid_price=Decimal("103.50"), ask_price=Decimal("106.50"),
            provider_timestamp=now, received_at=now,
        )
    )
    mem_db.commit()

    scanner = UniverseRollingScanner()
    res = scanner.validate_promoted_candidates(mem_db, symbols=["GOODBRK", "THINSPIKE"], mode="GROWW_LIVE")
    by_sym = {c["symbol"]: c for c in res["candidates"]}

    assert by_sym["GOODBRK"]["validation_status"] == "VALIDATED_FOR_STRATEGY_ENGINE"
    assert by_sym["GOODBRK"]["rvol"] is not None and by_sym["GOODBRK"]["rvol"] >= 1.5
    assert by_sym["THINSPIKE"]["validation_status"] == "FILTERED_OUT"
    assert any("ILLIQUID" in r for r in by_sym["THINSPIKE"]["rejection_reasons"])
    assert any("WIDE_BID_ASK_SPREAD" in r for r in by_sym["THINSPIKE"]["rejection_reasons"])


def test_position_telemetry_heavy_selling_order_book_and_resets():
    tracker = PositionTelemetryTracker()
    cfg = AdvancedSurveillanceConfig(sell_volume_surge_multiplier=2.5, order_book_sell_ratio_threshold=0.72)
    t0 = datetime(2026, 12, 22, 5, 0, 0, tzinfo=timezone.utc)

    # Seed 4 baseline samples (~100 vol/sec)
    for i in range(4):
        out = tracker.record_and_analyze(
            key="PAPER:1:RELIANCE", side="BUY", ts=t0 + timedelta(seconds=i * 4),
            ltp=1300.0 + i * 0.2, cumulative_volume=10000 + i * 400,
            buy_depth_5=3000, sell_depth_5=2500, unrealised_pnl_inr=50.0 + i * 15.0, cfg=cfg,
        )
        assert out["heavy_selling_detected"] is False
        assert out["order_book_pressure_detected"] is False

    # Duplicate timestamp must be safely ignored
    dup = tracker.record_and_analyze(
        key="PAPER:1:RELIANCE", side="BUY", ts=t0 + timedelta(seconds=12),
        ltp=1295.0, cumulative_volume=15000, buy_depth_5=500, sell_depth_5=5000,
        unrealised_pnl_inr=10.0, cfg=cfg,
    )
    assert dup["heavy_selling_detected"] is False

    # Heavy selling surge: 1800 vol in 4s = 450 vol/sec (4.5x baseline) while price drops & sell depth = 82% & bid shrinks
    surge = tracker.record_and_analyze(
        key="PAPER:1:RELIANCE", side="BUY", ts=t0 + timedelta(seconds=16),
        ltp=1298.5, cumulative_volume=13000, buy_depth_5=900, sell_depth_5=4100,
        unrealised_pnl_inr=45.0, cfg=cfg,
    )
    assert surge["heavy_selling_detected"] is True
    assert surge["volume_pace_ratio"] >= 2.5
    assert surge["order_book_pressure_detected"] is True
    assert surge["order_book_sell_ratio"] >= 0.72
    assert surge["mfe_peak_inr"] == 95.0
    assert surge["mfe_giveback_pct"] is not None and surge["mfe_giveback_pct"] > 50.0

    # Cumulative volume reset (lower than previous) must NOT falsely trigger
    reset = tracker.record_and_analyze(
        key="PAPER:1:RELIANCE", side="BUY", ts=t0 + timedelta(seconds=20),
        ltp=1297.0, cumulative_volume=100, buy_depth_5=900, sell_depth_5=4100,
        unrealised_pnl_inr=30.0, cfg=cfg,
    )
    assert reset["heavy_selling_detected"] is False


def test_surveillance_features_a_b_c_d_and_short_direction_safety():
    now = datetime(2026, 12, 22, 5, 30, 0, tzinfo=timezone.utc)

    # 1. MFE giveback ALONE (no confirming signals) must NOT trigger URGENT EXIT REVIEW
    mfe_only = evaluate_single_position_surveillance(
        SurveillanceInput(
            symbol="SIEMENS", exchange="NSE", product="MIS", side="BUY", net_quantity=5,
            average_price=3900.0, current_ltp=3910.0, price_source="groww_rest_quote",
            price_timestamp=now, broker_sync_timestamp=now, broker_connected=True,
            reconciliation_status="PAPER_SIMULATOR", stop_loss=3880.0, vwap=3905.0,
            mfe_peak_inr=120.0, mfe_giveback_pct=58.0, mfe_giveback_threshold_pct=35.0,
            market_is_open=True, now_utc=now,
        )
    )
    assert mfe_only["suggested_action"] != "URGENT EXIT REVIEW"
    assert not any(a["event_type"] == "MFE_GIVEBACK_URGENT_EXIT" for a in mfe_only["triggered_alerts"])

    # 2. MFE giveback + Heavy Selling + VWAP breakdown -> URGENT EXIT REVIEW + HEAVY SELLING DETECTED
    mfe_confirmed = evaluate_single_position_surveillance(
        SurveillanceInput(
            symbol="SIEMENS", exchange="NSE", product="MIS", side="BUY", net_quantity=5,
            average_price=3900.0, current_ltp=3908.0, price_source="groww_rest_quote",
            price_timestamp=now, broker_sync_timestamp=now, broker_connected=True,
            reconciliation_status="PAPER_SIMULATOR", stop_loss=3880.0, vwap=3912.0,
            latest_completed_close=3908.0, heavy_selling_detected=True, volume_pace_ratio=3.4,
            order_book_pressure_detected=True, order_book_sell_ratio=0.78, bid_depth_shrinking=True,
            mfe_peak_inr=120.0, mfe_giveback_pct=66.7, mfe_giveback_threshold_pct=35.0,
            broad_market_selloff=True, nifty_change_window_pct=-0.31, nifty_below_vwap=True,
            market_is_open=True, now_utc=now,
        )
    )
    ev_types = {a["event_type"] for a in mfe_confirmed["triggered_alerts"]}
    assert mfe_confirmed["suggested_action"] == "URGENT EXIT REVIEW"
    assert "HEAVY_SELLING_DETECTED" in ev_types
    assert "SELL_SIDE_ORDER_BOOK_PRESSURE" in ev_types
    assert "MFE_GIVEBACK_URGENT_EXIT" in ev_types
    assert "MARKET_WIDE_SELLOFF" in ev_types
    assert mfe_confirmed["live_order_execution_enabled"] is False

    # 3. Broad-market selloff must NOT apply long warning to a SHORT position!
    short_pos = evaluate_single_position_surveillance(
        SurveillanceInput(
            symbol="TCS", exchange="NSE", product="MIS", side="SHORT", net_quantity=-5,
            average_price=4000.0, current_ltp=3985.0, price_source="groww_rest_quote",
            price_timestamp=now, broker_sync_timestamp=now, broker_connected=True,
            reconciliation_status="PAPER_SIMULATOR", stop_loss=4020.0, vwap=3995.0,
            broad_market_selloff=True, nifty_change_window_pct=-0.35, nifty_below_vwap=True,
            market_is_open=True, now_utc=now,
        )
    )
    short_evs = {a["event_type"] for a in short_pos["triggered_alerts"]}
    assert "MARKET_WIDE_SELLOFF" not in short_evs
    assert short_pos["suggested_action"] == "HOLD"


@pytest.mark.asyncio
async def test_open_paper_positions_surveillance_and_broad_market_weakness(mem_db):
    now = datetime(2026, 12, 22, 5, 30, 0, tzinfo=timezone.utc)
    # Seed NIFTY decline of -0.32% over 4 minutes
    mem_db.add_all([
        MarketIndexSnapshot(
            symbol="NIFTY", exchange="NSE", value=Decimal("24500.00"),
            source="groww_rest_quote", data_classification="LIVE",
            recorded_at=now - timedelta(minutes=4),
        ),
        MarketIndexSnapshot(
            symbol="NIFTY", exchange="NSE", value=Decimal("24421.60"),
            source="groww_rest_quote", data_classification="LIVE",
            recorded_at=now,
        ),
    ])
    inst = InstrumentMaster(
        exchange="NSE", segment="CASH", trading_symbol="RELIANCE", groww_symbol="NSE-RELIANCE",
        exchange_token="2885", company_name="Reliance Industries Limited", instrument_type="EQ",
        sector="Energy", universe_stage=1, is_index=False, is_active=True,
    )
    acct = PaperAccount(name="Default Paper Account", starting_capital=Decimal("10000.00"), available_cash=Decimal("7400.00"))
    mem_db.add_all([inst, acct])
    mem_db.commit()

    mem_db.add(
        PaperPosition(
            account_id=acct.id, trading_symbol="RELIANCE", exchange="NSE",
            product="INTRADAY", side="LONG", quantity=2, average_entry_price=Decimal("1300.00"),
            stop_loss=Decimal("1285.00"), target_price=Decimal("1330.00"), is_open=True,
        )
    )
    mem_db.add(
        MarketObservation(
            instrument_id=inst.id, source="groww_rest_quote", data_classification="LIVE",
            quality_status="VALID", ltp=Decimal("1298.00"), volume=500000,
            provider_timestamp=now, received_at=now,
        )
    )
    mem_db.commit()

    mkt = evaluate_broad_market_weakness(mem_db, sector="Energy", now_utc=now)
    assert mkt["market_selloff_detected"] is True
    assert mkt["nifty_change_window_pct"] <= -0.25

    eng = PositionSurveillanceEngine()
    snap = await eng.evaluate_open_paper_positions(mem_db, now_utc=now)
    assert snap["open_paper_count"] == 1
    assert snap["live_order_execution_enabled"] is False
    item = snap["paper_open_positions_surveillance"][0]
    assert item["position_domain"] == "PAPER_SIMULATOR"
    assert any(a["event_type"] == "MARKET_WIDE_SELLOFF" for a in item["triggered_alerts"])
    summary = eng.get_warning_summary()
    assert summary["open_paper_positions_count"] == 1
    assert summary["active_warnings"]["market_weakness_warnings"] == 1
