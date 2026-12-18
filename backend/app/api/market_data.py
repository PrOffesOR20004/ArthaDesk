"""Data Mode Control, Demo Market Data Sync (Yahoo Finance Delayed), and Simulation Fixture Routes."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import IST
from app.database import get_db
from app.models.tables import (
    ActualGrowwHolding,
    InstrumentMaster,
    MarketIndexSnapshot,
    MarketObservation,
    OHLCVCandle,
    ProviderHealthLog,
    UserSetting,
)
from app.providers.base import ProviderError
from app.providers.demo import DEFAULT_DEMO_WATCHLIST, DemoMarketDataProvider
from app.providers.demo.poller import demo_feed_poller
from app.providers.groww.instruments import SUPPORTED_INDICES
from app.providers.simulation import SimulationDataProvider
from app.quant.accuracy_engine import build_accuracy_centre_report
from app.quant.decision_engine import evaluate_stock_decision, evaluate_universe_decisions
from app.services.data_mode import (
    CANDLE_SOURCES_BY_MODE,
    OBSERVATION_SOURCES_BY_MODE,
    VALID_DATA_MODES,
    get_active_data_mode,
    get_mode_info,
    resolve_request_mode,
    set_active_data_mode,
)

router = APIRouter(prefix="/api/v1", tags=["Data Modes & Demo Market Data"])


class SetDataModeRequest(BaseModel):
    mode: str  # GROWW_LIVE | DEMO_FEED | HISTORICAL | SIMULATION


class DemoSyncWatchlistRequest(BaseModel):
    symbols: list[str] | None = None
    include_indices: bool = True
    intervals: list[str] = ["5m", "1d"]
    use_stage1_universe: bool = False


class DemoSyncSymbolRequest(BaseModel):
    trading_symbol: str
    exchange: str = "NSE"
    interval: str = "5m"
    range_override: str | None = None


def _persist_demo_symbol(
    db: Session,
    inst: InstrumentMaster,
    quote: Any,
    candles: list[Any],
) -> tuple[int, int]:
    """Persist validated Yahoo Finance demo quote & candles strictly under demo source tags."""
    obs_inserted = 0
    if quote is not None:
        db.add(
            MarketObservation(
                instrument_id=inst.id,
                source=quote.source,
                data_classification=quote.data_classification,
                quality_status=quote.quality_status,
                ltp=quote.ltp,
                open_price=quote.open_price,
                high_price=quote.high_price,
                low_price=quote.low_price,
                prev_close=quote.prev_close,
                average_price=quote.average_price,
                change_abs=quote.change_abs,
                change_pct=quote.change_pct,
                volume=quote.volume,
                traded_value=quote.traded_value,
                provider_timestamp=quote.provider_timestamp,
                received_at=quote.received_at or datetime.now(timezone.utc),
                raw_metadata=quote.raw_metadata,
            )
        )
        obs_inserted = 1
        if inst.is_index:
            db.add(
                MarketIndexSnapshot(
                    symbol=inst.trading_symbol,
                    exchange=inst.exchange,
                    value=quote.ltp,
                    open_value=quote.open_price,
                    high_value=quote.high_price,
                    low_value=quote.low_price,
                    prev_close=quote.prev_close,
                    change_abs=quote.change_abs,
                    change_pct=quote.change_pct,
                    source=quote.source,
                    data_classification=quote.data_classification,
                    provider_timestamp=quote.provider_timestamp,
                )
            )

    candles_inserted = 0
    if candles:
        iv = candles[0].interval
        src = candles[0].source
        existing_ts = {
            (r[0].replace(tzinfo=timezone.utc) if r[0].tzinfo is None else r[0].astimezone(timezone.utc))
            for r in db.query(OHLCVCandle.timestamp)
            .filter_by(instrument_id=inst.id, interval=iv, source=src)
            .all()
        }
        to_add: list[OHLCVCandle] = []
        for c in candles:
            ts_utc = c.timestamp.replace(tzinfo=timezone.utc) if c.timestamp.tzinfo is None else c.timestamp.astimezone(timezone.utc)
            if ts_utc in existing_ts:
                continue
            existing_ts.add(ts_utc)
            to_add.append(
                OHLCVCandle(
                    instrument_id=inst.id,
                    interval=c.interval,
                    session_date=ts_utc.astimezone(IST).date(),
                    timestamp=ts_utc,
                    open=c.open,
                    high=c.high,
                    low=c.low,
                    close=c.close,
                    volume=c.volume,
                    volume_source=c.volume_source,
                    is_complete=c.is_complete,
                    source=c.source,
                    data_classification=c.data_classification,
                    quality_status=c.quality_status,
                )
            )
        if to_add:
            db.add_all(to_add)
            candles_inserted = len(to_add)

    return obs_inserted, candles_inserted


@router.get("/data-mode")
def get_data_mode_overview(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Return active data mode and per-provider storage/health telemetry."""
    active_mode = get_active_data_mode(db)
    providers: dict[str, Any] = {}
    for m in VALID_DATA_MODES:
        info = get_mode_info(m)
        obs_sources = OBSERVATION_SOURCES_BY_MODE[m]
        candle_sources = CANDLE_SOURCES_BY_MODE[m]
        obs_symbols = (
            db.query(func.count(func.distinct(MarketObservation.instrument_id)))
            .filter(MarketObservation.source.in_(obs_sources))
            .scalar()
            or 0
        )
        candle_count = (
            db.query(func.count(OHLCVCandle.id))
            .filter(OHLCVCandle.source.in_(candle_sources))
            .scalar()
            or 0
        )
        last_obs = (
            db.query(func.max(MarketObservation.received_at))
            .filter(MarketObservation.source.in_(obs_sources))
            .scalar()
        )
        providers[m] = {
            **info,
            "stored_quote_symbols": int(obs_symbols),
            "stored_candles": int(candle_count),
            "last_updated_at": last_obs.isoformat() if last_obs else None,
        }

    return {
        "active_mode": active_mode,
        "active_mode_info": providers[active_mode],
        "providers": providers,
        "supported_demo_intervals": ["1m (5d max)", "5m (60d max)", "15m (60d max)", "1d (multi-year)"],
        "default_demo_watchlist": DEFAULT_DEMO_WATCHLIST,
        "live_order_execution_enabled": False,
    }


