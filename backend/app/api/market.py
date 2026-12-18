"""Market Overview, Sector Analyser, Stock Screener, Daily Plan, Individual Stock Analysis & Candles Routes."""

from __future__ import annotations

from datetime import date, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import IST
from app.database import get_db
from app.models.tables import ActualGrowwHolding, DailyMarketReport, InstrumentMaster, MarketObservation, OHLCVCandle, UserSetting
from app.quant.accuracy_engine import evaluate_instrument_accuracy
from app.quant.data_quality import CandleBar, get_market_phase, run_data_quality_gate
from app.quant.decision_engine import evaluate_stock_decision
from app.services.data_mode import (
    CANDLE_SOURCES_BY_MODE,
    OBSERVATION_SOURCES_BY_MODE,
    apply_signal_mode_safety,
    compute_freshness_status,
    get_mode_info,
    resolve_request_mode,
)
from app.quant.indicators import (
    compute_adx,
    compute_atr,
    compute_bollinger_bands,
    compute_ema,
    compute_macd,
    compute_operators_vs_retailers_research_proxy,
    compute_relative_volume,
    compute_rsi,
    compute_support_resistance,
    compute_vwap,
)
from app.quant.market_regime import detect_market_regime
from app.quant.scoring import compute_combined_score
from app.quant.strategies.ema_trend import evaluate_ema_trend
from app.quant.strategies.orb import compute_opening_range_15m, evaluate_orb_breakout, evaluate_orb_retest
from app.quant.strategies.volume_breakout import evaluate_volume_breakout
from app.quant.strategies.vwap_pullback import evaluate_vwap_pullback
from app.services.coverage_service import (
    build_canonical_coverage_snapshot,
    classify_data_freshness,
    resolve_canonical_instrument,
)
from app.services.daily_plan_service import build_comprehensive_daily_plan
from app.services.market_service import (
    get_daily_trading_plan,
    get_market_overview,
    get_sector_analysis,
    run_stock_screener,
)
from app.services.portfolio_service import get_portfolio_dashboard

router = APIRouter(prefix="/api/v1/market", tags=["Market & Analysis"])


class EODReportSaveRequest(BaseModel):
    session_date: date
    lessons_recorded: str


@router.get("/overview")
def market_overview(
    universe_stage: int = Query(default=1, ge=1, le=5),
    db: Session = Depends(get_db),
    mode: str | None = Query(default=None),
) -> dict[str, Any]:
    return get_market_overview(db, universe_stage=universe_stage, mode=mode)


@router.get("/sectors")
def market_sectors(
    db: Session = Depends(get_db),
    mode: str | None = Query(default=None),
) -> dict[str, Any]:
    return get_sector_analysis(db, mode=mode)


@router.get("/screener")
def stock_screener(
    stage: int = Query(default=1, ge=1, le=5),
    sector: str | None = None,
    min_change_pct: float | None = None,
    max_change_pct: float | None = None,
    min_traded_value: float | None = None,
    search: str | None = None,
    db: Session = Depends(get_db),
    mode: str | None = Query(default=None),
) -> dict[str, Any]:
    return run_stock_screener(
        db,
        stage=stage,
        sector=sector,
        min_change_pct=min_change_pct,
        max_change_pct=max_change_pct,
        min_traded_value=min_traded_value,
        search=search,
        mode=mode,
    )


@router.get("/coverage")
def canonical_market_coverage(
    q: str = Query(default=""),
    category: str | None = Query(default=None),
    sector: str | None = Query(default=None),
    sort_by: str = Query(default="priority"),
    sort_desc: bool = Query(default=True),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    include_items: bool = Query(default=True),
    db: Session = Depends(get_db),
    mode: str | None = Query(default=None),
) -> dict[str, Any]:
    """Single authoritative 10-tier coverage & filterable instrument directory (v0.7.2 Section 3)."""
    return build_canonical_coverage_snapshot(
        db,
        mode=mode,
        include_items=include_items,
        q=q,
        category_filter=category,
        sector_filter=sector,
        sort_by=sort_by,
        sort_desc=sort_desc,
        limit=limit,
        offset=offset,
    )


