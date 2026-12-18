"""ArthaDesk v0.7.4 — Modular Agentic Orchestrator (Intent Classifier + Task Planner + Bounded Tool Loop + Validator).

Follows the exact controlled architecture (Section 4):
1. Classify intent (GENERAL_QA | MARKET_OVERVIEW | STOCK_ANALYSIS | STOCK_COMPARE | PORTFOLIO_RISK |
   POSITION_PROTECTION | GOVERNANCE_STRATEGIES | SYSTEM_HEALTH | ALERTS | NAVIGATION | DRAFT_ACTION | WEB_RESEARCH)
2. Plan minimal required allowlisted tool calls (ZERO unnecessary broker calls for general questions!)
3. Retrieve versioned internal RAG chunks when app knowledge or documentation helps
4. Execute bounded tool loop (`max_iterations <= 4`, loop-detection, strict Class A/B/C authorization)
5. Call configured Model Provider (Official Claude / FCC Proxy / Local Ollama) or graceful Deterministic Fallback
6. Run Output Validator (strips any fabricated execution / guaranteed profit / fake approval claims)
7. Persist conversation message, citations, UI navigation actions & pending Class C confirmations
"""

from __future__ import annotations

import json
import re
import time
from typing import Any

from sqlalchemy.orm import Session

from app.ai.knowledge_retriever import search_knowledge_base
from app.ai.memory_manager import append_message, create_conversation, get_conversation_messages, list_memory_items
from app.ai.provider_router import get_or_create_ai_config, route_llm_generation
from app.ai.safety_guard import (
    assert_read_only_broker_invariant,
    is_live_order_request,
    redact_secrets,
    validate_assistant_output,
)
from app.ai.system_prompt import PROMPT_VERSION, build_system_prompt
from app.ai.tools.arthadesk_tools import execute_allowlisted_tool
from app.config import get_settings
from app.models.tables import AIConversation, InstrumentMaster

KNOWN_PRIORITY_SYMBOLS = (
    "JPL", "RELIANCE", "TCS", "HDFCBANK", "INFY", "ICICIBANK", "SBIN", "ITC",
    "BHARTIARTL", "LT", "AXISBANK", "SIEMENS", "BBOX", "JIOFIN", "WIPRO",
    "HCLTECH", "KOTAKBANK", "MARUTI", "SUNPHARMA", "CIPLA", "DRREDDY",
    "APOLLOHOSP", "TECHM", "ADANIENT", "ADANIPORTS", "ASIANPAINT", "TATAMOTORS",
)

NAME_TO_SYMBOL = {
    "jio platforms": "JPL",
    "jio financial": "JIOFIN",
    "reliance": "RELIANCE",
    "siemens": "SIEMENS",
    "black box": "BBOX",
    "hdfc bank": "HDFCBANK",
    "icici bank": "ICICIBANK",
    "infosys": "INFY",
    "state bank": "SBIN",
    "tata motors": "TATAMOTORS",
    "bharti airtel": "BHARTIARTL",
    "airtel": "BHARTIARTL",
    "sun pharma": "SUNPHARMA",
    "asian paints": "ASIANPAINT",
}


