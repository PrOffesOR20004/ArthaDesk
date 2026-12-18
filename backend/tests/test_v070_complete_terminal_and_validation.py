"""ArthaDesk v0.7.0 Comprehensive Automated Test Suite.

Covers:
1. Full NSE Cash-Equity Market Scanner (dynamic eligibility, exclusions, ISIN verification JPL vs JIOFIN).
2. All 20 Intraday Strategies (10 LONG + 10 SHORT) — zero runtime exceptions & valid schemas.
3. 5-Ledger Portfolio Accounting (open vs closed positions, gross realised P&L, dual concentration breaches).
4. Authoritative Central Candidate & Risk Engine + Read-Only AI Companion Context (Section 9 & 19).
5. Clock-Skew vs Calibrated Latency Separation, Sector Coverage Provisional Guard & Freshness Integrity.
6. Controlled Dynamic Live-Update Propagation Test (Section 20.5: tick -> forming bar -> completed bar -> P&L -> alert).
7. ML Strict Source Isolation (`groww_historical_candles` vs `yahoo_finance_demo`) & 24-Artifact Feature Parity.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import IST, get_settings
from app.database import Base
from app.models.tables import (
    ActualGrowwHolding,
    ActualGrowwPosition,
    InstrumentMaster,
    MarketObservation,
    OHLCVCandle,
    UserSetting,
)
from types import SimpleNamespace
from app.providers.groww.feed import GrowwFeedManager
from app.quant.candle_engine import build_provisional_candles_from_ticks
from app.quant.data_quality import CandleBar
from app.quant.ml.features import ENTRY_FEATURE_NAMES, EXIT_FEATURE_NAMES
from app.quant.ml.trainer import load_verified_symbol_bars
from app.quant.strategies.intraday_suite import (
    INTRADAY_STRATEGY_REGISTRY,
    evaluate_any_intraday_strategy,
)
from app.services.candidate_service import (
    VALID_CANDIDATE_STATUSES,
    build_ai_companion_context,
    get_authoritative_candidates,
)
from app.services.daily_ops import dispatch_operational_alert
from app.services.market_service import get_market_overview, get_sector_analysis
from app.services.portfolio_service import get_portfolio_dashboard
from app.services.universe_scanner import (
    ensure_verified_instrument_metadata,
    partition_nse_cash_universe,
    search_eligible_universe,
)


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
        engine.dispose()


def _make_intraday_bars(n: int = 50, start_price: float = 1300.0) -> list[CandleBar]:
    """Generate deterministic IST regular-session 5m CandleBar objects for strategy testing."""
    prev_day = datetime(2026, 12, 16, 9, 15, tzinfo=IST)
    today = datetime(2026, 12, 17, 9, 15, tzinfo=IST)
    bars: list[CandleBar] = []
    px = start_price
    # Include 20 prior-day bars so PDH/PDL/prev_close/RVOL all resolve cleanly
    for i in range(20):
        ts = prev_day + timedelta(minutes=5 * i)
        o = round(px, 2)
        c = round(px + (0.8 if i % 2 == 0 else -0.6), 2)
        bars.append(
            CandleBar(
                timestamp=ts.astimezone(timezone.utc),
                open=o,
                high=round(max(o, c) + 2.0, 2),
                low=round(min(o, c) - 1.8, 2),
                close=c,
                volume=45000 + (i * 1000),
                is_complete=True,
                interval="5m",
                source="groww_historical_candles",
            )
        )
        px = c
    for i in range(n):
        ts = today + timedelta(minutes=5 * i)
        step = 1.8 if (i % 5 != 0) else -2.1
        o = round(px, 2)
        c = round(px + step, 2)
        bars.append(
            CandleBar(
                timestamp=ts.astimezone(timezone.utc),
                open=o,
                high=round(max(o, c) + 2.4, 2),
                low=round(min(o, c) - 1.9, 2),
                close=c,
                volume=55000 + (i * 1500),
                is_complete=True,
                interval="5m",
                source="groww_historical_candles",
            )
        )
        px = c
    return bars


# ---------------------------------------------------------------------------
# 1. FULL NSE CASH-EQUITY SCANNER & ISIN IDENTITY VERIFICATION (JPL vs JIOFIN)
# ---------------------------------------------------------------------------
def test_universe_scanner_partitions_exclusions_and_verifies_isin(db_session):
    rows = [
        InstrumentMaster(
            trading_symbol="JPL",
            groww_symbol="NSE-JPL",
            exchange="NSE",
            segment="CASH",
            instrument_type="EQ",
            exchange_token="766830",
            isin="INE0BJO01010",
            company_name="JPL",
            sector="Unclassified",
            is_active=True,
        ),
        InstrumentMaster(
            trading_symbol="JIOFIN",
            groww_symbol="NSE-JIOFIN",
            exchange="NSE",
            segment="CASH",
            instrument_type="EQ",
            exchange_token="18143",
            isin="INE758E01017",
            company_name="Jio Financial Services Limited",
            sector="Financial Services",
            is_active=True,
        ),
        InstrumentMaster(
            trading_symbol="RELIANCE",
            groww_symbol="NSE-RELIANCE",
            exchange="NSE",
            segment="CASH",
            instrument_type="EQ",
            exchange_token="2885",
            isin="INE002A01018",
            company_name="Reliance Industries Limited",
            sector="Energy",
            is_active=True,
        ),
        # Exclusions: Index, BSE, ETF, Halted, Incomplete Mapping
        InstrumentMaster(
            trading_symbol="NIFTY",
            groww_symbol="NSE-NIFTY",
            exchange="NSE",
            segment="CASH",
            instrument_type="IDX",
            exchange_token="NIFTY",
            company_name="NIFTY 50 Index",
            is_index=True,
            is_active=True,
        ),
        InstrumentMaster(
            trading_symbol="RELIANCE_BSE",
            groww_symbol="BSE-RELIANCE",
            exchange="BSE",
            segment="CASH",
            instrument_type="EQ",
            exchange_token="500325",
            company_name="Reliance Industries Limited BSE",
            is_active=True,
        ),
        InstrumentMaster(
            trading_symbol="NIFTYBEES",
            groww_symbol="NSE-NIFTYBEES",
            exchange="NSE",
            segment="CASH",
            instrument_type="EQ",
            exchange_token="10576",
            company_name="Nippon India ETF Nifty 50 BeES",
            is_active=True,
        ),
        InstrumentMaster(
            trading_symbol="HALTEDCO",
            groww_symbol="NSE-HALTEDCO",
            exchange="NSE",
            segment="CASH",
            instrument_type="EQ",
            exchange_token="99999",
            company_name="Halted Corp Ltd",
            is_halted=True,
            is_active=True,
        ),
        InstrumentMaster(
            trading_symbol="NOTOKEN",
            groww_symbol="NSE-NOTOKEN",
            exchange="NSE",
            segment="CASH",
            instrument_type="EQ",
            exchange_token=None,
            company_name="No Token Ltd",
            is_active=True,
        ),
    ]
    db_session.add_all(rows)
    db_session.commit()

    # ISIN-verified enrichment: JPL -> Jio Platforms Limited, never confused with JIOFIN
    updated = ensure_verified_instrument_metadata(db_session)
    assert updated >= 1
    jpl = db_session.query(InstrumentMaster).filter_by(trading_symbol="JPL").one()
    jiofin = db_session.query(InstrumentMaster).filter_by(trading_symbol="JIOFIN").one()
    assert jpl.company_name == "Jio Platforms Limited"
    assert jpl.isin == "INE0BJO01010"
    assert jiofin.company_name == "Jio Financial Services Limited"
    assert jiofin.isin == "INE758E01017"

    part = partition_nse_cash_universe(db_session)
    assert part["eligible_count"] == 3
    assert {r.trading_symbol for r in part["eligible_nse_eq"]} == {"JPL", "JIOFIN", "RELIANCE"}
    assert part["excluded_total"] == 5
    assert part["excluded_breakdown"].get("INDEX_NOT_EQUITY") == 1
    assert part["excluded_breakdown"].get("INCOMPLETE_MAPPING") == 1

    res = search_eligible_universe(db_session, q="Jio Platforms", mode="GROWW_LIVE")
    assert res["total_matched"] == 1
    assert res["items"][0]["symbol"] == "JPL"
    assert res["coverage"]["total_eligible_nse_eq"] == 3


# ---------------------------------------------------------------------------
# 2. ALL 20 INTRADAY STRATEGIES — ZERO EXCEPTIONS & VALID SCHEMA
# ---------------------------------------------------------------------------
def test_all_20_intraday_strategies_execute_cleanly():
    assert len(INTRADAY_STRATEGY_REGISTRY) == 20
    bars = _make_intraday_bars(55, start_price=1300.0)
    results = [
        evaluate_any_intraday_strategy(
            code,
            "RELIANCE",
            bars,
            exchange="NSE",
            regime="TRENDING_BULLISH",
        )
        for code in INTRADAY_STRATEGY_REGISTRY
    ]
    assert len(results) == 20
    long_count = sum(1 for code, meta in INTRADAY_STRATEGY_REGISTRY.items() if meta["side"] == "LONG")
    short_count = sum(1 for code, meta in INTRADAY_STRATEGY_REGISTRY.items() if meta["side"] == "SHORT")
    assert long_count == 10
    assert short_count == 10
    for r in results:
        assert r.strategy_code in INTRADAY_STRATEGY_REGISTRY
        assert r.direction in {"BUY", "SELL", "WAIT", "NEUTRAL"}
        assert r.state in {
            "CONFIRMED BY RULES",
            "POTENTIAL BUY",
            "POTENTIAL SELL",
            "PENDING",
            "WATCH",
            "NO TRADE",
            "BLOCKED",
            "INVALIDATED",
            "DATA UNAVAILABLE",
        }


# ---------------------------------------------------------------------------
# 3. 5-LEDGER PORTFOLIO ACCOUNTING & DUAL CONCENTRATION BREACHES
# ---------------------------------------------------------------------------
def test_portfolio_five_ledgers_open_vs_closed_and_dual_concentration(db_session):
    jpl = InstrumentMaster(
        trading_symbol="JPL",
        groww_symbol="NSE-JPL",
        exchange="NSE",
        segment="CASH",
        instrument_type="EQ",
        exchange_token="766830",
        isin="INE0BJO01010",
        company_name="Jio Platforms Limited",
        sector="Telecom & Digital Services",
        is_active=True,
    )
    rel = InstrumentMaster(
        trading_symbol="RELIANCE",
        groww_symbol="NSE-RELIANCE",
        exchange="NSE",
        segment="CASH",
        instrument_type="EQ",
        exchange_token="2885",
        isin="INE002A01018",
        company_name="Reliance Industries Limited",
        sector="Energy",
        is_active=True,
    )
    bbox = InstrumentMaster(
        trading_symbol="BBOX",
        groww_symbol="NSE-BBOX",
        exchange="NSE",
        segment="CASH",
        instrument_type="EQ",
        exchange_token="341",
        isin="INE676A01027",
        company_name="Black Box Limited",
        sector="IT",
        is_active=True,
    )
    db_session.add_all([jpl, rel, bbox])
    db_session.flush()

    now = datetime.now(timezone.utc)
    db_session.add_all(
        [
            ActualGrowwHolding(
                trading_symbol="JPL",
                exchange="NSE",
                isin="INE0BJO01010",
                quantity=12,
                average_price=Decimal("1119.00"),
                synced_at=now,
            ),
            ActualGrowwHolding(
                trading_symbol="RELIANCE",
                exchange="NSE",
                isin="INE002A01018",
                quantity=9,
                average_price=Decimal("1301.20"),
                synced_at=now,
            ),
            # Closed today intraday position (quantity == 0, gross realised -38.20)
            ActualGrowwPosition(
                trading_symbol="BBOX",
                exchange="NSE",
                segment="CASH",
                product="MIS",
                quantity=0,
                average_price=Decimal("1130.00"),
                realised_pnl=Decimal("-38.20"),
                synced_at=now,
            ),
            MarketObservation(
                instrument_id=jpl.id,
                source="groww_rest_quote",
                ltp=Decimal("1125.00"),
                volume=12000,
                provider_timestamp=now,
                received_at=now,
                data_classification="LIVE",
                quality_status="VALID",
            ),
            MarketObservation(
                instrument_id=rel.id,
                source="groww_rest_quote",
                ltp=Decimal("1315.00"),
                volume=95000,
                provider_timestamp=now,
                received_at=now,
                data_classification="LIVE",
                quality_status="VALID",
            ),
        ]
    )
    db_session.commit()

    dash = get_portfolio_dashboard(db_session)
    summary = dash["summary"]
    assert summary["holdings_count"] == 2
    assert summary["open_positions_count"] == 0
    assert summary["closed_positions_today_count"] == 1
    assert Decimal(summary["today_realised_pnl_gross"]) == Decimal("-38.20")

    assert len(dash["open_positions"]) == 0
    assert len(dash["closed_positions"]) == 1
    assert dash["closed_positions"][0]["display_name"] == "Black Box Limited (BBOX)"
    assert dash["closed_positions"][0]["status"] == "CLOSED"

    # Both holdings exceed 25% -> BOTH must be flagged in breached_holdings
    conc = dash["analytics"]["concentration_risk"]
    assert conc["breached"] is True
    breached_syms = {b["symbol"] for b in conc["breached_holdings"]}
    assert breached_syms == {"JPL", "RELIANCE"}

    # Verify display_name & both cost and market weights
    by_sym = {h["trading_symbol"]: h for h in dash["holdings"]}
    assert by_sym["JPL"]["display_name"] == "Jio Platforms Limited (JPL)"
    assert by_sym["RELIANCE"]["display_name"] == "Reliance Industries Limited (RELIANCE)"
    assert by_sym["JPL"]["invested_weight_pct"] > 50.0
    assert by_sym["JPL"]["market_value_weight_pct"] is not None
    assert "ledger_1_actual_demat_holdings" in dash["five_ledgers"]
    assert "ledger_3_closed_groww_today_positions" in dash["five_ledgers"]
    assert "ledger_5_paper_simulator_separate" in dash["five_ledgers"]


# ---------------------------------------------------------------------------
# 4. CENTRAL CANDIDATE ENGINE & READ-ONLY AI COMPANION CONTEXT
# ---------------------------------------------------------------------------
def test_central_candidates_exit_monitoring_and_readonly_ai_context(db_session):
    now = datetime.now(timezone.utc)
    rel = InstrumentMaster(
        trading_symbol="RELIANCE",
        groww_symbol="NSE-RELIANCE",
        exchange="NSE",
        segment="CASH",
        instrument_type="EQ",
        exchange_token="2885",
        isin="INE002A01018",
        company_name="Reliance Industries Limited",
        sector="Energy",
        universe_stage=1,
        is_active=True,
    )
    db_session.add(rel)
    db_session.flush()
    db_session.add(
        ActualGrowwHolding(
            trading_symbol="RELIANCE",
            exchange="NSE",
            isin="INE002A01018",
            quantity=9,
            average_price=Decimal("1301.20"),
            synced_at=now,
        )
    )
    db_session.add(
        MarketObservation(
            instrument_id=rel.id,
            source="groww_rest_quote",
            ltp=Decimal("1310.00"),
            volume=50000,
            provider_timestamp=now,
            received_at=now,
            data_classification="LIVE",
            quality_status="VALID",
        )
    )
    db_session.commit()

    cands = get_authoritative_candidates(db_session, mode="GROWW_LIVE")
    assert cands["live_order_execution_enabled"] is False
    # Exit monitoring MUST evaluate actual Groww holdings even when 0 short candidates qualify
    assert len(cands["exit_monitoring"]) == 1
    assert cands["exit_monitoring"][0]["symbol"] == "RELIANCE"
    for p in cands["all_candidates"]:
        assert p["status"] in VALID_CANDIDATE_STATUSES
        assert p["quantity_display"] == "QUANTITY NOT AVAILABLE"
        assert p["live_actionable"] is False

    ctx = build_ai_companion_context(db_session, mode="GROWW_LIVE")
    assert ctx["read_only"] is True
    assert ctx["live_order_execution_enabled"] is False
    assert "actual_portfolio_summary" in ctx
    assert "authoritative_candidates" in ctx


# ---------------------------------------------------------------------------
# 5. CLOCK-SKEW SEPARATION, SECTOR PROVISIONAL GUARD & FRESHNESS INTEGRITY
# ---------------------------------------------------------------------------
def test_clock_skew_separation_and_sector_provisional_guard(db_session):
    # Test GrowwFeedManager negative raw delay -> separated into clock_skew_ms, calibrated latency >= 0
    mgr = GrowwFeedManager(hub=SimpleNamespace(client_count=0))
    # Simulate 5 samples where exchange clock is 450ms ahead of local clock (-450ms raw) + jitter
    mgr._delay_samples_ms.extend([-450.0, -445.0, -430.0, -460.0, -440.0])
    stats = mgr.get_diagnostics()
    assert stats["clock_skew_ms"] < 0
    assert stats["median_latency_ms"] >= 0.0
    assert stats["p95_latency_ms"] >= 0.0
    assert stats["avg_provider_delay_ms"] >= 0.0

    # Sector with 1/6 covered must NEVER be labeled STRONGEST — must be PROVISIONAL / INSUFFICIENT COVERAGE
    now = datetime.now(timezone.utc)
    insts = []
    for i in range(6):
        inst = InstrumentMaster(
            trading_symbol=f"ITSTOCK{i}",
            groww_symbol=f"NSE-ITSTOCK{i}",
            exchange="NSE",
            segment="CASH",
            instrument_type="EQ",
            exchange_token=str(1000 + i),
            company_name=f"IT Stock {i}",
            sector="IT",
            universe_stage=1,
            is_active=True,
        )
        insts.append(inst)
    db_session.add_all(insts)
    db_session.flush()
    db_session.add(
        MarketObservation(
            instrument_id=insts[0].id,
            source="groww_rest_quote",
            ltp=Decimal("1500.00"),
            change_pct=3.5,
            volume=100000,
            provider_timestamp=now,
            received_at=now,
            data_classification="LIVE",
            quality_status="VALID",
        )
    )
    db_session.commit()

    sec = get_sector_analysis(db_session, mode="GROWW_LIVE")
    it_sec = next(s for s in sec["sectors"] if s["sector"] == "IT")
    assert it_sec["constituents_covered"] == 1
    assert it_sec["constituents_total"] == 6
    assert it_sec["confidence_status"] in ("PROVISIONAL", "INSUFFICIENT COVERAGE")
    assert it_sec["momentum_state"] != "STRONGEST"

    # Market overview freshness must never claim FRESH_LIVE without a timestamp
    ov = get_market_overview(db_session, universe_stage=1, mode="GROWW_LIVE")
    if ov["last_updated_at"] is None:
        assert (ov.get("provider_status") or {}).get("freshness_status") != "FRESH_LIVE"


# ---------------------------------------------------------------------------
# 6. CONTROLLED DYNAMIC LIVE-UPDATE PROPAGATION TEST (SECTION 20.5)
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_controlled_dynamic_live_update_propagation(db_session):
    """Proves deterministic end-to-end propagation:
    live ticks -> forming 1m bar -> rollover completed bar -> LTP & Portfolio P&L -> deduplicated alert.
    """
    rel = InstrumentMaster(
        trading_symbol="RELIANCE",
        groww_symbol="NSE-RELIANCE",
        exchange="NSE",
        segment="CASH",
        instrument_type="EQ",
        exchange_token="2885",
        isin="INE002A01018",
        company_name="Reliance Industries Limited",
        sector="Energy",
        is_active=True,
    )
    db_session.add(rel)
    db_session.flush()

    # Actual holding: 9 shares @ 1301.20
    db_session.add(
        ActualGrowwHolding(
            trading_symbol="RELIANCE",
            exchange="NSE",
            isin="INE002A01018",
            quantity=9,
            average_price=Decimal("1301.20"),
            synced_at=datetime(2026, 12, 18, 9, 15, tzinfo=IST).astimezone(timezone.utc),
        )
    )
    db_session.commit()

    t1 = datetime(2026, 12, 18, 10, 0, 5, tzinfo=IST).astimezone(timezone.utc)
    t2 = datetime(2026, 12, 18, 10, 0, 42, tzinfo=IST).astimezone(timezone.utc)
    t3 = datetime(2026, 12, 18, 10, 1, 3, tzinfo=IST).astimezone(timezone.utc)

    # Step 1: Two ticks inside 10:00 IST minute -> single PARTIAL_FORMING bar (reference_now = 10:00:45 IST)
    ticks_forming = [
        {"ltp": 1300.00, "provider_timestamp": t1, "ingestion_timestamp": t1, "verified_volume_delta": 1200},
        {"ltp": 1310.00, "provider_timestamp": t2, "ingestion_timestamp": t2, "verified_volume_delta": 4000},
    ]
    candles_step1, audit_1 = build_provisional_candles_from_ticks(
        "RELIANCE",
        "NSE",
        ticks_forming,
        timeframe="1m",
        reference_now_utc=datetime(2026, 12, 18, 10, 0, 45, tzinfo=IST).astimezone(timezone.utc),
    )
    assert len(candles_step1) == 1
    assert candles_step1[0].is_complete is False
    assert candles_step1[0].completeness_status == "PARTIAL_FORMING"
    assert candles_step1[0].open == 1300.00 and candles_step1[0].high == 1310.00 and candles_step1[0].close == 1310.00
    assert candles_step1[0].volume == 5200
    assert audit_1["dropped_invalid_price"] == 0

    # Step 2: Tick 3 arrives at 10:01:03 IST -> 10:00 bar is now COMPLETE, 10:01 bar is PARTIAL_FORMING
    ticks_rollover = ticks_forming + [
        {"ltp": 1322.50, "provider_timestamp": t3, "ingestion_timestamp": t3, "verified_volume_delta": 6800},
    ]
    candles_step2, _audit_2 = build_provisional_candles_from_ticks(
        "RELIANCE",
        "NSE",
        ticks_rollover,
        timeframe="1m",
        reference_now_utc=datetime(2026, 12, 18, 10, 1, 5, tzinfo=IST).astimezone(timezone.utc),
    )
    assert len(candles_step2) == 2
    bar_1000, bar_1001 = candles_step2[0], candles_step2[1]
    assert bar_1000.is_complete is True
    assert bar_1000.open == 1300.00 and bar_1000.high == 1310.00 and bar_1000.close == 1310.00
    assert bar_1001.is_complete is False
    assert bar_1001.close == 1322.50

    # Step 3: Persist completed bar + latest live observation into isolated DB
    db_session.add(
        OHLCVCandle(
            instrument_id=rel.id,
            interval="1m",
            session_date=bar_1000.interval_start.astimezone(IST).date(),
            timestamp=bar_1000.interval_start,
            open=Decimal(str(bar_1000.open)),
            high=Decimal(str(bar_1000.high)),
            low=Decimal(str(bar_1000.low)),
            close=Decimal(str(bar_1000.close)),
            volume=bar_1000.volume,
            is_complete=True,
            source="groww_live_candles",
            data_classification="LIVE",
            quality_status="VALID",
        )
    )
    db_session.add(
        MarketObservation(
            instrument_id=rel.id,
            source="groww_ws_ltp",
            ltp=Decimal("1322.50"),
            volume=112000,
            provider_timestamp=t3,
            received_at=t3,
            data_classification="LIVE",
            quality_status="VALID",
        )
    )
    db_session.commit()

    # Step 4: Portfolio P&L reflects live ₹1,322.50: 9 * (1322.50 - 1301.20) = +191.70
    dash = get_portfolio_dashboard(db_session)
    h = dash["holdings"][0]
    assert Decimal(h["current_price"]) == Decimal("1322.50")
    assert Decimal(h["unrealised_pnl"]) == Decimal("191.70")

    # Step 5: Operational alert dispatches cleanly and deduplicates on immediate repeat
    alert_1 = await dispatch_operational_alert(
        db_session,
        alert_type="PRICE_BREAKOUT",
        title="RELIANCE crossed ₹1,320.00",
        message="Live LTP ₹1,322.50 exceeded configured reference level.",
        severity="INFO",
        symbol="RELIANCE",
        provider_timestamp=t3,
        dedup_window_minutes=15,
    )
    assert alert_1["dispatched"] is True
    assert alert_1["deduplicated"] is False

    alert_2 = await dispatch_operational_alert(
        db_session,
        alert_type="PRICE_BREAKOUT",
        title="RELIANCE crossed ₹1,320.00",
        message="Duplicate trigger within 15m cooldown.",
        severity="INFO",
        symbol="RELIANCE",
        provider_timestamp=t3,
        dedup_window_minutes=15,
    )
    assert alert_2["dispatched"] is False
    assert alert_2["deduplicated"] is True


# ---------------------------------------------------------------------------
# 7. STRICT ML SOURCE ISOLATION & SAVED ARTIFACT FEATURE PARITY
# ---------------------------------------------------------------------------
def test_ml_candle_loader_strict_source_isolation(db_session):
    rel = InstrumentMaster(
        trading_symbol="RELIANCE",
        groww_symbol="NSE-RELIANCE",
        exchange="NSE",
        segment="CASH",
        instrument_type="EQ",
        exchange_token="2885",
        company_name="Reliance Industries Limited",
        is_active=True,
    )
    db_session.add(rel)
    db_session.flush()
    t = datetime(2026, 12, 17, 9, 15, tzinfo=IST).astimezone(timezone.utc)
    candles_to_add = []
    # 45 completed Groww bars (satisfies >=40 bar training threshold)
    for i in range(45):
        ts = t + timedelta(minutes=5 * i)
        candles_to_add.append(
            OHLCVCandle(
                instrument_id=rel.id,
                interval="5m",
                session_date=ts.astimezone(IST).date(),
                timestamp=ts,
                open=Decimal("1300"),
                high=Decimal("1305"),
                low=Decimal("1298"),
                close=Decimal("1303"),
                volume=10000 + i * 100,
                is_complete=True,
                source="groww_historical_candles",
                quality_status="VALID",
            )
        )
    # 45 completed Yahoo bars at distinct close price 1399
    for i in range(45):
        ts = t + timedelta(minutes=5 * i)
        candles_to_add.append(
            OHLCVCandle(
                instrument_id=rel.id,
                interval="5m",
                session_date=ts.astimezone(IST).date(),
                timestamp=ts,
                open=Decimal("1395"),
                high=Decimal("1402"),
                low=Decimal("1393"),
                close=Decimal("1399"),
                volume=12000 + i * 100,
                is_complete=True,
                source="yahoo_finance_demo",
                quality_status="VALID",
            )
        )
    # 1 incomplete Groww bar — must be strictly excluded
    inc_ts = t + timedelta(minutes=5 * 45)
    candles_to_add.append(
        OHLCVCandle(
            instrument_id=rel.id,
            interval="5m",
            session_date=inc_ts.astimezone(IST).date(),
            timestamp=inc_ts,
            open=Decimal("1305"),
            high=Decimal("1307"),
            low=Decimal("1304"),
            close=Decimal("1306"),
            volume=5000,
            is_complete=False,
            source="groww_historical_candles",
            quality_status="VALID",
        )
    )
    db_session.add_all(candles_to_add)
    db_session.commit()

    groww_map, _ = load_verified_symbol_bars(db_session, ["RELIANCE"], interval="5m", candle_source="groww_historical_candles")
    yahoo_map, _ = load_verified_symbol_bars(db_session, ["RELIANCE"], interval="5m", candle_source="yahoo_finance_demo")
    groww_bars = groww_map["RELIANCE"]
    yahoo_bars = yahoo_map["RELIANCE"]
    assert len(groww_bars) == 45
    assert all(b.close == 1303.0 for b in groww_bars)
    assert len(yahoo_bars) == 45
    assert all(b.close == 1399.0 for b in yahoo_bars)


def test_saved_ml_artifacts_exact_feature_parity_and_safety():
    """Verify every .joblib artifact in backend/models_store matches exact 33/42 feature parity."""
    import joblib

    assert get_settings().live_order_execution_enabled is False
    models_dir = Path(__file__).resolve().parents[1] / "artifacts" / "models"
    assert models_dir.exists(), "Expected backend/artifacts/models directory"
    artifacts = sorted(models_dir.glob("*.joblib"))
    assert len(artifacts) >= 24
    for path in artifacts:
        payload = joblib.load(path)
        task = payload.get("task", "")
        fnames = payload.get("feature_names")
        if task in ("ENTRY_LONG", "ENTRY_SHORT"):
            assert fnames == ENTRY_FEATURE_NAMES
            assert len(fnames) == 33
        elif task == "EXIT_REVERSAL":
            assert fnames == EXIT_FEATURE_NAMES
            assert len(fnames) == 42
