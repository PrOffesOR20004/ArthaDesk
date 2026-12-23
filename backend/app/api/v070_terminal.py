"""ArthaDesk v0.7.0 Unified Personal Terminal, Full NSE Universe Scanner, Central Candidates & AI Companion Routes."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.groww import get_live_dashboard_status
from app.config import IST
from app.database import get_db
from app.models.tables import AlertHistory
from app.quant.ml.registry import get_central_model_registry
from app.services.candidate_service import build_ai_companion_context, get_authoritative_candidates
from app.services.data_mode import resolve_request_mode
from app.services.economic_validation import get_economic_validation_dashboard, live_session_canary
from app.services.market_service import get_market_overview, get_sector_analysis
from app.services.portfolio_service import get_portfolio_dashboard
from app.services.position_surveillance import position_surveillance_engine
from app.services.universe_scanner import (
    run_missed_opportunity_audit,
    scan_rolling_groww_ltp_batch,
    search_eligible_universe,
    universe_rolling_scanner,
)
from app.providers.demo.poller import demo_feed_poller
from app.providers.groww.client import groww_rate_limiter

router = APIRouter(tags=["ArthaDesk v0.7.0 Personal Terminal & Full Universe Scanner"])


@router.get("/api/v1/scanner/universe")
def get_full_nse_universe_scanner(
    q: str = Query(default=""),
    sector: str | None = Query(default=None),
    only_with_live_data: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    mode: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Full NSE Cash-Equity Universe Scanner (4,363+ eligible NSE EQ stocks + 12-metric transparent coverage)."""
    return search_eligible_universe(
        db,
        q=q,
        sector=sector,
        only_with_live_data=only_with_live_data,
        limit=limit,
        offset=offset,
        mode=mode,
    )


