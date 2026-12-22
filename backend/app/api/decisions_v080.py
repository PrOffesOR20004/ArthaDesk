"""ArthaDesk v0.8.0 Plain-English Decision & Market Regime API Endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.decision_engine_v080 import build_decision_summary

router = APIRouter(prefix="/api/v1/decisions", tags=["v0.8.0 Plain-English Trading Decisions"])


@router.get("/summary")
def get_v080_decision_summary(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Single authoritative plain-English decision summary: Market Regime, BUY/WAIT verdict, and Open Position Actions."""
    return build_decision_summary(db)


@router.get("/market-regime")
def get_v080_market_regime(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Deterministic broader-market regime classification with plain-English explanation and exact coverage."""
    summary = build_decision_summary(db)
    return {
        "generated_at_ist": summary["generated_at_ist"],
        "market_phase": summary["market_phase"],
        "market_regime": summary["market_regime"],
        "coverage_funnel": summary["coverage_funnel"],
        "live_order_execution_enabled": False,
    }