@router.get("/daily-plan")
def daily_plan(
    session_date: date | None = None,
    db: Session = Depends(get_db),
    mode: str | None = Query(default=None),
    q: str = Query(default=""),
    category: str | None = Query(default=None),
    sector: str | None = Query(default=None),
    sort_by: str = Query(default="priority"),
    sort_desc: bool = Query(default=True),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return build_comprehensive_daily_plan(
        db,
        target_date=session_date,
        mode=mode if isinstance(mode, str) else None,
        q=q if isinstance(q, str) else "",
        category=category if isinstance(category, str) else None,
        sector=sector if isinstance(sector, str) else None,
        sort_by=sort_by if isinstance(sort_by, str) else "priority",
        sort_desc=sort_desc if isinstance(sort_desc, bool) else True,
        limit=limit if isinstance(limit, int) else 25,
        offset=offset if isinstance(offset, int) else 0,
    )


@router.post("/daily-plan/eod")
def save_eod_report(req: EODReportSaveRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    overview = get_market_overview(db)
    report = db.query(DailyMarketReport).filter_by(session_date=req.session_date).first()
    if not report:
        report = DailyMarketReport(session_date=req.session_date)
        db.add(report)
    report.market_and_sector_summary = overview["breadth"]
    report.stocks_scanned_count = overview["breadth"]["covered_count"]
    report.lessons_recorded = req.lessons_recorded
    db.commit()
    return {"status": "saved", "session_date": req.session_date.isoformat()}


@router.get("/symbols")
def search_symbols(q: str = Query(default=""), limit: int = Query(default=25, ge=1, le=100), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    query = db.query(InstrumentMaster).filter(InstrumentMaster.is_active.is_(True))
    if q.strip():
        like = f"%{q.strip().upper()}%"
        query = query.filter((InstrumentMaster.trading_symbol.ilike(like)) | (InstrumentMaster.company_name.ilike(like)))
    rows = query.order_by(InstrumentMaster.universe_stage.asc(), InstrumentMaster.trading_symbol.asc()).limit(limit).all()
    return [
        {
            "symbol": r.trading_symbol,
            "groww_symbol": r.groww_symbol,
            "company_name": r.company_name,
            "exchange": r.exchange,
            "sector": r.sector,
            "is_index": r.is_index,
        }
        for r in rows
    ]


@router.get("/stock/{symbol}")
def individual_stock_analysis(
    symbol: str,
    interval: str = Query(default="5m"),
    exchange: str = Query(default="NSE"),
    db: Session = Depends(get_db),
    mode: str | None = Query(default=None),
) -> dict[str, Any]:
    active_mode = resolve_request_mode(db, mode)
    mode_info = get_mode_info(active_mode)
    market_phase = get_market_phase()
    obs_sources = OBSERVATION_SOURCES_BY_MODE[active_mode]
    candle_sources = CANDLE_SOURCES_BY_MODE[active_mode]

    sym = symbol.upper().strip()
    resolved = resolve_canonical_instrument(db, sym, exchange=exchange)
    if not resolved["found"]:
        raise HTTPException(status_code=404, detail=resolved["unavailable_banner"] or f"Instrument {exchange}:{sym} not found.")

    # Unified Portfolio Connection (same underlying authoritative portfolio_service calculation!)
    portfolio_connection: dict[str, Any] | None = None
    try:
        port = get_portfolio_dashboard(db)
        conc_limit = float((port.get("analytics") or {}).get("concentration_limit_pct") or 25.0)
        for h in port.get("holdings", []):
            if str(h.get("trading_symbol", "")).upper() == sym:
                weight_cost = h.get("invested_weight_pct") or h.get("weight_pct")
                weight_mv = h.get("market_value_weight_pct")
                breached = bool(h.get("concentration_breached"))
                portfolio_connection = {
                    "is_held": True,
                    "symbol": sym,
                    "company_name": h.get("company_name"),
                    "display_name": h.get("display_name"),
                    "isin": h.get("isin"),
                    "quantity": h.get("quantity"),
                    "average_buy_price": float(h["average_price"]) if h.get("average_price") is not None else None,
                    "invested_value": float(h["invested_value"]) if h.get("invested_value") is not None else None,
                    "current_ltp": float(h["current_price"]) if h.get("current_price") is not None else None,
                    "current_value": float(h["current_value"]) if h.get("current_value") is not None else None,
                    "unrealised_pnl": float(h["unrealised_pnl"]) if h.get("unrealised_pnl") is not None else None,
                    "unrealised_return_pct": h.get("pnl_pct"),
                    "portfolio_weight_cost_pct": weight_cost,
                    "portfolio_weight_mv_pct": weight_mv,
                    "concentration_limit_pct": conc_limit,
                    "excess_concentration_cost_pct": round(max(0.0, float(weight_cost) - conc_limit), 2) if weight_cost is not None else None,
                    "excess_concentration_mv_pct": round(max(0.0, float(weight_mv) - conc_limit), 2) if weight_mv is not None else None,
                    "concentration_breach": breached,
                    "price_source": h.get("price_source"),
                    "observation_timestamp": h.get("price_timestamp"),
                    "exit_intelligence": h.get("exit_intelligence"),
                    "risk_note": (
                        f"Concentration exceeds {conc_limit:.0f}% limit (Cost weight: {weight_cost}% [+{round(max(0.0, float(weight_cost) - conc_limit), 2)}%], "
                        f"Market value weight: {weight_mv}% [+{round(max(0.0, float(weight_mv) - conc_limit), 2)}%])."
                        if (breached and weight_cost is not None and weight_mv is not None)
                        else f"Within configured {conc_limit:.0f}% single-stock concentration limit."
                    ),
                }
                break
    except Exception:
        portfolio_connection = None

    inst = resolved["instrument"]
    # Honest fallback when an actual holding exists without a valid InstrumentMaster mapping
    if inst is None or resolved["mapping_status"] == "HOLDING_UNMAPPED":
        h_obj = resolved["holding"]
        return {
            "data_mode": active_mode,
            "data_mode_info": mode_info,
            "interval": interval,
            "mapping_status": resolved["mapping_status"],
            "unavailable_banner": resolved["unavailable_banner"],
            "canonical_identity": resolved["canonical_identity"],
            "portfolio_connection": portfolio_connection,
            "instrument": {
                "symbol": sym,
                "groww_symbol": None,
                "company_name": (portfolio_connection or {}).get("company_name") or (h_obj.trading_symbol if h_obj else sym),
                "exchange": (h_obj.exchange if h_obj else exchange.upper()),
                "sector": "Unclassified",
                "tick_size": 0.05,
                "isin": h_obj.isin if h_obj else None,
                "is_halted": False,
                "mapping_status": resolved["mapping_status"],
            },
            "quote": {
                "available": False,
                "ltp": None,
                "source": "UNAVAILABLE",
                "provider_name": "UNAVAILABLE",
                "data_mode": active_mode,
                "data_classification": "UNAVAILABLE",
                "freshness_status": "UNAVAILABLE",
                "timezone": "Asia/Kolkata",
                "interval": interval,
                "timestamp": None,
                "retrieved_at": None,
            },
            "supported_intervals": [],
            "data_quality_gate": {
                "passed": False,
                "quality_status": "UNAVAILABLE",
                "issues": [resolved["unavailable_banner"] or "HOLDING FOUND — VERIFIED MARKET INSTRUMENT MAPPING UNAVAILABLE"],
                "volume_available": False,
                "signal_allowed": False,
                "evaluation_allowed": False,
                "live_signal_block_reason": resolved["unavailable_banner"],
            },
            "opening_range": {"is_complete": False, "reason": "Verified market mapping unavailable"},
            "support_resistance": {},
            "regime": {"regime": "UNCERTAIN", "action_guidance": "WAIT / NO TRADE"},
            "combined_score": {"score": None, "status": "INCOMPLETE"},
            "data_accuracy": {"quality_classification": "UNAVAILABLE", "source_verification_label": "UNAVAILABLE"},
            "stock_decision": None,
            "strategies": [],
            "latest_indicators": {},
            "candles": [],
        }

    # Prefer deep quote if recent, else latest observation (exact non-clipped)
    obs = (
        db.query(MarketObservation)
        .filter(
            MarketObservation.instrument_id == inst.id,
            MarketObservation.source.in_(obs_sources),
        )
        .order_by(MarketObservation.id.desc())
        .first()
    )
    q_obs = (
        db.query(MarketObservation)
        .filter(
            MarketObservation.instrument_id == inst.id,
            MarketObservation.source.in_(("groww_rest_quote",) if active_mode == "GROWW_LIVE" else ("yahoo_finance_demo_quote", "groww_rest_quote")),
        )
        .order_by(MarketObservation.id.desc())
        .first()
    )
    if q_obs is not None and (obs is None or obs.source == "groww_rest_ltp"):
        # Keep LTP from newest obs if newer, while retaining verified OHLC/volume/prev_close from quote
        pass

    # BUG FIX (v0.7.2): Fetch the MOST RECENT 500 candles (order desc then reverse), NEVER the oldest 500!
    candle_rows = (
        db.query(OHLCVCandle)
        .filter(
            OHLCVCandle.instrument_id == inst.id,
            OHLCVCandle.interval == interval,
            OHLCVCandle.source.in_(candle_sources),
        )
        .order_by(OHLCVCandle.timestamp.desc())
        .limit(500)
        .all()
    )
    candle_rows.reverse()

    # Determine which intervals are genuinely supported by stored candles for this instrument
    from sqlalchemy import func as sa_func

    iv_counts = dict(
        db.query(OHLCVCandle.interval, sa_func.count(OHLCVCandle.id))
        .filter(OHLCVCandle.instrument_id == inst.id, OHLCVCandle.source.in_(candle_sources), OHLCVCandle.is_complete.is_(True))
        .group_by(OHLCVCandle.interval)
        .all()
    )
    supported_intervals: list[str] = []
    if iv_counts.get("1m", 0) > 0:
        supported_intervals.append("1m")
    if iv_counts.get("1m", 0) >= 3:
        supported_intervals.append("3m")
    if iv_counts.get("5m", 0) > 0:
        supported_intervals.append("5m")
    if iv_counts.get("5m", 0) >= 2:
        supported_intervals.append("10m")
    if iv_counts.get("15m", 0) > 0 or iv_counts.get("5m", 0) >= 3:
        supported_intervals.append("15m")
    if iv_counts.get("5m", 0) >= 6:
        supported_intervals.append("30m")
    if iv_counts.get("5m", 0) >= 12:
        supported_intervals.append("60m")
    if iv_counts.get("1d", 0) > 0:
        supported_intervals.append("1d")
    bars = [
        CandleBar(
            timestamp=r.timestamp.replace(tzinfo=timezone.utc) if r.timestamp.tzinfo is None else r.timestamp,
            open=float(r.open),
            high=float(r.high),
            low=float(r.low),
            close=float(r.close),
            volume=r.volume,
            interval=r.interval,
            is_complete=r.is_complete,
            volume_source=r.volume_source,
            source=r.source,
            data_classification=r.data_classification,
            quality_status=r.quality_status,
        )
        for r in candle_rows
    ]

    expected_min = {"1m": 1, "5m": 5, "15m": 15, "1d": 1440}.get(interval, 5)
    gate = run_data_quality_gate(bars, expected_interval_minutes=expected_min)
    closes = [b.close for b in bars]
    vwaps = compute_vwap(bars)
    ema9 = compute_ema(closes, 9)
    ema21 = compute_ema(closes, 21)
    ema50 = compute_ema(closes, 50)
    ema200 = compute_ema(closes, 200)
    macd_pack = compute_macd(closes)
    rsi14 = compute_rsi(closes, 14)
    atr14 = compute_atr(bars, 14)
    adx_pack = compute_adx(bars, 14)
    bb = compute_bollinger_bands(closes, 20, 2.0)
    sr = compute_support_resistance(bars)
    orb_box = compute_opening_range_15m(bars)
    regime = detect_market_regime(bars)

    strategies = [
        evaluate_orb_breakout(sym, bars, exchange=inst.exchange, regime=regime.regime),
        evaluate_orb_retest(sym, bars, exchange=inst.exchange, regime=regime.regime),
        evaluate_vwap_pullback(sym, bars, exchange=inst.exchange, regime=regime.regime),
        evaluate_ema_trend(sym, bars, exchange=inst.exchange, regime=regime.regime),
        evaluate_volume_breakout(sym, bars, exchange=inst.exchange, regime=regime.regime),
    ]
    rvol = compute_relative_volume(bars[-1], bars) if bars else None
    score = compute_combined_score(
        symbol=sym,
        strategy_results=strategies,
        regime=regime.regime,
        rsi14=rsi14[-1] if rsi14 else None,
        rvol=rvol.relative_volume if (rvol and rvol.available) else None,
        sector_rel_strength_pct=None,
        liquidity_ok=(float(obs.traded_value) >= 10_000_000) if (obs and obs.traded_value is not None) else None,
    )

    eff_q = q_obs if q_obs is not None else obs
    primary_obs = obs or q_obs
    freshness = (
        classify_data_freshness(
            primary_obs.provider_timestamp or primary_obs.received_at,
            mode=active_mode,
            market_is_open=bool(market_phase["is_open"]),
            asset_kind="quote" if q_obs is not None else "ltp",
        )
        if primary_obs
        else "UNAVAILABLE"
    )
    safe_strategies = [
        apply_signal_mode_safety(s.to_dict(), active_mode, quality_passed=gate.signal_allowed)
        for s in strategies
    ]
    peer_sources = (
        OBSERVATION_SOURCES_BY_MODE["GROWW_LIVE"]
        if active_mode == "DEMO_FEED"
        else OBSERVATION_SOURCES_BY_MODE["DEMO_FEED"]
    )
    peer_obs = (
        db.query(MarketObservation)
        .filter(MarketObservation.instrument_id == inst.id, MarketObservation.source.in_(peer_sources))
        .order_by(MarketObservation.received_at.desc())
        .first()
    )
    data_accuracy = evaluate_instrument_accuracy(
        inst, eff_q, bars, mode=active_mode, interval_minutes=expected_min, peer_obs=peer_obs
    )
    held_in_groww = (portfolio_connection is not None) or (db.query(ActualGrowwHolding).filter_by(trading_symbol=sym).first() is not None)
    settings_row = db.query(UserSetting).first()
    stock_decision = evaluate_stock_decision(
        db,
        inst,
        mode=active_mode,
        interval=interval,
        nifty_regime=regime.regime,
        is_held_in_groww=held_in_groww,
        settings_row=settings_row,
    )

    ltp_val = float(primary_obs.ltp) if (primary_obs and primary_obs.ltp is not None) else None
    prev_close_val = float(eff_q.prev_close) if (eff_q and eff_q.prev_close is not None) else None
    chg_abs_val = (
        float(eff_q.change_abs)
        if (eff_q and eff_q.change_abs is not None)
        else (round(ltp_val - prev_close_val, 2) if (ltp_val is not None and prev_close_val is not None and prev_close_val > 0) else None)
    )
    chg_pct_val = (
        eff_q.change_pct
        if (eff_q and eff_q.change_pct is not None)
        else (round((ltp_val - prev_close_val) / prev_close_val * 100.0, 2) if (ltp_val is not None and prev_close_val is not None and prev_close_val > 0) else None)
    )

    return {
        "data_mode": active_mode,
        "data_mode_info": mode_info,
        "interval": interval,
        "mapping_status": resolved["mapping_status"],
        "unavailable_banner": resolved["unavailable_banner"],
        "canonical_identity": resolved["canonical_identity"],
        "portfolio_connection": portfolio_connection,
        "supported_intervals": supported_intervals,
        "instrument": {
            "symbol": inst.trading_symbol,
            "groww_symbol": inst.groww_symbol,
            "company_name": inst.company_name,
            "exchange": inst.exchange,
            "sector": inst.sector,
            "tick_size": float(inst.tick_size),
            "isin": inst.isin,
            "exchange_token": inst.exchange_token,
            "is_halted": inst.is_halted,
            "mapping_status": resolved["mapping_status"],
        },
        "quote": {
            "available": primary_obs is not None,
            "ltp": ltp_val,
            "open": float(eff_q.open_price) if (eff_q and eff_q.open_price) else None,
            "high": float(eff_q.high_price) if (eff_q and eff_q.high_price) else None,
            "low": float(eff_q.low_price) if (eff_q and eff_q.low_price) else None,
            "prev_close": prev_close_val,
            "change_abs": chg_abs_val,
            "change_pct": chg_pct_val,
            "volume": eff_q.volume if (eff_q and eff_q.volume is not None) else (primary_obs.volume if primary_obs else None),
            "traded_value": float(eff_q.traded_value) if (eff_q and eff_q.traded_value) else None,
            "bid_price": float(eff_q.bid_price) if (eff_q and eff_q.bid_price) else None,
            "ask_price": float(eff_q.ask_price) if (eff_q and eff_q.ask_price) else None,
            "source": primary_obs.source if primary_obs else "UNAVAILABLE",
            "provider_name": mode_info["provider_name"] if primary_obs else "UNAVAILABLE",
            "data_mode": active_mode,
            "data_classification": primary_obs.data_classification if primary_obs else "UNAVAILABLE",
            "freshness_status": freshness,
            "is_delayed": (
                (primary_obs.data_classification == "DELAYED")
                if primary_obs
                else mode_info["is_delayed"]
            ),
            "delay_minutes": (
                (primary_obs.raw_metadata or {}).get("delay_minutes")
                if (primary_obs and isinstance(primary_obs.raw_metadata, dict))
                else mode_info["delay_minutes"]
            ),
            "documented_delay_status": (
                (primary_obs.raw_metadata or {}).get("documented_delay_status")
                if (primary_obs and isinstance(primary_obs.raw_metadata, dict))
                else None
            ),
            "timezone": "Asia/Kolkata",
            "interval": interval,
            "timestamp": (primary_obs.provider_timestamp.isoformat() if primary_obs.provider_timestamp else primary_obs.received_at.isoformat()) if primary_obs else None,
            "retrieved_at": primary_obs.received_at.isoformat() if primary_obs else None,
        },
        "data_quality_gate": {
            "passed": gate.passed,
            "quality_status": gate.quality_status,
            "issues": gate.issues,
            "volume_available": gate.volume_available,
            "signal_allowed": gate.signal_allowed and active_mode == "GROWW_LIVE",
            "evaluation_allowed": gate.signal_allowed,
            "live_signal_block_reason": (
                None
                if (gate.signal_allowed and active_mode == "GROWW_LIVE")
                else (
                    mode_info["delay_disclosure"]
                    if active_mode != "GROWW_LIVE"
                    else "; ".join(gate.issues)
                )
            ),
        },
        "opening_range": orb_box.to_dict(),
        "support_resistance": sr,
        "regime": regime.to_dict(),
        "combined_score": score.to_dict(),
        "data_accuracy": data_accuracy,
        "stock_decision": stock_decision,
        "strategies": safe_strategies,
        "operators_vs_retailers_research": compute_operators_vs_retailers_research_proxy(bars),
        "latest_indicators": {
            "vwap": round(vwaps[-1], 2) if (vwaps and vwaps[-1] is not None) else None,
            "ema9": round(ema9[-1], 2) if (ema9 and ema9[-1] is not None) else None,
            "ema21": round(ema21[-1], 2) if (ema21 and ema21[-1] is not None) else None,
            "ema50": round(ema50[-1], 2) if (ema50 and ema50[-1] is not None) else None,
            "ema200": round(ema200[-1], 2) if (ema200 and ema200[-1] is not None) else None,
            "macd": round(macd_pack["macd"][-1], 3) if (macd_pack["macd"] and macd_pack["macd"][-1] is not None) else None,
            "macd_signal": round(macd_pack["signal"][-1], 3) if (macd_pack["signal"] and macd_pack["signal"][-1] is not None) else None,
            "macd_histogram": round(macd_pack["histogram"][-1], 3) if (macd_pack["histogram"] and macd_pack["histogram"][-1] is not None) else None,
            "rsi14": round(rsi14[-1], 2) if (rsi14 and rsi14[-1] is not None) else None,
            "atr14": round(atr14[-1], 4) if (atr14 and atr14[-1] is not None) else None,
            "adx14": round(adx_pack["adx"][-1], 2) if (adx_pack["adx"] and adx_pack["adx"][-1] is not None) else None,
            "bb_width_pct": round(bb["width_pct"][-1], 3) if (bb["width_pct"] and bb["width_pct"][-1] is not None) else None,
            "rvol": rvol.relative_volume if (rvol and rvol.available) else None,
        },
        "candles": [
            {
                "time": int(b.timestamp.timestamp()),
                "timestamp": b.timestamp.astimezone(IST).isoformat(),
                "open": b.open,
                "high": b.high,
                "low": b.low,
                "close": b.close,
                "volume": b.volume,
                "source": b.source,
                "data_classification": b.data_classification,
                "vwap": round(vwaps[i], 2) if vwaps[i] is not None else None,
                "ema9": round(ema9[i], 2) if ema9[i] is not None else None,
                "ema21": round(ema21[i], 2) if ema21[i] is not None else None,
            }
            for i, b in enumerate(bars)
        ],
    }