@router.post("/api/v1/scanner/scan-batch")
async def trigger_rolling_ltp_scan_batch(
    batch_offset: int = Query(default=0, ge=0),
    batch_size: int = Query(default=150, ge=10, le=500),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Run a rate-limited Groww /v1/live-data/ltp rolling batch scan across the full eligible NSE EQ universe."""
    return await scan_rolling_groww_ltp_batch(
        db,
        batch_offset=batch_offset,
        batch_size=batch_size,
    )


@router.get("/api/v1/scanner/scheduler/status")
def get_universe_scheduler_status() -> dict[str, Any]:
    """Return persistent rolling universe scheduler state, cycle duration, retry queue & tier progress."""
    return universe_rolling_scanner.get_status()


@router.post("/api/v1/scanner/scheduler/config")
def update_universe_scheduler_config(
    enabled: bool | None = Query(default=None),
    cycle_interval_seconds: int | None = Query(default=None, ge=60, le=3600),
) -> dict[str, Any]:
    if enabled is not None:
        universe_rolling_scanner.enabled = enabled
    if cycle_interval_seconds is not None:
        universe_rolling_scanner.cycle_interval_seconds = cycle_interval_seconds
    return universe_rolling_scanner.get_status()


@router.post("/api/v1/scanner/scheduler/run-full-pass")
async def trigger_full_universe_ltp_pass(
    max_batches: int | None = Query(default=None, ge=1, le=200),
    include_ohlc: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Execute a complete automated rolling LTP (+ optional OHLC) pass across ALL 4,165+ eligible NSE CASH EQ equities."""
    return await universe_rolling_scanner.run_full_universe_ltp_pass(
        db, max_batches=max_batches, include_ohlc=include_ohlc
    )


@router.get("/api/v1/scanner/anomaly-funnel")
def get_anomaly_funnel_status(
    mode: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Three-Stage Full-NSE Anomaly Detection Funnel snapshot (Stage 1 scan -> Stage 2 promotion -> Stage 3 validation)."""
    return universe_rolling_scanner.get_anomaly_funnel_snapshot(db, mode=mode)


@router.post("/api/v1/scanner/anomaly-funnel/validate")
def trigger_stage3_anomaly_validation(
    mode: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Run Stage-3 multi-factor technical & liquidity validation on promoted anomaly stocks."""
    return universe_rolling_scanner.validate_promoted_candidates(db, mode=mode)


@router.get("/api/v1/surveillance/paper-positions")
async def get_paper_positions_surveillance(
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Evaluate all open PaperPosition rows with Features A-D (strictly separated from Actual Groww positions)."""
    return await position_surveillance_engine.evaluate_open_paper_positions(db)


@router.get("/api/v1/scanner/missed-opportunities")
def get_missed_opportunity_audit(
    session_date: str | None = Query(default=None),
    mode: str | None = Query(default=None),
    min_move_pct: float = Query(default=2.5, ge=0.5, le=20.0),
    limit: int = Query(default=30, ge=1, le=100),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Section 5: Missed Opportunities / Scanner Audit classifying big movers into failure categories A-H."""
    return run_missed_opportunity_audit(
        db,
        session_date_str=session_date,
        mode=mode,
        min_move_pct=min_move_pct,
        limit=limit,
    )


@router.get("/api/v1/scanner/market-opportunities")
def get_all_market_opportunities_filtered(
    direction: str | None = Query(default=None, description="BUY | SELL"),
    strategy: str | None = Query(default=None),
    regime: str | None = Query(default=None),
    min_score: float | None = Query(default=None),
    min_rr: float | None = Query(default=None),
    mode: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Full-NSE BUY & SELL opportunities independent of personal watchlist (zero default watchlist filter)."""
    cands = get_authoritative_candidates(db, mode=mode)
    all_items = list(cands.get("buy_candidates") or []) + list(cands.get("short_candidates") or [])
    filtered: list[dict[str, Any]] = []
    for item in all_items:
        item_dir = "BUY" if item.get("direction") in ("LONG", "BUY") else "SELL"
        if direction and item_dir != direction.upper().strip():
            continue
        if strategy and strategy.lower() not in str(item.get("primary_strategy") or "").lower():
            continue
        if regime and regime.upper() != str(item.get("market_regime") or "").upper():
            continue
        if min_score is not None and abs(float(item.get("composite_score") or 0)) < min_score:
            continue
        if min_rr is not None and float(item.get("net_rr_ratio") or 0) < min_rr:
            continue
        filtered.append(item)
    return {
        "data_mode": cands.get("data_mode"),
        "live_order_execution_enabled": False,
        "watchlist_filter_applied": False,
        "total_buy": len(cands.get("buy_candidates") or []),
        "total_sell": len(cands.get("short_candidates") or []),
        "filtered_count": len(filtered),
        "items": filtered,
        "universe_coverage": cands.get("universe_coverage"),
    }


@router.post("/api/v1/scanner/scheduler/run-deep-quotes")
async def trigger_deep_quote_pass(
    max_symbols: int = Query(default=55, ge=5, le=100),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Stage-2 Deep Analysis: fetch full Groww /v1/live-data/quote (OHLC, verified volume, bid/ask)."""
    return await universe_rolling_scanner.run_deep_quote_pass(db, max_symbols=max_symbols)


@router.post("/api/v1/scanner/scheduler/expand-candles")
async def trigger_candle_coverage_expansion(
    max_new_symbols: int = Query(default=15, ge=1, le=50),
    days_back: int = Query(default=20, ge=5, le=28),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Incrementally ingest genuine Groww historical 5m & 15m candles across priority NSE EQ symbols."""
    return await universe_rolling_scanner.expand_groww_candle_coverage(
        db,
        max_new_symbols=max_new_symbols,
        days_back=days_back,
    )


@router.get("/api/v1/candidates")
def get_central_candidates(
    mode: str | None = Query(default=None),
    interval: str = Query(default="5m"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """One Authoritative Central Candidate & Risk Decision Engine consumed across all trading screens."""
    return get_authoritative_candidates(db, mode=mode, interval=interval)


@router.get("/api/v1/dashboard/home")
def get_personal_dashboard_home(
    mode: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Unified Personal Trading Dashboard payload (/dashboard) — all 7 sections from one authoritative snapshot."""
    active_mode = resolve_request_mode(db, mode)
    portfolio = get_portfolio_dashboard(db)
    overview = get_market_overview(db, universe_stage=1, mode=active_mode)
    sectors = get_sector_analysis(db, mode=active_mode)
    candidates = get_authoritative_candidates(db, mode=active_mode)
    live_status = get_live_dashboard_status(db)
    recent_alerts = [
        {
            "id": a.id,
            "symbol": a.trading_symbol,
            "severity": a.priority,
            "title": a.trigger_condition or a.event_type,
            "event_type": a.event_type,
            "message": a.message,
            "acknowledged": bool(a.acknowledged),
            "is_read": bool(a.acknowledged),
            "triggered_at": a.triggered_at.isoformat() if a.triggered_at else None,
        }
        for a in db.query(AlertHistory).order_by(AlertHistory.triggered_at.desc()).limit(12).all()
    ]

    # Context-aware default chart symbol: prefer user's first actual Groww holding/position (NOT hardcoded!)
    default_chart_symbol = None
    if portfolio.get("open_positions"):
        default_chart_symbol = portfolio["open_positions"][0]["trading_symbol"]
    elif portfolio.get("holdings"):
        # Prefer first holding that has verified Groww candles/quotes (e.g. RELIANCE or JPL)
        default_chart_symbol = portfolio["holdings"][0]["trading_symbol"]
    elif candidates.get("buy_candidates"):
        default_chart_symbol = candidates["buy_candidates"][0]["symbol"]
    else:
        default_chart_symbol = "RELIANCE"

    anomaly_funnel = universe_rolling_scanner.get_anomaly_funnel_snapshot(db, mode=active_mode)
    surveillance_summary = position_surveillance_engine.get_warning_summary()
    yahoo_backup_status = demo_feed_poller.get_status()
    missed_audit = run_missed_opportunity_audit(db, mode=active_mode, limit=15)

    return {
        "generated_at_ist": datetime.now(IST).isoformat(),
        "data_mode": active_mode,
        "live_order_execution_enabled": False,
        "default_chart_symbol": default_chart_symbol,
        "live_status": live_status,
        "portfolio": portfolio,
        "market_overview": overview,
        "sectors": sectors.get("sectors", [])[:8],
        "candidates": candidates,
        "alerts": recent_alerts,
        "anomaly_funnel": anomaly_funnel,
        "surveillance_summary": surveillance_summary,
        "missed_opportunity_audit": missed_audit,
        "yahoo_backup_status": {
            "enabled": yahoo_backup_status.get("enabled"),
            "status": yahoo_backup_status.get("status"),
            "last_success_at_ist": yahoo_backup_status.get("last_success_at_ist"),
            "role": "SECONDARY_BACKUP_DELAYED",
        },
        "api_rate_limiter": groww_rate_limiter.stats(),
    }


@router.get("/api/v1/assistant/context")
def get_ai_companion_readonly_context(
    mode: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Section 19 / v0.7.1 Section 14: Read-only structured context interface for future in-app AI Companion."""
    return build_ai_companion_context(db, mode=mode)


@router.get("/api/v1/ml/registry")
def get_ml_approval_registry(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Section 4.10: Central ML Model Approval Registry with 14 independent governance fields per model."""
    return get_central_model_registry(db)


@router.get("/api/v1/economic-validation/dashboard")
def get_economic_validation_lab_dashboard(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Section 6.8: Persistent Economic Validation Lab, Forward Programme, Strategy Governance & Live Canary."""
    return get_economic_validation_dashboard(db)


@router.get("/api/v1/canary/status")
def get_live_session_canary_status() -> dict[str, Any]:
    """Section 13: Persistent immutable Live NSE Session Canary status (honestly PENDING LIVE SESSION off-hours)."""
    return live_session_canary.get_status()
