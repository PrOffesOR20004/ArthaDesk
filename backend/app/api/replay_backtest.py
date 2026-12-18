"""Market Replay Lab & Backtesting Lab API Routes."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.tables import BacktestConfiguration, BacktestResult, InstrumentMaster, OHLCVCandle, ReplaySession
from app.services.backtest_service import run_historical_backtest, run_portfolio_constrained_backtest
from app.services.replay_service import create_replay_session, evaluate_replay_frame

router = APIRouter(prefix="/api/v1/research", tags=["Market Replay & Backtesting"])


class CreateReplayRequest(BaseModel):
    trading_symbol: str
    session_date: date
    interval: str = "5m"
    strategy_code: str = "orb_breakout_v1"
    exchange: str = "NSE"


class RunBacktestRequest(BaseModel):
    name: str
    strategy_code: str = "orb_breakout_v1"
    symbols: list[str]
    start_date: date
    end_date: date
    interval: str = "5m"
    starting_capital: float = 100000.0
    risk_per_trade_pct: float = 1.0
    slippage_bps: float = 5.0
    use_trailing_exit: bool = True
    params: dict[str, Any] = {}


@router.get("/available-sessions")
def list_available_historical_sessions(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    """Return distinct (symbol, session_date, interval, source) pairs actually stored in PostgreSQL."""
    rows = (
        db.query(
            InstrumentMaster.trading_symbol,
            OHLCVCandle.session_date,
            OHLCVCandle.interval,
            OHLCVCandle.source,
            OHLCVCandle.data_classification,
        )
        .join(InstrumentMaster, InstrumentMaster.id == OHLCVCandle.instrument_id)
        .distinct()
        .order_by(OHLCVCandle.session_date.desc())
        .limit(150)
        .all()
    )
    return [
        {
            "symbol": r[0],
            "session_date": r[1].isoformat(),
            "interval": r[2],
            "source": r[3],
            "data_classification": r[4],
            "dataset_type": "DETERMINISTIC_FIXTURE" if r[3] == "simulation_fixture" else "GENUINE_HISTORICAL",
        }
        for r in rows
    ]


@router.post("/replay/sessions")
def start_replay(req: CreateReplayRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    res = create_replay_session(
        db=db,
        trading_symbol=req.trading_symbol,
        session_date=req.session_date,
        interval=req.interval,
        strategy_code=req.strategy_code,
        exchange=req.exchange,
    )
    if "error" in res:
        raise HTTPException(status_code=404, detail=res["message"])
    return res


@router.get("/replay/sessions")
def list_replay_sessions(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.query(ReplaySession).order_by(ReplaySession.created_at.desc()).limit(25).all()
    return [
        {
            "id": r.id,
            "trading_symbol": r.trading_symbol,
            "session_date": r.session_date.isoformat(),
            "interval": r.interval,
            "strategy_code": r.strategy_code,
            "cursor_index": r.cursor_index,
            "total_bars": r.total_bars,
            "status": r.status,
            "data_provider": r.data_provider,
        }
        for r in rows
    ]


@router.get("/replay/sessions/{session_id}/frame")
def get_replay_frame(session_id: int, cursor: int | None = None, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return evaluate_replay_frame(db, session_id=session_id, cursor_index=cursor)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/backtests/run")
def run_backtest_endpoint(req: RunBacktestRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return run_historical_backtest(
            db=db,
            name=req.name,
            strategy_code=req.strategy_code,
            symbols=req.symbols,
            start_date=req.start_date,
            end_date=req.end_date,
            interval=req.interval,
            starting_capital=Decimal(str(req.starting_capital)),
            risk_per_trade_pct=req.risk_per_trade_pct,
            slippage_bps=req.slippage_bps,
            params=req.params,
            use_trailing_exit=req.use_trailing_exit,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


class RunPortfolioBacktestRequest(BaseModel):
    name: str
    strategy_codes: list[str]
    symbols: list[str]
    start_date: date
    end_date: date
    interval: str = "5m"
    starting_capital: float = 100000.0
    per_trade_allocation_pct: float = 20.0
    max_open_positions: int = 3
    max_total_exposure_pct: float = 80.0
    max_concentration_pct: float = 25.0
    daily_loss_limit_pct: float = 2.0
    slippage_bps: float = 5.0


@router.post("/backtests/portfolio")
def run_portfolio_backtest_endpoint(req: RunPortfolioBacktestRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Capital-constrained multi-symbol portfolio backtest with automated loss diagnosis (v0.7.2 Section 7.3)."""
    try:
        return run_portfolio_constrained_backtest(
            db=db,
            name=req.name,
            strategy_codes=req.strategy_codes,
            symbols=req.symbols,
            start_date=req.start_date,
            end_date=req.end_date,
            interval=req.interval,
            starting_capital=Decimal(str(req.starting_capital)),
            per_trade_allocation_pct=req.per_trade_allocation_pct,
            max_open_positions=req.max_open_positions,
            max_total_exposure_pct=req.max_total_exposure_pct,
            max_concentration_pct=req.max_concentration_pct,
            daily_loss_limit_pct=req.daily_loss_limit_pct,
            slippage_bps=req.slippage_bps,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/backtests")
def list_backtests(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = (
        db.query(BacktestResult, BacktestConfiguration)
        .join(BacktestConfiguration, BacktestConfiguration.id == BacktestResult.config_id)
        .order_by(BacktestResult.run_at.desc())
        .limit(30)
        .all()
    )
    return [
        {
            "result_id": r.id,
            "name": c.name,
            "strategy_code": c.strategy_code,
            "strategy_version": c.strategy_version,
            "symbols": c.symbols,
            "interval": c.interval,
            "date_range": [c.start_date.isoformat(), c.end_date.isoformat()],
            "data_provider": r.data_provider,
            "total_trades": r.total_trades,
            "winners": r.winners,
            "losers": r.losers,
            "win_rate": r.win_rate,
            "gross_pnl": str(r.gross_pnl),
            "total_charges": str(r.total_charges),
            "net_pnl": str(r.net_pnl),
            "profit_factor": r.profit_factor,
            "approval_status": ((r.oos_split_metrics or {}).get("accuracy_metrics") or {}).get("approval_status"),
            "avg_mae_pct": ((r.oos_split_metrics or {}).get("accuracy_metrics") or {}).get("avg_mae_pct"),
            "avg_mfe_pct": ((r.oos_split_metrics or {}).get("accuracy_metrics") or {}).get("avg_mfe_pct"),
            "avg_exit_efficiency_pct": ((r.oos_split_metrics or {}).get("accuracy_metrics") or {}).get("avg_exit_efficiency_pct"),
            "use_trailing_exit": ((r.oos_split_metrics or {}).get("accuracy_metrics") or {}).get("trailing_exit_enabled"),
            "expectancy": r.expectancy,
            "max_drawdown": str(r.max_drawdown),
            "max_consecutive_losses": r.max_consecutive_losses,
            "regime_breakdown": r.regime_breakdown,
            "oos_split_metrics": r.oos_split_metrics,
            "notes": r.notes,
            "run_at": r.run_at.isoformat(),
        }
        for r, c in rows
    ]
