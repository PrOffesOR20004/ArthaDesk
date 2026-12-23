"""Isolated TrueData Live Paper Trading & Zero-Lookahead Historical Market Replay API Routes.

SAFETY:
- Permanently paper-trading only (`LIVE_ORDER_EXECUTION_ENABLED=false`).
- Never exposes TRUEDATA_USERNAME or TRUEDATA_PASSWORD.
- Never routes production Groww/Yahoo failover through TrueData.
- Prevents conflicting concurrent live paper or historical replay sessions.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.truedata_testing_service import (
    compute_session_results,
    truedata_testing_engine,
)

router = APIRouter(prefix="/api/v1/testing", tags=["Isolated Testing & Historical Replay"])


class LivePaperStartRequest(BaseModel):
    symbols: list[str] = Field(default_factory=lambda: ["RELIANCE", "TCS", "HDFCBANK", "SBIN", "INFY"])
    initial_capital: float = Field(default=10000.0, gt=0, le=10_000_000)
    strategies: list[str] | None = None


class ReplayStartRequest(BaseModel):
    trading_date: str = Field(..., description="ISO date YYYY-MM-DD")
    symbols: list[str] = Field(default_factory=lambda: ["RELIANCE", "TCS", "SIEMENS"])
    speed: str = Field(default="5x", description="1x | 2x | 5x | 10x | max")
    initial_capital: float = Field(default=10000.0, gt=0, le=10_000_000)
    strategies: list[str] | None = None


@router.get("/status")
def get_testing_environment_status(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Return isolated testing environment status, data-feed routing table, TrueData config state & recent sessions."""
    return truedata_testing_engine.get_overall_status(db)


@router.post("/live/start")
async def start_truedata_live_paper(
    req: LivePaperStartRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Explicitly start an isolated TrueData Live Paper Trading session (never auto-starts)."""
    return await truedata_testing_engine.start_live_paper_session(
        db,
        symbols=req.symbols,
        initial_capital=req.initial_capital,
        strategies=req.strategies,
    )


@router.post("/live/stop")
async def stop_truedata_live_paper(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Stop active TrueData Live Paper Trading session and persist final metrics."""
    return await truedata_testing_engine.stop_live_paper_session(db, reason="USER_STOPPED")


@router.get("/live/metrics")
def get_truedata_live_paper_metrics(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Return provisional/completed metrics for the active TrueData Live Paper session."""
    return truedata_testing_engine.get_live_metrics(db)


@router.get("/replay/sessions")
def list_historical_replay_sessions(db: Session = Depends(get_db)) -> dict[str, Any]:
    """List available historical dates and past replay runs."""
    return truedata_testing_engine.list_available_replay_sessions(db)


@router.post("/replay/start")
async def start_historical_replay(
    req: ReplayStartRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Start a zero-lookahead historical market replay session with unique run ID."""
    return await truedata_testing_engine.start_replay_session(
        db,
        trading_date_str=req.trading_date,
        symbols=req.symbols,
        speed=req.speed,
        initial_capital=req.initial_capital,
        strategies=req.strategies,
    )


@router.post("/replay/pause")
def pause_historical_replay(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Pause the active historical replay session."""
    return truedata_testing_engine.pause_replay(db)


@router.post("/replay/resume")
def resume_historical_replay(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Resume a paused historical replay session."""
    return truedata_testing_engine.resume_replay(db)


@router.post("/replay/stop")
async def stop_historical_replay(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Stop the active historical replay session cleanly."""
    return await truedata_testing_engine.stop_replay(db)


@router.get("/replay/status")
def get_historical_replay_status() -> dict[str, Any]:
    """Return current simulated clock, progress, events processed, and errors for active replay."""
    return truedata_testing_engine.get_replay_status()


@router.get("/results/{session_id}")
def get_testing_session_results(
    session_id: int,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return full trading, strategy, and signal-quality analytics for a live paper or replay session."""
    res = compute_session_results(db, session_id)
    if not res.get("ok"):
        raise HTTPException(status_code=404, detail=res.get("error", "Testing session not found."))
    return res
