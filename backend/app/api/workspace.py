"""Watchlists, Alerts Centre, Trade Journal, and Domain-Separated Performance Analytics Routes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.tables import AlertHistory, AlertRule, TradeJournalEntry, Watchlist, WatchlistStock
from app.services.analytics_service import compute_domain_performance, emit_alert

router = APIRouter(prefix="/api/v1/workspace", tags=["Watchlists, Alerts, Journal & Analytics"])


class CreateWatchlistRequest(BaseModel):
    name: str
    category: str = "custom"
    description: str | None = None


class AddWatchlistStockRequest(BaseModel):
    trading_symbol: str
    exchange: str = "NSE"
    sector: str | None = None
    notes: str | None = None


class CreateAlertRuleRequest(BaseModel):
    trading_symbol: str | None = None
    event_type: str
    condition_operator: str = ">="
    threshold_value: float | None = None
    priority: str = "MEDIUM"
    dedup_window_seconds: int = 300


class JournalEntryRequest(BaseModel):
    domain: str = "MANUAL_ACTUAL"  # ACTUAL_GROWW / MANUAL_ACTUAL / PAPER_SIMULATED
    trading_symbol: str
    exchange: str = "NSE"
    horizon: str = "intraday"
    strategy_code: str | None = None
    strategy_version: str | None = "1.0.0"
    direction: str = "BUY"
    quantity: int
    entry_price: float
    exit_price: float | None = None
    stop_loss: float | None = None
    target_price: float | None = None
    charges: float = 0.0
    market_regime: str | None = None
    sector: str | None = None
    rule_followed: bool = True
    entry_rationale: str | None = None
    exit_rationale: str | None = None
    notes: str | None = None


@router.get("/watchlists")
def list_watchlists(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.query(Watchlist).order_by(Watchlist.is_pinned.desc(), Watchlist.id.asc()).all()
    return [
        {
            "id": w.id,
            "name": w.name,
            "category": w.category,
            "is_system": w.is_system,
            "is_pinned": w.is_pinned,
            "description": w.description,
            "stocks": [
                {
                    "id": s.id,
                    "trading_symbol": s.trading_symbol,
                    "exchange": s.exchange,
                    "sector": s.sector,
                    "notes": s.notes,
                    "pinned": s.pinned,
                }
                for s in w.items
            ],
        }
        for w in rows
    ]


@router.post("/watchlists")
def create_watchlist(req: CreateWatchlistRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    if db.query(Watchlist).filter_by(name=req.name.strip()).first():
        raise HTTPException(status_code=400, detail="Watchlist name already exists")
    w = Watchlist(name=req.name.strip(), category=req.category, description=req.description)
    db.add(w)
    db.commit()
    db.refresh(w)
    return {"id": w.id, "name": w.name}


@router.post("/watchlists/{watchlist_id}/stocks")
def add_stock_to_watchlist(watchlist_id: int, req: AddWatchlistStockRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    w = db.query(Watchlist).filter_by(id=watchlist_id).first()
    if not w:
        raise HTTPException(status_code=404, detail="Watchlist not found")
    sym = req.trading_symbol.upper().strip()
    if db.query(WatchlistStock).filter_by(watchlist_id=watchlist_id, trading_symbol=sym).first():
        return {"status": "already_exists", "trading_symbol": sym}
    item = WatchlistStock(
        watchlist_id=watchlist_id,
        trading_symbol=sym,
        exchange=req.exchange.upper(),
        sector=req.sector,
        notes=req.notes,
    )
    db.add(item)
    db.commit()
    return {"status": "added", "id": item.id, "trading_symbol": sym}


@router.delete("/watchlists/{watchlist_id}/stocks/{symbol}")
def remove_stock_from_watchlist(watchlist_id: int, symbol: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    deleted = (
        db.query(WatchlistStock)
        .filter_by(watchlist_id=watchlist_id, trading_symbol=symbol.upper())
        .delete()
    )
    db.commit()
    return {"deleted": deleted}


@router.get("/alerts")
def list_alerts(db: Session = Depends(get_db)) -> dict[str, Any]:
    from app.services.position_surveillance import position_surveillance_engine

    rules = db.query(AlertRule).order_by(AlertRule.created_at.desc()).all()
    history = db.query(AlertHistory).order_by(AlertHistory.triggered_at.desc()).limit(100).all()
    delivery_by_id = {
        rec["alert_id"]: rec.get("delivery_states", {})
        for rec in position_surveillance_engine.delivery_log
        if rec.get("alert_id") is not None
    }
    return {
        "rules": [
            {
                "id": r.id,
                "trading_symbol": r.trading_symbol,
                "event_type": r.event_type,
                "condition_operator": r.condition_operator,
                "threshold_value": r.threshold_value,
                "priority": r.priority,
                "is_active": r.is_active,
                "snoozed_until": r.snoozed_until.isoformat() if r.snoozed_until else None,
            }
            for r in rules
        ],
        "history": [
            {
                "id": h.id,
                "trading_symbol": h.trading_symbol,
                "event_type": h.event_type,
                "priority": h.priority,
                "observed_value": h.observed_value,
                "trigger_condition": h.trigger_condition,
                "message": h.message,
                "source": h.source,
                "data_freshness": h.data_freshness,
                "setup_still_valid": h.setup_still_valid,
                "acknowledged": h.acknowledged,
                "triggered_at": h.triggered_at.isoformat(),
                "delivery_states": delivery_by_id.get(
                    h.id,
                    {
                        "event_created": True,
                        "event_persisted": True,
                        "websocket_delivered": False,
                        "browser_received": False,
                        "browser_notification_displayed": False,
                        "remote_push_status": "NOT_CONFIGURED",
                    },
                ),
            }
            for h in history
        ],
        "unacknowledged_count": sum(1 for h in history if not h.acknowledged),
        "delivery_summary": position_surveillance_engine.get_delivery_status(),
    }


@router.get("/alerts/delivery-status")
def get_alert_delivery_status(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Truthful alert delivery diagnostics (raw sockets vs unique browser sessions, acks, external channels)."""
    from app.providers.groww.feed import stream_hub
    from app.services.position_surveillance import position_surveillance_engine

    hub_stats = stream_hub.get_stats()
    return {
        "ws_hub": hub_stats,
        "delivery": position_surveillance_engine.get_delivery_status(),
        "db_total_alerts": db.query(AlertHistory).count(),
        "db_unacknowledged_alerts": db.query(AlertHistory).filter(AlertHistory.acknowledged.is_(False)).count(),
        "external_channels": {
            "web_push": "NOT_CONFIGURED",
            "telegram": "NOT_CONFIGURED",
            "email": "NOT_CONFIGURED",
        },
    }


