"""ArthaDesk v0.7.4 — AI-First Assistant, Proactive Monitor, Voice/Push & Unified Protection API Routes."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.ai.evaluator import run_versioned_ai_evaluation
from app.ai.knowledge_retriever import discover_live_routes, refresh_knowledge_base
from app.ai.memory_manager import (
    clear_conversation,
    create_conversation,
    delete_memory_item,
    get_conversation_messages,
    list_conversations,
    list_memory_items,
    save_memory_item,
)
from app.ai.orchestrator import run_agent_turn
from app.ai.proactive_monitor import (
    list_proactive_insights,
    proactive_monitor_worker,
    trigger_isolated_simulated_scenario,
)
from app.ai.provider_router import get_provider_status_summary, update_ai_config
from app.ai.tools.arthadesk_tools import execute_allowlisted_tool, get_public_tool_catalog
from app.config import IST
from app.database import get_db
from app.models.tables import (
    ActualGrowwHolding,
    AIToolAuditLog,
    ManualActualTradeRecord,
    PaperPosition,
    ProactiveInsight,
    WebPushSubscription,
)
from app.services.portfolio_service import get_portfolio_dashboard

router = APIRouter(prefix="/api/v1/ai", tags=["ArthaDesk AI Assistant & Proactive Monitor"])


class AIChatRequest(BaseModel):
    message: str
    conversation_id: int | None = None
    current_route: str | None = None
    mode: str = "GROWW_LIVE"
    force_deterministic: bool = False


class AIConfirmActionRequest(BaseModel):
    tool_name: str
    arguments: dict[str, Any] = {}
    conversation_id: int | None = None


class AISettingsUpdateRequest(BaseModel):
    preferred_provider: str | None = None
    preferred_model: str | None = None
    fallback_provider: str | None = None
    fallback_model: str | None = None
    anthropic_base_url: str | None = None
    anthropic_api_key: str | None = None
    fcc_base_url: str | None = None
    fcc_api_key: str | None = None
    fcc_model: str | None = None
    ollama_base_url: str | None = None
    ollama_model: str | None = None
    web_search_enabled: bool | None = None
    voice_enabled: bool | None = None
    voice_auto_speak: bool | None = None
    memory_enabled: bool | None = None
    response_style: str | None = None
    preferred_language: str | None = None
    max_output_tokens: int | None = None
    daily_token_budget: int | None = None


class AIMemoryRequest(BaseModel):
    key: str
    value: str
    category: str = "preference"


class PushSubscribeRequest(BaseModel):
    endpoint: str
    p256dh: str
    auth_key: str
    user_agent: str | None = None


class HoldingProtectionPlanRequest(BaseModel):
    symbol: str
    stop_loss: float | None = None
    target_price: float | None = None
    thesis: str | None = None


class SimulateProactiveRequest(BaseModel):
    scenario: str = "STOP_CROSSED"  # STOP_CROSSED | RESEARCH_OPPORTUNITY
    symbol: str = "RELIANCE"


@router.get("/status")
def ai_system_status(db: Session = Depends(get_db)) -> dict[str, Any]:
    prov = get_provider_status_summary(db)
    mon = proactive_monitor_worker.get_status()
    ins = list_proactive_insights(db, include_simulated=True, limit=10)
    push_count = db.query(WebPushSubscription).filter(WebPushSubscription.is_active.is_(True)).count()
    return {
        "version": "v0.7.4",
        "read_only_broker_enforced": True,
        "live_order_execution_enabled": False,
        "provider": prov,
        "proactive_monitor": mon,
        "unread_insights_count": ins["unread_count"],
        "tools_registered": len(get_public_tool_catalog()),
        "routes_discovered": len(discover_live_routes()),
        "web_push_subscriptions_active": push_count,
        "voice_capabilities": {
            "browser_web_speech_stt": True,
            "browser_speech_synthesis_tts": True,
            "languages_supported": ["en-IN", "en-US", "hi-IN"],
            "privacy_note": "Microphone captures audio strictly on explicit user click; audio is never silently recorded or persisted to disk.",
        },
    }


@router.post("/chat")
async def ai_chat(req: AIChatRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return await run_agent_turn(
            db,
            message=req.message,
            conversation_id=req.conversation_id,
            current_route=req.current_route,
            mode=req.mode,
            force_deterministic=req.force_deterministic,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.post("/confirm-action")
def ai_confirm_action(req: AIConfirmActionRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Execute an explicitly confirmed Class C persistent draft/configuration action (NEVER broker orders)."""
    try:
        return execute_allowlisted_tool(
            db,
            tool_name=req.tool_name,
            arguments=req.arguments,
            conversation_id=req.conversation_id,
            confirmed=True,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.get("/settings")
def get_ai_settings(db: Session = Depends(get_db)) -> dict[str, Any]:
    return get_provider_status_summary(db)


@router.put("/settings")
def put_ai_settings(req: AISettingsUpdateRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    update_ai_config(db, req.model_dump(exclude_none=True))
    return get_provider_status_summary(db)


@router.get("/tools")
def list_ai_tools() -> dict[str, Any]:
    tools = get_public_tool_catalog()
    return {
        "total_tools": len(tools),
        "broker_write_tools_count": 0,
        "read_only_enforced": True,
        "tools": tools,
    }


@router.get("/routes")
def list_ai_routes() -> dict[str, Any]:
    routes = discover_live_routes()
    return {"total_routes": len(routes), "routes": routes}


@router.post("/kb/refresh")
def refresh_ai_kb() -> dict[str, Any]:
    return refresh_knowledge_base()


@router.get("/conversations")
def api_list_conversations(db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"conversations": list_conversations(db)}


@router.post("/conversations")
def api_create_conversation(current_route: str | None = None, db: Session = Depends(get_db)) -> dict[str, Any]:
    c = create_conversation(db, current_route=current_route)
    return {"id": c.id, "title": c.title, "current_route": c.current_route}


@router.get("/conversations/{conversation_id}/messages")
def api_get_messages(conversation_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"conversation_id": conversation_id, "messages": get_conversation_messages(db, conversation_id)}


@router.delete("/conversations/{conversation_id}")
def api_delete_conversation(conversation_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    return clear_conversation(db, conversation_id)


@router.get("/memory")
def api_list_memory(db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"items": list_memory_items(db)}


@router.post("/memory")
def api_save_memory(req: AIMemoryRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return save_memory_item(db, key=req.key, value=req.value, category=req.category)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/memory/{item_id}")
def api_delete_memory(item_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    return delete_memory_item(db, item_id)


@router.get("/proactive/status")
def api_proactive_status() -> dict[str, Any]:
    return proactive_monitor_worker.get_status()


@router.get("/proactive/insights")
def api_proactive_insights(
    include_simulated: bool = Query(default=True),
    limit: int = Query(default=30, ge=1, le=100),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return {
        "worker": proactive_monitor_worker.get_status(),
        **list_proactive_insights(db, include_simulated=include_simulated, limit=limit),
    }


@router.post("/proactive/run-cycle")
async def api_run_proactive_cycle(db: Session = Depends(get_db)) -> dict[str, Any]:
    return await proactive_monitor_worker.run_cycle(db)


@router.post("/proactive/insights/{insight_id}/ack")
def api_ack_insight(insight_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    ins = db.query(ProactiveInsight).filter_by(id=insight_id).first()
    if not ins:
        raise HTTPException(status_code=404, detail="Insight not found.")
    ins.acknowledged = True
    db.commit()
    return {"acknowledged": True, "id": insight_id}


@router.post("/proactive/simulate")
async def api_simulate_proactive(req: SimulateProactiveRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    return await trigger_isolated_simulated_scenario(db, scenario=req.scenario, symbol=req.symbol)


@router.get("/audit-logs")
def api_tool_audit_logs(limit: int = Query(default=30, ge=1, le=100), db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = db.query(AIToolAuditLog).order_by(AIToolAuditLog.created_at.desc()).limit(limit).all()
    return {
        "logs": [
            {
                "id": r.id,
                "conversation_id": r.conversation_id,
                "tool_name": r.tool_name,
                "action_class": r.action_class,
                "arguments_redacted": r.arguments_redacted,
                "status": r.status,
                "confirmed": r.confirmed,
                "duration_ms": r.duration_ms,
                "error_message": r.error_message,
                "created_at_ist": r.created_at.astimezone(IST).isoformat(),
            }
            for r in rows
        ]
    }


@router.post("/push/subscribe")
def api_push_subscribe(req: PushSubscribeRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    existing = db.query(WebPushSubscription).filter_by(endpoint=req.endpoint).first()
    if existing:
        existing.p256dh = req.p256dh
        existing.auth_key = req.auth_key
        existing.is_active = True
    else:
        existing = WebPushSubscription(
            endpoint=req.endpoint,
            p256dh=req.p256dh,
            auth_key=req.auth_key,
            user_agent=(req.user_agent or "")[:250],
            is_active=True,
        )
        db.add(existing)
    db.commit()
    return {"subscribed": True, "subscription_id": existing.id}


@router.get("/push/status")
def api_push_status(db: Session = Depends(get_db)) -> dict[str, Any]:
    cnt = db.query(WebPushSubscription).filter(WebPushSubscription.is_active.is_(True)).count()
    return {
        "active_subscriptions": cnt,
        "service_worker_path": "/sw.js",
        "browser_notification_supported": True,
        "remote_vapid_configured": False,
        "honest_disclosure": (
            "Browser Desktop Notifications and Service Worker registration are active while the local backend runs. "
            "Remote push delivery when the browser/machine is powered off requires VAPID keys and an always-on server."
        ),
    }


@router.get("/position-protection/unified")
def api_unified_position_protection(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Unified 3-domain Position Protection Centre (Actual Groww Holdings + Manual Positions + Paper Positions)."""
    port = get_portfolio_dashboard(db)
    holdings = port.get("holdings") or []
    manual_open = db.query(ManualActualTradeRecord).filter(ManualActualTradeRecord.exited_at.is_(None)).all()
    paper_open = db.query(PaperPosition).filter(PaperPosition.is_open.is_(True)).all()

    holdings_out = []
    for h in holdings:
        ltp = float(h["current_price"]) if h.get("current_price") is not None else None
        sl = float(h["configured_stop_loss"]) if h.get("configured_stop_loss") is not None else None
        tgt = float(h["configured_target"]) if h.get("configured_target") is not None else None
        qty = int(h.get("quantity") or 0)
        dist_sl = round((ltp - sl) / ltp * 100.0, 2) if (ltp and sl and ltp > 0) else None
        dist_tgt = round((tgt - ltp) / ltp * 100.0, 2) if (ltp and tgt and ltp > 0) else None
        risk_inr = round(max(0.0, (ltp - sl) * qty), 2) if (ltp and sl) else None
        mon_state = "PROTECTION_NOT_CONFIGURED" if sl is None else ("STOP_CROSSED" if (ltp is not None and ltp <= sl) else "MONITORING_ACTIVE")
        holdings_out.append(
            {
                "domain": "ACTUAL_GROWW_HOLDING",
                "symbol": h["trading_symbol"],
                "company_name": h["company_name"],
                "isin": h.get("isin"),
                "quantity": qty,
                "average_entry": float(h["average_price"]),
                "latest_price": ltp,
                "current_pnl": float(h["unrealised_pnl"]) if h.get("unrealised_pnl") is not None else None,
                "pnl_pct": h.get("pnl_pct"),
                "configured_stop_loss": sl,
                "configured_target": tgt,
                "original_thesis": h.get("original_thesis"),
                "risk_in_rupees": risk_inr,
                "distance_to_stop_pct": dist_sl,
                "distance_to_target_pct": dist_tgt,
                "concentration_weight_mv_pct": h.get("market_value_weight_pct"),
                "concentration_breached": h.get("concentration_breached"),
                "monitoring_status": mon_state,
                "price_source": h.get("price_source"),
                "observation_timestamp": h.get("price_timestamp"),
            }
        )

    return {
        "evaluated_at_ist": datetime.now(IST).isoformat(),
        "read_only_broker_enforced": True,
        "actual_groww_holdings": holdings_out,
        "manual_open_positions": [
            {
                "id": m.id,
                "domain": "MANUAL_ACTUAL_POSITION",
                "symbol": m.trading_symbol,
                "direction": m.direction,
                "quantity": m.quantity,
                "entry_price": float(m.entry_price),
                "stop_loss": float(m.stop_loss) if m.stop_loss else None,
                "target_price": float(m.target_price) if m.target_price else None,
            }
            for m in manual_open
        ],
        "paper_open_positions_count": len(paper_open),
    }


@router.post("/position-protection/holding")
def api_save_holding_protection(req: HoldingProtectionPlanRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    res = execute_allowlisted_tool(
        db,
        tool_name="save_holding_protection_plan",
        arguments=req.model_dump(),
        confirmed=True,
    )
    if not res["result"].get("ok"):
        raise HTTPException(status_code=404, detail=res["result"].get("summary"))
    return res["result"]


@router.get("/eval/run")
async def api_run_ai_evaluation(db: Session = Depends(get_db)) -> dict[str, Any]:
    return await run_versioned_ai_evaluation(db)
