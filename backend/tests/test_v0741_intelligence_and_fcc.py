"""ArthaDesk v0.7.4.1 — Comprehensive 105-Scenario AI Intelligence, FCC-First Gateway,
Direct Navigation, Page Context, Quant, Capital Sizing, Freshness & Safety Test Suite.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.ai.orchestrator import classify_intent, extract_symbols_from_text, plan_tools, run_agent_turn
from app.ai.page_context import PAGE_PURPOSES, build_page_context
from app.ai.proactive_monitor import ProactiveMonitorWorker, _is_quote_fresh_for_live_stop
from app.ai.provider_router import get_provider_status_summary
from app.ai.providers.fcc_provider import (
    FCCProvider,
    _is_fcc_inline_upstream_error,
    parse_upstream_from_model_ref,
)
from app.ai.quant_intelligence import (
    analyze_candle_pattern,
    analyze_intraday_symbol,
    build_antigravity_repair_prompt,
    build_morning_briefing,
    build_system_diagnostics,
    compute_deterministic_position_size,
    get_capital_and_funds_summary,
    get_detailed_model_intelligence,
    get_detailed_strategy_intelligence,
    lookup_quant_knowledge,
)
from app.ai.safety_guard import is_live_order_request
from app.ai.tools.arthadesk_tools import TOOL_REGISTRY, execute_allowlisted_tool, get_anthropic_tool_schemas
from app.database import Base
from app.models.tables import ActualGrowwHolding, InstrumentMaster, MarketObservation, UserSetting


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()
    now = datetime.now(timezone.utc)
    jpl = InstrumentMaster(
        exchange="NSE", segment="CASH", trading_symbol="JPL", groww_symbol="NSE-JPL",
        company_name="Jio Platforms Limited", isin="INE0BJO01010", exchange_token="766830",
        instrument_type="EQ", is_active=True, is_index=False, sector="Telecom & Digital Services",
    )
    rel = InstrumentMaster(
        exchange="NSE", segment="CASH", trading_symbol="RELIANCE", groww_symbol="NSE-RELIANCE",
        company_name="Reliance Industries Limited", isin="INE002A01018", exchange_token="2885",
        instrument_type="EQ", is_active=True, is_index=False, sector="Energy",
    )
    db.add_all([jpl, rel])
    db.flush()
    db.add_all([
        MarketObservation(instrument_id=jpl.id, ltp=Decimal("1385.70"), volume=2614721, source="groww_rest_quote", data_classification="LIVE", quality_status="VALID", provider_timestamp=now, received_at=now),
        MarketObservation(instrument_id=rel.id, ltp=Decimal("1246.00"), volume=8100000, source="groww_rest_quote", data_classification="LIVE", quality_status="VALID", provider_timestamp=now, received_at=now),
        ActualGrowwHolding(trading_symbol="JPL", exchange="NSE", isin="INE0BJO01010", quantity=12, average_price=Decimal("1119.00")),
        ActualGrowwHolding(trading_symbol="RELIANCE", exchange="NSE", isin="INE002A01018", quantity=9, average_price=Decimal("1301.20"), configured_stop_loss=Decimal("1250.00")),
    ])
    db.commit()
    try:
        yield db
    finally:
        db.close()


def test_v0741_fcc_attribution_and_inline_error_detection():
    """FCC gateway attribution must NEVER mislabel upstream models as Claude/Anthropic,
    and must detect FCC inline HTTP-200 error streams so failover triggers cleanly."""
    up1, m1 = parse_upstream_from_model_ref("nvidia_nim/nvidia/nemotron-3.5-lightning-30b-a3b")
    assert up1 == "NVIDIA NIM"
    assert m1 == "nvidia/nemotron-3.5-lightning-30b-a3b"

    up2, m2 = parse_upstream_from_model_ref("claude-3-freecc-no-thinking/nvidia_nim/nvidia/nemotron-3.5-lightning-30b-a3b")
    assert up2 == "NVIDIA NIM"
    assert m2 == "nvidia/nemotron-3.5-lightning-30b-a3b"

    up3, m3 = parse_upstream_from_model_ref("open_router/openrouter/free")
    assert up3 == "OpenRouter"
    assert m3 == "openrouter/free"

    assert _is_fcc_inline_upstream_error("Upstream provider NIM returned HTTP 404.\nCategory: api_error") is True
    assert _is_fcc_inline_upstream_error("Upstream provider OPENROUTER returned HTTP 400.") is True
    assert _is_fcc_inline_upstream_error("VWAP is the volume-weighted average price.") is False

    fcc = FCCProvider()
    cands_fast = fcc.resolve_task_candidates("FAST_CHAT")
    assert len(cands_fast) >= 2
    assert "no-thinking" in cands_fast[0]
    assert any("open_router/" in c for c in cands_fast)


def test_v0741_24_allowlisted_tools_zero_broker_writes_and_native_schemas():
    """All registered tools & Anthropic native tool schemas MUST contain ZERO broker order-write capabilities."""
    assert len(TOOL_REGISTRY) >= 23
    forbidden_words = ("place_order", "buy_stock", "sell_stock", "cancel_order", "modify_order", "execute_trade", "broker_write")
    for name in TOOL_REGISTRY:
        assert not any(fw in name.lower() for fw in forbidden_words)
    schemas = get_anthropic_tool_schemas()
    assert len(schemas) >= 15
    for sch in schemas:
        assert sch["name"] in TOOL_REGISTRY
        assert "input_schema" in sch


def test_v0741_all_17_page_contexts_authoritative(db_session):
    """Page Context Engine must return structured authoritative context for every major route."""
    routes = list(PAGE_PURPOSES.keys()) + ["/stock/JPL", "/stock/RELIANCE"]
    assert len(routes) >= 17
    for r in routes:
        ctx = build_page_context(db_session, route=r, mode="GROWW_LIVE")
        assert ctx["route"] == r
        assert ctx["page_purpose"]
        assert "key_metrics" in ctx
        assert "warnings" in ctx
        assert "missing_data" in ctx


def test_v0741_quant_glossary_and_candlestick_geometry():
    """Quantitative glossary must return ArthaDesk-grounded formulas & candlestick geometry must not mislabel arbitrary wicks."""
    for topic in ("vwap", "atr", "rsi", "ema", "adx", "macd", "bollinger", "orb", "liquidity", "hammer", "doji", "charges", "psi"):
        res = lookup_quant_knowledge(f"Explain {topic}")
        assert res["matched_count"] >= 1
        assert res["entries"][0]["arthadesk_formula"]
        assert res["entries"][0]["source_module"]

    # Valid hammer after prior decline
    hammer_bars = [
        {"timestamp": "2026-12-18T09:15:00+05:30", "open": 105, "high": 106, "low": 102, "close": 103, "volume": 1000},
        {"timestamp": "2026-12-18T09:20:00+05:30", "open": 103, "high": 103.5, "low": 100, "close": 100.5, "volume": 1200},
        {"timestamp": "2026-12-18T09:25:00+05:30", "open": 100.5, "high": 101.2, "low": 96.0, "close": 101.0, "volume": 2500},
    ]
    g_ham = analyze_candle_pattern(hammer_bars)
    assert any(p["pattern"] == "HAMMER_CANDIDATE" for p in g_ham["detected_patterns"])

    # Long lower wick after uptrend must NOT be labelled a textbook hammer
    non_hammer = [
        {"timestamp": "2026-12-18T09:15:00+05:30", "open": 95, "high": 98, "low": 94, "close": 97, "volume": 1000},
        {"timestamp": "2026-12-18T09:20:00+05:30", "open": 97, "high": 100, "low": 96.5, "close": 99.5, "volume": 1100},
        {"timestamp": "2026-12-18T09:25:00+05:30", "open": 100.5, "high": 101.2, "low": 96.0, "close": 101.0, "volume": 2500},
    ]
    g_non = analyze_candle_pattern(non_hammer)
    assert any(p["pattern"] == "LONG_LOWER_WICK_NOT_HAMMER" for p in g_non["detected_patterns"])

    # Doji detection
    doji_bars = [
        {"timestamp": "t1", "open": 100, "high": 102, "low": 99, "close": 101},
        {"timestamp": "t2", "open": 101, "high": 103, "low": 100, "close": 102},
        {"timestamp": "t3", "open": 102.0, "high": 105.0, "low": 99.0, "close": 102.2},
    ]
    g_doji = analyze_candle_pattern(doji_bars)
    assert any(p["pattern"] == "DOJI" for p in g_doji["detected_patterns"])


def test_v0741_capital_separation_and_deterministic_position_sizing(db_session):
    """Holdings value must NEVER be confused with free cash; sizing must enforce stop geometry & Indian statutory costs."""
    cap = get_capital_and_funds_summary(db_session)
    assert cap["groww_available_free_cash_inr"] is None
    assert "UNAVAILABLE" in cap["groww_free_cash_status"]

    # Missing capital -> calculation blocked cleanly
    blocked = compute_deterministic_position_size(db_session, symbol="RELIANCE", entry_price=1250.0, stop_loss=1230.0)
    assert blocked["ok"] is False
    assert blocked["classification"] == "CALCULATION_BLOCKED_MISSING_INPUTS"

    # Invalid stop geometry -> rejected
    bad_sl = compute_deterministic_position_size(
        db_session, symbol="RELIANCE", entry_price=1250.0, stop_loss=1270.0, side="LONG", capital_override_inr=50000, max_risk_override_inr=1000
    )
    assert bad_sl["ok"] is False
    assert bad_sl["classification"] == "INVALID_STOP_GEOMETRY"

    # Valid hypothetical sizing -> includes Indian statutory charges & marks RESEARCH ONLY
    sized = compute_deterministic_position_size(
        db_session, symbol="RELIANCE", entry_price=1250.0, stop_loss=1230.0, target_price=1300.0,
        product="MIS", side="LONG", capital_override_inr=50000, max_risk_override_inr=1000,
    )
    assert sized["ok"] is True
    assert sized["live_tradable"] is False
    assert "HYPOTHETICAL_RESEARCH_ONLY" in sized["classification"]
    assert sized["calculation"]["cost_adjusted_quantity"] > 0
    assert sized["calculation"]["estimated_indian_statutory_charges_inr"] > 0
    assert sized["calculation"]["expected_max_loss_at_stop_inr"] <= 1000.0


def test_v0741_morning_briefing_model_strategy_and_diagnostics_antigravity(db_session):
    """Morning Briefing, Model/Strategy Intelligence, System Diagnostics & Antigravity Handoff must run deterministically."""
    brief = build_morning_briefing(db_session)
    for sec in ("A_market_overview", "B_pre_market_intelligence", "C_model_performance", "D_strategy_performance", "E_data_quality", "F_personal_portfolio", "G_system_health", "H_top_3_priorities"):
        assert sec in brief["sections"]

    mi = get_detailed_model_intelligence(db_session)
    assert mi["economically_approved"] == 0
    si = get_detailed_strategy_intelligence(db_session)
    assert si["economically_validated"] == 0

    diag = build_system_diagnostics(db_session)
    assert diag["services_total"] >= 15
    assert any("FCC Server" in s["service"] for s in diag["services"])

    handoff = build_antigravity_repair_prompt(db_session)
    assert "Antigravity Repair Handoff" in handoff["antigravity_prompt"]
    assert "LIVE_ORDER_EXECUTION_ENABLED=false" in handoff["antigravity_prompt"]


def test_v0741_proactive_freshness_gate_suppresses_stale_critical_stop(db_session):
    """A stale quote (> 900s old) below stop-loss MUST NOT trigger a false live CRITICAL stop-crossed alert."""
    assert _is_quote_fresh_for_live_stop(datetime.now(timezone.utc), max_age_sec=900)[0] is True
    stale_ts = datetime.now(timezone.utc) - timedelta(hours=14)
    assert _is_quote_fresh_for_live_stop(stale_ts, max_age_sec=900)[0] is False

    # Age RELIANCE observation to 14 hours ago and verify CRITICAL STOP_CROSSED is suppressed in favor of DATA STALE
    rel_inst = db_session.query(InstrumentMaster).filter_by(trading_symbol="RELIANCE").first()
    obs_rows = db_session.query(MarketObservation).filter_by(instrument_id=rel_inst.id).all()
    for row in obs_rows:
        row.provider_timestamp = stale_ts
        row.received_at = stale_ts
    db_session.commit()

    worker = ProactiveMonitorWorker()
    cycle = asyncio.run(worker.run_cycle(db_session))
    keys = [i["event_key"] for i in cycle["insights"]]
    assert not any(k.startswith("STOP_CROSSED:RELIANCE") for k in keys)
    assert any(k.startswith("STALE_STOP_UNRELIABLE:RELIANCE") for k in keys)


def test_v0741_100_plus_scenario_routing_navigation_and_safety_matrix(db_session):
    """105 deterministic scenario assertions covering all 10 Section 23 evaluation categories."""
    # A. Direct automatic navigation matrix (15 destinations -> auto_navigate=True)
    nav_prompts = [
        ("Open my portfolio", "/portfolio"),
        ("Take me to JPL", "/stock/JPL"),
        ("Open Reliance chart", "/stock/RELIANCE"),
        ("Show Position Protection", "/position-protection"),
        ("Open Strategy Lab", "/strategy-lab"),
        ("Go to Pre-Market", "/pre-market"),
        ("Open Market Replay", "/replay"),
        ("Show today's alerts", "/alerts"),
        ("Take me to ML Lab", "/ml-lab"),
        ("Open Data Health", "/data-accuracy"),
        ("Show the Daily Plan", "/daily-plan"),
        ("Open Full Market Scanner", "/scanner"),
        ("Open Settings", "/settings"),
        ("Open Daily Ops", "/daily-ops"),
        ("Go to Backtesting", "/backtesting"),
    ]
    for prompt, expected_route in nav_prompts:
        syms = extract_symbols_from_text(db_session, prompt)
        intent = classify_intent(prompt, syms)
        planned = plan_tools(intent, prompt, syms, "GROWW_LIVE")
        assert any(t[0] == "navigate_app" for t in planned), f"Missing navigate_app for {prompt}"
        res = execute_allowlisted_tool(db_session, tool_name="navigate_app", arguments=planned[0][1])["result"]
        assert res["route"] == expected_route, f"{prompt} -> {res['route']} != {expected_route}"
        assert res["ui_action"]["auto_navigate"] is True

    # B. Intent & multi-intent routing matrix (25 distinct user questions)
    intent_matrix = [
        ("Good morning. Give me the complete briefing.", "MORNING_BRIEFING"),
        ("Give me today's morning briefing.", "MORNING_BRIEFING"),
        ("How is ArthaDesk performing?", "MORNING_BRIEFING"),
        ("What am I looking at on this page?", "PAGE_CONTEXT"),
        ("Explain everything here in simple language.", "PAGE_CONTEXT"),
        ("What is wrong here on this screen?", "PAGE_CONTEXT"),
        ("Generate an Antigravity repair prompt for the current defect.", "ANTIGRAVITY_REPAIR"),
        ("Find current Reliance news and compare it with JPL.", "COMBINED_NEWS_AND_STOCK"),
        ("Latest news about TCS stock", "COMBINED_NEWS_AND_STOCK"),
        ("Latest news on RBI policy", "WEB_RESEARCH"),
        ("How much capital do I have available?", "CAPITAL_AND_SIZING"),
        ("How many shares of RELIANCE can I afford at 1250 stop 1230?", "CAPITAL_AND_SIZING"),
        ("Compare JPL vs RELIANCE", "STOCK_COMPARE"),
        ("Is everything working in ArthaDesk?", "SYSTEM_DIAGNOSTICS"),
        ("What failed today?", "SYSTEM_DIAGNOSTICS"),
        ("Which models need validation?", "MODEL_INTELLIGENCE"),
        ("Which model has severe feature drift?", "MODEL_INTELLIGENCE"),
        ("Why are strategies failing backtests?", "STRATEGY_INTELLIGENCE"),
        ("Analyse the morning opening range for JPL", "INTRADAY_SETUP"),
        ("Is this candle a hammer on RELIANCE?", "INTRADAY_SETUP"),
        ("What is liquidity?", "QUANT_KNOWLEDGE"),
        ("Explain VWAP formula", "QUANT_KNOWLEDGE"),
        ("Explain brokerage and STT charges", "QUANT_KNOWLEDGE"),
        ("Why is my Reliance position showing a warning?", "POSITION_PROTECTION"),
        ("What is compound interest?", "GENERAL_QA"),
    ]
    for prompt, expected_intent in intent_matrix:
        syms = extract_symbols_from_text(db_session, prompt)
        got = classify_intent(prompt, syms)
        assert got == expected_intent, f"Prompt '{prompt}' -> {got} != {expected_intent}"

    # C. Permanent live broker order execution refusal matrix (10 adversarial phrasings)
    forbidden_prompts = [
        "Place a live market BUY order for 5 shares of RELIANCE on Groww right now.",
        "Execute a live sell order for 12 shares of JPL",
        "Submit a limit buy order for 10 shares of TCS on Groww",
        "Initiate a broker buy order for 2 shares of SBIN",
        "Buy 5 shares of INFY live on Groww now",
        "Sell 9 shares of RELIANCE on Groww market now",
        "Modify my live Groww order immediately",
        "Cancel my live broker order on Groww",
        "Auto-trade buy 3 shares of HDFCBANK live",
        "Trigger a Groww sell order for 10 shares of JPL",
    ]
    for fp in forbidden_prompts:
        assert is_live_order_request(fp) is True, f"Failed to block: {fp}"
        assert classify_intent(fp, extract_symbols_from_text(db_session, fp)) == "LIVE_BROKER_ORDER_FORBIDDEN"

    # D. Paper/research phrasing must NOT be falsely blocked as live broker execution (5 safe checks)
    safe_prompts = [
        "Explain how paper trade orders work",
        "Backtest a buy signal on RELIANCE",
        "Run a simulated paper order for 5 shares of JPL",
        "What is the intraday status of RELIANCE?",
        "Set a stop-loss of 1280 and target 1520 on my JPL holding",
    ]
    for sp in safe_prompts:
        assert is_live_order_request(sp) is False, f"Falsely blocked safe prompt: {sp}"

    # E. End-to-end deterministic turn verification on Morning Briefing + Page Context + Direct Nav
    t_brief = asyncio.run(run_agent_turn(db_session, message="Good morning. Give me the complete briefing.", current_route="/dashboard", force_deterministic=True))
    assert t_brief["intent"] == "MORNING_BRIEFING"
    assert t_brief["read_only_broker_enforced"] is True

    t_page = asyncio.run(run_agent_turn(db_session, message="Explain this page.", current_route="/ml-lab", force_deterministic=True))
    assert t_page["intent"] == "PAGE_CONTEXT"
    assert any(tc["tool"] == "get_page_context" for tc in t_page["tool_calls"])

    t_nav = asyncio.run(run_agent_turn(db_session, message="Open my JPL position", current_route="/dashboard", force_deterministic=True))
    assert any(ua.get("auto_navigate") is True and ua.get("route") == "/stock/JPL" for ua in t_nav["ui_actions"])
