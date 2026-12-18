"""Independent Paper Trading Simulator API Routes (PAPER_SIMULATED ONLY)."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.tables import InstrumentMaster, MarketObservation, PaperOrder, PaperPosition, PaperTrade
from app.quant.exit_intelligence import evaluate_exit_intelligence
from app.services.data_mode import OBSERVATION_SOURCES_BY_MODE, get_mode_info, resolve_request_mode
from app.services.paper_trading import (
    evaluate_paper_position_trailing_exit,
    get_or_create_default_paper_account,
    place_paper_order,
    reset_paper_account,
    square_off_intraday_paper_positions,
    try_fill_paper_order,
)

router = APIRouter(prefix="/api/v1/paper", tags=["Paper Trading Simulator"])


class PaperOrderRequest(BaseModel):
    trading_symbol: str
    exchange: str = "NSE"
    product: str = "INTRADAY"
    side: str
    order_type: str = "MARKET"
    quantity: int
    observed_price: float | None = None
    limit_price: float | None = None
    stop_price: float | None = None
    stop_loss: float | None = None
    target_price: float | None = None
    strategy_code: str | None = None
    observed_volume: int | None = None
    price_mode: str | None = None  # GROWW_LIVE | DEMO_FEED | SIMULATION | MANUAL
    is_replay: bool = False
    replay_session_id: int | None = None


class PaperAccountConfigRequest(BaseModel):
    allow_position_averaging: bool | None = None
    slippage_bps: float | None = None
    max_daily_loss: float | None = None
    max_trades_per_day: int | None = None


class PaperResetRequest(BaseModel):
    starting_capital: float = 100000.0
    confirm_reset: bool = False


class PaperFillTickRequest(BaseModel):
    observed_price: float
    observed_volume: int | None = None


class TrailingExitEvalRequest(BaseModel):
    observed_price: float | None = None
    auto_execute_exit: bool = False
    mode: str | None = None
    ist_hhmm_override: str | None = None


class IntradaySquareOffRequest(BaseModel):
    mode: str | None = None
    only_shorts: bool = False


@router.get("/dashboard")
def paper_dashboard(
    db: Session = Depends(get_db),
    mode: str | None = Query(default=None),
) -> dict[str, Any]:
    active_mode = resolve_request_mode(db, mode)
    mode_info = get_mode_info(active_mode)
    obs_sources = OBSERVATION_SOURCES_BY_MODE[active_mode]
    acc = get_or_create_default_paper_account(db)
    positions = db.query(PaperPosition).filter_by(account_id=acc.id, is_open=True).order_by(PaperPosition.opened_at.desc()).all()
    orders = db.query(PaperOrder).filter_by(account_id=acc.id).order_by(PaperOrder.created_at.desc()).limit(50).all()
    trades = db.query(PaperTrade).filter_by(account_id=acc.id).order_by(PaperTrade.executed_at.desc()).limit(50).all()

    unrealised_total = Decimal("0.00")
    pos_out: list[dict[str, Any]] = []
    for p in positions:
        ltp = p.last_observed_price
        price_source = "manual_or_last_fill"
        inst = db.query(InstrumentMaster).filter_by(exchange=p.exchange, trading_symbol=p.trading_symbol).first()
        if inst:
            obs = (
                db.query(MarketObservation)
                .filter(MarketObservation.instrument_id == inst.id, MarketObservation.source.in_(obs_sources))
                .order_by(MarketObservation.received_at.desc())
                .first()
            )
            if obs:
                ltp = obs.ltp
                price_source = f"{obs.source} ({obs.data_classification})"
        unr = None
        if ltp is not None:
            unr = ((ltp - p.average_entry_price) if p.side == "LONG" else (p.average_entry_price - ltp)) * Decimal(p.quantity)
            unrealised_total += unr

        exit_intel = evaluate_exit_intelligence(
            symbol=p.trading_symbol,
            domain="PAPER_SIMULATED",
            side=p.side,
            entry_price=float(p.average_entry_price),
            observed_price=float(ltp) if ltp is not None else None,
            stop_loss=float(p.stop_loss) if p.stop_loss is not None else None,
            target_price=float(p.target_price) if p.target_price is not None else None,
            source=price_source,
            timestamp=datetime.now(timezone.utc),
            is_intraday=(p.product == "INTRADAY"),
        )
        pos_out.append(
            {
                "id": p.id,
                "domain_label": "PAPER_SIMULATED",
                "trading_symbol": p.trading_symbol,
                "exchange": p.exchange,
                "product": p.product,
                "side": p.side,
                "close_action": "SELL_EXISTING_HOLDING" if p.side == "LONG" else "BUY_TO_COVER",
                "quantity": p.quantity,
                "average_entry_price": str(p.average_entry_price),
                "last_observed_price": str(ltp) if ltp is not None else None,
                "price_source": price_source,
                "unrealised_pnl": f"{unr:.2f}" if unr is not None else None,
                "stop_loss": str(p.stop_loss) if p.stop_loss else None,
                "target_price": str(p.target_price) if p.target_price else None,
                "strategy_code": p.strategy_code,
                "exit_intelligence": exit_intel.to_dict(),
                "opened_at": p.opened_at.isoformat(),
            }
        )

    return {
        "domain_label": "PAPER_SIMULATED",
        "data_mode": active_mode,
        "data_mode_info": mode_info,
        "disclaimer": "INDEPENDENT PAPER TRADING SIMULATOR — Virtual funds only. Zero connection to live Groww orders.",
        "account": {
            "id": acc.id,
            "name": acc.name,
            "starting_capital": str(acc.starting_capital),
            "available_cash": str(acc.available_cash),
            "realised_pnl": str(acc.realised_pnl),
            "unrealised_pnl": f"{unrealised_total:.2f}",
            "total_charges_paid": str(acc.total_charges_paid),
            "allow_position_averaging": acc.allow_position_averaging,
            "slippage_bps": acc.slippage_bps,
            "max_daily_loss": str(acc.max_daily_loss),
            "max_trades_per_day": acc.max_trades_per_day,
            "reset_count": acc.reset_count,
        },
        "positions": pos_out,
        "orders": [
            {
                "id": o.id,
                "trading_symbol": o.trading_symbol,
                "product": o.product,
                "side": o.side,
                "order_action": (o.fill_assumptions or {}).get("order_action") or ("BUY_OPEN_LONG" if o.side == "BUY" else "SELL_OR_SHORT"),
                "order_type": o.order_type,
                "quantity": o.quantity,
                "filled_quantity": o.filled_quantity,
                "limit_price": str(o.limit_price) if o.limit_price else None,
                "stop_price": str(o.stop_price) if o.stop_price else None,
                "avg_fill_price": str(o.avg_fill_price) if o.avg_fill_price else None,
                "status": o.status,
                "rejection_reason": o.rejection_reason,
                "is_replay": o.is_replay,
                "created_at": o.created_at.isoformat(),
            }
            for o in orders
        ],
        "trades": [
            {
                "id": t.id,
                "order_id": t.order_id,
                "trading_symbol": t.trading_symbol,
                "product": t.product,
                "side": t.side,
                "quantity": t.quantity,
                "execution_price": str(t.execution_price),
                "gross_pnl": str(t.gross_pnl),
                "charges": str(t.charges),
                "slippage_cost": str(t.slippage_cost),
                "net_pnl": str(t.net_pnl),
                "strategy_code": t.strategy_code,
                "executed_at": t.executed_at.isoformat(),
            }
            for t in trades
        ],
    }


@router.post("/orders")
def create_paper_order(req: PaperOrderRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    obs_price = Decimal(str(req.observed_price)) if req.observed_price is not None else None
    price_source_label = "MANUAL_SIMULATED_PRICE"
    if obs_price is None:
        active_mode = resolve_request_mode(db, req.price_mode)
        obs_sources = OBSERVATION_SOURCES_BY_MODE[active_mode]
        inst = db.query(InstrumentMaster).filter_by(exchange=req.exchange.upper(), trading_symbol=req.trading_symbol.upper()).first()
        if inst:
            obs = (
                db.query(MarketObservation)
                .filter(MarketObservation.instrument_id == inst.id, MarketObservation.source.in_(obs_sources))
                .order_by(MarketObservation.received_at.desc())
                .first()
            )
            if obs:
                obs_price = obs.ltp
                price_source_label = f"{obs.source} ({obs.data_classification})"

    try:
        res = place_paper_order(
            db=db,
            trading_symbol=req.trading_symbol,
            side=req.side,
            order_type=req.order_type,
            quantity=req.quantity,
            observed_price=obs_price,
            limit_price=Decimal(str(req.limit_price)) if req.limit_price is not None else None,
            stop_price=Decimal(str(req.stop_price)) if req.stop_price is not None else None,
            product=req.product,
            exchange=req.exchange,
            strategy_code=req.strategy_code,
            stop_loss=Decimal(str(req.stop_loss)) if req.stop_loss is not None else None,
            target_price=Decimal(str(req.target_price)) if req.target_price is not None else None,
            observed_volume=req.observed_volume,
            is_replay=req.is_replay,
            replay_session_id=req.replay_session_id,
        )
        res["price_source"] = price_source_label
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/orders/{order_id}/evaluate-fill")
def evaluate_pending_order(order_id: int, req: PaperFillTickRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    acc = get_or_create_default_paper_account(db)
    order = db.query(PaperOrder).filter_by(id=order_id, account_id=acc.id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Paper order not found")
    filled = try_fill_paper_order(
        db,
        acc,
        order,
        observed_price=Decimal(str(req.observed_price)),
        observed_volume=req.observed_volume,
    )
    db.commit()
    db.refresh(order)
    return {"order_id": order.id, "filled_now": filled, "status": order.status, "filled_quantity": order.filled_quantity}


@router.post("/orders/{order_id}/cancel")
def cancel_paper_order(order_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    order = db.query(PaperOrder).filter_by(id=order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Paper order not found")
    if order.status not in ("PENDING", "PARTIAL"):
        raise HTTPException(status_code=400, detail=f"Cannot cancel order in status {order.status}")
    order.status = "CANCELLED"
    db.commit()
    return {"order_id": order.id, "status": "CANCELLED"}


@router.put("/account/config")
def update_paper_config(req: PaperAccountConfigRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    acc = get_or_create_default_paper_account(db)
    if req.allow_position_averaging is not None:
        acc.allow_position_averaging = req.allow_position_averaging
    if req.slippage_bps is not None:
        acc.slippage_bps = req.slippage_bps
    if req.max_daily_loss is not None:
        acc.max_daily_loss = Decimal(str(req.max_daily_loss))
    if req.max_trades_per_day is not None:
        acc.max_trades_per_day = req.max_trades_per_day
    db.commit()
    return {"status": "updated"}


@router.post("/account/reset")
def reset_paper(req: PaperResetRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return reset_paper_account(db, Decimal(str(req.starting_capital)), req.confirm_reset)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/positions/{position_id}/evaluate-trailing-exit")
def evaluate_trailing_exit_route(
    position_id: int,
    req: TrailingExitEvalRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    active_mode = resolve_request_mode(db, req.mode)
    try:
        return evaluate_paper_position_trailing_exit(
            db,
            position_id,
            mode=active_mode,
            observed_price=Decimal(str(req.observed_price)) if req.observed_price is not None else None,
            auto_execute_exit=req.auto_execute_exit,
            ist_hhmm_override=req.ist_hhmm_override,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/square-off-intraday")
def square_off_intraday_route(
    req: IntradaySquareOffRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    active_mode = resolve_request_mode(db, req.mode)
    return square_off_intraday_paper_positions(db, mode=active_mode, only_shorts=req.only_shorts)