@router.put("/data-mode")
def update_data_mode(req: SetDataModeRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        info = set_active_data_mode(db, req.mode)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"active_mode": info["mode"], "active_mode_info": info}


@router.post("/demo/sync-symbol")
async def sync_demo_symbol(req: DemoSyncSymbolRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Fetch genuine delayed quote + OHLCV candles from Yahoo Finance for one NSE/BSE symbol."""
    sym = req.trading_symbol.strip().upper()
    exch = req.exchange.strip().upper()
    inst = db.query(InstrumentMaster).filter_by(exchange=exch, segment="CASH", trading_symbol=sym).first()
    if not inst:
        inst = InstrumentMaster(
            exchange=exch,
            segment="CASH",
            trading_symbol=sym,
            groww_symbol=f"{exch}-{sym}",
            company_name=sym,
            source="demo_provider_discovery",
        )
        db.add(inst)
        db.flush()

    provider = DemoMarketDataProvider()
    quote, candles, report = await provider.fetch_symbol_data(
        trading_symbol=sym,
        exchange=exch,
        interval=req.interval,
        range_override=req.range_override,
        is_index=inst.is_index,
    )
    obs_added, candles_added = _persist_demo_symbol(db, inst, quote, candles)
    db.add(
        ProviderHealthLog(
            provider="yahoo_finance_demo",
            component=f"demo_{req.interval}",
            status="HEALTHY",
            message=f"Synced DEMO DELAYED {exch}:{sym} ({req.interval}): LTP={quote.ltp}, {report.valid_bars} valid bars ({candles_added} new).",
        )
    )
    db.commit()

    return {
        "provider": provider.PROVIDER_NAME,
        "data_mode": "DEMO_FEED",
        "data_classification": quote.data_classification,
        "delay_minutes": report.delay_minutes,
        "documented_delay_status": report.documented_delay_status,
        "symbol": sym,
        "exchange": exch,
        "interval": req.interval,
        "ltp": str(quote.ltp),
        "prev_close": str(quote.prev_close) if quote.prev_close is not None else None,
        "change_pct": quote.change_pct,
        "volume": quote.volume,
        "provider_timestamp": quote.provider_timestamp.isoformat() if quote.provider_timestamp else None,
        "received_at": quote.received_at.isoformat() if quote.received_at else None,
        "observations_inserted": obs_added,
        "candles_inserted_new": candles_added,
        "validation": report.to_dict(),
    }


@router.post("/demo/sync-watchlist")
async def sync_demo_watchlist(
    req: DemoSyncWatchlistRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    """Fetch genuine delayed Yahoo Finance data for a representative NSE watchlist + benchmark indices."""
    provider = DemoMarketDataProvider(pace_seconds=0.12)
    intervals = [iv for iv in (req.intervals or ["5m"]) if iv in ("1m", "5m", "15m", "1d")]
    if not intervals:
        intervals = ["5m"]

    if req.use_stage1_universe:
        insts = (
            db.query(InstrumentMaster)
            .filter(
                InstrumentMaster.exchange == "NSE",
                InstrumentMaster.segment == "CASH",
                InstrumentMaster.is_index.is_(False),
                InstrumentMaster.is_active.is_(True),
                InstrumentMaster.universe_stage <= 1,
            )
            .order_by(InstrumentMaster.trading_symbol.asc())
            .all()
        )
        target_symbols = [i.trading_symbol for i in insts]
    else:
        target_symbols = [s.strip().upper() for s in (req.symbols or DEFAULT_DEMO_WATCHLIST) if s.strip()]

    synced_results: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    total_candles_new = 0
    total_obs_added = 0

    # 1. Sync Benchmark Indices if requested
    indices_synced = 0
    if req.include_indices:
        for idx_sym, _idx_name, idx_exch in SUPPORTED_INDICES:
            inst = db.query(InstrumentMaster).filter_by(exchange=idx_exch, segment="CASH", trading_symbol=idx_sym).first()
            if not inst:
                continue
            for iv in intervals:
                try:
                    quote, candles, report = await provider.fetch_symbol_data(
                        trading_symbol=idx_sym, exchange=idx_exch, interval=iv, is_index=True
                    )
                    o_add, c_add = _persist_demo_symbol(
                        db, inst, quote if iv == intervals[0] else None, candles
                    )
                    total_obs_added += o_add
                    total_candles_new += c_add
                    if iv == intervals[0]:
                        indices_synced += 1
                    synced_results.append(
                        {
                            "symbol": idx_sym,
                            "exchange": idx_exch,
                            "is_index": True,
                            "interval": iv,
                            "ltp": str(quote.ltp),
                            "change_pct": quote.change_pct,
                            "valid_bars": report.valid_bars,
                            "candles_new": c_add,
                            "last_bar_ist": report.last_bar_ist,
                            "gap_count": report.gap_count,
                        }
                    )
                except ProviderError as exc:
                    errors.append({"symbol": idx_sym, "interval": iv, "error": exc.message, "category": exc.category})

    # 2. Sync Equity Watchlist
    equities_synced_set: set[str] = set()
    for sym in target_symbols:
        inst = db.query(InstrumentMaster).filter_by(exchange="NSE", segment="CASH", trading_symbol=sym).first()
        if not inst:
            errors.append({"symbol": sym, "interval": "all", "error": "Not found in NSE CASH InstrumentMaster", "category": "NOT_FOUND"})
            continue
        for iv in intervals:
            try:
                quote, candles, report = await provider.fetch_symbol_data(
                    trading_symbol=sym, exchange="NSE", interval=iv, is_index=False
                )
                o_add, c_add = _persist_demo_symbol(
                    db, inst, quote if iv == intervals[0] else None, candles
                )
                total_obs_added += o_add
                total_candles_new += c_add
                equities_synced_set.add(sym)
                synced_results.append(
                    {
                        "symbol": sym,
                        "exchange": "NSE",
                        "is_index": False,
                        "interval": iv,
                        "ltp": str(quote.ltp),
                        "prev_close": str(quote.prev_close) if quote.prev_close else None,
                        "change_pct": quote.change_pct,
                        "volume": quote.volume,
                        "valid_bars": report.valid_bars,
                        "candles_new": c_add,
                        "zero_volume_bars": report.zero_volume_bars,
                        "dropped_invalid_ohlc": report.dropped_invalid_ohlc,
                        "dropped_duplicates": report.dropped_duplicates,
                        "gap_count": report.gap_count,
                        "first_bar_ist": report.first_bar_ist,
                        "last_bar_ist": report.last_bar_ist,
                    }
                )
            except ProviderError as exc:
                errors.append({"symbol": sym, "interval": iv, "error": exc.message, "category": exc.category})

    db.add(
        ProviderHealthLog(
            provider="yahoo_finance_demo",
            component="demo_watchlist_sync",
            status="HEALTHY" if synced_results else "DOWN",
            message=(
                f"Demo sync ({','.join(intervals)}): {len(equities_synced_set)}/{len(target_symbols)} equities, "
                f"{indices_synced}/{len(SUPPORTED_INDICES)} indices, {total_candles_new} new candles, {len(errors)} errors."
            ),
        )
    )
    db.commit()

    return {
        "provider": provider.PROVIDER_NAME,
        "data_mode": "DEMO_FEED",
        "data_classification": "DEMO",
        "delay_minutes": None,
        "delay_disclosure": (
            "Yahoo Finance SLN2310 lists BSE (.BO) as 15m delayed and NSE (.NS) as Real-time (ICE Data Services), "
            "polled over HTTP (not tick-by-tick WebSocket). Per-instrument timeliness is classified LIVE / DELAYED / UNKNOWN; "
            "evaluation & simulation only — live actionable recommendations are blocked."
        ),
        "intervals": intervals,
        "equities_requested": len(target_symbols),
        "equities_synced": len(equities_synced_set),
        "indices_synced": indices_synced,
        "observations_inserted": total_obs_added,
        "candles_inserted_new": total_candles_new,
        "errors_count": len(errors),
        "errors": errors,
        "results": synced_results,
        "synced_at": datetime.now(timezone.utc).isoformat(),
    }


@router.post("/simulation/seed-fixture")
def seed_simulation_fixture(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Seed deterministic SIMULATED fixtures strictly isolated from Groww & Demo datasets."""
    return SimulationDataProvider().seed_deterministic_fixtures(db)


class DemoPollerConfigRequest(BaseModel):
    enabled: bool | None = None
    interval_seconds: int | None = None  # 30 | 60 | 120
    watchlist: list[str] | None = None


class DemoPollerTriggerRequest(BaseModel):
    force_when_closed: bool = False
    include_5m_candles: bool = True


@router.get("/demo/poller/status")
def get_demo_poller_status(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Return continuous Demo Feed poller telemetry, health, countdown, and recent cycle audit trail."""
    status = demo_feed_poller.get_status()
    status["active_data_mode"] = get_active_data_mode(db)
    return status


@router.put("/demo/poller/config")
def update_demo_poller_config(req: DemoPollerConfigRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Configure auto-refresh ON/OFF, polling interval (30s/60s/120s), or watchlist."""
    try:
        status = demo_feed_poller.configure(
            enabled=req.enabled,
            interval_seconds=req.interval_seconds,
            watchlist=req.watchlist,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    status["active_data_mode"] = get_active_data_mode(db)
    return status


@router.post("/demo/poller/trigger")
async def trigger_demo_poller_cycle(
    req: DemoPollerTriggerRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    """Run one non-overlapping polling cycle immediately (respects MARKET_CLOSED unless force_when_closed=True)."""
    result = await demo_feed_poller.run_cycle(
        db,
        force_when_closed=req.force_when_closed,
        include_5m_candles=req.include_5m_candles,
    )
    return {
        "cycle_result": result,
        "poller_status": demo_feed_poller.get_status(),
    }


@router.get("/accuracy/report")
def data_accuracy_centre_report(
    stage: int = Query(default=1, ge=1, le=5),
    interval: str = Query(default="5m"),
    db: Session = Depends(get_db),
    mode: str | None = Query(default=None),
) -> dict[str, Any]:
    """Part 5: Central Data Accuracy & Validation Centre report across the active universe."""
    return build_accuracy_centre_report(db, mode=mode, stage=stage, interval=interval)


@router.get("/intelligence/decisions")
def stock_decisions_universe(
    stage: int = Query(default=1, ge=1, le=5),
    interval: str = Query(default="5m"),
    sector: str | None = Query(default=None),
    classification: str | None = Query(default=None),
    db: Session = Depends(get_db),
    mode: str | None = Query(default=None),
) -> dict[str, Any]:
    """Part 6: Central Stock Decision Intelligence across the active universe."""
    return evaluate_universe_decisions(
        db,
        mode=mode,
        stage=stage,
        interval=interval,
        sector=sector,
        classification=classification,
    )


@router.get("/intelligence/stock/{symbol}")
def stock_decision_single(
    symbol: str,
    exchange: str = Query(default="NSE"),
    interval: str = Query(default="5m"),
    db: Session = Depends(get_db),
    mode: str | None = Query(default=None),
) -> dict[str, Any]:
    """Part 6: Detailed single-stock decision intelligence with 7 transparent factors and risk veto."""
    active_mode = resolve_request_mode(db, mode)
    sym = symbol.upper().strip()
    inst = db.query(InstrumentMaster).filter_by(exchange=exchange.upper(), segment="CASH", trading_symbol=sym).first()
    if not inst:
        raise HTTPException(status_code=404, detail=f"Instrument {exchange}:{sym} not found.")
    held = db.query(ActualGrowwHolding).filter_by(trading_symbol=sym).first() is not None
    settings_row = db.query(UserSetting).first()
    return evaluate_stock_decision(
        db,
        inst,
        mode=active_mode,
        interval=interval,
        is_held_in_groww=held,
        settings_row=settings_row,
    )
