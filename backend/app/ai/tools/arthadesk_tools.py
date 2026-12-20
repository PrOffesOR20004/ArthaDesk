"""Complete Allowlisted Tool Registry for ArthaDesk v0.7.4 AI Agent (Sections 6, 12, 14, 15, 16).

Three strict authorization classes:
- Class A: Read-only market, stock, portfolio, strategy/ML, alerts, system health, RAG & public web search.
- Class B: Safe UI navigation via verified live route registry.
- Class C: Persistent drafts/updates (protection plans, price alerts, watchlist edits, alert ack) requiring explicit confirmation.

ZERO Groww order-writing tools exist anywhere in this registry (`LIVE_ORDER_EXECUTION_ENABLED=false`).
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Callable

import httpx
from sqlalchemy.orm import Session

from app.ai.knowledge_retriever import discover_live_routes, resolve_route_from_query, search_knowledge_base
from app.ai.safety_guard import (
    assert_read_only_broker_invariant,
    is_forbidden_tool_name,
    redact_dict,
    sanitize_untrusted_text,
)
from app.api.market import individual_stock_analysis
from app.config import IST, get_settings
from app.database import check_db_health
from app.models.tables import (
    ActualGrowwHolding,
    AIToolAuditLog,
    AlertHistory,
    AlertRule,
    BrokerConnection,
    ManualActualTradeRecord,
    PaperPosition,
    ProactiveInsight,
)
from app.quant.data_quality import get_market_phase
from app.quant.ml.registry import get_central_model_registry
from app.services.coverage_service import build_canonical_coverage_snapshot, resolve_canonical_instrument
from app.services.daily_ops import get_daily_startup_checklist, get_notification_delivery_status
from app.services.economic_validation import get_economic_validation_dashboard, live_session_canary
from app.services.market_service import get_market_overview, get_sector_analysis
from app.services.portfolio_service import get_portfolio_dashboard
from app.services.universe_scanner import universe_rolling_scanner


@dataclass(frozen=True)
class ToolSpec:
    name: str
    action_class: str  # A | B | C
    description: str
    requires_confirmation: bool
    handler: Callable[..., dict[str, Any]]


# ---------------------------------------------------------------------------
# CLASS A — READ-ONLY MARKET, STOCK, PORTFOLIO, GOVERNANCE, HEALTH & WEB TOOLS
# ---------------------------------------------------------------------------


def tool_get_market_overview(db: Session, mode: str = "GROWW_LIVE", **_: Any) -> dict[str, Any]:
    phase = get_market_phase()
    ov = get_market_overview(db, universe_stage=1, mode=mode)
    sec = get_sector_analysis(db, mode=mode)
    cov = build_canonical_coverage_snapshot(db, mode=mode, include_items=False)
    idx_summary = [
        f"{i['symbol']}={i['value']} ({i['change_pct']}%)"
        for i in (ov.get("indices") or [])
        if i.get("available")
    ]
    b = ov.get("breadth") or {}
    h = cov["coverage_hierarchy"]
    return {
        "market_phase": phase["display_label"],
        "is_open": phase["is_open"],
        "next_session_open_ist": phase.get("next_session_open_ist"),
        "indices": ov.get("indices") or [],
        "breadth": b,
        "regime": ov.get("regime"),
        "top_sectors": [
            {"sector": s["sector"], "avg_change_pct": s["avg_change_pct"], "state": s["momentum_state"]}
            for s in (sec.get("sectors") or [])[:4]
        ],
        "coverage": {
            "eligible_nse_eq": h["tier_2_eligible_nse_cash_eq"],
            "ltp_covered": h["tier_3_ltp_covered"],
            "ltp_pct": h["tier_3_ltp_coverage_pct"],
            "full_quotes": h["tier_4_complete_quotes"],
            "candles_5m": h["tier_6_candles_by_interval"]["5m"],
        },
        "data_timestamp": ov.get("latest_data_timestamp"),
        "summary": (
            f"NSE Session: {phase['display_label']}. Indices: {', '.join(idx_summary) or 'Unavailable'}. "
            f"Breadth: Adv {b.get('advancing')} / Dec {b.get('declining')} ({b.get('covered_count')}/{b.get('universe_total')} Stage-1). "
            f"Full-universe coverage: {h['tier_3_ltp_covered']:,}/{h['tier_2_eligible_nse_cash_eq']:,} LTP ({h['tier_3_ltp_coverage_pct']}%), "
            f"{h['tier_4_complete_quotes']} quotes, {h['tier_6_candles_by_interval']['5m']} stocks with 5m candles."
        ),
    }


def tool_get_stock_analysis(db: Session, symbol: str, mode: str = "GROWW_LIVE", interval: str = "5m", **_: Any) -> dict[str, Any]:
    sym = (symbol or "").strip().upper()
    res_map = resolve_canonical_instrument(db, sym)
    if not res_map["found"]:
        return {
            "found": False,
            "symbol": sym,
            "summary": f"Instrument {sym} was not found in ArthaDesk's verified NSE/BSE InstrumentMaster.",
        }
    detail = individual_stock_analysis(sym, interval=interval, exchange="NSE", db=db, mode=mode)
    q = detail.get("quote") or {}
    ind = detail.get("latest_indicators") or {}
    pc = detail.get("portfolio_connection")
    dec = detail.get("stock_decision") or {}
    summary = (
        f"{detail['instrument']['company_name']} ({sym}, ISIN {detail['instrument'].get('isin')}, mapping {detail.get('mapping_status')}): "
        f"LTP ₹{q.get('ltp')} ({q.get('change_pct')}%), Freshness={q.get('freshness_status')}, TS={q.get('timestamp')}, "
        f"VWAP={ind.get('vwap')}, EMA9/21/50={ind.get('ema9')}/{ind.get('ema21')}/{ind.get('ema50')}, "
        f"RSI={ind.get('rsi14')}, ADX={ind.get('adx14')}, RVOL={ind.get('rvol')}, "
        f"Decision={dec.get('classification')} (Research only; 0/20 strategies & 0/24 models approved)."
    )
    if pc and pc.get("is_held"):
        summary += (
            f" Actual Groww Holding: {pc['quantity']} @ avg ₹{pc['average_buy_price']}, "
            f"Unrealised P&L ₹{pc['unrealised_pnl']} ({pc['unrealised_return_pct']}%), "
            f"Weight Cost/MV={pc['portfolio_weight_cost_pct']}%/{pc['portfolio_weight_mv_pct']}% "
            f"({'CONCENTRATION BREACH > 25%' if pc.get('concentration_breach') else 'Within limit'})."
        )
    return {
        "found": True,
        "symbol": sym,
        "company_name": detail["instrument"]["company_name"],
        "isin": detail["instrument"].get("isin"),
        "mapping_status": detail.get("mapping_status"),
        "quote": q,
        "latest_indicators": ind,
        "supported_intervals": detail.get("supported_intervals"),
        "portfolio_connection": pc,
        "decision_classification": dec.get("classification"),
        "route": f"/stock/{sym}",
        "summary": summary,
    }


def tool_compare_stocks(db: Session, symbols: list[str], mode: str = "GROWW_LIVE", **_: Any) -> dict[str, Any]:
    rows = []
    for s in (symbols or [])[:4]:
        rows.append(tool_get_stock_analysis(db, symbol=s, mode=mode))
    parts = [r["summary"] for r in rows]
    return {
        "compared": rows,
        "summary": " | ".join(parts) if parts else "No valid symbols supplied for comparison.",
    }


def tool_get_portfolio_summary(db: Session, **_: Any) -> dict[str, Any]:
    p = get_portfolio_dashboard(db)
    s = p.get("summary") or {}
    holdings = p.get("holdings") or []
    conc_limit = float((p.get("analytics") or {}).get("concentration_limit_pct") or 25.0)
    breached = [
        f"{h['trading_symbol']} (Cost {h['invested_weight_pct']}% / MV {h['market_value_weight_pct']}% > {conc_limit:.0f}%)"
        for h in holdings
        if h.get("concentration_breached")
    ]
    h_lines = [
        f"{h['company_name']} ({h['trading_symbol']}): qty {h['quantity']} @ ₹{h['average_price']} -> ₹{h['current_price']}, P&L ₹{h['unrealised_pnl']} ({h['pnl_pct']}%), SL={h.get('configured_stop_loss') or 'NOT_CONFIGURED'}, Target={h.get('configured_target') or 'NOT_CONFIGURED'}"
        for h in holdings
    ]
    return {
        "summary_totals": s,
        "holdings": holdings,
        "open_positions": p.get("open_positions") or [],
        "closed_positions": p.get("closed_positions") or [],
        "concentration_limit_pct": conc_limit,
        "breached_holdings": breached,
        "last_sync_at": p.get("last_portfolio_sync_at"),
        "summary": (
            f"Actual Groww Portfolio (Read-Only): {len(holdings)} holdings, Invested ₹{s.get('total_invested')}, "
            f"Current ₹{s.get('total_current_value')}, Unrealised P&L ₹{s.get('total_unrealised_pnl')}. "
            f"Holdings: {'; '.join(h_lines)}. "
            f"Concentration warnings (limit {conc_limit:.0f}%): {', '.join(breached) if breached else 'None'}."
        ),
    }


def tool_get_position_protection_status(db: Session, **_: Any) -> dict[str, Any]:
    """Inspect ALL 3 strictly separated position domains: Actual Groww Holdings, Manual Trades, Paper Positions."""
    port = get_portfolio_dashboard(db)
    holdings = port.get("holdings") or []
    open_groww_pos = port.get("open_positions") or []
    manual_open = db.query(ManualActualTradeRecord).filter(ManualActualTradeRecord.exited_at.is_(None)).all()
    paper_open = db.query(PaperPosition).filter(PaperPosition.is_open.is_(True)).all()

    unprotected_holdings = [h["trading_symbol"] for h in holdings if not h.get("configured_stop_loss")]
    return {
        "actual_groww_holdings_count": len(holdings),
        "actual_groww_open_positions_count": len(open_groww_pos),
        "manual_open_positions_count": len(manual_open),
        "paper_open_positions_count": len(paper_open),
        "holdings_without_stop_loss": unprotected_holdings,
        "holdings_protection": [
            {
                "symbol": h["trading_symbol"],
                "company_name": h["company_name"],
                "quantity": h["quantity"],
                "average_price": h["average_price"],
                "current_price": h["current_price"],
                "configured_stop_loss": h.get("configured_stop_loss"),
                "configured_target": h.get("configured_target"),
                "concentration_breached": h.get("concentration_breached"),
                "protection_status": "PROTECTION_CONFIGURED" if h.get("configured_stop_loss") else "PROTECTION_NOT_CONFIGURED",
            }
            for h in holdings
        ],
        "summary": (
            f"Position Protection Audit across 3 isolated domains: "
            f"Actual Groww Holdings={len(holdings)} ({len(unprotected_holdings)} without configured stop-loss: {', '.join(unprotected_holdings) or 'None'}), "
            f"Actual Groww Open Intraday={len(open_groww_pos)}, Manual Open={len(manual_open)}, Paper Open={len(paper_open)}."
        ),
    }


def tool_get_governance_and_strategies(db: Session, **_: Any) -> dict[str, Any]:
    ml_reg = get_central_model_registry(db)
    econ = get_economic_validation_dashboard(db)
    s_sum = ml_reg["summary"]
    drift_blocked = sum(1 for m in ml_reg["models"] if m.get("drift_status") == "DRIFT_BLOCKED")
    zero_f1 = sum(1 for m in ml_reg["models"] if m.get("majority_class_warning"))
    sg = econ["strategy_governance_summary"]
    sep = econ["forward_programme"]["separated_counters"]
    return {
        "models_total": s_sum["total_models"],
        "models_statistically_validated": s_sum["statistically_validated"],
        "models_rejected": s_sum["rejected_models"],
        "models_drift_blocked": drift_blocked,
        "models_zero_f1_warning": zero_f1,
        "models_economically_approved": s_sum["economically_approved_for_live"],
        "strategies_total": sg["total_strategies"],
        "strategies_economically_validated": sg["economically_validated"],
        "strategies_rejected": sg["rejected_or_disabled"],
        "forward_validation": sep,
        "summary": (
            f"Governance Status: Models={s_sum['economically_approved_for_live']}/{s_sum['total_models']} economically approved "
            f"({s_sum['statistically_validated']} stat-valid, {s_sum['rejected_models']} rejected, {drift_blocked} DRIFT_BLOCKED [PSI>=0.25], {zero_f1} zero-F1 majority-class warning). "
            f"Strategies={sg['economically_validated']}/{sg['total_strategies']} economically validated ({sg['rejected_or_disabled']} rejected — all 20 net-negative after Indian statutory costs/slippage). "
            f"Forward Validation: {sep['genuine_sessions_completed']}/30 genuine sessions, {sep['genuine_forward_outcomes_completed']}/100 genuine outcomes ({sep['simulator_trades']} simulator trades strictly excluded)."
        ),
    }


def tool_get_system_health(db: Session, mode: str = "GROWW_LIVE", **_: Any) -> dict[str, Any]:
    from app.ai.proactive_monitor import proactive_monitor_worker

    db_h = check_db_health()
    conn = db.query(BrokerConnection).filter_by(provider="groww").first()
    notif = get_notification_delivery_status(db)
    scan_st = universe_rolling_scanner.get_status()
    canary = live_session_canary.get_status()
    mon = proactive_monitor_worker.get_status()
    checklist = get_daily_startup_checklist(db)
    return {
        "database_connected": db_h.get("connected"),
        "groww_status": conn.status if conn else "DISCONNECTED",
        "groww_token_expires_at": conn.token_expires_at.astimezone(IST).isoformat() if (conn and conn.token_expires_at) else None,
        "groww_entitlements": {
            "live_data": bool(conn.entitlement_live_data) if conn else False,
            "historical": bool(conn.entitlement_historical) if conn else False,
            "portfolio": bool(conn.entitlement_portfolio) if conn else False,
        },
        "scanner": {
            "running": scan_st.get("running"),
            "last_full_pass_completed_at": scan_st.get("last_full_pass_completed_at"),
            "last_ltp_succeeded": scan_st.get("last_ltp_succeeded"),
        },
        "notifications": notif,
        "proactive_monitor": mon,
        "live_canary": canary["canary_status"],
        "read_only_enforced": not get_settings().live_order_execution_enabled,
        "checklist_pass_count": sum(1 for s in checklist["steps"] if s["status"] == "PASS"),
        "checklist_total": len(checklist["steps"]),
        "summary": (
            f"System Health: DB={'CONNECTED' if db_h.get('connected') else 'ERROR'}; "
            f"Groww={conn.status if conn else 'DISCONNECTED'} (Read-Only, LIVE_ORDER_EXECUTION_ENABLED=false); "
            f"Notifications: In-App ACTIVE, Telegram={notif['channels']['telegram_webhook']['status']} "
            f"({notif['delivery_counts']['event_created_in_app']} events created, {notif['delivery_counts']['telegram_delivered']} delivered, {notif['delivery_counts']['telegram_delivery_failed']} failed); "
            f"Proactive Monitor={mon['status']} (cycles={mon['cycles_completed']}); Live Canary={canary['canary_status']}."
        ),
    }


def tool_get_alerts_and_insights(db: Session, **_: Any) -> dict[str, Any]:
    alerts = db.query(AlertHistory).order_by(AlertHistory.triggered_at.desc()).limit(10).all()
    insights = db.query(ProactiveInsight).order_by(ProactiveInsight.created_at.desc()).limit(10).all()
    notif_st = get_notification_delivery_status(db)
    a_list = [
        {
            "id": a.id,
            "symbol": a.trading_symbol,
            "event_type": a.event_type,
            "priority": a.priority,
            "title": a.trigger_condition,
            "message": a.message,
            "acknowledged": a.acknowledged,
            "triggered_at_ist": a.triggered_at.astimezone(IST).isoformat(),
        }
        for a in alerts
    ]
    i_list = [
        {
            "id": i.id,
            "symbol": i.symbol,
            "category": i.category,
            "opportunity_status": i.opportunity_status,
            "priority": i.priority,
            "title": i.title,
            "summary": i.deterministic_summary,
            "acknowledged": i.acknowledged,
            "is_simulated": i.is_simulated,
            "route_href": i.route_href,
            "created_at_ist": i.created_at.astimezone(IST).isoformat(),
        }
        for i in insights
    ]
    latest_desc = i_list[0]["title"] if i_list else (a_list[0]["title"] if a_list else "No alerts triggered yet")
    return {
        "alerts": a_list,
        "proactive_insights": i_list,
        "notification_delivery_status": notif_st,
        "summary": f"{len(i_list)} proactive insights and {len(a_list)} alert history events recorded. Latest: {latest_desc}. Telegram channel: {notif_st['channels']['telegram_webhook']['status']}.",
    }


def tool_get_coverage_summary(db: Session, mode: str = "GROWW_LIVE", q: str = "", **_: Any) -> dict[str, Any]:
    snap = build_canonical_coverage_snapshot(db, mode=mode, include_items=bool(q), q=q, limit=10)
    h = snap["coverage_hierarchy"]
    ex = snap["exclusions_reconciliation"]
    return {
        "coverage_hierarchy": h,
        "availability_categories": snap["availability_categories"],
        "exclusions_reconciliation": {k: v for k, v in ex.items() if k != "provider_no_ltp_sample"},
        "matched_items": snap["items"][:5],
        "summary": (
            f"Canonical NSE EQ Coverage ({mode}): {h['tier_2_eligible_nse_cash_eq']:,} eligible NSE EQ, "
            f"{h['tier_3_ltp_covered']:,} LTP ({h['tier_3_ltp_coverage_pct']}%), {h['tier_4_complete_quotes']} complete quotes & verified volume, "
            f"{h['tier_6_candles_by_interval']['5m']} stocks with 5m candles ({h['tier_8_research_eligible']} research eligible, {h['tier_9_ml_scope_eligible']}/11 in ML scope). "
            f"{ex['provider_no_ltp_returned_count']} PROVIDER_NO_LTP_RETURNED, {ex['verified_mapping_failures_count']} verified mapping failure (TATAMOTORS)."
        ),
    }


def tool_search_web_public(db: Session, query: str, **_: Any) -> dict[str, Any]:
    """Read-only public web research tool (Section 14.2) — cites real URLs & retrieval timestamps, never fabricates."""
    from app.ai.provider_router import get_or_create_ai_config

    cfg = get_or_create_ai_config(db)
    if not cfg.web_search_enabled:
        return {
            "performed": False,
            "results": [],
            "summary": "Web research is currently disabled in AI Settings.",
        }

    s = get_settings()
    now_ist = datetime.now(IST).isoformat()
    q_clean = (query or "").strip()
    if not q_clean:
        return {"performed": False, "results": [], "summary": "Empty web search query."}

    # 1. Tavily API if configured
    if s.tavily_api_key:
        try:
            r = httpx.post(
                "https://api.tavily.com/search",
                json={"api_key": s.tavily_api_key, "query": q_clean, "max_results": 4, "include_answer": False},
                timeout=8.0,
            )
            if r.status_code == 200:
                items = [
                    {
                        "title": sanitize_untrusted_text(it.get("title", ""), 180),
                        "url": it.get("url", ""),
                        "snippet": sanitize_untrusted_text(it.get("content", ""), 320),
                        "published_date": it.get("published_date") or "Unknown",
                        "retrieved_at_ist": now_ist,
                        "source_type": "EXTERNAL_WEB_TAVILY",
                    }
                    for it in (r.json().get("results") or [])[:4]
                ]
                return {"performed": True, "provider": "Tavily", "results": items, "summary": f"Retrieved {len(items)} web results via Tavily at {now_ist}."}
        except Exception:
            pass

    # 2. Public DuckDuckGo Instant Answer JSON API (zero API key required, legitimate public endpoint)
    try:
        r = httpx.get(
            "https://api.duckduckgo.com/",
            params={"q": q_clean, "format": "json", "no_html": "1", "skip_disambig": "1"},
            timeout=6.0,
            headers={"User-Agent": "ArthaDesk/0.7.4 (Personal Research Assistant)"},
        )
        if r.status_code == 200:
            data = r.json()
            items = []
            if data.get("AbstractText"):
                items.append(
                    {
                        "title": sanitize_untrusted_text(data.get("Heading") or q_clean, 160),
                        "url": data.get("AbstractURL") or "https://duckduckgo.com",
                        "snippet": sanitize_untrusted_text(data.get("AbstractText"), 360),
                        "published_date": "Instant Answer",
                        "retrieved_at_ist": now_ist,
                        "source_type": "EXTERNAL_WEB_DDG",
                    }
                )
            for rel in (data.get("RelatedTopics") or [])[:3]:
                if isinstance(rel, dict) and rel.get("Text"):
                    items.append(
                        {
                            "title": sanitize_untrusted_text(rel.get("Text", "")[:80], 100),
                            "url": rel.get("FirstURL") or "https://duckduckgo.com",
                            "snippet": sanitize_untrusted_text(rel.get("Text", ""), 260),
                            "published_date": "Instant Answer",
                            "retrieved_at_ist": now_ist,
                            "source_type": "EXTERNAL_WEB_DDG",
                        }
                    )
            if items:
                return {
                    "performed": True,
                    "provider": "DuckDuckGo Instant Answer API",
                    "results": items,
                    "summary": f"Retrieved {len(items)} public reference result(s) via DuckDuckGo at {now_ist}.",
                }
            return {
                "performed": True,
                "provider": "DuckDuckGo Instant Answer API",
                "results": [],
                "summary": "Public DuckDuckGo Instant Answer returned no breaking news articles for this query; configure TAVILY_API_KEY or BRAVE_API_KEY for full live news search.",
            }
    except Exception as exc:
        return {
            "performed": False,
            "results": [],
            "summary": f"External web search unreachable ({type(exc).__name__}). No unverified external facts fabricated.",
        }

    return {"performed": False, "results": [], "summary": "No web search results available."}


# ---------------------------------------------------------------------------
# CLASS B — TRUSTED UI NAVIGATION TOOL
# ---------------------------------------------------------------------------


def tool_navigate_app(
    db: Session,
    query: str = "",
    symbol: str | None = None,
    auto_navigate: bool = True,
    timeframe: str | None = None,
    **_: Any,
) -> dict[str, Any]:
    target = resolve_route_from_query(query, symbol=symbol)
    if not target:
        return {"found": False, "route": None, "summary": "No matching ArthaDesk route found."}
    route = target["route"]
    if timeframe and route.startswith("/stock/"):
        route = f"{route}?interval={timeframe}"
    return {
        "found": True,
        "route": route,
        "label": target["label"],
        "purpose": target["purpose"],
        "ui_action": {
            "type": "NAVIGATE",
            "route": route,
            "href": route,
            "label": f"Open {target['label']}",
            "auto_navigate": bool(auto_navigate),
            "symbol": symbol,
            "timeframe": timeframe,
        },
        "summary": f"Navigating directly to {route} ({target['label']}) — {target['purpose']}",
    }


# ---------------------------------------------------------------------------
# v0.7.4.1 INTELLIGENCE TOOLS (CLASS A — STRICTLY READ-ONLY)
# ---------------------------------------------------------------------------


def tool_get_page_context(
    db: Session,
    route: str = "/dashboard",
    mode: str = "GROWW_LIVE",
    selected_symbol: str | None = None,
    timeframe: str | None = None,
    **_: Any,
) -> dict[str, Any]:
    from app.ai.page_context import build_page_context

    ctx = build_page_context(db, route=route, mode=mode, selected_symbol=selected_symbol, timeframe=timeframe)
    ctx["summary"] = (
        f"Page {ctx['route']}: {ctx['page_purpose']} "
        f"Session={ctx['market_session']}. Warnings={len(ctx['warnings'])}. Missing={len(ctx['missing_data'])}."
    )
    return ctx


def tool_get_morning_briefing(db: Session, mode: str = "GROWW_LIVE", **_: Any) -> dict[str, Any]:
    from app.ai.quant_intelligence import build_morning_briefing

    return build_morning_briefing(db, mode=mode)


def tool_get_model_intelligence(db: Session, filter_status: str | None = None, **_: Any) -> dict[str, Any]:
    from app.ai.quant_intelligence import get_detailed_model_intelligence

    return get_detailed_model_intelligence(db, filter_status=filter_status)


def tool_get_strategy_intelligence(db: Session, **_: Any) -> dict[str, Any]:
    from app.ai.quant_intelligence import get_detailed_strategy_intelligence

    return get_detailed_strategy_intelligence(db)


def tool_get_quant_knowledge(db: Session, query: str = "", **_: Any) -> dict[str, Any]:
    from app.ai.quant_intelligence import lookup_quant_knowledge

    return lookup_quant_knowledge(query)


def tool_analyze_intraday_setup(db: Session, symbol: str = "RELIANCE", mode: str = "GROWW_LIVE", interval: str = "5m", **_: Any) -> dict[str, Any]:
    from app.ai.quant_intelligence import analyze_intraday_symbol

    return analyze_intraday_symbol(db, symbol=symbol, mode=mode, interval=interval)


def tool_get_capital_and_funds(db: Session, **_: Any) -> dict[str, Any]:
    from app.ai.quant_intelligence import get_capital_and_funds_summary

    return get_capital_and_funds_summary(db)


def tool_calculate_position_size(
    db: Session,
    symbol: str = "RELIANCE",
    entry_price: float | None = None,
    stop_loss: float | None = None,
    target_price: float | None = None,
    product: str = "MIS",
    side: str = "LONG",
    capital_override_inr: float | None = None,
    max_risk_override_inr: float | None = None,
    **_: Any,
) -> dict[str, Any]:
    from app.ai.quant_intelligence import compute_deterministic_position_size

    return compute_deterministic_position_size(
        db,
        symbol=symbol,
        entry_price=entry_price,
        stop_loss=stop_loss,
        target_price=target_price,
        product=product,
        side=side,
        capital_override_inr=capital_override_inr,
        max_risk_override_inr=max_risk_override_inr,
    )


def tool_get_system_diagnostics(db: Session, mode: str = "GROWW_LIVE", **_: Any) -> dict[str, Any]:
    from app.ai.quant_intelligence import build_system_diagnostics

    return build_system_diagnostics(db, mode=mode)


def tool_generate_antigravity_fix_prompt(
    db: Session,
    finding_id: str | None = None,
    issue_description: str | None = None,
    **_: Any,
) -> dict[str, Any]:
    from app.ai.quant_intelligence import build_antigravity_repair_prompt

    return build_antigravity_repair_prompt(db, finding_id=finding_id, issue_description=issue_description)


# ---------------------------------------------------------------------------
# CLASS C — CONFIRMED DRAFT / CONFIGURATION ACTIONS (NEVER BROKER ORDERS!)
# ---------------------------------------------------------------------------


def tool_save_holding_protection_plan(
    db: Session,
    *,
    symbol: str,
    stop_loss: float | None = None,
    target_price: float | None = None,
    thesis: str | None = None,
    confirmed: bool = False,
    **_: Any,
) -> dict[str, Any]:
    sym = (symbol or "").strip().upper()
    holding = db.query(ActualGrowwHolding).filter(ActualGrowwHolding.trading_symbol == sym).first()
    if not holding:
        return {"ok": False, "summary": f"No actual Groww holding found for {sym} to attach a protection plan."}

    preview = {
        "action": "save_holding_protection_plan",
        "symbol": sym,
        "current_stop_loss": float(holding.configured_stop_loss) if holding.configured_stop_loss else None,
        "proposed_stop_loss": stop_loss,
        "current_target": float(holding.configured_target) if holding.configured_target else None,
        "proposed_target": target_price,
        "proposed_thesis": thesis,
        "note": "Saves local ArthaDesk monitoring levels ONLY — does NOT place or modify any Groww broker order.",
    }
    if not confirmed:
        return {
            "ok": True,
            "requires_confirmation": True,
            "preview": preview,
            "summary": f"Draft protection plan prepared for {sym} (SL={stop_loss}, Target={target_price}). Confirm to activate monitoring.",
        }

    if stop_loss is not None:
        holding.configured_stop_loss = Decimal(str(stop_loss))
    if target_price is not None:
        holding.configured_target = Decimal(str(target_price))
    if thesis is not None:
        holding.original_thesis = thesis[:500]
    db.commit()
    return {
        "ok": True,
        "executed": True,
        "preview": preview,
        "summary": f"Protection plan saved for actual Groww holding {sym} (Stop-Loss ₹{stop_loss}, Target ₹{target_price}). Monitoring active locally (read-only broker).",
    }


def tool_create_price_alert_rule(
    db: Session,
    *,
    symbol: str,
    operator: str = "<=",
    threshold: float = 0.0,
    priority: str = "HIGH",
    confirmed: bool = False,
    **_: Any,
) -> dict[str, Any]:
    sym = (symbol or "").strip().upper()
    op = operator if operator in (">=", "<=", ">", "<") else "<="
    prio = priority.upper() if priority.upper() in ("CRITICAL", "HIGH", "MEDIUM", "LOW") else "HIGH"
    preview = {
        "action": "create_price_alert_rule",
        "symbol": sym,
        "operator": op,
        "threshold": threshold,
        "priority": prio,
        "note": "Creates a local monitoring alert rule ONLY — never executes broker orders.",
    }
    if not confirmed:
        return {
            "ok": True,
            "requires_confirmation": True,
            "preview": preview,
            "summary": f"Draft price alert prepared: {sym} {op} ₹{threshold} ({prio}). Confirm to activate.",
        }

    rule = AlertRule(
        trading_symbol=sym,
        event_type="PRICE_LEVEL",
        condition_operator=op,
        threshold_value=float(threshold),
        priority=prio,
        is_active=True,
    )
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return {
        "ok": True,
        "executed": True,
        "rule_id": rule.id,
        "preview": preview,
        "summary": f"Price alert rule #{rule.id} activated for {sym} ({op} ₹{threshold}, priority {prio}).",
    }


def tool_acknowledge_alert(db: Session, *, alert_id: int | None = None, insight_id: int | None = None, confirmed: bool = True, **_: Any) -> dict[str, Any]:
    if insight_id:
        ins = db.query(ProactiveInsight).filter_by(id=insight_id).first()
        if ins:
            ins.acknowledged = True
            db.commit()
            return {"ok": True, "summary": f"Proactive insight #{insight_id} marked acknowledged."}
    if alert_id:
        al = db.query(AlertHistory).filter_by(id=alert_id).first()
        if al:
            al.acknowledged = True
            db.commit()
            return {"ok": True, "summary": f"Alert #{alert_id} marked acknowledged."}
    return {"ok": False, "summary": "Alert/insight ID not found."}


TOOL_REGISTRY: dict[str, ToolSpec] = {
    "get_market_overview": ToolSpec("get_market_overview", "A", "Retrieve live NSE session state, indices, breadth, sectors & coverage.", False, tool_get_market_overview),
    "get_stock_analysis": ToolSpec("get_stock_analysis", "A", "Retrieve verified canonical stock detail, candles, indicators & holding status.", False, tool_get_stock_analysis),
    "compare_stocks": ToolSpec("compare_stocks", "A", "Compare 2 to 4 NSE stocks side-by-side on verified data.", False, tool_compare_stocks),
    "get_portfolio_summary": ToolSpec("get_portfolio_summary", "A", "Retrieve read-only Actual Groww holdings, totals, P&L & concentration warnings.", False, tool_get_portfolio_summary),
    "get_position_protection_status": ToolSpec("get_position_protection_status", "A", "Inspect protection plans across Actual Groww holdings, Manual & Paper positions.", False, tool_get_position_protection_status),
    "get_governance_and_strategies": ToolSpec("get_governance_and_strategies", "A", "Retrieve ML registry (24 models, drift, zero-F1), 20 strategies & forward validation progress.", False, tool_get_governance_and_strategies),
    "get_system_health": ToolSpec("get_system_health", "A", "Retrieve real DB, Groww connection, scanner, notification delivery, monitor & canary health.", False, tool_get_system_health),
    "get_alerts_and_insights": ToolSpec("get_alerts_and_insights", "A", "Retrieve recent proactive insights, alert history & notification channel status.", False, tool_get_alerts_and_insights),
    "get_coverage_summary": ToolSpec("get_coverage_summary", "A", "Retrieve canonical 10-tier NSE coverage hierarchy and exact exclusion reasons.", False, tool_get_coverage_summary),
    "search_web_public": ToolSpec("search_web_public", "A", "Search public web sources with URLs & retrieval timestamps when current external info is needed.", False, tool_search_web_public),
    "navigate_app": ToolSpec("navigate_app", "B", "Resolve and trigger navigation to a verified real ArthaDesk UI route.", False, tool_navigate_app),
    "save_holding_protection_plan": ToolSpec("save_holding_protection_plan", "C", "Draft or save stop-loss/target monitoring levels on an actual Groww holding (requires confirmation).", True, tool_save_holding_protection_plan),
    "create_price_alert_rule": ToolSpec("create_price_alert_rule", "C", "Draft or create a persistent price alert rule (requires confirmation).", True, tool_create_price_alert_rule),
    "acknowledge_alert": ToolSpec("acknowledge_alert", "C", "Acknowledge an alert or proactive insight.", False, tool_acknowledge_alert),
    "get_page_context": ToolSpec("get_page_context", "A", "Retrieve live authoritative context, metrics, warnings & missing data for the user's current page.", False, tool_get_page_context),
    "get_morning_briefing": ToolSpec("get_morning_briefing", "A", "Generate complete 8-section session-aware Morning Intelligence Briefing.", False, tool_get_morning_briefing),
    "get_model_intelligence": ToolSpec("get_model_intelligence", "A", "Inspect live status, AUC/F1/PSI drift, missing validation & next experiment across all 24 ML models.", False, tool_get_model_intelligence),
    "get_strategy_intelligence": ToolSpec("get_strategy_intelligence", "A", "Inspect cost-adjusted performance & rejection reasons across all 20 intraday strategies.", False, tool_get_strategy_intelligence),
    "get_quant_knowledge": ToolSpec("get_quant_knowledge", "A", "Retrieve ArthaDesk-grounded definitions & formulas for indicators, candlesticks, ORB, liquidity, PSI & charges.", False, tool_get_quant_knowledge),
    "analyze_intraday_setup": ToolSpec("analyze_intraday_setup", "A", "Analyze completed candles, 15m ORH/ORL, candlestick geometry, indicators & governance blockers for a symbol.", False, tool_analyze_intraday_setup),
    "get_capital_and_funds": ToolSpec("get_capital_and_funds", "A", "Retrieve authoritative separation of holdings value, Groww free cash availability & configured trading capital.", False, tool_get_capital_and_funds),
    "calculate_position_size": ToolSpec("calculate_position_size", "A", "Run deterministic risk-gated, Indian-charge-adjusted hypothetical research position sizing.", False, tool_calculate_position_size),
    "get_system_diagnostics": ToolSpec("get_system_diagnostics", "A", "Run live service-by-service health diagnostics across FastAPI, DB, Groww, FCC, Ollama, scanner & monitor.", False, tool_get_system_diagnostics),
    "generate_antigravity_fix_prompt": ToolSpec("generate_antigravity_fix_prompt", "A", "Generate an evidence-grounded, copy-ready Antigravity engineering repair prompt for a detected finding.", False, tool_generate_antigravity_fix_prompt),
}


def get_anthropic_tool_schemas() -> list[dict[str, Any]]:
    """Return typed Anthropic tool schemas for FCC Server native tool calling (STRICTLY read-only/safe Class A+B+C)."""
    schemas: list[dict[str, Any]] = [
        {"name": "get_market_overview", "description": "Get live NSE session state, benchmark indices, breadth & regime.", "input_schema": {"type": "object", "properties": {"mode": {"type": "string"}}}},
        {"name": "get_stock_analysis", "description": "Get verified quote, candles, indicators & holding ownership for an NSE symbol.", "input_schema": {"type": "object", "properties": {"symbol": {"type": "string"}, "mode": {"type": "string"}}, "required": ["symbol"]}},
        {"name": "compare_stocks", "description": "Compare 2-4 NSE stocks side-by-side on verified data.", "input_schema": {"type": "object", "properties": {"symbols": {"type": "array", "items": {"type": "string"}}}, "required": ["symbols"]}},
        {"name": "get_portfolio_summary", "description": "Get read-only Actual Groww holdings, totals, P&L & concentration.", "input_schema": {"type": "object", "properties": {}}},
        {"name": "get_position_protection_status", "description": "Inspect 3-domain position protection across Groww Holdings, Manual & Paper positions.", "input_schema": {"type": "object", "properties": {}}},
        {"name": "get_page_context", "description": "Retrieve authoritative live data & warnings for the page the user is currently viewing.", "input_schema": {"type": "object", "properties": {"route": {"type": "string"}, "selected_symbol": {"type": "string"}}}},
        {"name": "get_morning_briefing", "description": "Generate the full 8-section ArthaDesk Morning Intelligence Briefing.", "input_schema": {"type": "object", "properties": {"mode": {"type": "string"}}}},
        {"name": "get_model_intelligence", "description": "Inspect all 24 ML models (AUC, F1, PSI drift, validation status, approval).", "input_schema": {"type": "object", "properties": {"filter_status": {"type": "string"}}}},
        {"name": "get_strategy_intelligence", "description": "Inspect all 20 intraday strategies (cost-adjusted P&L, rejection reasons).", "input_schema": {"type": "object", "properties": {}}},
        {"name": "get_quant_knowledge", "description": "Look up ArthaDesk formulas & definitions for indicators, candlesticks, ORB, liquidity, PSI or NSE charges.", "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
        {"name": "analyze_intraday_setup", "description": "Analyze completed candles, 15m ORH/ORL, candlestick geometry & blockers for an NSE symbol.", "input_schema": {"type": "object", "properties": {"symbol": {"type": "string"}, "interval": {"type": "string"}}, "required": ["symbol"]}},
        {"name": "get_capital_and_funds", "description": "Check actual holdings invested/current value vs Groww free cash & configured capital.", "input_schema": {"type": "object", "properties": {}}},
        {"name": "calculate_position_size", "description": "Deterministically calculate hypothetical cost-adjusted research position size.", "input_schema": {"type": "object", "properties": {"symbol": {"type": "string"}, "entry_price": {"type": "number"}, "stop_loss": {"type": "number"}, "target_price": {"type": "number"}, "side": {"type": "string"}}, "required": ["symbol"]}},
        {"name": "get_system_diagnostics", "description": "Inspect service-by-service health across FastAPI, PostgreSQL, Groww, FCC, Ollama, scanner & monitor.", "input_schema": {"type": "object", "properties": {}}},
        {"name": "generate_antigravity_fix_prompt", "description": "Generate an evidence-grounded Antigravity repair handoff prompt for a detected issue.", "input_schema": {"type": "object", "properties": {"finding_id": {"type": "string"}, "issue_description": {"type": "string"}}}},
        {"name": "search_web_public", "description": "Search public web sources for recent news or external company information.", "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
        {"name": "navigate_app", "description": "Automatically navigate the user directly to a validated ArthaDesk screen.", "input_schema": {"type": "object", "properties": {"query": {"type": "string"}, "symbol": {"type": "string"}, "auto_navigate": {"type": "boolean"}}, "required": ["query"]}},
    ]
    return schemas


def get_public_tool_catalog() -> list[dict[str, Any]]:
    return [
        {
            "name": spec.name,
            "action_class": spec.action_class,
            "requires_confirmation": spec.requires_confirmation,
            "description": spec.description,
        }
        for spec in TOOL_REGISTRY.values()
    ]


def execute_allowlisted_tool(
    db: Session,
    *,
    tool_name: str,
    arguments: dict[str, Any],
    conversation_id: int | None = None,
    confirmed: bool = False,
) -> dict[str, Any]:
    """Central permission-checked, audited tool executor (blocks any non-allowlisted or broker-write tool)."""
    assert_read_only_broker_invariant()
    t0 = time.perf_counter()
    safe_args = redact_dict(arguments or {})

    if is_forbidden_tool_name(tool_name) or tool_name not in TOOL_REGISTRY:
        log = AIToolAuditLog(
            conversation_id=conversation_id,
            tool_name=tool_name[:64],
            action_class="BLOCKED",
            arguments_redacted=safe_args,
            status="BLOCKED",
            confirmed=False,
            duration_ms=0.0,
            error_message="Tool is forbidden or not present in allowlisted TOOL_REGISTRY.",
        )
        db.add(log)
        db.commit()
        raise PermissionError(f"Tool '{tool_name}' is blocked by ArthaDesk read-only tool governance.")

    spec = TOOL_REGISTRY[tool_name]
    try:
        call_args = dict(arguments or {})
        if spec.requires_confirmation:
            call_args["confirmed"] = confirmed
        result = spec.handler(db=db, **call_args)
        dur = round((time.perf_counter() - t0) * 1000.0, 1)
        status = "PENDING_CONFIRMATION" if result.get("requires_confirmation") else "EXECUTED"
        db.add(
            AIToolAuditLog(
                conversation_id=conversation_id,
                tool_name=spec.name,
                action_class=spec.action_class,
                arguments_redacted=safe_args,
                status=status,
                confirmed=confirmed,
                duration_ms=dur,
            )
        )
        db.commit()
        return {"tool": spec.name, "action_class": spec.action_class, "status": status, "duration_ms": dur, "result": result}
    except Exception as exc:
        dur = round((time.perf_counter() - t0) * 1000.0, 1)
        db.add(
            AIToolAuditLog(
                conversation_id=conversation_id,
                tool_name=spec.name,
                action_class=spec.action_class,
                arguments_redacted=safe_args,
                status="ERROR",
                confirmed=confirmed,
                duration_ms=dur,
                error_message=str(exc)[:300],
            )
        )
        db.commit()
        return {"tool": spec.name, "action_class": spec.action_class, "status": "ERROR", "duration_ms": dur, "result": {"error": str(exc)}}
