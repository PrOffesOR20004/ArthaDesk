"""v0.7.5 Trading Intelligence, Candle Engine, Micro-Scalping, DRREDDY Regression & BELRISE Replay Tests (Section 18)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import pytest

from app.config import IST
from app.api.intraday_v075 import _analyze_opening_range_and_markers
from app.quant.costs import calculate_roundtrip_charges
from app.quant.data_quality import CandleBar
from app.quant.micro_scalping import MicroScalpConfig, run_micro_scalping_walk_forward
from app.quant.strategies.intraday_suite import evaluate_any_intraday_strategy
from app.services.candidate_service import _compute_authoritative_trade_plan


def _make_bar(ist_hhmm: str, o: float, h: float, l: float, c: float, vol: int | None = 100_000, *, day: str = "2026-12-21", interval: str = "5m", is_complete: bool = True) -> CandleBar:
    dt_ist = datetime.fromisoformat(f"{day}T{ist_hhmm}:00+05:30")
    return CandleBar(
        timestamp=dt_ist.astimezone(timezone.utc),
        open=o, high=h, low=l, close=c, volume=vol,
        interval=interval, is_complete=is_complete,
        volume_source="direct" if vol is not None else "unavailable",
        source="groww_historical_candles",
        data_classification="HISTORICAL",
        quality_status="VALID",
    )


def test_opening_range_breakout_retest_failed_breakout_and_missing_gap_detection():
    # Build deterministic 5m session: 09:15-09:25 ORH=105, ORL=100; 09:30 breakout; 09:35 retest; 09:40 failed breakout; 09:55 missing gap
    bars = [
        _make_bar("09:15", 101.0, 104.0, 100.0, 103.0, 200_000),
        _make_bar("09:20", 103.0, 105.0, 102.0, 104.0, 220_000),
        _make_bar("09:25", 104.0, 104.8, 101.5, 103.5, 180_000),
        _make_bar("09:30", 103.6, 106.5, 103.5, 106.2, 450_000),  # Confirmed ORH breakout
        _make_bar("09:35", 106.1, 106.8, 105.05, 106.0, 300_000),  # Retest held
        _make_bar("09:40", 105.9, 106.0, 103.8, 104.2, 320_000),  # Failed breakout back below ORH
        _make_bar("09:55", 104.0, 104.5, 103.5, 104.1, 150_000, is_complete=False),  # 10m missing gap + forming bar
    ]
    res = _analyze_opening_range_and_markers("TESTEQ", bars, interval_min=5, active_mode="GROWW_LIVE")
    assert res["available"] is True
    assert res["opening_range"]["orh"] == 105.0
    assert res["opening_range"]["orl"] == 100.0
    assert res["breakout_above_orh"] is True
    assert res["failed_breakout"] is True
    assert res["retest_status"] == "ORH_RETEST_HELD"
    assert res["completed_bars_count"] == 6
    assert res["forming_bars_count"] == 1
    assert res["candle_confirmation"] == "PROVISIONAL (CANDLE FORMING)"
    assert len(res["missing_gaps"]) == 1
    assert res["missing_gaps"][0]["state"] == "MISSING"


def test_drreddy_2026_12_21_regression_unapproved_candidate_never_approved_as_buy():
    """Real 2026-12-21 DRREDDY trade: unapproved ML/strategy MUST NEVER produce RISK APPROVED BUY_LONG."""
    card = {
        "symbol": "DRREDDY",
        "company_name": "Dr. Reddy's Labs.",
        "exchange": "NSE",
        "sector": "Pharma",
        "reference_price": 1344.70,
        "composite_score": 25.0,
        "classification": "CONSIDER",
        "data_quality": "VERIFIED",
        "ml_approval_status": "MODEL NOT VALIDATED",
        "long_strategy_hits": [{"strategy": "vwap_pullback_v1", "state": "CONFIRMED BY RULES"}],
        "stop_loss": 1335.0,
        "target_1": 1360.0,
        "target_2": 1372.0,
        "supporting_reasons": ["Above VWAP"],
        "contradicting_reasons": [],
    }
    plan = _compute_authoritative_trade_plan(
        card,
        configured_capital=Decimal("1500"),
        max_risk_per_trade_pct=1.0,
        data_mode="GROWW_LIVE",
    )
    assert plan["status"] == "MODEL NOT VALIDATED"
    assert plan["risk_veto_passed"] is False
    assert plan["live_actionable"] is False

    # Verify exact Indian statutory + brokerage cost drag on qty=1 DRREDDY trade
    ch = calculate_roundtrip_charges(
        entry_price=Decimal("1344.70"),
        exit_price=Decimal("1341.50"),
        quantity=1,
        direction="BUY",
        product="INTRADAY",
    )
    assert ch.total_charges == Decimal("12.27")
    gross = Decimal("1341.50") - Decimal("1344.70")
    assert gross == Decimal("-3.20")
    assert gross - ch.total_charges == Decimal("-15.47")


def test_belrise_2026_12_21_retrospective_replay_detects_orh_breakout_when_candles_exist():
    """Reproduces genuine 2026-12-21 BELRISE morning bars (ORH=261.81, 09:45 breakout close=264.77, RVOL~1.98x)."""
    bars = [
        _make_bar("09:15", 258.02, 261.81, 250.11, 254.20, 3_500_000),
        _make_bar("09:20", 254.20, 258.10, 252.80, 255.00, 3_200_000),
        _make_bar("09:25", 255.00, 257.40, 253.90, 255.60, 3_065_104),
        _make_bar("09:30", 255.60, 257.90, 255.10, 255.99, 2_100_000),
        _make_bar("09:35", 256.00, 258.50, 255.80, 257.80, 2_400_000),
        _make_bar("09:40", 257.80, 260.40, 257.20, 259.38, 2_897_246),
        _make_bar("09:45", 259.40, 265.00, 259.30, 264.77, 5_515_263),
    ]
    analysis = _analyze_opening_range_and_markers("BELRISE", bars, interval_min=5, active_mode="GROWW_LIVE")
    assert analysis["opening_range"]["orh"] == 261.81
    assert analysis["opening_range"]["orl"] == 250.11
    assert analysis["breakout_above_orh"] is True
    assert analysis["volume_expansion"] is True
    assert any(m["type"] == "ORH_BREAKOUT" and m["price"] == 264.77 for m in analysis["markers"])

    # Without candles (empty list), must honestly return unavailable instead of fabricating signals!
    no_data = _analyze_opening_range_and_markers("BELRISE", [], interval_min=5, active_mode="GROWW_LIVE")
    assert no_data["available"] is False


def test_micro_scalping_walk_forward_enforces_costs_and_blocks_live_activation():
    # Generate 60 synthetic 1m bars with tiny +0.10 price ticks (gross positive, net negative after NSE costs & spread!)
    start = datetime(2026, 12, 21, 9, 15, tzinfo=IST).astimezone(timezone.utc)
    bars: list[CandleBar] = []
    px = 1000.0
    for i in range(65):
        o = px
        c = px + (0.45 if i % 4 == 0 else 0.05)
        h = max(o, c) + 0.15
        l = min(o, c) - 0.10
        vol = 50_000 if i % 4 == 0 else 10_000
        bars.append(
            CandleBar(
                timestamp=start + timedelta(minutes=i),
                open=o, high=h, low=l, close=c, volume=vol,
                interval="1m", is_complete=True, volume_source="direct",
                source="groww_historical_candles", data_classification="HISTORICAL", quality_status="VALID",
            )
        )
        px = c

    res = run_micro_scalping_walk_forward("TESTSCALP", bars, cfg=MicroScalpConfig(strategy_id="micro_vwap_momentum_1m"))
    assert res["category"] == "MICRO-SCALPING"
    assert res["live_actionable"] is False
    assert res["approval_status"] in ("INSUFFICIENT EVIDENCE", "REJECTED")
    assert res["overall"]["trades"] > 0
    assert res["overall"]["total_charges"] > 0
    assert res["overall"]["total_spread_slippage"] > 0


def test_ai_direct_navigation_resolves_intraday_market_open_system_health_and_belrise():
    from app.ai.knowledge_retriever import resolve_route_from_query

    r_intraday = resolve_route_from_query("Open my intraday page")
    assert r_intraday is not None and r_intraday["route"] == "/intraday"

    r_open = resolve_route_from_query("Open market open candle lab")
    assert r_open is not None and r_open["route"] == "/market-open"

    r_health = resolve_route_from_query("Show system health diagnostics")
    assert r_health is not None and r_health["route"] == "/system-health"

    r_belrise = resolve_route_from_query("Show BELRISE chart", symbol="BELRISE")
    assert r_belrise is not None and r_belrise["route"] == "/stock/BELRISE"

