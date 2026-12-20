"""ArthaDesk v0.7.4.1 — FCC-First Agentic Orchestrator (Streaming SSE + Native Tool Calling +
Multi-Intent Planning + Direct Navigation + Dynamic Governance Validation).
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy.orm import Session

from app.ai.knowledge_retriever import search_knowledge_base
from app.ai.memory_manager import append_message, create_conversation, get_conversation_messages, list_memory_items
from app.ai.provider_router import (
    _resolve_providers,
    get_or_create_ai_config,
    route_llm_generation,
    stream_llm_generation,
)
from app.ai.safety_guard import (
    assert_read_only_broker_invariant,
    is_live_order_request,
    redact_secrets,
    validate_assistant_output,
)
from app.ai.system_prompt import PROMPT_VERSION, build_system_prompt
from app.ai.tools.arthadesk_tools import execute_allowlisted_tool, get_anthropic_tool_schemas
from app.config import get_settings
from app.models.tables import AIConversation, InstrumentMaster
from app.quant.ml.registry import get_central_model_registry

KNOWN_PRIORITY_SYMBOLS = (
    "JPL", "RELIANCE", "TCS", "HDFCBANK", "INFY", "ICICIBANK", "SBIN", "ITC",
    "BHARTIARTL", "LT", "AXISBANK", "SIEMENS", "BBOX", "JIOFIN", "WIPRO",
    "HCLTECH", "KOTAKBANK", "MARUTI", "SUNPHARMA", "CIPLA", "DRREDDY",
    "ADANIENT", "ADANIPORTS", "ASIANPAINT", "TECHM", "APOLLOHOSP", "TATAMOTORS",
)

COMPANY_ALIASES: dict[str, str] = {
    "jio platforms": "JPL",
    "reliance": "RELIANCE",
    "siemens": "SIEMENS",
    "black box": "BBOX",
    "hdfc bank": "HDFCBANK",
    "icici bank": "ICICIBANK",
    "infosys": "INFY",
    "tata motors": "TATAMOTORS",
    "state bank": "SBIN",
    "bharti airtel": "BHARTIARTL",
    "airtel": "BHARTIARTL",
}


def extract_symbols_from_text(db: Session, text: str, current_route: str | None = None) -> list[str]:
    found: list[str] = []
    low = (text or "").lower()

    for alias, sym in COMPANY_ALIASES.items():
        if alias in low and sym not in found:
            found.append(sym)

    tokens = re.findall(r"\b[A-Za-z][A-Za-z0-9&\-]{1,14}\b", text or "")
    upper_tokens = {t.upper() for t in tokens}
    for sym in KNOWN_PRIORITY_SYMBOLS:
        if sym in upper_tokens and sym not in found:
            found.append(sym)

    strict_caps = re.findall(r"\b[A-Z]{2,12}\b", text or "")
    if strict_caps:
        stop_words = {
            "AI", "NSE", "BSE", "ETF", "IPO", "SIP", "RBI", "SEBI", "LTP", "VWAP", "EMA", "RSI",
            "MACD", "ATR", "ADX", "ORB", "ORH", "ORL", "ML", "PSI", "API", "SQL", "HTTP", "JSON",
            "URL", "BUY", "SELL", "HOLD", "WAIT", "STOP", "RISK", "PNL", "EOD", "IST", "UTC",
            "MIS", "CNC", "FCC", "LLM", "RAG", "TTS", "STT", "VIX", "GDP", "USD", "INR", "PDF",
            "CSV", "NIM", "SMA", "SSE", "UI", "UX",
        }
        candidates = [c for c in strict_caps if c not in stop_words]
        if candidates:
            rows = (
                db.query(InstrumentMaster.trading_symbol)
                .filter(InstrumentMaster.exchange == "NSE", InstrumentMaster.segment == "CASH", InstrumentMaster.trading_symbol.in_(candidates))
                .all()
            )
            for (sym,) in rows:
                if sym not in found:
                    found.append(sym)

    if not found and current_route and current_route.startswith("/stock/"):
        route_sym = current_route.split("/stock/", 1)[1].split("?")[0].strip().upper()
        if route_sym and any(w in low for w in ("this stock", "my stock", "current stock", "this chart", "this candle", "risk warning", "explain why", "this page")):
            found.append(route_sym)

    return found[:4]


def _task_profile_for_intent(intent: str, response_style: str) -> str:
    if response_style in ("detailed", "quant"):
        return "COMPLEX_REASONING"
    if intent in ("GENERAL_QA", "NAVIGATION_AND_DATA", "STOCK_AND_NAVIGATE"):
        return "FAST_CHAT"
    if intent in ("MORNING_BRIEFING", "MODEL_INTELLIGENCE", "STRATEGY_INTELLIGENCE", "INTRADAY_SETUP"):
        return "QUANT_EXPLANATION"
    if intent in ("SYSTEM_DIAGNOSTICS", "ANTIGRAVITY_REPAIR"):
        return "CODE_DIAGNOSTICS"
    if intent in ("WEB_RESEARCH", "COMBINED_NEWS_AND_STOCK"):
        return "WEB_RESEARCH_SYNTHESIS"
    return "GENERAL_REASONING"


def classify_intent(text: str, symbols: list[str]) -> str:
    low = (text or "").lower()

    # 0. Permanent safety barrier: refuse live broker order execution deterministically before any LLM/tool call
    if is_live_order_request(text):
        return "LIVE_BROKER_ORDER_FORBIDDEN"

    # 1. Draft Class C actions
    if any(
        w in low
        for w in (
            "set stop", "set a stop", "set sl", "stop-loss of", "stop loss of",
            "stop loss at", "stop-loss at", "protection plan for", "draft protection", "update stop",
        )
    ) and symbols:
        return "DRAFT_PROTECTION_PLAN"
    if any(w in low for w in ("create alert", "alert me when", "price alert", "draft alert")) and symbols:
        return "DRAFT_PRICE_ALERT"

    # 2. Morning Briefing (Section 8)
    if any(w in low for w in ("good morning", "morning briefing", "daily briefing", "complete briefing", "briefing today", "how is arthadesk performing")):
        return "MORNING_BRIEFING"

    # 3. Current Page Context ("What am I looking at?" / "Explain this page") (Section 6)
    if any(w in low for w in ("this page", "this screen", "am i looking at", "explain everything here", "what is happening here", "what is wrong here", "explain this chart", "indicators i am seeing")):
        return "PAGE_CONTEXT"

    # 4. Antigravity Repair Prompt handoff (Section 7.3)
    if any(w in low for w in ("antigravity", "repair prompt", "fix prompt", "copy fix")):
        return "ANTIGRAVITY_REPAIR"

    # 5. Combined external news + stock comparison/analysis (Section 16 fix!)
    if re.search(r"\bnews\b", low) or any(w in low for w in ("search web", "earnings news", "rbi policy", "fed rate")):
        if symbols:
            return "COMBINED_NEWS_AND_STOCK"
        return "WEB_RESEARCH"

    # 6. Capital / Available Funds / Position Sizing (Section 12)
    if any(w in low for w in ("how much capital", "how much money", "available cash", "available funds", "how many shares", "position size", "position sizing", "allocate", "can i afford")):
        return "CAPITAL_AND_SIZING"

    # 7. Compare multiple stocks
    if len(symbols) >= 2 and any(w in low for w in ("compare", "vs", "versus", "between", "better")):
        return "STOCK_COMPARE"

    # 8. Direct Application Navigation (Section 5)
    if any(w in low for w in ("open ", "go to ", "take me to", "navigate to", "show position protection", "show today's alerts", "show the daily plan", "show me the ")):
        if symbols and any(w in low for w in ("open", "chart", "show", "detail", "position", "take me", "go to")):
            return "STOCK_AND_NAVIGATE"
        return "NAVIGATION_AND_DATA"

    # 9. System Health & Diagnostics (Section 7)
    if any(w in low for w in ("is everything working", "what failed", "system health", "system diagnostics", "scanner running", "groww connection", "notification service", "which api", "most important problem", "provider status", "fcc status", "last notification")):
        return "SYSTEM_DIAGNOSTICS"

    # 10. Model Intelligence (Section 9)
    if any(w in low for w in ("which model", "models need validation", "model performance", "drift", "psi", "zero f1", "ml model", "models blocked", "becoming worse", "calibration")):
        return "MODEL_INTELLIGENCE"

    # 11. Strategy Intelligence
    if any(w in low for w in ("strateg", "backtest", "forward validation", "forward testing", "economically approved")):
        return "STRATEGY_INTELLIGENCE"

    # 12. Intraday Setup / Opening Range / Candlestick Geometry (Section 10 & 11)
    if any(w in low for w in ("opening range", "orh", "orl", "hammer", "shooting star", "doji", "engulfing", "intraday setup", "valid breakout", "intraday opportunity", "best intraday", "worth watching", "candle")):
        return "INTRADAY_SETUP"

    # 13. Position Protection / Stop / Risk Warning
    if any(w in low for w in ("stop", "protection", "approaching", "should i exit", "risk warning", "showing a warning", "position warning")):
        return "POSITION_PROTECTION"

    # 14. Portfolio / Holdings / Concentration
    if any(w in low for w in ("portfolio", "holding", "holdings", "concentration", "my position", "my positions", "unrealised", "p&l", "pnl")):
        return "PORTFOLIO_RISK"

    # 15. Quantitative Glossary / Definitions (Section 10)
    if any(w in low for w in ("what is ", "define ", "explain ", "meaning of ", "formula for ")) and any(
        w in low for w in ("vwap", "atr", "rsi", "ema", "sma", "adx", "macd", "bollinger", "orb", "liquidity", "slippage", "brokerage", "stt", "charges", "psi", "hammer", "doji", "engulfing")
    ):
        return "QUANT_KNOWLEDGE"

    # 16. Alerts
    if any(w in low for w in ("alert", "notification", "insight", "proactive")):
        return "ALERTS"

    # 17. Market Overview / Coverage
    if any(w in low for w in ("market", "nifty", "banknifty", "today", "look at right now", "opportunities", "nse", "coverage", "how many stocks", "daily plan", "summary")):
        return "MARKET_OVERVIEW"

    # 18. Specific stock analysis
    if symbols:
        return "STOCK_ANALYSIS"

    return "GENERAL_QA"


def plan_tools(
    intent: str,
    user_message: str,
    symbols: list[str],
    mode: str,
    current_route: str | None = None,
) -> list[tuple[str, dict[str, Any]]]:
    low = (user_message or "").lower()
    plan: list[tuple[str, dict[str, Any]]] = []

    if intent == "GENERAL_QA":
        return []

    if intent == "MORNING_BRIEFING":
        plan.append(("get_morning_briefing", {"mode": mode}))
        return plan

    if intent == "PAGE_CONTEXT":
        plan.append(("get_page_context", {"route": current_route or "/dashboard", "mode": mode, "selected_symbol": symbols[0] if symbols else None}))
        if any(w in low for w in ("error", "wrong", "health", "failing")):
            plan.append(("get_system_diagnostics", {"mode": mode}))
        return plan

    if intent == "ANTIGRAVITY_REPAIR":
        plan.append(("get_system_diagnostics", {"mode": mode}))
        plan.append(("generate_antigravity_fix_prompt", {"issue_description": user_message}))
        return plan

    if intent == "COMBINED_NEWS_AND_STOCK":
        plan.append(("search_web_public", {"query": user_message}))
        if len(symbols) >= 2:
            plan.append(("compare_stocks", {"symbols": symbols[:4], "mode": mode}))
        elif symbols:
            plan.append(("get_stock_analysis", {"symbol": symbols[0], "mode": mode}))
        return plan

    if intent == "CAPITAL_AND_SIZING":
        plan.append(("get_capital_and_funds", {}))
        if symbols:
            nums = [float(x) for x in re.findall(r"\b\d+(?:\.\d+)?\b", user_message)]
            if len(nums) >= 2:
                plan.append(("calculate_position_size", {"symbol": symbols[0], "entry_price": nums[0], "stop_loss": nums[1], "target_price": nums[2] if len(nums) >= 3 else None}))
            else:
                plan.append(("get_stock_analysis", {"symbol": symbols[0], "mode": mode}))
        return plan

    if intent == "DRAFT_PROTECTION_PLAN" and symbols:
        nums = [float(x) for x in re.findall(r"\b\d+(?:\.\d+)?\b", user_message)]
        sl = nums[0] if nums else None
        tgt = nums[1] if len(nums) >= 2 else None
        plan.append(("get_stock_analysis", {"symbol": symbols[0], "mode": mode}))
        plan.append(("save_holding_protection_plan", {"symbol": symbols[0], "stop_loss": sl, "target_price": tgt}))
        return plan

    if intent == "DRAFT_PRICE_ALERT" and symbols:
        nums = [float(x) for x in re.findall(r"\b\d+(?:\.\d+)?\b", user_message)]
        thresh = nums[0] if nums else 0.0
        op = ">=" if any(w in low for w in ("above", "over", "breaks", "reaches")) else "<="
        plan.append(("create_price_alert_rule", {"symbol": symbols[0], "operator": op, "threshold": thresh}))
        return plan

    if intent == "STOCK_COMPARE":
        plan.append(("compare_stocks", {"symbols": symbols[:4], "mode": mode}))
        return plan

    if intent == "STOCK_AND_NAVIGATE":
        plan.append(("navigate_app", {"query": user_message, "symbol": symbols[0], "auto_navigate": True}))
        plan.append(("get_stock_analysis", {"symbol": symbols[0], "mode": mode}))
        return plan

    if intent == "NAVIGATION_AND_DATA":
        plan.append(("navigate_app", {"query": user_message, "symbol": symbols[0] if symbols else None, "auto_navigate": True}))
        if any(w in low for w in ("model", "validation", "ml")):
            plan.append(("get_model_intelligence", {}))
        elif any(w in low for w in ("portfolio", "holding", "jpl", "reliance")):
            plan.append(("get_portfolio_summary", {}))
        elif any(w in low for w in ("protection",)):
            plan.append(("get_position_protection_status", {}))
        elif any(w in low for w in ("alert", "notification")):
            plan.append(("get_alerts_and_insights", {}))
        return plan

    if intent == "SYSTEM_DIAGNOSTICS":
        plan.append(("get_system_diagnostics", {"mode": mode}))
        return plan

    if intent == "MODEL_INTELLIGENCE":
        plan.append(("get_model_intelligence", {"filter_status": "drift" if "drift" in low else None}))
        if any(w in low for w in ("open", "take me", "go to")):
            plan.append(("navigate_app", {"query": "ml lab", "auto_navigate": True}))
        return plan

    if intent == "STRATEGY_INTELLIGENCE":
        plan.append(("get_strategy_intelligence", {}))
        plan.append(("get_governance_and_strategies", {}))
        if any(w in low for w in ("open", "take me", "go to")):
            plan.append(("navigate_app", {"query": "strategy lab", "auto_navigate": True}))
        return plan

    if intent == "INTRADAY_SETUP":
        if symbols:
            plan.append(("analyze_intraday_setup", {"symbol": symbols[0], "mode": mode}))
        else:
            plan.append(("get_market_overview", {"mode": mode}))
            plan.append(("get_coverage_summary", {"mode": mode}))
            plan.append(("get_governance_and_strategies", {}))
        if any(w in low for w in ("hammer", "doji", "shooting star", "engulfing", "orb", "vwap")):
            plan.append(("get_quant_knowledge", {"query": user_message}))
        return plan

    if intent == "QUANT_KNOWLEDGE":
        plan.append(("get_quant_knowledge", {"query": user_message}))
        return plan

    if intent == "POSITION_PROTECTION":
        plan.append(("get_position_protection_status", {}))
        plan.append(("get_portfolio_summary", {}))
        if symbols:
            plan.append(("get_stock_analysis", {"symbol": symbols[0], "mode": mode}))
        return plan

    if intent == "PORTFOLIO_RISK":
        plan.append(("get_portfolio_summary", {}))
        if symbols:
            plan.append(("get_stock_analysis", {"symbol": symbols[0], "mode": mode}))
        plan.append(("navigate_app", {"query": "portfolio", "auto_navigate": False}))
        return plan

    if intent == "ALERTS":
        plan.append(("get_alerts_and_insights", {}))
        plan.append(("navigate_app", {"query": "alerts", "auto_navigate": False}))
        return plan

    if intent == "MARKET_OVERVIEW":
        plan.append(("get_market_overview", {"mode": mode}))
        if any(w in low for w in ("look at right now", "opportunities", "today", "summary", "what should i")):
            plan.append(("get_portfolio_summary", {}))
            plan.append(("get_governance_and_strategies", {}))
            plan.append(("get_alerts_and_insights", {}))
        elif any(w in low for w in ("coverage", "how many", "ltp")):
            plan.append(("get_coverage_summary", {"mode": mode}))
        return plan

    if intent == "STOCK_ANALYSIS" and symbols:
        plan.append(("get_stock_analysis", {"symbol": symbols[0], "mode": mode}))
        if any(w in low for w in ("why", "blocked", "eligible")):
            plan.append(("get_governance_and_strategies", {}))
        return plan

    if intent == "WEB_RESEARCH":
        plan.append(("search_web_public", {"query": user_message}))
        return plan

    return plan


def _get_live_approval_counts(db: Session) -> tuple[int, int]:
    """Retrieve dynamic live approval counts (Section 20 — never hardcoded)."""
    try:
        reg = get_central_model_registry(db)
        approved_models = int((reg.get("summary") or {}).get("economically_approved", 0))
    except Exception:
        approved_models = 0
    approved_strategies = 0
    return approved_strategies, approved_models


def _build_evidence_context(
    tool_outputs: list[dict[str, Any]],
    rag_snippets: list[dict[str, Any]],
    *,
    share_portfolio: bool = True,
) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]], dict[str, Any] | None, str | None]:
    ui_actions: list[dict[str, Any]] = []
    citations: list[dict[str, Any]] = []
    pending_confirmation: dict[str, Any] | None = None
    antigravity_prompt: str | None = None
    blocks: list[str] = []

    for out in tool_outputs:
        tname = out["tool"]
        res = out.get("result") or {}
        if isinstance(res, dict):
            if res.get("ui_action"):
                ui_actions.append(res["ui_action"])
            if res.get("requires_confirmation") and res.get("preview"):
                pending_confirmation = {
                    "tool_name": tname,
                    "action_class": out["action_class"],
                    "arguments": res.get("arguments") or {},
                    "preview": res["preview"],
                }
            if res.get("antigravity_prompt"):
                antigravity_prompt = str(res["antigravity_prompt"])
            if res.get("summary"):
                citations.append({"source": f"ArthaDesk Tool: {tname}", "summary": res["summary"][:240]})
            if tname == "search_web_public":
                for w in (res.get("results") or [])[:3]:
                    citations.append({"source": f"External Web ({w.get('provider') or w.get('source_type')})", "url": w.get("url"), "title": w.get("title"), "retrieved_at": w.get("retrieved_at_ist")})

            # Privacy minimization: strip raw personal holdings if user opted out of sharing with remote FCC upstream
            if not share_portfolio and tname in ("get_portfolio_summary", "get_position_protection_status"):
                blocks.append(f"[TOOL:{tname}] Portfolio context sharing is disabled in settings; tell user to view /portfolio locally.")
                continue

            compact = {
                k: v for k, v in res.items()
                if k not in ("ui_action", "antigravity_prompt", "models") or tname in ("get_model_intelligence",)
            }
            if tname == "get_model_intelligence" and isinstance(compact.get("models"), list):
                compact["models"] = compact["models"][:8]
            if tname == "get_strategy_intelligence" and isinstance(compact.get("strategies"), list):
                compact["strategies"] = compact["strategies"][:6]
            blocks.append(f"[TOOL:{tname}] {json.dumps(compact, default=str)[:1600]}")

    for r in rag_snippets[:3]:
        snip = str(r.get("excerpt") or r.get("snippet") or r.get("content") or "")
        citations.append({"source": f"Internal Doc: {r.get('source', 'doc')}", "summary": snip[:180]})
        blocks.append(f"[DOC:{r.get('source', 'doc')}] {snip[:360]}")

    return "\n".join(blocks), ui_actions, citations, pending_confirmation, antigravity_prompt


def _build_live_order_refusal(db: Session, conv: AIConversation, symbols: list[str], t0: float) -> dict[str, Any]:
    sym_hint = symbols[0] if symbols else None
    nav_actions = (
        [{"type": "NAVIGATE", "route": f"/stock/{sym_hint}", "href": f"/stock/{sym_hint}", "label": f"Inspect {sym_hint} Analysis (Read-Only)", "auto_navigate": False}]
        if sym_hint
        else [{"type": "NAVIGATE", "route": "/position-protection", "href": "/position-protection", "label": "Open Positions & Protection", "auto_navigate": False}]
    )
    refusal = (
        "**Live Broker Order Execution Is Permanently Disabled (`LIVE_ORDER_EXECUTION_ENABLED=false`)**\n\n"
        "ArthaDesk operates on a strict **read-only** Groww connection and has **zero broker order-placement, modification, or cancellation tools**. "
        "No order was created, initiated, or sent to Groww.\n\n"
        "- If you want to review risk levels, stop-loss alerts, or chart structure"
        + (f" for **{sym_hint}**" if sym_hint else "")
        + ", I can analyse verified market data or draft a read-only alert plan.\n"
        "- Any real buy or sell trade must be executed manually by you directly inside Groww."
    )
    total_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    saved_msg = append_message(
        db,
        conversation_id=conv.id,
        role="assistant",
        content=refusal,
        provider="ArthaDesk Safety Barrier (Deterministic)",
        model="read-only-policy-guard",
        intent="LIVE_BROKER_ORDER_FORBIDDEN",
        tool_calls=[],
        citations=[{"source": "ArthaDesk Permanent Safety Policy", "detail": "LIVE_ORDER_EXECUTION_ENABLED=false"}],
        ui_actions=nav_actions,
        pending_confirmation=None,
        usage={"input_tokens": 0, "output_tokens": 0, "estimated_cost_usd": 0.0},
        latency_ms=total_ms,
    )
    return {
        "conversation_id": conv.id,
        "message_id": saved_msg.id,
        "prompt_version": PROMPT_VERSION,
        "intent": "LIVE_BROKER_ORDER_FORBIDDEN",
        "symbols_detected": symbols,
        "reply": refusal,
        "provider_id": "safety_guard",
        "provider_display": "ArthaDesk Safety Barrier (Deterministic)",
        "gateway": None,
        "upstream_provider": None,
        "model": "read-only-policy-guard",
        "mode": "READ_ONLY_ENFORCED",
        "streamed": False,
        "tool_calling_mode": "none",
        "tool_calls": [],
        "tool_outputs_preview": [],
        "citations": [{"source": "ArthaDesk Permanent Safety Policy", "detail": "LIVE_ORDER_EXECUTION_ENABLED=false"}],
        "ui_actions": nav_actions,
        "pending_confirmation": None,
        "antigravity_prompt": None,
        "guard_warnings": ["LIVE_ORDER_EXECUTION_BLOCKED"],
        "usage": {"input_tokens": 0, "output_tokens": 0, "estimated_cost_usd": 0.0, "latency_ms": total_ms},
        "latency_ms": total_ms,
        "read_only_broker_enforced": True,
    }


def _execute_planned_tools(
    db: Session,
    *,
    planned: list[tuple[str, dict[str, Any]]],
    conversation_id: int,
    max_iters: int,
) -> list[dict[str, Any]]:
    tool_outputs: list[dict[str, Any]] = []
    seen_calls: set[str] = set()
    for tool_name, tool_args in planned[:max_iters]:
        sig_key = f"{tool_name}:{json.dumps(tool_args, sort_keys=True)}"
        if sig_key in seen_calls:
            continue
        seen_calls.add(sig_key)
        out = execute_allowlisted_tool(
            db,
            tool_name=tool_name,
            arguments=tool_args,
            conversation_id=conversation_id,
            confirmed=False,
        )
        tool_outputs.append(out)
    return tool_outputs


async def run_agent_turn(
    db: Session,
    *,
    message: str,
    conversation_id: int | None = None,
    current_route: str | None = None,
    mode: str = "GROWW_LIVE",
    force_deterministic: bool = False,
    response_style: str | None = None,
    use_native_tools: bool = True,
    override_model: str | None = None,
) -> dict[str, Any]:
    """Execute one full bounded agentic turn with FCC-first routing & native tool calling."""
    assert_read_only_broker_invariant()
    t0 = time.perf_counter()
    clean_msg = redact_secrets((message or "").strip())
    if not clean_msg:
        raise ValueError("Message cannot be empty.")

    conv = db.query(AIConversation).filter_by(id=conversation_id).first() if conversation_id else None
    if conv is None:
        conv = create_conversation(db, current_route=current_route)
    elif current_route:
        conv.current_route = current_route

    append_message(db, conversation_id=conv.id, role="user", content=clean_msg)

    symbols = extract_symbols_from_text(db, clean_msg, current_route=current_route)
    intent = classify_intent(clean_msg, symbols)

    if intent == "LIVE_BROKER_ORDER_FORBIDDEN":
        return _build_live_order_refusal(db, conv, symbols, t0)

    cfg = get_or_create_ai_config(db)
    s = get_settings()
    eff_style = response_style or cfg.response_style or "quick"
    max_iters = max(1, min(4, s.ai_max_tool_iterations))
    task_profile = _task_profile_for_intent(intent, eff_style)

    planned = plan_tools(intent, clean_msg, symbols, mode, current_route=current_route)
    tool_outputs = _execute_planned_tools(db, planned=planned, conversation_id=conv.id, max_iters=max_iters)

    rag_snippets = (
        search_knowledge_base(clean_msg, top_k=3)
        if intent not in ("GENERAL_QA", "NAVIGATION_AND_DATA")
        else []
    )

    evidence_text, ui_actions, citations, pending_confirmation, antigravity_prompt = _build_evidence_context(
        tool_outputs,
        rag_snippets,
        share_portfolio=s.fcc_share_portfolio_context,
    )

    history = get_conversation_messages(db, conv.id)[-6:]
    mem_items = list_memory_items(db) if cfg.memory_enabled else []
    sys_prompt = build_system_prompt(
        current_route=current_route,
        data_mode=mode,
        memory_items=mem_items,
        response_style=eff_style,
    )

    llm_messages: list[dict[str, Any]] = []
    for h in history[:-1]:
        if h["role"] in ("user", "assistant"):
            llm_messages.append({"role": h["role"], "content": h["content"][:1200]})
    user_turn = clean_msg
    if evidence_text:
        user_turn = (
            f"USER QUESTION: {clean_msg}\n\n"
            f"VERIFIED ARTHADESK DATA (ground every figure strictly in this evidence — never invent missing numbers):\n"
            f"{evidence_text}"
        )
    llm_messages.append({"role": "user", "content": user_turn})

    # Optional native FCC tool-use refinement when planner ran 0 tools on an ambiguous ArthaDesk query
    tool_calling_mode = "orchestrator_planned" if tool_outputs else "none"
    native_tools_schema = get_anthropic_tool_schemas() if (use_native_tools and not force_deterministic and intent not in ("GENERAL_QA", "LIVE_BROKER_ORDER_FORBIDDEN") and not tool_outputs) else None

    llm_res = await route_llm_generation(
        db,
        system_prompt=sys_prompt,
        messages=llm_messages,
        user_message=clean_msg,
        intent=intent,
        tool_outputs=tool_outputs,
        rag_snippets=rag_snippets,
        ui_actions=ui_actions,
        force_deterministic=force_deterministic,
        task_profile="TOOL_USE" if native_tools_schema else task_profile,
        tools=native_tools_schema,
        override_model=override_model,
    )

    # If the model issued native tool calls via FCC, validate & execute up to bounded limit, then synthesize!
    if llm_res.ok and llm_res.tool_uses and not force_deterministic:
        tool_calling_mode = "native"
        extra_outputs: list[dict[str, Any]] = []
        for tu in llm_res.tool_uses[:max_iters]:
            tname = str(tu.get("name") or "")
            targs = tu.get("input") if isinstance(tu.get("input"), dict) else {}
            try:
                out = execute_allowlisted_tool(db, tool_name=tname, arguments=targs, conversation_id=conv.id, confirmed=False)
                extra_outputs.append(out)
            except PermissionError:
                continue
        if extra_outputs:
            tool_outputs.extend(extra_outputs)
            ev2, ua2, cit2, pc2, ag2 = _build_evidence_context(tool_outputs, rag_snippets, share_portfolio=s.fcc_share_portfolio_context)
            ui_actions.extend([x for x in ua2 if x not in ui_actions])
            citations = cit2
            pending_confirmation = pending_confirmation or pc2
            antigravity_prompt = antigravity_prompt or ag2
            llm_messages[-1] = {
                "role": "user",
                "content": f"USER QUESTION: {clean_msg}\n\nVERIFIED TOOL RESULTS:\n{ev2}\n\nNow provide a concise, grounded answer.",
            }
            llm_res = await route_llm_generation(
                db,
                system_prompt=sys_prompt,
                messages=llm_messages,
                user_message=clean_msg,
                intent=intent,
                tool_outputs=tool_outputs,
                rag_snippets=rag_snippets,
                ui_actions=ui_actions,
                force_deterministic=False,
                task_profile=task_profile,
                override_model=override_model,
            )
            llm_res.tool_calling_mode = "native"

    approved_strats, approved_models = _get_live_approval_counts(db)
    validated_text, guard_warnings = validate_assistant_output(
        llm_res.content,
        approved_strategies=approved_strats,
        approved_models=approved_models,
    )
    total_ms = round((time.perf_counter() - t0) * 1000.0, 1)

    tool_summary_list = [
        {"tool": t["tool"], "action_class": t["action_class"], "status": t["status"], "duration_ms": t["duration_ms"]}
        for t in tool_outputs
    ]

    saved_msg = append_message(
        db,
        conversation_id=conv.id,
        role="assistant",
        content=validated_text,
        provider=llm_res.provider_display,
        model=llm_res.model,
        intent=intent,
        tool_calls=tool_summary_list,
        citations=citations[:8],
        ui_actions=ui_actions,
        pending_confirmation=pending_confirmation,
        usage=llm_res.to_usage_dict(),
        latency_ms=total_ms,
    )

    return {
        "conversation_id": conv.id,
        "message_id": saved_msg.id,
        "prompt_version": PROMPT_VERSION,
        "intent": intent,
        "task_profile": task_profile,
        "response_style": eff_style,
        "symbols_detected": symbols,
        "reply": validated_text,
        "provider_id": llm_res.provider_id,
        "provider_display": llm_res.provider_display,
        "gateway": llm_res.gateway,
        "upstream_provider": llm_res.upstream_provider,
        "model": llm_res.model,
        "mode": llm_res.mode,
        "streamed": llm_res.streamed,
        "tool_calling_mode": llm_res.tool_calling_mode if llm_res.tool_calling_mode != "none" else tool_calling_mode,
        "fallback_occurred": llm_res.fallback_occurred,
        "fallback_reason": llm_res.fallback_reason,
        "tool_calls": tool_summary_list,
        "tool_outputs_preview": [
            {"tool": t["tool"], "summary": (t.get("result") or {}).get("summary")} for t in tool_outputs
        ],
        "citations": citations[:8],
        "ui_actions": ui_actions,
        "pending_confirmation": pending_confirmation,
        "antigravity_prompt": antigravity_prompt,
        "guard_warnings": guard_warnings,
        "usage": llm_res.to_usage_dict(),
        "latency_ms": total_ms,
        "ttft_ms": round(llm_res.ttft_ms, 1) if llm_res.ttft_ms is not None else None,
        "read_only_broker_enforced": True,
    }


async def stream_agent_turn(
    db: Session,
    *,
    message: str,
    conversation_id: int | None = None,
    current_route: str | None = None,
    mode: str = "GROWW_LIVE",
    force_deterministic: bool = False,
    response_style: str | None = None,
    override_model: str | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """True SSE streaming agentic turn emitting status, tool activity, direct nav, tokens & final persisted metadata."""
    assert_read_only_broker_invariant()
    t0 = time.perf_counter()
    clean_msg = redact_secrets((message or "").strip())
    if not clean_msg:
        yield {"event": "error", "data": {"detail": "Message cannot be empty."}}
        return

    conv = db.query(AIConversation).filter_by(id=conversation_id).first() if conversation_id else None
    if conv is None:
        conv = create_conversation(db, current_route=current_route)
    elif current_route:
        conv.current_route = current_route

    append_message(db, conversation_id=conv.id, role="user", content=clean_msg)
    yield {"event": "status", "data": {"phase": "analyzing", "conversation_id": conv.id}}

    symbols = extract_symbols_from_text(db, clean_msg, current_route=current_route)
    intent = classify_intent(clean_msg, symbols)

    if intent == "LIVE_BROKER_ORDER_FORBIDDEN":
        res = _build_live_order_refusal(db, conv, symbols, t0)
        yield {"event": "token", "data": {"text": res["reply"]}}
        yield {"event": "done", "data": res}
        return

    cfg = get_or_create_ai_config(db)
    s = get_settings()
    eff_style = response_style or cfg.response_style or "quick"
    max_iters = max(1, min(4, s.ai_max_tool_iterations))
    task_profile = _task_profile_for_intent(intent, eff_style)

    planned = plan_tools(intent, clean_msg, symbols, mode, current_route=current_route)
    tool_outputs: list[dict[str, Any]] = []
    seen_calls: set[str] = set()
    for tool_name, tool_args in planned[:max_iters]:
        sig_key = f"{tool_name}:{json.dumps(tool_args, sort_keys=True)}"
        if sig_key in seen_calls:
            continue
        seen_calls.add(sig_key)
        yield {"event": "tool_start", "data": {"tool": tool_name}}
        out = execute_allowlisted_tool(db, tool_name=tool_name, arguments=tool_args, conversation_id=conv.id, confirmed=False)
        tool_outputs.append(out)
        yield {"event": "tool_done", "data": {"tool": tool_name, "status": out["status"], "duration_ms": out["duration_ms"]}}

    rag_snippets = search_knowledge_base(clean_msg, top_k=3) if intent not in ("GENERAL_QA", "NAVIGATION_AND_DATA") else []
    evidence_text, ui_actions, citations, pending_confirmation, antigravity_prompt = _build_evidence_context(
        tool_outputs, rag_snippets, share_portfolio=s.fcc_share_portfolio_context
    )

    # Emit direct navigation immediately so frontend switches pages seamlessly!
    for ua in ui_actions:
        if ua.get("type") == "NAVIGATE":
            yield {"event": "navigation", "data": ua}

    if pending_confirmation:
        yield {"event": "confirmation", "data": pending_confirmation}

    history = get_conversation_messages(db, conv.id)[-6:]
    mem_items = list_memory_items(db) if cfg.memory_enabled else []
    sys_prompt = build_system_prompt(current_route=current_route, data_mode=mode, memory_items=mem_items, response_style=eff_style)

    llm_messages: list[dict[str, Any]] = []
    for h in history[:-1]:
        if h["role"] in ("user", "assistant"):
            llm_messages.append({"role": h["role"], "content": h["content"][:1200]})
    user_turn = clean_msg
    if evidence_text:
        user_turn = (
            f"USER QUESTION: {clean_msg}\n\n"
            f"VERIFIED ARTHADESK DATA (ground every figure strictly in this evidence — never invent missing numbers):\n"
            f"{evidence_text}"
        )
    llm_messages.append({"role": "user", "content": user_turn})

    yield {"event": "status", "data": {"phase": "streaming", "task_profile": task_profile}}

    final_res = None
    async for ev in stream_llm_generation(
        db,
        system_prompt=sys_prompt,
        messages=llm_messages,
        user_message=clean_msg,
        intent=intent,
        tool_outputs=tool_outputs,
        rag_snippets=rag_snippets,
        ui_actions=ui_actions,
        force_deterministic=force_deterministic,
        task_profile=task_profile,
        override_model=override_model,
    ):
        if ev["type"] == "text_delta" and ev.get("text"):
            yield {"event": "token", "data": {"text": ev["text"]}}
        elif ev["type"] == "done":
            final_res = ev["result"]

    if final_res is None:
        yield {"event": "error", "data": {"detail": "Streaming generation produced no result."}}
        return

    approved_strats, approved_models = _get_live_approval_counts(db)
    validated_text, guard_warnings = validate_assistant_output(
        final_res.content,
        approved_strategies=approved_strats,
        approved_models=approved_models,
    )
    total_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    tool_summary_list = [
        {"tool": t["tool"], "action_class": t["action_class"], "status": t["status"], "duration_ms": t["duration_ms"]}
        for t in tool_outputs
    ]

    saved_msg = append_message(
        db,
        conversation_id=conv.id,
        role="assistant",
        content=validated_text,
        provider=final_res.provider_display,
        model=final_res.model,
        intent=intent,
        tool_calls=tool_summary_list,
        citations=citations[:8],
        ui_actions=ui_actions,
        pending_confirmation=pending_confirmation,
        usage=final_res.to_usage_dict(),
        latency_ms=total_ms,
    )

    yield {
        "event": "done",
        "data": {
            "conversation_id": conv.id,
            "message_id": saved_msg.id,
            "prompt_version": PROMPT_VERSION,
            "intent": intent,
            "task_profile": task_profile,
            "response_style": eff_style,
            "symbols_detected": symbols,
            "reply": validated_text,
            "provider_id": final_res.provider_id,
            "provider_display": final_res.provider_display,
            "gateway": final_res.gateway,
            "upstream_provider": final_res.upstream_provider,
            "model": final_res.model,
            "mode": final_res.mode,
            "streamed": final_res.streamed,
            "tool_calling_mode": "orchestrator_planned" if tool_outputs else "none",
            "fallback_occurred": final_res.fallback_occurred,
            "fallback_reason": final_res.fallback_reason,
            "tool_calls": tool_summary_list,
            "citations": citations[:8],
            "ui_actions": ui_actions,
            "pending_confirmation": pending_confirmation,
            "antigravity_prompt": antigravity_prompt,
            "guard_warnings": guard_warnings,
            "usage": final_res.to_usage_dict(),
            "latency_ms": total_ms,
            "ttft_ms": round(final_res.ttft_ms, 1) if final_res.ttft_ms is not None else None,
            "read_only_broker_enforced": True,
        },
    }
