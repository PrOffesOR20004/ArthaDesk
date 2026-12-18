"""ORB Strategy, Multi-Strategy Scanner, Buy/Sell Opportunities, Regime Intelligence, Trade Plan & Short-Term Module Routes."""

from __future__ import annotations

from datetime import timezone
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.tables import InstrumentMaster, MarketObservation, OHLCVCandle, StrategyDefinition, UserSetting
from app.quant.costs import CostSchedule, calculate_roundtrip_charges
from app.quant.data_quality import CandleBar, filter_continuous_session_bars
from app.quant.indicators import compute_relative_volume, compute_rsi
from app.quant.market_regime import REGIME_STRATEGY_MAP, detect_market_regime
from app.quant.premarket import build_premarket_intelligence_report
from app.quant.ranking_engine import build_whole_market_ranking
from app.quant.risk_engine import RiskProfile, TradeCandidateInput, evaluate_risk_and_trade_plan
from app.quant.scoring import DEFAULT_EXPERIMENTAL_WEIGHTS, compute_combined_score
from app.quant.strategies.ema_trend import evaluate_ema_trend
from app.quant.strategies.intraday_suite import (
    INTRADAY_STRATEGY_REGISTRY,
    check_indian_short_eligibility,
    evaluate_any_intraday_strategy,
)
from app.quant.strategies.orb import evaluate_orb_breakout, evaluate_orb_retest
from app.quant.strategies.short_term import evaluate_short_term_delivery
from app.quant.strategies.volume_breakout import evaluate_volume_breakout
from app.quant.strategies.vwap_pullback import evaluate_vwap_pullback
from app.services.data_mode import (
    CANDLE_SOURCES_BY_MODE,
    OBSERVATION_SOURCES_BY_MODE,
    apply_signal_mode_safety,
    get_mode_info,
    resolve_request_mode,
)

router = APIRouter(prefix="/api/v1/strategies", tags=["Strategies, Regime & Risk"])


class TradePlanRequest(BaseModel):
    symbol: str
    exchange: str = "NSE"
    direction: str = "BUY"
    strategy_code: str = "orb_breakout_v1"
    product: str = "INTRADAY"
    entry_price: float
    stop_loss: float
    stop_method: str = "Opening Range Midpoint"
    target_1: float | None = None
    target_2: float | None = None
    data_fresh: bool = True
    volume_available: bool = True
    candle_complete: bool = True
    traded_value: float | None = None
    spread_pct: float | None = None
    extension_pct: float | None = None
    override_capital: float | None = None
    override_max_risk_amount: float | None = None


def _load_bars(
    db: Session, inst_id: int, interval: str = "5m", limit: int = 120, mode: str = "GROWW_LIVE"
) -> list[CandleBar]:
    candle_sources = CANDLE_SOURCES_BY_MODE[mode]
    rows = (
        db.query(OHLCVCandle)
        .filter(
            OHLCVCandle.instrument_id == inst_id,
            OHLCVCandle.interval == interval,
            OHLCVCandle.source.in_(candle_sources),
        )
        .order_by(OHLCVCandle.timestamp.desc())
        .limit(limit)
        .all()
    )
    rows.reverse()
    return [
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
        for r in rows
    ]


