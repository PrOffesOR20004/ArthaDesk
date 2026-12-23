"""Tests proving full-NSE market discovery independent of watchlist, repeated momentum continuation, and missed-opportunity audit."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import get_settings
from app.database import Base
from app.models.tables import InstrumentMaster, MarketObservation, OHLCVCandle
from app.quant.data_quality import CandleBar
from app.quant.decision_engine import evaluate_universe_decisions
from app.services.universe_scanner import (
    AnomalyFunnelConfig,
    UniverseRollingScanner,
    detect_intraday_momentum_continuation,
    run_missed_opportunity_audit,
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


def _seed_candles(db, inst_id: int, start_utc: datetime, prices: list[tuple[float, float, float, float, int]], source: str = "groww_historical_candles"):
    for i, (o, h, l, c, v) in enumerate(prices):
        ts = start_utc + timedelta(minutes=5 * i)
        db.add(
            OHLCVCandle(
                instrument_id=inst_id,
                interval="5m",
                session_date=ts.date(),
                timestamp=ts,
                open=Decimal(f"{o:.2f}"),
                high=Decimal(f"{h:.2f}"),
                low=Decimal(f"{l:.2f}"),
                close=Decimal(f"{c:.2f}"),
                volume=v,
                volume_source="direct",
                is_complete=True,
                source=source,
                data_classification="HISTORICAL",
                quality_status="VALID",
            )
        )


def test_non_watchlist_stage5_bullish_and_bearish_stocks_enter_decision_engine(mem_db):
    """Proves a universe_stage=5 stock outside ANY watchlist is discovered, promoted, and evaluated."""
    now = datetime.now(timezone.utc)
    bull_inst = InstrumentMaster(
        exchange="NSE", segment="CASH", trading_symbol="OUTSIDEBUY", groww_symbol="NSE-OUTSIDEBUY",
        exchange_token="70001", company_name="Outside Watchlist Bull Ltd", instrument_type="EQ",
        sector="Auto", universe_stage=5, is_index=False, is_active=True,
    )
    bear_inst = InstrumentMaster(
        exchange="NSE", segment="CASH", trading_symbol="OUTSIDESELL", groww_symbol="NSE-OUTSIDESELL",
        exchange_token="70002", company_name="Outside Watchlist Bear Ltd", instrument_type="EQ",
        sector="Metals", universe_stage=5, is_index=False, is_active=True,
    )
    illiquid_inst = InstrumentMaster(
        exchange="NSE", segment="CASH", trading_symbol="THINVOL", groww_symbol="NSE-THINVOL",
        exchange_token="70003", company_name="Thin Volume Ltd", instrument_type="EQ",
        sector="IT", universe_stage=5, is_index=False, is_active=True,
    )
    stale_inst = InstrumentMaster(
        exchange="NSE", segment="CASH", trading_symbol="STALEMOVER", groww_symbol="NSE-STALEMOVER",
        exchange_token="70004", company_name="Stale Mover Ltd", instrument_type="EQ",
        sector="Pharma", universe_stage=5, is_index=False, is_active=True,
    )
    yahoo_inst = InstrumentMaster(
        exchange="NSE", segment="CASH", trading_symbol="YAHOOBACKUP", groww_symbol="NSE-YAHOOBACKUP",
        exchange_token="70005", company_name="Yahoo Backup Only Ltd", instrument_type="EQ",
        sector="Energy", universe_stage=5, is_index=False, is_active=True,
    )
    mem_db.add_all([bull_inst, bear_inst, illiquid_inst, stale_inst, yahoo_inst])
    mem_db.commit()

    # Fresh Groww quotes + 25 rising bars for OUTSIDEBUY, falling bars for OUTSIDESELL
    mem_db.add_all([
        MarketObservation(
            instrument_id=bull_inst.id, source="groww_rest_quote", data_classification="LIVE",
            quality_status="VALID", ltp=Decimal("1045.00"), open_price=Decimal("1000.00"),
            high_price=Decimal("1046.00"), low_price=Decimal("998.00"), prev_close=Decimal("1000.00"),
            change_pct=4.5, volume=400000, traded_value=Decimal("410000000.00"),
            bid_price=Decimal("1044.90"), ask_price=Decimal("1045.10"),
            provider_timestamp=now, received_at=now,
        ),
        MarketObservation(
            instrument_id=bear_inst.id, source="groww_rest_quote", data_classification="LIVE",
            quality_status="VALID", ltp=Decimal("955.00"), open_price=Decimal("1000.00"),
            high_price=Decimal("1002.00"), low_price=Decimal("954.00"), prev_close=Decimal("1000.00"),
            change_pct=-4.5, volume=420000, traded_value=Decimal("405000000.00"),
            bid_price=Decimal("954.90"), ask_price=Decimal("955.10"),
            provider_timestamp=now, received_at=now,
        ),
        MarketObservation(
            instrument_id=illiquid_inst.id, source="groww_rest_quote", data_classification="LIVE",
            quality_status="VALID", ltp=Decimal("105.00"), open_price=Decimal("100.00"),
            high_price=Decimal("105.50"), low_price=Decimal("99.50"), prev_close=Decimal("100.00"),
            change_pct=5.0, volume=200, traded_value=Decimal("21000.00"),
            bid_price=Decimal("103.00"), ask_price=Decimal("107.00"),
            provider_timestamp=now, received_at=now,
        ),
        MarketObservation(
            instrument_id=stale_inst.id, source="groww_rest_quote", data_classification="LIVE",
            quality_status="STALE", ltp=Decimal("520.00"), open_price=Decimal("500.00"),
            high_price=Decimal("521.00"), low_price=Decimal("499.00"), prev_close=Decimal("500.00"),
            change_pct=4.0, volume=100000, traded_value=Decimal("52000000.00"),
            provider_timestamp=now - timedelta(hours=3), received_at=now - timedelta(hours=3),
        ),
        MarketObservation(
            instrument_id=yahoo_inst.id, source="yahoo_finance_demo_quote", data_classification="DELAYED",
            quality_status="VALID", ltp=Decimal("315.00"), open_price=Decimal("300.00"),
            high_price=Decimal("316.00"), low_price=Decimal("299.00"), prev_close=Decimal("300.00"),
            change_pct=5.0, volume=250000, traded_value=Decimal("78000000.00"),
            provider_timestamp=now, received_at=now,
        ),
    ])
    start_ts = now - timedelta(minutes=5 * 26)
    _seed_candles(mem_db, bull_inst.id, start_ts, [(1000 + i * 1.8, 1002 + i * 1.8, 999 + i * 1.8, 1001.5 + i * 1.8, 25000 if i < 24 else 80000) for i in range(25)])
    _seed_candles(mem_db, bear_inst.id, start_ts, [(1000 - i * 1.8, 1001 - i * 1.8, 998 - i * 1.8, 998.5 - i * 1.8, 25000 if i < 24 else 80000) for i in range(25)])
    mem_db.commit()

    # 1. Stage 1->2 discovers BOTH non-watchlist stocks & isolates Yahoo backup
    scanner = UniverseRollingScanner()
    anoms = scanner.detect_stage1_anomalies(
        mem_db, [bull_inst, bear_inst, illiquid_inst, stale_inst, yahoo_inst],
        config=AnomalyFunnelConfig(), allow_yahoo_backup=True,
    )
    a_map = {a["symbol"]: a for a in anoms}
    assert "OUTSIDEBUY" in a_map and a_map["OUTSIDEBUY"]["direction_bias"] == "BULLISH"
    assert "OUTSIDESELL" in a_map and a_map["OUTSIDESELL"]["direction_bias"] == "BEARISH"
    assert a_map["YAHOOBACKUP"]["live_actionable"] is False
    assert a_map["YAHOOBACKUP"]["confidence_downgraded"] is True

    # 2. Decision engine (even with default stage=1!) MUST include universe_stage=5 dynamic stocks
    dec_pack = evaluate_universe_decisions(mem_db, mode="GROWW_LIVE", stage=1, interval="5m")
    evaluated_syms = {d["symbol"] for d in dec_pack["decisions"]}
    assert "OUTSIDEBUY" in evaluated_syms
    assert "OUTSIDESELL" in evaluated_syms

    # 3. Stage 3 validates liquid breakout/breakdown and rejects illiquid spike
    s3 = scanner.validate_promoted_candidates(
        mem_db, symbols=["OUTSIDEBUY", "OUTSIDESELL", "THINVOL"], mode="GROWW_LIVE"
    )
    s3_map = {c["symbol"]: c for c in s3["candidates"]}
    assert s3_map["OUTSIDEBUY"]["validation_status"] == "VALIDATED_FOR_STRATEGY_ENGINE"
    assert s3_map["OUTSIDESELL"]["validation_status"] == "VALIDATED_FOR_STRATEGY_ENGINE"
    assert s3_map["THINVOL"]["validation_status"] == "FILTERED_OUT"
    assert any("ILLIQUID" in r for r in s3_map["THINVOL"]["rejection_reasons"])

    # 4. Missed opportunity audit runs cleanly across big movers
    audit = run_missed_opportunity_audit(mem_db, mode="GROWW_LIVE", min_move_pct=2.5)
    assert audit["total_big_movers_audited"] >= 2
    assert get_settings().live_order_execution_enabled is False


def test_repeated_momentum_continuation_fresh_vs_overextended():
    """Proves repeated upward momentum detects fresh continuation breakout AND flags over-extended chasing."""
    t0 = datetime(2026, 12, 23, 3, 45, 0, tzinfo=timezone.utc)
    # Build 12 bars: impulse leg 1 (100->101.2), 4-bar tight consolidation (100.9..101.4), fresh breakout bar (101.9)
    specs = [
        (100.0, 100.5, 99.9, 100.4, 15000),
        (100.4, 101.0, 100.3, 100.9, 22000),
        (100.9, 101.3, 100.8, 101.2, 25000),  # Leg 1
        (101.2, 101.3, 100.9, 101.0, 12000),  # pullback
        (101.0, 101.2, 100.9, 101.1, 11000),
        (101.1, 101.3, 101.0, 101.2, 12000),
        (101.2, 101.35, 101.05, 101.25, 13000),
        (101.25, 102.0, 101.2, 101.95, 42000),  # Leg 2 fresh consolidation breakout
    ]
    bars = [
        CandleBar(t0 + timedelta(minutes=5 * i), o, h, l, c, v, "5m", True, "direct", "groww_historical_candles", "HISTORICAL", "VALID")
        for i, (o, h, l, c, v) in enumerate(specs)
    ]
    fresh = detect_intraday_momentum_continuation(bars, ltp=101.95)
    assert fresh["detected"] is True
    assert fresh["direction"] == "BUY"
    assert fresh["momentum_legs"] >= 2
    assert fresh["status"] == "FRESH_CONTINUATION_ENTRY"
    assert fresh["too_extended"] is False

    # Now simulate an over-extended price (+6% above VWAP) -> must NOT chase!
    extended = detect_intraday_momentum_continuation(bars, ltp=107.50)
    assert extended["too_extended"] is True
    assert extended["status"] == "TOO_EXTENDED_DO_NOT_CHASE"