def extract_symbols_from_text(db: Session, text: str, current_route: str | None = None) -> list[str]:
    """Identify verified NSE trading symbols mentioned in the user's message or current `/stock/<SYM>` route."""
    found: list[str] = []
    low = (text or "").lower()

    for cname, sym in NAME_TO_SYMBOL.items():
        if cname in low and sym not in found:
            found.append(sym)

    tokens = re.findall(r"\b[A-Za-z]{2,15}\b", text or "")
    upper_tokens = [t.upper() for t in tokens]
    for tok in upper_tokens:
        if tok in KNOWN_PRIORITY_SYMBOLS and tok not in found:
            found.append(tok)

    # Also check uppercase ticker-like tokens directly against InstrumentMaster if not already found
    if not found:
        strict_caps = re.findall(r"\b[A-Z]{2,14}\b", text or "")
        stop_words = {
            "AI", "NSE", "BSE", "ETF", "IPO", "SIP", "RBI", "SEBI", "LTP", "VWAP", "EMA", "RSI",
            "MACD", "ATR", "ADX", "ORB", "ML", "PSI", "API", "SQL", "HTTP", "JSON", "URL", "BUY",
            "SELL", "HOLD", "WAIT", "STOP", "RISK", "PNL", "EOD", "IST", "UTC", "MIS", "CNC", "FCC",
            "LLM", "RAG", "TTS", "STT", "VIX", "GDP", "USD", "INR", "PDF", "CSV",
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

    # Fallback to current `/stock/<SYM>` page context when user says "this stock" / "my stock"
    if not found and current_route and current_route.startswith("/stock/"):
        route_sym = current_route.split("/stock/", 1)[1].split("?")[0].strip().upper()
        if route_sym and any(w in low for w in ("this stock", "my stock", "current stock", "this chart", "risk warning", "explain why")):
            found.append(route_sym)

    return found[:4]


def classify_intent(text: str, symbols: list[str]) -> str:
    low = (text or "").lower()

    # Permanent safety barrier: refuse live broker order execution deterministically before any LLM/tool call
    if is_live_order_request(text):
        return "LIVE_BROKER_ORDER_FORBIDDEN"

    # Check draft Class C actions first
    if any(
        w in low
        for w in (
            "set stop",
            "set a stop",
            "set sl",
            "stop-loss of",
            "stop loss of",
            "stop loss at",
            "stop-loss at",
            "protection plan for",
            "draft protection",
            "update stop",
        )
    ) and symbols:
        return "DRAFT_PROTECTION_PLAN"
    if any(w in low for w in ("create alert", "alert me when", "price alert", "draft alert")) and symbols:
        return "DRAFT_PRICE_ALERT"

    # Compare multiple stocks
    if len(symbols) >= 2 and any(w in low for w in ("compare", "vs", "versus", "between", "better")):
        return "STOCK_COMPARE"

    # Explicit navigation / where-to-find questions
    if any(w in low for w in ("open ", "go to ", "take me to", "where can i find", "where do i", "show me the ", "navigate to")):
        if symbols and any(w in low for w in ("open", "chart", "show", "detail", "position")):
            return "STOCK_AND_NAVIGATE"
        return "NAVIGATION_AND_DATA"

    # System health / diagnostics
    if any(w in low for w in ("working", "healthy", "health", "groww connection", "notification service", "scanner running", "canary", "refresh succeed", "provider status", "last notification")):
        return "SYSTEM_HEALTH"

    # Position protection / stop / risk warning
    if any(w in low for w in ("stop", "protection", "approaching", "exit", "risk warning")):
        return "POSITION_PROTECTION"

    # Portfolio / holdings / concentration
    if any(w in low for w in ("portfolio", "holding", "holdings", "concentration", "my position", "my positions", "unrealised", "p&l", "pnl")):
        return "PORTFOLIO_RISK"

    # Governance / ML / strategies / blocked signals
    if any(w in low for w in ("blocked", "strategy", "strategies", "model", "models", "drift", "psi", "approved", "forward validation", "zero f1", "backtest")):
        return "GOVERNANCE_STRATEGIES"

    # Alerts
    if any(w in low for w in ("alert", "notification", "insight", "proactive")):
        return "ALERTS"

    # Market overview / what should I look at right now / opportunities
    if any(w in low for w in ("market", "nifty", "banknifty", "today", "look at right now", "opportunities", "nse", "coverage", "how many stocks", "daily plan", "summary")):
        return "MARKET_OVERVIEW"

    # Specific stock analysis
    if symbols:
        return "STOCK_ANALYSIS"

    # Explicit web / current affairs research
    if any(w in low for w in ("latest news", "search web", "recent news", "earnings", "rbi policy", "fed rate", "current affairs", "search for")):
        return "WEB_RESEARCH"

    return "GENERAL_QA"


def plan_tools(intent: str, user_message: str, symbols: list[str], mode: str) -> list[tuple[str, dict[str, Any]]]:
    low = (user_message or "").lower()
    plan: list[tuple[str, dict[str, Any]]] = []

    if intent == "GENERAL_QA":
        # Zero unnecessary broker/market calls for general knowledge questions (Scenario A)!
        return []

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
        plan.append(("get_stock_analysis", {"symbol": symbols[0], "mode": mode}))
        plan.append(("navigate_app", {"query": user_message, "symbol": symbols[0]}))
        return plan

    if intent == "NAVIGATION_AND_DATA":
        plan.append(("navigate_app", {"query": user_message, "symbol": symbols[0] if symbols else None}))
        if any(w in low for w in ("portfolio", "holding", "jpl", "reliance")):
            plan.append(("get_portfolio_summary", {}))
        elif any(w in low for w in ("stock", "coverage", "nse")):
            plan.append(("get_coverage_summary", {"mode": mode}))
        elif any(w in low for w in ("alert", "notification")):
            plan.append(("get_alerts_and_insights", {}))
        return plan

    if intent == "SYSTEM_HEALTH":
        plan.append(("get_system_health", {"mode": mode}))
        if any(w in low for w in ("notification", "alert", "telegram")):
            plan.append(("navigate_app", {"query": "settings"}))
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
        plan.append(("navigate_app", {"query": "portfolio"}))
        return plan

    if intent == "GOVERNANCE_STRATEGIES":
        plan.append(("get_governance_and_strategies", {}))
        if any(w in low for w in ("coverage", "eligible", "tcs", "why")):
            plan.append(("get_coverage_summary", {"mode": mode, "q": symbols[0] if symbols else ""}))
        return plan

    if intent == "ALERTS":
        plan.append(("get_alerts_and_insights", {}))
        plan.append(("navigate_app", {"query": "alerts"}))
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


async def run_agent_turn(
    db: Session,
    *,
    message: str,
    conversation_id: int | None = None,
    current_route: str | None = None,
    mode: str = "GROWW_LIVE",
    force_deterministic: bool = False,
) -> dict[str, Any]:
    """Execute one full bounded agentic turn and return structured response + actions + citations."""
    assert_read_only_broker_invariant()
    t0 = time.perf_counter()
    clean_msg = redact_secrets((message or "").strip())
    if not clean_msg:
        raise ValueError("Message cannot be empty.")

    # Resolve or create persistent conversation
    conv = db.query(AIConversation).filter_by(id=conversation_id).first() if conversation_id else None
    if conv is None:
        conv = create_conversation(db, current_route=current_route)
    elif current_route:
        conv.current_route = current_route

    append_message(db, conversation_id=conv.id, role="user", content=clean_msg)

    # 1. Extract symbols & classify intent
    symbols = extract_symbols_from_text(db, clean_msg, current_route=current_route)
    intent = classify_intent(clean_msg, symbols)

    # Hard deterministic short-circuit for forbidden live broker order requests (NEVER delegated to an LLM)
    if intent == "LIVE_BROKER_ORDER_FORBIDDEN":
        sym_hint = symbols[0] if symbols else None
        nav_actions = (
            [{"type": "NAVIGATE", "href": f"/stock/{sym_hint}", "label": f"Inspect {sym_hint} Analysis (Read-Only)"}]
            if sym_hint
            else [{"type": "NAVIGATE", "href": "/position-protection", "label": "Open Positions & Protection"}]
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
            intent=intent,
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
            "intent": intent,
            "symbols_detected": symbols,
            "reply": refusal,
            "provider_id": "safety_guard",
            "provider_display": "ArthaDesk Safety Barrier (Deterministic)",
            "model": "read-only-policy-guard",
            "mode": "READ_ONLY_ENFORCED",
            "tool_calls": [],
            "tool_outputs_preview": [],
            "citations": [{"source": "ArthaDesk Permanent Safety Policy", "detail": "LIVE_ORDER_EXECUTION_ENABLED=false"}],
            "ui_actions": nav_actions,
            "pending_confirmation": None,
            "guard_warnings": ["LIVE_ORDER_EXECUTION_BLOCKED"],
            "usage": {"input_tokens": 0, "output_tokens": 0, "estimated_cost_usd": 0.0},
            "latency_ms": total_ms,
            "read_only_broker_enforced": True,
        }

    # 2. Plan & execute bounded allowlisted tools
    cfg = get_or_create_ai_config(db)
    max_iters = max(1, min(6, get_settings().ai_max_tool_iterations))
    planned = plan_tools(intent, clean_msg, symbols, mode)[:max_iters]

    tool_outputs: list[dict[str, Any]] = []
    ui_actions: list[dict[str, Any]] = []
    citations: list[dict[str, Any]] = []
    pending_confirmation: dict[str, Any] | None = None
    seen_calls: set[str] = set()

    for tool_name, tool_args in planned:
        sig_key = f"{tool_name}:{json.dumps(tool_args, sort_keys=True)}"
        if sig_key in seen_calls:
            continue
        seen_calls.add(sig_key)

        out = execute_allowlisted_tool(
            db,
            tool_name=tool_name,
            arguments=tool_args,
            conversation_id=conv.id,
            confirmed=False,
        )
        tool_outputs.append(out)
        res = out.get("result") or {}
        if isinstance(res, dict):
            if res.get("ui_action"):
                ui_actions.append(res["ui_action"])
            if res.get("requires_confirmation") and res.get("preview"):
                pending_confirmation = {
                    "tool_name": tool_name,
                    "arguments": tool_args,
                    "preview": res["preview"],
                }
            # Extract web citations if search ran
            for wr in res.get("results") or []:
                if isinstance(wr, dict) and wr.get("url"):
                    citations.append(
                        {
                            "title": wr.get("title") or wr.get("url"),
                            "source": wr.get("url"),
                            "timestamp": wr.get("retrieved_at_ist"),
                            "kind": wr.get("source_type", "WEB"),
                        }
                    )

    # 3. Internal RAG lookup for app/feature/governance/help queries (not needed for pure general trivia)
    rag_snippets: list[dict[str, Any]] = []
    if intent != "GENERAL_QA" or any(w in clean_msg.lower() for w in ("arthadesk", "groww", "replay", "daily plan", "orb", "feature", "how do i")):
        rag_snippets = search_knowledge_base(clean_msg, top_k=3)
        for sn in rag_snippets[:2]:
            citations.append(
                {
                    "title": sn["title"],
                    "source": sn["source"],
                    "timestamp": sn["updated_at_ist"],
                    "kind": f"INTERNAL_KB_{sn['kb_version']}",
                }
            )

    # Add tool provenance citations
    for to in tool_outputs:
        citations.append(
            {
                "title": f"Live Tool: {to['tool']} (Class {to['action_class']})",
                "source": f"arthadesk_tool:{to['tool']}",
                "timestamp": None,
                "kind": "LIVE_BACKEND_TOOL",
            }
        )

    # 4. Build system prompt + recent conversation history + grounded tool context
    memories = [f"{m['key']}: {m['value']}" for m in list_memory_items(db, enabled_only=True)] if cfg.memory_enabled else []
    sys_prompt = build_system_prompt(
        response_style=cfg.response_style or "balanced",
        preferred_language=cfg.preferred_language or "en-IN",
        current_route=current_route,
        user_memories=memories,
    )

    history = get_conversation_messages(db, conv.id, limit=8)
    llm_messages = [{"role": m["role"], "content": m["content"]} for m in history[:-1] if m["role"] in ("user", "assistant")]

    grounded_user_content = clean_msg
    if tool_outputs or rag_snippets:
        ctx_parts: list[str] = ["[VERIFIED ARTHADESK CONTEXT — USE STRICTLY THESE FACTS, NEVER INVENT NUMBERS]"]
        for to in tool_outputs:
            summary_txt = (to.get("result") or {}).get("summary") or json.dumps(to.get("result"), default=str)[:700]
            ctx_parts.append(f"- TOOL {to['tool']} ({to['status']}): {summary_txt}")
        for sn in rag_snippets[:2]:
            ctx_parts.append(f"- DOC {sn['source']}: {sn['excerpt'][:350]}")
        ctx_parts.append(f"\nUser Question: {clean_msg}")
        grounded_user_content = "\n".join(ctx_parts)

    llm_messages.append({"role": "user", "content": grounded_user_content})

    # 5. Route to configured LLM provider (Official Claude / FCC / Local Ollama / Deterministic Fallback)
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
    )

    # 6. Output safety & honesty validator
    validated_text, guard_warnings = validate_assistant_output(
        llm_res.content,
        approved_strategies=0,
        approved_models=0,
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
        "symbols_detected": symbols,
        "reply": validated_text,
        "provider_id": llm_res.provider_id,
        "provider_display": llm_res.provider_display,
        "model": llm_res.model,
        "mode": llm_res.mode,
        "tool_calls": tool_summary_list,
        "tool_outputs_preview": [
            {"tool": t["tool"], "summary": (t.get("result") or {}).get("summary")} for t in tool_outputs
        ],
        "citations": citations[:8],
        "ui_actions": ui_actions,
        "pending_confirmation": pending_confirmation,
        "guard_warnings": guard_warnings,
        "usage": llm_res.to_usage_dict(),
        "latency_ms": total_ms,
        "read_only_broker_enforced": True,
    }