@router.get("/definitions")
def list_strategy_definitions(db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = db.query(StrategyDefinition).order_by(StrategyDefinition.id.asc()).all()
    return {
        "strategies": [
            {
                "code": r.code,
                "name": r.name,
                "stage": r.stage,
                "horizon": r.horizon,
                "timeframe": r.timeframe,
                "description": r.description,
                "is_enabled": r.is_enabled,
            }
            for r in rows
        ],
        "regime_strategy_map": REGIME_STRATEGY_MAP,
        "experimental_scoring_weights": DEFAULT_EXPERIMENTAL_WEIGHTS,
    }


@router.get("/scan")
def run_multi_strategy_scan(
    stage: int = Query(default=1, ge=1, le=5),
    direction: str | None = Query(default=None),  # BUY / SELL / None
    strategy_filter: str | None = Query(default=None),
    db: Session = Depends(get_db),
    mode: str | None = Query(default=None),
) -> dict[str, Any]:
    """Scan eligible universe across all 5 initial strategies with strict mode isolation & signal safety."""
    active_mode = resolve_request_mode(db, mode)
    mode_info = get_mode_info(active_mode)
    obs_sources = OBSERVATION_SOURCES_BY_MODE[active_mode]

    universe = (
        db.query(InstrumentMaster)
        .filter(
            InstrumentMaster.exchange == "NSE",
            InstrumentMaster.segment == "CASH",
            InstrumentMaster.is_index.is_(False),
            InstrumentMaster.is_active.is_(True),
            InstrumentMaster.universe_stage <= stage,
        )
        .order_by(InstrumentMaster.trading_symbol.asc())
        .all()
    )

    candidates: list[dict[str, Any]] = []
    symbols_with_candles = 0

    for inst in universe:
        bars = _load_bars(db, inst.id, interval="5m", limit=180, mode=active_mode)
        if not bars:
            continue
        symbols_with_candles += 1
        regime = detect_market_regime(bars)
        strats = [
            evaluate_orb_breakout(inst.trading_symbol, bars, inst.exchange, regime.regime),
            evaluate_orb_retest(inst.trading_symbol, bars, inst.exchange, regime.regime),
            evaluate_vwap_pullback(inst.trading_symbol, bars, inst.exchange, regime.regime),
            evaluate_ema_trend(inst.trading_symbol, bars, inst.exchange, regime.regime),
            evaluate_volume_breakout(inst.trading_symbol, bars, inst.exchange, regime.regime),
        ]
        if strategy_filter:
            strats = [s for s in strats if s.strategy_code == strategy_filter]

        closes = [b.close for b in bars]
        rsi = compute_rsi(closes, 14)[-1]
        rvol = compute_relative_volume(bars[-1], bars)
        obs = (
            db.query(MarketObservation)
            .filter(
                MarketObservation.instrument_id == inst.id,
                MarketObservation.source.in_(obs_sources),
            )
            .order_by(MarketObservation.received_at.desc())
            .first()
        )
        score = compute_combined_score(
            symbol=inst.trading_symbol,
            strategy_results=strats,
            regime=regime.regime,
            rsi14=rsi,
            rvol=rvol.relative_volume if rvol.available else None,
            sector_rel_strength_pct=0.0 if obs else None,
            liquidity_ok=(float(obs.traded_value) >= 10_000_000) if (obs and obs.traded_value is not None) else True,
        )

        primary = next((s for s in strats if s.state == "CONFIRMED BY RULES"), None) or next(
            (s for s in strats if s.state in ("POTENTIAL BUY", "POTENTIAL SELL", "PENDING")), strats[0] if strats else None
        )
        if not primary:
            continue
        if direction and primary.direction != direction.upper():
            continue

        safe_primary = apply_signal_mode_safety(primary.to_dict(), active_mode)
        safe_all = [apply_signal_mode_safety(s.to_dict(), active_mode) for s in strats]

        candidates.append(
            {
                "symbol": inst.trading_symbol,
                "company_name": inst.company_name,
                "sector": inst.sector or "Unclassified",
                "last_close": bars[-1].close,
                "regime": regime.regime,
                "primary_strategy": safe_primary,
                "strategies": safe_all,
                "combined_score": score.to_dict(),
                "data_mode": active_mode,
                "data_classification": mode_info["data_classification"],
                "data_source": bars[-1].source,
                "live_actionable": safe_primary["live_actionable"],
                "timestamp": bars[-1].timestamp.isoformat(),
            }
        )

    candidates.sort(key=lambda c: abs(c["combined_score"]["net_score"] or 0), reverse=True)
    return {
        "data_mode": active_mode,
        "data_mode_info": mode_info,
        "live_signals_blocked": active_mode != "GROWW_LIVE",
        "signal_safety_notice": (
            None
            if active_mode == "GROWW_LIVE"
            else f"{mode_info['label']} ({mode_info['data_classification']}): Live actionable trade recommendations are blocked (WAIT / NO TRADE). Technical rule evaluations are shown strictly for evaluation/simulation."
        ),
        "universe_total": len(universe),
        "symbols_with_5m_candles": symbols_with_candles,
        "candidates_count": len(candidates),
        "candidates": candidates,
        "empty_state_reason": (
            None
            if symbols_with_candles > 0
            else (
                "No stored Groww live 5-minute OHLCV candles found (Groww free plan returns HTTP 403 for market data). Switch to DEMO FEED or SIMULATION to evaluate strategies."
                if active_mode == "GROWW_LIVE"
                else f"No stored 5-minute OHLCV candles found in {mode_info['label']} mode. Sync Demo Watchlist or Seed Simulation Fixtures first."
            )
        ),
    }


@router.get("/short-term")
def short_term_opportunities(
    db: Session = Depends(get_db),
    mode: str | None = Query(default=None),
) -> dict[str, Any]:
    """Separate Same-Day-to-2-Trading-Days Delivery Module (Spec §32 — LONG ONLY)."""
    active_mode = resolve_request_mode(db, mode)
    mode_info = get_mode_info(active_mode)
    universe = (
        db.query(InstrumentMaster)
        .filter_by(exchange="NSE", segment="CASH", is_index=False, is_active=True)
        .filter(InstrumentMaster.universe_stage <= 1)
        .all()
    )
    results: list[dict[str, Any]] = []
    covered = 0
    for inst in universe:
        daily = _load_bars(db, inst.id, interval="1d", limit=60, mode=active_mode)
        if not daily:
            continue
        covered += 1
        res = evaluate_short_term_delivery(inst.trading_symbol, daily, exchange=inst.exchange)
        safe = apply_signal_mode_safety(res.to_dict(), active_mode)
        results.append({"company_name": inst.company_name, "sector": inst.sector, **safe})

    return {
        "data_mode": active_mode,
        "data_mode_info": mode_info,
        "module": "SHORT_TERM_SAME_DAY_TO_2_TRADING_DAYS",
        "policy": "DELIVERY LONG ONLY — Overnight shorting is prohibited in this module (Spec §32).",
        "universe_total": len(universe),
        "symbols_with_daily_candles": covered,
        "opportunities": results,
    }


@router.post("/trade-plan/evaluate")
def evaluate_trade_plan_endpoint(req: TradePlanRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Run Central Risk Management Veto, realistic Indian cost calculation, and position sizing."""
    settings_row = db.query(UserSetting).first()
    total_cap = (
        Decimal(str(req.override_capital))
        if req.override_capital is not None
        else (settings_row.total_trading_capital if settings_row else None)
    )
    avail_cap = (
        Decimal(str(req.override_capital))
        if req.override_capital is not None
        else (settings_row.available_capital if settings_row else None)
    )
    max_risk_amt = (
        Decimal(str(req.override_max_risk_amount))
        if req.override_max_risk_amount is not None
        else (settings_row.max_risk_per_trade_amount if settings_row else None)
    )

    profile = RiskProfile(
        total_trading_capital=total_cap,
        available_capital=avail_cap,
        max_risk_per_trade_amount=max_risk_amt,
        max_risk_per_trade_pct=settings_row.max_risk_per_trade_pct if settings_row else None,
        max_daily_loss=settings_row.max_daily_loss if settings_row else None,
        max_trades_per_day=settings_row.max_trades_per_day if settings_row else None,
        max_simultaneous_positions=settings_row.max_simultaneous_positions if settings_row else None,
        max_capital_exposure_pct=settings_row.max_capital_exposure_pct if settings_row else None,
        max_sector_exposure_pct=settings_row.max_sector_exposure_pct if settings_row else None,
        min_net_rr_ratio=settings_row.min_net_rr_ratio if settings_row else 2.0,
        max_consecutive_losses=settings_row.max_consecutive_losses if settings_row else None,
        min_liquidity_traded_value=settings_row.min_liquidity_traded_value if settings_row else Decimal("10000000"),
        max_spread_pct=settings_row.max_spread_pct if settings_row else 0.25,
    )
    cand = TradeCandidateInput(
        symbol=req.symbol.upper(),
        exchange=req.exchange.upper(),
        direction=req.direction.upper(),
        strategy_code=req.strategy_code,
        entry_price=Decimal(str(req.entry_price)),
        stop_loss=Decimal(str(req.stop_loss)),
        stop_method=req.stop_method,
        target_1=Decimal(str(req.target_1)) if req.target_1 is not None else None,
        target_2=Decimal(str(req.target_2)) if req.target_2 is not None else None,
        product=req.product.upper(),
        data_fresh=req.data_fresh,
        volume_available=req.volume_available,
        candle_complete=req.candle_complete,
        traded_value=Decimal(str(req.traded_value)) if req.traded_value is not None else None,
        spread_pct=req.spread_pct,
        extension_pct=req.extension_pct,
    )
    return evaluate_risk_and_trade_plan(cand, profile, CostSchedule()).to_dict()


@router.get("/costs/estimate")
def estimate_costs(
    entry_price: float,
    exit_price: float,
    quantity: int,
    direction: str = "BUY",
    product: str = "INTRADAY",
) -> dict[str, Any]:
    return calculate_roundtrip_charges(
        Decimal(str(entry_price)), Decimal(str(exit_price)), quantity, direction, product
    ).to_dict()


@router.get("/premarket")
def premarket_intelligence(
    db: Session = Depends(get_db),
    mode: str | None = Query(default=None),
    stage: int = Query(default=1, ge=1, le=5),
) -> dict[str, Any]:
    return build_premarket_intelligence_report(db, mode=mode, stage=stage)


@router.get("/ranking")
def whole_market_ranking(
    db: Session = Depends(get_db),
    mode: str | None = Query(default=None),
    stage: int = Query(default=1, ge=1, le=5),
    interval: str = Query(default="5m"),
) -> dict[str, Any]:
    return build_whole_market_ranking(db, mode=mode, stage=stage, interval=interval)


@router.get("/intraday-suite/{symbol}")
def evaluate_full_intraday_suite(
    symbol: str,
    db: Session = Depends(get_db),
    mode: str | None = Query(default=None),
    interval: str = Query(default="5m"),
) -> dict[str, Any]:
    active_mode = resolve_request_mode(db, mode)
    candle_sources = CANDLE_SOURCES_BY_MODE[active_mode]
    sym = symbol.upper().strip()
    inst = db.query(InstrumentMaster).filter_by(exchange="NSE", segment="CASH", trading_symbol=sym).first()
    bars: list[CandleBar] = []
    if inst:
        rows = (
            db.query(OHLCVCandle)
            .filter(OHLCVCandle.instrument_id == inst.id, OHLCVCandle.interval == interval, OHLCVCandle.source.in_(candle_sources))
            .order_by(OHLCVCandle.timestamp.desc())
            .limit(120)
            .all()
        )
        rows.reverse()
        bars, _ = filter_continuous_session_bars(
            [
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
                )
                for r in rows
            ]
        )

    regime = detect_market_regime(bars[-60:]).regime if len(bars) >= 30 else "UNCERTAIN"
    short_elig = check_indian_short_eligibility(
        symbol=sym,
        exchange="NSE",
        is_halted=bool(inst.is_halted) if inst else False,
        is_active=bool(inst.is_active) if inst else True,
        ltp=bars[-1].close if bars else None,
        upper_circuit=float(inst.upper_circuit) if (inst and inst.upper_circuit) else None,
    )
    long_out = []
    short_out = []
    for code, meta in INTRADAY_STRATEGY_REGISTRY.items():
        res = evaluate_any_intraday_strategy(
            code, sym, bars, exchange="NSE", regime=regime, eligibility=short_elig if meta["side"] == "SHORT" else None
        )
        d = apply_signal_mode_safety(res.to_dict(), active_mode)
        d["order_action"] = meta["order_action"]
        if meta["side"] == "LONG":
            long_out.append(d)
        else:
            short_out.append(d)

    return {
        "symbol": sym,
        "data_mode": active_mode,
        "regime": regime,
        "candles_used": len(bars),
        "short_eligibility": short_elig,
        "long_strategies": long_out,
        "short_strategies": short_out,
    }
