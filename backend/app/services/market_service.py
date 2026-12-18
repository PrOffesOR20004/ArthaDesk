"""Market Overview, Sector Analyser, Progressive Stock Screener, and Daily Trading Plan Services.

Strictly enforces data-mode isolation across GROWW_LIVE, DEMO_FEED, HISTORICAL, and SIMULATION.
- Never fabricates market prices, volume, breadth, or sector rankings when data is unavailable.
- Returns `None` (displayed as `N/A`, never `0`) for advancing/declining/unchanged when covered_count == 0.
- Keeps Market Regime `UNCERTAIN` and Adaptive Guidance `WAIT / NO TRADE` when valid candles are absent.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.config import IST
from app.models.tables import (
    BrokerConnection,
    DailyMarketReport,
    InstrumentMaster,
    MarketIndexSnapshot,
    MarketObservation,
    OHLCVCandle,
)
from app.providers.groww.instruments import CONSTITUENT_SOURCE_DATE, SUPPORTED_INDICES, SUPPORTED_SECTORS
from app.quant.data_quality import CandleBar, get_market_phase
from app.quant.market_regime import detect_market_regime
from app.services.data_mode import (
    CANDLE_SOURCES_BY_MODE,
    INDEX_SOURCES_BY_MODE,
    OBSERVATION_SOURCES_BY_MODE,
    compute_freshness_status,
    get_mode_info,
    resolve_request_mode,
)


def _latest_observations_by_instrument(db: Session, mode: str) -> dict[int, MarketObservation]:
    """Return exact latest observation per instrument_id using SQL max(id) — zero LIMIT clipping."""
    from sqlalchemy import func

    allowed_sources = OBSERVATION_SOURCES_BY_MODE[mode]
    subq = (
        db.query(
            MarketObservation.instrument_id,
            func.max(MarketObservation.id).label("max_id"),
        )
        .filter(MarketObservation.source.in_(allowed_sources))
        .group_by(MarketObservation.instrument_id)
        .subquery()
    )
    rows = db.query(MarketObservation).join(subq, MarketObservation.id == subq.c.max_id).all()
    return {r.instrument_id: r for r in rows}


def get_market_overview(
    db: Session, universe_stage: int = 1, mode: str | None = None
) -> dict[str, Any]:
    active_mode = resolve_request_mode(db, mode)
    mode_info = get_mode_info(active_mode)
    conn = db.query(BrokerConnection).filter_by(provider="groww").first()
    groww_live_entitled = bool(conn and conn.status == "CONNECTED" and conn.entitlement_live_data)
    provider_status = (
        ("CONNECTED" if groww_live_entitled else (conn.status if conn else "DISCONNECTED"))
        if active_mode == "GROWW_LIVE"
        else active_mode
    )
    market_phase = get_market_phase()
    index_sources = INDEX_SOURCES_BY_MODE[active_mode]
    candle_sources = CANDLE_SOURCES_BY_MODE[active_mode]

    # Benchmark Indices strictly filtered by active data mode
    indices_data: list[dict[str, Any]] = []
    for sym, name, exch in SUPPORTED_INDICES:
        snap = (
            db.query(MarketIndexSnapshot)
            .filter(
                MarketIndexSnapshot.symbol == sym,
                MarketIndexSnapshot.exchange == exch,
                MarketIndexSnapshot.source.in_(index_sources),
            )
            .order_by(desc(MarketIndexSnapshot.recorded_at))
            .first()
        )
        freshness = (
            compute_freshness_status(snap.provider_timestamp or snap.recorded_at, active_mode, market_phase["is_open"])
            if snap
            else "UNAVAILABLE"
        )
        indices_data.append(
            {
                "symbol": sym,
                "name": name,
                "exchange": exch,
                "available": snap is not None,
                "value": float(snap.value) if snap else None,
                "open": float(snap.open_value) if (snap and snap.open_value) else None,
                "high": float(snap.high_value) if (snap and snap.high_value) else None,
                "low": float(snap.low_value) if (snap and snap.low_value) else None,
                "prev_close": float(snap.prev_close) if (snap and snap.prev_close) else None,
                "change_abs": float(snap.change_abs) if (snap and snap.change_abs is not None) else None,
                "change_pct": snap.change_pct if snap else None,
                "source": snap.source if snap else "UNAVAILABLE",
                "provider_name": mode_info["provider_name"] if snap else "UNAVAILABLE",
                "data_mode": active_mode,
                "data_classification": snap.data_classification if snap else "UNAVAILABLE",
                "freshness_status": freshness,
                "is_delayed": mode_info["is_delayed"],
                "delay_minutes": mode_info["delay_minutes"],
                "timestamp": snap.provider_timestamp.isoformat() if (snap and snap.provider_timestamp) else None,
                "retrieved_at": snap.recorded_at.isoformat() if snap else None,
                "timezone": "Asia/Kolkata",
            }
        )

    # Universe equities & breadth strictly filtered by active data mode
    universe = (
        db.query(InstrumentMaster)
        .filter(
            InstrumentMaster.exchange == "NSE",
            InstrumentMaster.segment == "CASH",
            InstrumentMaster.is_index.is_(False),
            InstrumentMaster.is_active.is_(True),
            InstrumentMaster.universe_stage <= universe_stage,
        )
        .all()
    )
    obs_map = _latest_observations_by_instrument(db, active_mode)

    rows_with_obs: list[dict[str, Any]] = []
    adv = dec = unch = 0
    latest_retrieved: datetime | None = None
    latest_provider_ts: datetime | None = None

    for inst in universe:
        obs = obs_map.get(inst.id)
        if not obs:
            continue
        if latest_retrieved is None or obs.received_at > latest_retrieved:
            latest_retrieved = obs.received_at
        if obs.provider_timestamp and (latest_provider_ts is None or obs.provider_timestamp > latest_provider_ts):
            latest_provider_ts = obs.provider_timestamp

        chg = obs.change_pct
        if chg is not None:
            if chg > 0.05:
                adv += 1
            elif chg < -0.05:
                dec += 1
            else:
                unch += 1
        # Never report FRESH_LIVE when provider timestamp is missing (fixes FRESH_LIVE · Never defect)
        eff_ts = obs.provider_timestamp or obs.received_at
        freshness = (
            compute_freshness_status(eff_ts, active_mode, market_phase["is_open"])
            if eff_ts is not None
            else "UNAVAILABLE"
        )
        # Compute verified turnover ONLY from genuine positive volume (never invent volume)
        verified_tv = (
            float(obs.traded_value)
            if (obs.traded_value is not None and float(obs.traded_value) > 0)
            else (
                round(float(obs.ltp) * int(obs.volume), 2)
                if (obs.volume is not None and int(obs.volume) > 0 and float(obs.ltp) > 0)
                else None
            )
        )
        rows_with_obs.append(
            {
                "symbol": inst.trading_symbol,
                "company_name": inst.company_name,
                "exchange": inst.exchange,
                "sector": inst.sector or "Unclassified",
                "ltp": float(obs.ltp),
                "change_abs": float(obs.change_abs) if obs.change_abs is not None else None,
                "change_pct": obs.change_pct,
                "volume": obs.volume,
                "traded_value": verified_tv,
                "source": obs.source,
                "provider_name": mode_info["provider_name"],
                "data_mode": active_mode,
                "data_classification": obs.data_classification,
                "quality_status": obs.quality_status,
                "freshness_status": freshness,
                "is_delayed": mode_info["is_delayed"],
                "delay_minutes": mode_info["delay_minutes"],
                "timestamp": eff_ts.isoformat() if eff_ts else None,
                "retrieved_at": obs.received_at.isoformat() if obs.received_at else None,
                "timezone": "Asia/Kolkata",
            }
        )

    covered = len(rows_with_obs)
    data_available = covered > 0
    # Section 3: Return None (rendered as N/A, NEVER 0) when covered == 0!
    ad_ratio = (
        (round(adv / dec, 2) if dec > 0 else (float(adv) if adv > 0 else None))
        if data_available
        else None
    )

    gainers = sorted([r for r in rows_with_obs if r["change_pct"] is not None], key=lambda x: x["change_pct"], reverse=True)[:8]
    losers = sorted([r for r in rows_with_obs if r["change_pct"] is not None], key=lambda x: x["change_pct"])[:8]
    most_active = sorted(
        [r for r in rows_with_obs if r["traded_value"] is not None and r["traded_value"] > 0 and (r["volume"] or 0) > 0],
        key=lambda x: x["traded_value"],
        reverse=True,
    )[:8]

    # Market Regime from NIFTY 5m candles strictly in active data mode
    nifty_inst = db.query(InstrumentMaster).filter_by(exchange="NSE", trading_symbol="NIFTY").first()
    regime_dict: dict[str, Any]
    if nifty_inst:
        nifty_rows = (
            db.query(OHLCVCandle)
            .filter(
                OHLCVCandle.instrument_id == nifty_inst.id,
                OHLCVCandle.interval == "5m",
                OHLCVCandle.source.in_(candle_sources),
            )
            .order_by(OHLCVCandle.timestamp.desc())
            .limit(80)
            .all()
        )
        nifty_rows.reverse()
        bars = [
            CandleBar(
                timestamp=r.timestamp.replace(tzinfo=timezone.utc) if r.timestamp.tzinfo is None else r.timestamp,
                open=float(r.open),
                high=float(r.high),
                low=float(r.low),
                close=float(r.close),
                volume=r.volume,
                is_complete=r.is_complete,
                volume_source=r.volume_source,
                source=r.source,
            )
            for r in nifty_rows
        ]
        regime_dict = detect_market_regime(bars, ad_ratio=ad_ratio).to_dict()
    else:
        regime_dict = detect_market_regime([], ad_ratio=ad_ratio).to_dict()

    if not data_available:
        regime_dict["action_guidance"] = "WAIT / NO TRADE"
    elif active_mode != "GROWW_LIVE":
        regime_dict["live_action_guidance"] = "WAIT / NO TRADE"
        regime_dict["mode_note"] = (
            f"{mode_info['label']} ({mode_info['data_classification']}): regime computed for evaluation/study only. "
            "Live trading guidance remains WAIT / NO TRADE."
        )

    if data_available:
        empty_reason = None
    elif active_mode == "GROWW_LIVE":
        empty_reason = (
            "Groww live market-data entitlement is unavailable (HTTP 403 on free Groww API plan; requires ₹499/mo + 18% GST). "
            "Switch to DEMO FEED in the top bar to evaluate ArthaDesk with genuine delayed Yahoo Finance NSE/BSE data, or use SIMULATION mode."
        )
    elif active_mode == "DEMO_FEED":
        empty_reason = (
            "DEMO FEED is active, but no delayed Yahoo Finance watchlist observations have been synced yet. "
            "Click 'Sync Demo Watchlist' to fetch genuine ~15m delayed NSE/BSE data."
        )
    elif active_mode == "SIMULATION":
        empty_reason = (
            "SIMULATION mode is active, but no deterministic fixtures have been seeded yet. "
            "Click 'Seed Simulation Fixtures' to populate clearly labelled SIMULATED test sessions."
        )
    else:
        empty_reason = "No stored historical observations available for this universe."

    return {
        "data_mode": active_mode,
        "data_mode_info": mode_info,
        "provider_status": provider_status,
        "groww_live_entitled": groww_live_entitled,
        "market_phase": market_phase,
        "last_updated_at": latest_retrieved.isoformat() if latest_retrieved else None,
        "latest_data_timestamp": latest_provider_ts.isoformat() if latest_provider_ts else None,
        "indices": indices_data,
        "breadth": {
            "universe_label": f"Stage {universe_stage} (NIFTY 50 + Leaders)" if universe_stage == 1 else f"Stage <= {universe_stage}",
            "universe_total": len(universe),
            "covered_count": covered,
            "coverage_pct": round(covered / len(universe) * 100.0, 1) if universe else 0.0,
            "advancing": adv if data_available else None,
            "declining": dec if data_available else None,
            "unchanged": unch if data_available else None,
            "ad_ratio": ad_ratio,
            "data_available": data_available,
            "data_mode": active_mode,
            "data_classification": mode_info["data_classification"] if data_available else "UNAVAILABLE",
        },
        "regime": regime_dict,
        "top_gainers": gainers,
        "top_losers": losers,
        "most_active": most_active,
        "empty_state_reason": empty_reason,
    }


def get_sector_analysis(db: Session, mode: str | None = None) -> dict[str, Any]:
    active_mode = resolve_request_mode(db, mode)
    mode_info = get_mode_info(active_mode)
    market_phase = get_market_phase()
    obs_map = _latest_observations_by_instrument(db, active_mode)
    index_sources = INDEX_SOURCES_BY_MODE[active_mode]

    nifty_snap = (
        db.query(MarketIndexSnapshot)
        .filter(
            MarketIndexSnapshot.symbol == "NIFTY",
            MarketIndexSnapshot.exchange == "NSE",
            MarketIndexSnapshot.source.in_(index_sources),
        )
        .order_by(desc(MarketIndexSnapshot.recorded_at))
        .first()
    )
    nifty_chg = nifty_snap.change_pct if nifty_snap else None

    sectors: list[dict[str, Any]] = []
    for sec in SUPPORTED_SECTORS:
        members = (
            db.query(InstrumentMaster)
            .filter_by(exchange="NSE", segment="CASH", sector=sec, is_active=True)
            .all()
        )
        member_rows: list[dict[str, Any]] = []
        adv = dec = 0
        chgs: list[float] = []
        for m in members:
            obs = obs_map.get(m.id)
            if obs:
                c = obs.change_pct
                if c is not None:
                    chgs.append(c)
                    if c > 0.05:
                        adv += 1
                    elif c < -0.05:
                        dec += 1
                freshness = compute_freshness_status(obs.provider_timestamp or obs.received_at, active_mode, market_phase["is_open"])
                member_rows.append(
                    {
                        "symbol": m.trading_symbol,
                        "company_name": m.company_name,
                        "ltp": float(obs.ltp),
                        "change_pct": c,
                        "volume": obs.volume,
                        "source": obs.source,
                        "data_classification": obs.data_classification,
                        "freshness_status": freshness,
                        "timestamp": obs.provider_timestamp.isoformat() if obs.provider_timestamp else obs.received_at.isoformat(),
                        "retrieved_at": obs.received_at.isoformat(),
                    }
                )
            else:
                member_rows.append(
                    {
                        "symbol": m.trading_symbol,
                        "company_name": m.company_name,
                        "ltp": None,
                        "change_pct": None,
                        "volume": None,
                        "source": "UNAVAILABLE",
                        "data_classification": "UNAVAILABLE",
                        "freshness_status": "UNAVAILABLE",
                        "timestamp": None,
                        "retrieved_at": None,
                    }
                )

        has_data = len(chgs) > 0
        total_m = len(members)
        covered_m = len(chgs)
        cov_pct = round(covered_m / total_m * 100.0, 1) if total_m > 0 else 0.0
        sufficient_cov = covered_m >= 2 and cov_pct >= 50.0
        confidence_status = (
            "VERIFIED"
            if sufficient_cov
            else ("PROVISIONAL" if covered_m >= 2 else ("INSUFFICIENT COVERAGE" if covered_m == 1 else "UNAVAILABLE"))
        )

        avg_chg = round(sum(chgs) / len(chgs), 2) if has_data else None
        rel_strength = round(avg_chg - nifty_chg, 2) if (avg_chg is not None and nifty_chg is not None) else None
        state = "UNAVAILABLE"
        if avg_chg is not None:
            if not sufficient_cov:
                # Section 16 rule: NEVER label a sector STRONGEST / WEAKEST when <50% or <2 constituents are covered!
                state = "PROVISIONAL" if covered_m >= 2 else "INSUFFICIENT COVERAGE"
            elif avg_chg >= 0.75 and adv > dec:
                state = "STRONGEST"
            elif avg_chg <= -0.75 and dec > adv:
                state = "WEAKEST"
            elif avg_chg > 0:
                state = "IMPROVING"
            else:
                state = "WEAKENING"

        sectors.append(
            {
                "sector": sec,
                "constituents_total": total_m,
                "eligible_constituents": total_m,
                "constituents_covered": covered_m,
                "coverage_pct": cov_pct,
                "confidence_status": confidence_status,
                "avg_change_pct": avg_chg,
                "relative_strength_vs_nifty": rel_strength,
                "advancing": adv if has_data else None,
                "declining": dec if has_data else None,
                "momentum_state": state,
                "constituents": sorted(member_rows, key=lambda x: x["change_pct"] if x["change_pct"] is not None else -999, reverse=True),
            }
        )

    sectors.sort(key=lambda s: s["avg_change_pct"] if s["avg_change_pct"] is not None else -999, reverse=True)
    return {
        "data_mode": active_mode,
        "data_mode_info": mode_info,
        "constituent_source_date": CONSTITUENT_SOURCE_DATE,
        "nifty_change_pct": nifty_chg,
        "sectors": sectors,
        "workflow_note": (
            f"Sector rotation computed strictly from {mode_info['provider_name']} ({mode_info['data_classification']}). "
            "Strong sector alone does not imply every member is a BUY."
        ),
    }


def run_stock_screener(
    db: Session,
    stage: int = 1,
    sector: str | None = None,
    min_change_pct: float | None = None,
    max_change_pct: float | None = None,
    min_traded_value: float | None = None,
    search: str | None = None,
    mode: str | None = None,
) -> dict[str, Any]:
    active_mode = resolve_request_mode(db, mode)
    mode_info = get_mode_info(active_mode)
    market_phase = get_market_phase()

    q = db.query(InstrumentMaster).filter(
        InstrumentMaster.exchange == "NSE",
        InstrumentMaster.segment == "CASH",
        InstrumentMaster.is_index.is_(False),
        InstrumentMaster.is_active.is_(True),
        InstrumentMaster.universe_stage <= stage,
    )
    if sector:
        q = q.filter(InstrumentMaster.sector == sector)
    if search:
        like = f"%{search.upper()}%"
        q = q.filter((InstrumentMaster.trading_symbol.ilike(like)) | (InstrumentMaster.company_name.ilike(like)))

    instruments = q.order_by(InstrumentMaster.trading_symbol.asc()).all()
    obs_map = _latest_observations_by_instrument(db, active_mode)

    matched: list[dict[str, Any]] = []
    covered = 0
    for inst in instruments:
        obs = obs_map.get(inst.id)
        chg = obs.change_pct if obs else None
        tv = float(obs.traded_value) if (obs and obs.traded_value is not None) else None
        if obs:
            covered += 1

        if min_change_pct is not None and (chg is None or chg < min_change_pct):
            continue
        if max_change_pct is not None and (chg is None or chg > max_change_pct):
            continue
        if min_traded_value is not None and (tv is None or tv < min_traded_value):
            continue

        freshness = (
            compute_freshness_status(obs.provider_timestamp or obs.received_at, active_mode, market_phase["is_open"])
            if obs
            else "UNAVAILABLE"
        )
        matched.append(
            {
                "symbol": inst.trading_symbol,
                "groww_symbol": inst.groww_symbol,
                "company_name": inst.company_name,
                "exchange": inst.exchange,
                "sector": inst.sector or "Unclassified",
                "universe_stage": inst.universe_stage,
                "ltp": float(obs.ltp) if obs else None,
                "change_pct": chg,
                "volume": obs.volume if obs else None,
                "traded_value": tv,
                "source": obs.source if obs else "UNAVAILABLE",
                "provider_name": mode_info["provider_name"] if obs else "UNAVAILABLE",
                "data_mode": active_mode,
                "data_classification": obs.data_classification if obs else "UNAVAILABLE",
                "quality_status": obs.quality_status if obs else "UNAVAILABLE",
                "freshness_status": freshness,
                "timestamp": (obs.provider_timestamp.isoformat() if obs.provider_timestamp else obs.received_at.isoformat()) if obs else None,
                "retrieved_at": obs.received_at.isoformat() if obs else None,
            }
        )

    stage_labels = {
        1: "Stage 1 — NIFTY 50 + Leaders",
        2: "Stage 2 — NIFTY 100",
        3: "Stage 3 — NIFTY 200",
        4: "Stage 4 — NIFTY 500",
        5: "Stage 5 — All Active Groww NSE Cash Equities",
    }
    return {
        "data_mode": active_mode,
        "data_mode_info": mode_info,
        "universe_label": stage_labels.get(stage, f"Stage {stage}"),
        "universe_total": len(instruments),
        "live_data_covered": covered,
        "matched_count": len(matched),
        "last_scan_at": datetime.now(timezone.utc).isoformat(),
        "items": matched,
    }


def get_daily_trading_plan(
    db: Session, target_date: date | None = None, mode: str | None = None
) -> dict[str, Any]:
    active_mode = resolve_request_mode(db, mode)
    s_date = target_date or datetime.now(IST).date()
    phase = get_market_phase()
    overview = get_market_overview(db, universe_stage=1, mode=active_mode)
    sectors = get_sector_analysis(db, mode=active_mode)

    report = db.query(DailyMarketReport).filter_by(session_date=s_date).first()
    return {
        "data_mode": active_mode,
        "data_mode_info": overview["data_mode_info"],
        "session_date": s_date.isoformat(),
        "market_phase": phase,
        "provider_status": overview["provider_status"],
        "workflow_stages": {
            "pre_market": {
                "title": "Pre-Market Briefing (Before 09:15 IST)",
                "nifty_snapshot": next((i for i in overview["indices"] if i["symbol"] == "NIFTY"), None),
                "banknifty_snapshot": next((i for i in overview["indices"] if i["symbol"] == "BANKNIFTY"), None),
                "global_and_vix_note": "GIFT NIFTY, India VIX, and overnight corporate news require verified feed configuration; unavailable items are never fabricated.",
                "bullish_watchlist": [g["symbol"] for g in overview["top_gainers"][:5]],
                "bearish_watchlist": [l["symbol"] for l in overview["top_losers"][:5]],
                "avoid_caution": ["Avoid opening entries during the first 15 minutes (09:15–09:30 IST)."],
            },
            "opening_observation": {
                "title": "Opening Observation (09:15–09:30 IST)",
                "rule": "Observe completed first 15-minute range (ORH/ORL). Do not confirm ORB breakouts before 09:30 IST.",
                "is_active_now": phase["is_opening_range"],
            },
            "post_opening_range_scan": {
                "title": "Post-Opening-Range Scan (After 09:30 IST)",
                "regime": overview["regime"],
                "leading_sectors": [s["sector"] for s in sectors["sectors"][:3] if s["avg_change_pct"] is not None],
                "lagging_sectors": [s["sector"] for s in sectors["sectors"][-3:] if s["avg_change_pct"] is not None],
            },
            "end_of_day_report": {
                "stored": report is not None,
                "lessons_recorded": report.lessons_recorded if report else None,
                "stocks_scanned_count": report.stocks_scanned_count if report else overview["breadth"]["covered_count"],
            },
        },
    }
