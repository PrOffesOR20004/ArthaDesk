"""Read-Only Actual Groww Portfolio, Manual Actual Records, Reconciliation & Exit Intelligence Routes."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.tables import ActualGrowwHolding, ActualGrowwPosition, ManualActualTradeRecord
from app.providers.base import ProviderError
from app.services.portfolio_service import (
    compute_tradebook_fifo_summary,
    evaluate_holding_review,
    get_portfolio_dashboard,
    import_tradebook_csv,
    sync_groww_portfolio_readonly,
)
from app.services.position_reconciliation import position_reconciliation_tracker
from app.services.position_surveillance import position_surveillance_engine

router = APIRouter(prefix="/api/v1/portfolio", tags=["Actual Groww Portfolio (Read-Only)"])


class TradebookCsvImportRequest(BaseModel):
    csv_text: str


class LevelUpdateRequest(BaseModel):
    configured_stop_loss: float | None = None
    configured_target: float | None = None
    original_strategy: str | None = None
    original_thesis: str | None = None


class ManualActualTradeRequest(BaseModel):
    trading_symbol: str
    exchange: str = "NSE"
    position_type: str = "INTRADAY"
    direction: str = "BUY"
    quantity: int
    entry_price: float
    exit_price: float | None = None
    stop_loss: float | None = None
    target_price: float | None = None
    charges: float = 0.0
    status: str = "OPEN"
    strategy_code: str | None = None
    thesis: str | None = None


@router.get("")
def portfolio_overview(db: Session = Depends(get_db)) -> dict[str, Any]:
    return get_portfolio_dashboard(db)


@router.get("/review")
def portfolio_holding_review(db: Session = Depends(get_db)) -> dict[str, Any]:
    return evaluate_holding_review(db)


@router.get("/tradebook-fifo")
def portfolio_tradebook_fifo(db: Session = Depends(get_db)) -> dict[str, Any]:
    return compute_tradebook_fifo_summary(db)


@router.post("/import-tradebook-csv")
def portfolio_import_tradebook_csv(req: TradebookCsvImportRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return import_tradebook_csv(db, req.csv_text)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/reconciliation")
def portfolio_reconciliation_status(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Return authoritative Groww position reconciliation status, margins, diff events, and open/closed trades."""
    dash = get_portfolio_dashboard(db)
    return {
        "reconciliation_status": dash["reconciliation_status"],
        "last_portfolio_sync_at": dash["last_portfolio_sync_at"],
        "broker_connected": dash["broker_connected"],
        "reconciliation": dash["reconciliation"],
        "verified_margins": dash["verified_margins"],
        "open_positions": dash["open_positions"],
        "closed_positions": dash["closed_positions"],
        "holdings_count": dash["summary"]["holdings_count"],
        "live_order_execution_enabled": False,
    }


@router.get("/surveillance")
async def portfolio_surveillance(
    sync_broker: bool = False,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return real-time position surveillance for MY ACTUAL OPEN GROWW INTRADAY TRADES."""
    return await position_surveillance_engine.evaluate_all_actual_positions(db, sync_broker=sync_broker)


@router.post("/surveillance/run")
async def trigger_portfolio_surveillance(
    sync_broker: bool = True,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Trigger immediate broker reconciliation + position surveillance evaluation (strictly read-only)."""
    return await position_surveillance_engine.evaluate_all_actual_positions(db, sync_broker=sync_broker)


@router.post("/sync")
async def sync_portfolio(db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return await sync_groww_portfolio_readonly(db)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.patch("/holdings/{holding_id}/levels")
def update_holding_levels(holding_id: int, req: LevelUpdateRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    h = db.query(ActualGrowwHolding).filter_by(id=holding_id).first()
    if not h:
        raise HTTPException(status_code=404, detail="Holding not found")
    if req.configured_stop_loss is not None:
        h.configured_stop_loss = Decimal(str(req.configured_stop_loss))
    if req.configured_target is not None:
        h.configured_target = Decimal(str(req.configured_target))
    if req.original_strategy is not None:
        h.original_strategy = req.original_strategy
    if req.original_thesis is not None:
        h.original_thesis = req.original_thesis
    db.commit()
    return {"status": "updated", "id": h.id}


@router.patch("/positions/{position_id}/levels")
def update_position_levels(position_id: int, req: LevelUpdateRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    p = db.query(ActualGrowwPosition).filter_by(id=position_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Position not found")
    if req.configured_stop_loss is not None:
        p.configured_stop_loss = Decimal(str(req.configured_stop_loss))
    if req.configured_target is not None:
        p.configured_target = Decimal(str(req.configured_target))
    if req.original_strategy is not None:
        p.original_strategy = req.original_strategy
    if req.original_thesis is not None:
        p.original_thesis = req.original_thesis
    db.commit()
    return {"status": "updated", "id": p.id}


@router.post("/manual-trades")
def add_manual_trade(req: ManualActualTradeRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    rec = ManualActualTradeRecord(
        trading_symbol=req.trading_symbol.upper().strip(),
        exchange=req.exchange.upper(),
        position_type=req.position_type.upper(),
        direction=req.direction.upper(),
        quantity=req.quantity,
        entry_price=Decimal(str(req.entry_price)),
        exit_price=Decimal(str(req.exit_price)) if req.exit_price is not None else None,
        stop_loss=Decimal(str(req.stop_loss)) if req.stop_loss is not None else None,
        target_price=Decimal(str(req.target_price)) if req.target_price is not None else None,
        charges=Decimal(str(req.charges)),
        status=req.status.upper(),
        strategy_code=req.strategy_code,
        thesis=req.thesis,
        provenance="MANUAL_USER_ENTRY",
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return {"id": rec.id, "domain_label": "MANUAL_ACTUAL_UNVERIFIED", "status": rec.status}
