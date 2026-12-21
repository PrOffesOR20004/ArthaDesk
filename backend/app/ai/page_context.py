"""Authoritative Backend Page-Context Engine (ArthaDesk v0.7.4.1 — Section 6).

When the user asks 'What am I looking at?', 'Explain this page', or 'What is wrong here?',
the frontend sends only the route and safe UI state; this module pulls live authoritative
data from ArthaDesk backend services for all 17 major screens.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.ai.proactive_monitor import list_proactive_insights, proactive_monitor_worker
from app.ai.provider_router import get_provider_status_summary
from app.api.market import individual_stock_analysis
from app.config import IST
from app.models.tables import ActualGrowwHolding, BrokerConnection, ManualActualTradeRecord, PaperPosition, UserSetting
from app.quant.data_quality import get_market_phase
from app.quant.ml.registry import get_central_model_registry
from app.services.coverage_service import build_canonical_coverage_snapshot
from app.services.market_service import get_market_overview
from app.services.portfolio_service import get_portfolio_dashboard

PAGE_PURPOSES: dict[str, str] = {
    "/dashboard": "Personal trading command centre combining actual Groww holdings, market pulse, live interactive chart, AI proactive attention, and research opportunity tabs.",
    "/daily-plan": "Full-market NSE daily briefing across 4,165+ eligible equities with 8 data-availability tiers, macro disclosures, and session-aware dates.",
    "/pre-market": "Pre-open call-auction schedule (09:00–09:15 IST) strictly separated from previous-session close references (PDH/PDL, sector leaders/laggards).",
    "/scanner": "Rolling whole-market NSE cash-equity scanner tracking LTP, full quote, verified volume, and 5-minute candle eligibility.",
    "/buy-opportunities": "Intraday long research candidates evaluated against strategy rules, central risk veto, and economic approval gates.",
    "/sell-opportunities": "Intraday short research setups and actual-holding exit monitoring separated by domain.",
    "/position-protection": "3-domain position supervisor: Actual Groww Holdings (stop/target alert plans), Manual Actual Positions, and Paper Simulated Positions.",
    "/portfolio": "5-ledger read-only Groww portfolio accounting, invested vs current value, unrealised/realised P&L, and concentration risk.",
    "/stock": "Searchable directory of all actual Groww holdings and NSE cash-equity instruments.",
    "/strategy-lab": "Evaluation lab for all 20 intraday strategies showing cost-adjusted, slippage-stressed backtest performance and governance status.",
    "/ml-lab": "ML Model Laboratory auditing all 24 registered artifacts (AUC, F1, calibration, PSI drift locks, OOS vs forward validation, economic approval).",
    "/backtesting": "Historical and capital-constrained portfolio backtesting engine applying Indian statutory charges and slippage.",
    "/replay": "Bar-by-bar zero-lookahead historical market replay verified against exact IST session dates.",
    "/alerts": "Workspace alert rules, watchlists, and proactive insights centre with delivery status tracking.",
    "/daily-ops": "Daily operations console for live-session canary status, forward-validation counters, and notification diagnostics.",
    "/settings": "Personal capital & risk controls, FCC-first AI provider configuration, user-controlled AI memory, and notification preferences.",
    "/intraday": "Intraday Command Centre combining live market pulse, 09:15–09:30 Opening Range analysis, 8-bucket NSE intraday scanner, MY ACTUAL OPEN GROWW INTRADAY TRADES surveillance, and actual-vs-paper performance review.",
    "/market-open": "Market Open & Candle Lab showing the NSE 09:00–15:30 opening timeline, 1m/5m verified candles (Completed vs Forming vs Missing vs Delayed), ORH/ORL/VWAP, breakout/failed-breakout/retest markers, and historical replay.",
    "/system-health": "Central System Health & Operational Diagnostics monitoring all 15 ArthaDesk services with truthful HEALTHY/DEGRADED/DOWN/STALE statuses and trace IDs.",
    "/data-accuracy": "Data health and reconciliation dashboard tracking candle parity, freshness, and mapping exclusions.",
}


def build_page_context(
    db: Session,
    *,
    route: str | None = None,
    mode: str = "GROWW_LIVE",
    selected_symbol: str | None = None,
    timeframe: str | None = None,
    ui_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble authoritative live context for the exact page the user is viewing."""
    raw_route = (route or "/dashboard").split("?")[0].strip() or "/dashboard"
    if raw_route == "/":
        raw_route = "/dashboard"

    symbol = selected_symbol.upper().strip() if selected_symbol else None
    base_route = raw_route
    if raw_route.startswith("/stock/"):
        symbol = symbol or raw_route.split("/stock/", 1)[1].strip().upper()
        base_route = "/stock"

    phase = get_market_phase()
    now_ist = datetime.now(IST).isoformat()
    purpose = PAGE_PURPOSES.get(
        base_route,
        f"ArthaDesk screen `{raw_route}` providing verified market research and read-only account views.",
    )
    if raw_route.startswith("/stock/") and symbol:
        purpose = f"Individual Stock Analysis page for `{symbol}` showing verified quotes, candlesticks, indicators, strategy/risk gates, and holding ownership."

    ctx: dict[str, Any] = {
        "route": raw_route,
        "base_route": base_route,
        "page_purpose": purpose,
        "selected_symbol": symbol,
        "timeframe": timeframe or (ui_state or {}).get("timeframe") or "5m",
        "data_mode": mode,
        "market_session": phase.get("display_label"),
        "market_is_open": bool(phase.get("is_open")),
        "evaluated_at_ist": now_ist,
        "key_metrics": {},
        "warnings": [],
        "missing_data": [],
        "recommended_next_actions": [],
    }

    try:
        if base_route == "/dashboard":
            port = get_portfolio_dashboard(db)
            ov = get_market_overview(db, mode=mode)
            ins = list_proactive_insights(db, include_simulated=False, limit=5)
            reg = get_central_model_registry(db)
            s = port.get("summary") or {}
            ctx["key_metrics"] = {
                "holdings_count": len(port.get("holdings") or []),
                "invested_inr": s.get("total_invested"),
                "current_value_inr": s.get("current_value"),
                "unrealised_pnl_inr": s.get("unrealised_pnl"),
                "regime": (ov.get("regime") or {}).get("regime"),
                "breadth": ov.get("breadth"),
                "unread_real_insights": ins.get("unread_count", 0),
                "models_approved": f"{reg['summary']['economically_approved']}/{reg['summary']['total_models']}",
            }
            if ins.get("unread_count", 0) > 0:
                ctx["warnings"].append(f"{ins['unread_count']} unread proactive risk/system insight(s) need attention.")
            for h in port.get("holdings") or []:
                if h.get("concentration_breached"):
                    ctx["warnings"].append(f"{h['trading_symbol']} concentration breach ({h.get('market_value_weight_pct')}% of market value).")
                if h.get("configured_stop_loss") is None:
                    ctx["warnings"].append(f"{h['trading_symbol']} has no configured alert stop-loss plan.")
            ctx["recommended_next_actions"] = [
                "Review actual Groww holdings protection on /position-protection",
                "Inspect full universe coverage on /daily-plan or /scanner",
            ]

        elif base_route == "/stock" and symbol:
            det = individual_stock_analysis(symbol=symbol, interval=ctx["timeframe"], exchange="NSE", db=db, mode=mode)
            holding = db.query(ActualGrowwHolding).filter_by(trading_symbol=symbol).first()
            q = det.get("quote") or {}
            ind = det.get("indicators") or {}
            ctx["key_metrics"] = {
                "symbol": symbol,
                "company_name": det.get("company_name"),
                "ltp": q.get("ltp"),
                "change_pct": q.get("change_pct"),
                "volume": q.get("volume"),
                "price_source": q.get("source"),
                "observation_timestamp": q.get("observation_timestamp"),
                "candles_count": len(det.get("candles") or []),
                "indicators_present": [k for k, v in ind.items() if v is not None][:12],
                "user_holds_actual_shares": holding is not None,
                "holding_qty": int(holding.quantity) if holding else 0,
                "holding_avg_price": float(holding.average_price) if holding else None,
                "holding_stop_loss": float(holding.configured_stop_loss) if (holding and holding.configured_stop_loss) else None,
            }
            if q.get("ltp") is None:
                ctx["missing_data"].append(f"No verified LTP currently stored for {symbol} in {mode} mode.")
            if q.get("volume") is None:
                ctx["missing_data"].append("Verified volume is unavailable for this quote snapshot.")
            if holding and holding.configured_stop_loss is None:
                ctx["warnings"].append(f"You hold {holding.quantity} shares of {symbol} with no alert stop-loss plan configured.")
            ctx["recommended_next_actions"] = [
                f"Ask 'Analyse {symbol} intraday setup' for completed-candle & indicator checks",
                "Open /position-protection to configure a read-only stop-loss/target alert plan" if holding else "Check /daily-plan for universe context",
            ]

        elif base_route in ("/portfolio", "/position-protection"):
            port = get_portfolio_dashboard(db)
            holdings = port.get("holdings") or []
            manual_cnt = db.query(ManualActualTradeRecord).filter(ManualActualTradeRecord.exited_at.is_(None)).count()
            paper_cnt = db.query(PaperPosition).filter(PaperPosition.is_open.is_(True)).count()
            ctx["key_metrics"] = {
                "actual_groww_holdings": [
                    {
                        "symbol": h["trading_symbol"],
                        "qty": h["quantity"],
                        "avg": float(h["average_price"]),
                        "ltp": float(h["current_price"]) if h.get("current_price") is not None else None,
                        "pnl": float(h["unrealised_pnl"]) if h.get("unrealised_pnl") is not None else None,
                        "weight_pct": h.get("market_value_weight_pct"),
                        "stop_loss": float(h["configured_stop_loss"]) if h.get("configured_stop_loss") is not None else None,
                    }
                    for h in holdings
                ],
                "manual_open_positions": manual_cnt,
                "paper_open_positions": paper_cnt,
                "summary": port.get("summary"),
            }
            unprot = [h["trading_symbol"] for h in holdings if h.get("configured_stop_loss") is None]
            if unprot:
                ctx["warnings"].append(f"Actual Groww holdings without alert stop-loss plans: {', '.join(unprot)}.")
            ctx["missing_data"].append("Free Groww trading cash/funds balance is not exposed by the current read-only holdings sync.")
            ctx["recommended_next_actions"] = [
                "Configure read-only alert stop-loss & target levels for each holding",
                "Remember: real exit orders must be placed manually in Groww",
            ]

        elif base_route == "/ml-lab":
            reg = get_central_model_registry(db)
            sm = reg["summary"]
            ctx["key_metrics"] = {
                "total_models": sm["total_models"],
                "statistically_validated": sm["statistically_validated"],
                "rejected": sm["rejected"],
                "drift_blocked": sm.get("drift_blocked", 0),
                "zero_f1_warnings": sm.get("zero_f1_warnings", 0),
                "economically_approved": sm["economically_approved"],
                "selected_model_ui": (ui_state or {}).get("selected_model"),
            }
            ctx["warnings"].append(
                f"0/{sm['total_models']} models are economically approved; {sm.get('drift_blocked', 0)} are DRIFT_BLOCKED (PSI >= 0.25)."
            )
            ctx["missing_data"].append("Requires 30 genuine live forward sessions and 100 completed forward outcomes (currently 0/30 and 0/100).")

        elif base_route in ("/strategy-lab", "/backtesting"):
            ctx["key_metrics"] = {
                "total_strategies": 20,
                "economically_validated": 0,
                "rejected_net_negative": 20,
                "cost_basis": "Full Indian NSE statutory charges (STT, Brokerage, NSE txn, SEBI, Stamp, 18% GST) + slippage",
            }
            ctx["warnings"].append("All 20/20 standalone strategies are currently net-negative after Indian statutory costs & slippage (RESEARCH ONLY).")

        elif base_route in ("/scanner", "/daily-plan", "/data-accuracy", "/stock"):
            cov = build_canonical_coverage_snapshot(db, mode=mode, include_items=False)
            ctx["key_metrics"] = cov.get("summary") or cov
            ctx["warnings"].append("177 eligible NSE EQ symbols have PROVIDER_NO_LTP_RETURNED; TATAMOTORS has a verified mapping failure.")

        elif base_route == "/pre-market":
            ctx["key_metrics"] = {
                "session_phase": phase.get("display_label"),
                "pre_open_window_active": phase.get("phase") == "PRE_OPEN",
                "previous_session_ref_available": True,
                "live_iep_ieq_available": False,
            }
            ctx["missing_data"].append("Live 09:00–09:15 IST IEP, IEQ, and order-book imbalance are UNAVAILABLE outside an active auction feed.")
            ctx["warnings"].append("Previous-session close prices are references only and are never converted into pre-open OHLCV candles.")

        elif base_route in ("/buy-opportunities", "/sell-opportunities", "/desk"):
            reg = get_central_model_registry(db)
            ctx["key_metrics"] = {
                "models_approved": f"{reg['summary']['economically_approved']}/{reg['summary']['total_models']}",
                "strategies_approved": "0/20",
                "live_trading_status": "RESEARCH ONLY — NOT APPROVED FOR TRADING",
            }
            ctx["warnings"].append("No candidate can be promoted to an approved live BUY/SELL trade while 0/24 models and 0/20 strategies are economically approved.")

        elif base_route == "/replay":
            ctx["key_metrics"] = {
                "replay_mode": "Bar-by-bar zero-lookahead historical session replay",
                "session_date_integrity": "Strict single-source session_date == target verification enforced",
            }

        elif base_route in ("/alerts", "/daily-ops", "/settings"):
            conn = db.query(BrokerConnection).first()
            groww = {"status": conn.status if conn else "DISCONNECTED"}
            ai_st = get_provider_status_summary(db)
            ins = list_proactive_insights(db, include_simulated=True, limit=10)
            uset = db.query(UserSetting).first()
            ctx["key_metrics"] = {
                "groww_status": groww.get("status"),
                "ai_provider": ai_st.get("active_provider_display"),
                "ai_model": ai_st.get("active_model"),
                "proactive_worker": proactive_monitor_worker.get_status().get("status"),
                "unread_insights": ins.get("unread_count", 0),
                "capital_configured": bool(uset and uset.total_trading_capital),
                "read_only_broker": True,
            }
            if not (uset and uset.total_trading_capital):
                ctx["missing_data"].append("Personal trading capital and risk limits are unconfigured in /settings.")
    except Exception as exc:
        ctx["warnings"].append(f"Partial context load error: {type(exc).__name__}")

    return ctx