@router.post("/alerts/{alert_id}/delivered")
def mark_alert_browser_delivered(alert_id: int, displayed: bool = True, client_id: str | None = None) -> dict[str, Any]:
    """Record explicit browser receipt & display confirmation (proves delivery beyond DB persistence)."""
    from app.services.position_surveillance import position_surveillance_engine

    ok = position_surveillance_engine.mark_browser_delivered(alert_id, displayed=displayed, client_id=client_id)
    return {"alert_id": alert_id, "recorded": ok, "displayed": displayed, "client_id": client_id}


@router.post("/alerts/{alert_id}/resolve")
def resolve_alert(alert_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    h = db.query(AlertHistory).filter_by(id=alert_id).first()
    if not h:
        raise HTTPException(status_code=404, detail="Alert not found")
    h.acknowledged = True
    h.setup_still_valid = False
    db.commit()
    return {"id": h.id, "acknowledged": True, "resolved": True}


@router.post("/alerts/rules")
def create_alert_rule(req: CreateAlertRuleRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    r = AlertRule(
        trading_symbol=req.trading_symbol.upper() if req.trading_symbol else None,
        event_type=req.event_type.upper(),
        condition_operator=req.condition_operator,
        threshold_value=req.threshold_value,
        priority=req.priority.upper(),
        dedup_window_seconds=req.dedup_window_seconds,
    )
    db.add(r)
    db.commit()
    db.refresh(r)
    return {"id": r.id, "event_type": r.event_type}


@router.post("/alerts/{alert_id}/acknowledge")
def acknowledge_alert(alert_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    h = db.query(AlertHistory).filter_by(id=alert_id).first()
    if not h:
        raise HTTPException(status_code=404, detail="Alert not found")
    h.acknowledged = True
    db.commit()
    return {"id": h.id, "acknowledged": True}


@router.post("/alerts/rules/{rule_id}/snooze")
def snooze_rule(rule_id: int, minutes: int = 30, db: Session = Depends(get_db)) -> dict[str, Any]:
    r = db.query(AlertRule).filter_by(id=rule_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Alert rule not found")
    r.snoozed_until = datetime.now(timezone.utc) + timedelta(minutes=minutes)
    db.commit()
    return {"id": r.id, "snoozed_until": r.snoozed_until.isoformat()}


@router.get("/journal")
def list_journal(domain: str | None = None, db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    q = db.query(TradeJournalEntry)
    if domain:
        q = q.filter(TradeJournalEntry.domain == domain.upper())
    rows = q.order_by(TradeJournalEntry.entered_at.desc()).limit(200).all()
    return [
        {
            "id": j.id,
            "domain": j.domain,
            "trading_symbol": j.trading_symbol,
            "exchange": j.exchange,
            "horizon": j.horizon,
            "strategy_code": j.strategy_code,
            "strategy_version": j.strategy_version,
            "direction": j.direction,
            "quantity": j.quantity,
            "entry_price": str(j.entry_price),
            "exit_price": str(j.exit_price) if j.exit_price else None,
            "stop_loss": str(j.stop_loss) if j.stop_loss else None,
            "target_price": str(j.target_price) if j.target_price else None,
            "charges": str(j.charges),
            "gross_pnl": str(j.gross_pnl) if j.gross_pnl is not None else None,
            "net_pnl": str(j.net_pnl) if j.net_pnl is not None else None,
            "market_regime": j.market_regime,
            "sector": j.sector,
            "rule_followed": j.rule_followed,
            "entry_rationale": j.entry_rationale,
            "exit_rationale": j.exit_rationale,
            "notes": j.notes,
            "entered_at": j.entered_at.isoformat(),
            "exited_at": j.exited_at.isoformat() if j.exited_at else None,
        }
        for j in rows
    ]


@router.post("/journal")
def create_journal_entry(req: JournalEntryRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    if req.domain.upper() not in ("ACTUAL_GROWW", "MANUAL_ACTUAL", "PAPER_SIMULATED"):
        raise HTTPException(status_code=400, detail="domain must be ACTUAL_GROWW, MANUAL_ACTUAL, or PAPER_SIMULATED")
    entry_d = Decimal(str(req.entry_price))
    exit_d = Decimal(str(req.exit_price)) if req.exit_price is not None else None
    chg_d = Decimal(str(req.charges))
    gross = net = None
    if exit_d is not None:
        diff = (exit_d - entry_d) if req.direction.upper() == "BUY" else (entry_d - exit_d)
        gross = (diff * Decimal(req.quantity)).quantize(Decimal("0.01"))
        net = (gross - chg_d).quantize(Decimal("0.01"))

    j = TradeJournalEntry(
        domain=req.domain.upper(),
        trading_symbol=req.trading_symbol.upper().strip(),
        exchange=req.exchange.upper(),
        horizon=req.horizon,
        strategy_code=req.strategy_code,
        strategy_version=req.strategy_version,
        direction=req.direction.upper(),
        quantity=req.quantity,
        entry_price=entry_d,
        exit_price=exit_d,
        stop_loss=Decimal(str(req.stop_loss)) if req.stop_loss is not None else None,
        target_price=Decimal(str(req.target_price)) if req.target_price is not None else None,
        charges=chg_d,
        gross_pnl=gross,
        net_pnl=net,
        market_regime=req.market_regime,
        sector=req.sector,
        rule_followed=req.rule_followed,
        entry_rationale=req.entry_rationale,
        exit_rationale=req.exit_rationale,
        notes=req.notes,
        exited_at=datetime.now(timezone.utc) if exit_d is not None else None,
    )
    db.add(j)
    db.commit()
    db.refresh(j)
    return {"id": j.id, "domain": j.domain, "net_pnl": str(j.net_pnl) if j.net_pnl is not None else None}


@router.get("/analytics")
def performance_analytics(db: Session = Depends(get_db)) -> dict[str, Any]:
    return compute_domain_performance(db)
