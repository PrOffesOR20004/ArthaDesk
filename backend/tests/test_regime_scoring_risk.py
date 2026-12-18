"""Unit & edge-case tests for Market Regime, Scoring (-100..+100), Indian Cost Model, Risk Veto & Exit Intelligence."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.config import IST
from app.quant.costs import calculate_roundtrip_charges
from app.quant.data_quality import CandleBar
from app.quant.exit_intelligence import evaluate_exit_intelligence
from app.quant.market_regime import detect_market_regime
from app.quant.risk_engine import RiskProfile, TradeCandidateInput, evaluate_risk_and_trade_plan
from app.quant.scoring import compute_combined_score
from app.quant.strategies.base import StrategyResult


def _mk_bars(count: int, step: float, spread: float = 0.6) -> list[CandleBar]:
    t0 = datetime(2026, 12, 14, 9, 15, tzinfo=IST)
    bars = []
    price = 1000.0
    for i in range(count):
        o = price
        c = price + step
        h = max(o, c) + spread
        l = min(o, c) - spread
        bars.append(
            CandleBar(
                timestamp=(t0 + timedelta(minutes=5 * i)).astimezone(timezone.utc),
                open=o,
                high=h,
                low=l,
                close=c,
                volume=15000,
            )
        )
        price = c
    return bars


def test_market_regime_all_states():
    # Insufficient bars -> UNCERTAIN
    assert detect_market_regime(_mk_bars(10, 1.0)).regime == "UNCERTAIN"

    # Trending bullish
    bull = detect_market_regime(_mk_bars(55, 2.0, spread=0.5), ad_ratio=2.0)
    assert bull.regime == "TRENDING_BULLISH" and "orb_breakout_v1" in bull.prioritised_strategies

    # Trending bearish
    bear = detect_market_regime(_mk_bars(55, -2.0, spread=0.5), ad_ratio=0.4)
    assert bear.regime == "TRENDING_BEARISH"

    # High volatility
    hv = detect_market_regime(_mk_bars(55, 0.5, spread=12.0))
    assert hv.regime == "HIGH_VOLATILITY"


def test_combined_score_incomplete_on_missing_inputs_and_conflict_detection():
    s_buy = StrategyResult("RELIANCE", "NSE", "orb_breakout_v1", "1.0.0", "BUY", "CONFIRMED BY RULES", "5m", "2026-12-14T04:05:00Z")
    s_sell = StrategyResult("RELIANCE", "NSE", "ema_trend_v1", "1.0.0", "SELL", "CONFIRMED BY RULES", "5m", "2026-12-14T04:05:00Z")

    # Missing RVOL -> must return INCOMPLETE and net_score=None (no silent weight redistribution!)
    inc = compute_combined_score("RELIANCE", [s_buy], "TRENDING_BULLISH", rsi14=62.0, rvol=None, sector_rel_strength_pct=0.8, liquidity_ok=True)
    assert inc.score_status == "INCOMPLETE" and inc.net_score is None and "relative_volume" in inc.missing_inputs

    # Complete with conflict detected
    conf = compute_combined_score("RELIANCE", [s_buy, s_sell], "UNCERTAIN", rsi14=50.0, rvol=1.8, sector_rel_strength_pct=0.0, liquidity_ok=True)
    assert conf.score_status == "EXPERIMENTAL_COMPLETE"
    assert len(conf.conflicts) == 1
    assert -100 <= conf.net_score <= 100


def test_indian_nse_groww_statutory_costs_accuracy():
    # Intraday: 100 shares bought @ ₹1000, sold @ ₹1020 (buy=100,000, sell=102,000)
    intra = calculate_roundtrip_charges(Decimal("1000"), Decimal("1020"), 100, "BUY", "INTRADAY")
    # Brokerage: capped at ₹20 buy + ₹20 sell = ₹40
    assert intra.brokerage == Decimal("40.00")
    # STT intraday: 0.025% on sell value (102,000) = ₹25.50
    assert intra.stt == Decimal("25.50")
    # Stamp duty intraday: 0.003% on buy value (100,000) = ₹3.00
    assert intra.stamp_duty == Decimal("3.00")
    assert intra.dp_charge == Decimal("0.00")
    assert intra.total_charges > Decimal("75.00")

    # Delivery: STT 0.1% on both sides (202,000 * 0.001 = ₹202.00) + DP charge ₹23.50 + GST
    deliv = calculate_roundtrip_charges(Decimal("1000"), Decimal("1020"), 100, "BUY", "DELIVERY")
    assert deliv.stt == Decimal("202.00")
    assert deliv.stamp_duty == Decimal("15.00")
    assert deliv.dp_charge == Decimal("23.50")
    assert deliv.total_charges > intra.total_charges


def test_central_risk_veto_gates_and_position_sizing():
    # Unconfigured capital -> VETOED (never invents capital!)
    unconf = RiskProfile(total_trading_capital=None, available_capital=None, max_risk_per_trade_amount=None)
    cand = TradeCandidateInput(
        symbol="RELIANCE",
        exchange="NSE",
        direction="BUY",
        strategy_code="orb_breakout_v1",
        entry_price=Decimal("1000"),
        stop_loss=Decimal("990"),
        stop_method="OR Midpoint",
        target_1=Decimal("1015"),
        target_2=Decimal("1025"),
    )
    res_unconf = evaluate_risk_and_trade_plan(cand, unconf)
    assert not res_unconf.approved and any("capital_configured" in r for r in res_unconf.veto_reasons)

    # Configured profile: capital ₹100,000, max risk ₹1,000, min net R:R 1:2
    prof = RiskProfile(
        total_trading_capital=Decimal("100000"),
        available_capital=Decimal("100000"),
        max_risk_per_trade_amount=Decimal("1000"),
        max_daily_loss=Decimal("3000"),
        max_trades_per_day=3,
        max_simultaneous_positions=2,
        min_net_rr_ratio=2.0,
    )
    # Gross 1:2.50 drops to Net 1:1.95 after realistic Indian charges + slippage -> VETOED!
    res_marginal = evaluate_risk_and_trade_plan(cand, prof)
    assert res_marginal.approved is False and res_marginal.gross_rr == 2.5 and res_marginal.net_rr < 2.0

    # Higher justified target (1030) achieves Net R:R >= 2.0 -> APPROVED!
    cand_ok = TradeCandidateInput(
        symbol="RELIANCE",
        exchange="NSE",
        direction="BUY",
        strategy_code="orb_breakout_v1",
        entry_price=Decimal("1000"),
        stop_loss=Decimal("990"),
        stop_method="OR Midpoint",
        target_1=Decimal("1018"),
        target_2=Decimal("1030"),
    )
    res_ok = evaluate_risk_and_trade_plan(cand_ok, prof)
    assert res_ok.approved is True and res_ok.suggested_quantity > 0 and res_ok.net_rr >= 2.0

    # Stale data / missing volume / poor net R:R -> VETOED
    bad_cand = TradeCandidateInput(
        symbol="RELIANCE",
        exchange="NSE",
        direction="BUY",
        strategy_code="orb_breakout_v1",
        entry_price=Decimal("1000"),
        stop_loss=Decimal("990"),
        stop_method="OR Midpoint",
        target_1=Decimal("1005"),
        target_2=Decimal("1008"),  # < 1:2 R:R
        data_fresh=False,
        volume_available=False,
        is_halted_or_circuit=True,
    )
    res_bad = evaluate_risk_and_trade_plan(bad_cand, prof)
    assert not res_bad.approved
    assert len(res_bad.veto_reasons) >= 4


def test_exit_intelligence_statuses():
    now = datetime.now(timezone.utc)
    # Stop-loss observed
    sl = evaluate_exit_intelligence("RELIANCE", "ACTUAL_GROWW", "LONG", 1000, 989.5, 990, 1020, "groww_rest_quote", now)
    assert sl.status == "STOP-LOSS PRICE OBSERVED"

    # Target observed
    tg = evaluate_exit_intelligence("RELIANCE", "ACTUAL_GROWW", "LONG", 1000, 1021, 990, 1020, "groww_rest_quote", now)
    assert tg.status == "TARGET PRICE OBSERVED"

    # Failed ORB breakout -> ORIGINAL SETUP INVALIDATED
    inv = evaluate_exit_intelligence("RELIANCE", "PAPER_SIMULATED", "LONG", 1005, 998, 990, 1025, "paper", now, orh=1000)
    assert inv.status == "ORIGINAL SETUP INVALIDATED"

    # Square-off time reached
    sq = evaluate_exit_intelligence("RELIANCE", "PAPER_SIMULATED", "LONG", 1000, 1002, 990, 1020, "paper", now, is_intraday=True, ist_hhmm="15:16", squareoff_hhmm="15:15")
    assert sq.status == "EXIT CONDITION REACHED"

    # Partial profit booking (>= 70%)
    pb = evaluate_exit_intelligence("RELIANCE", "ACTUAL_GROWW", "LONG", 1000, 1015, 990, 1020, "groww_rest_quote", now)
    assert pb.status == "CONSIDER PARTIAL PROFIT BOOKING"
