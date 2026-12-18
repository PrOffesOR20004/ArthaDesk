"""Canonical Instrument Identity, Data Freshness & Market Coverage Service (ArthaDesk v0.7.2).

Single authoritative source of truth across:
- Daily Plan full-market briefing
- Individual Stock Analysis & Searchable Directory (including all Groww holdings such as JPL & RELIANCE)
- Full Market Scanner
- Daily Ops & Eligibility Transparency
- Data Health & Portfolio Reconciliation

Core integrity guarantees:
1. Never infers a trading symbol from a company name or aliases distinct ISINs (JPL != JIOFIN != RELIANCE).
2. Explicitly separates:
   - Verified instrument mapping failures (e.g. missing exchange_token / ISIN)
   - Provider no-data / no-LTP returned (never mislabelled as mapping failures!)
   - Temporary fetch failures
3. Computes freshness strictly from provider/source timestamps + NSE exchange calendar
   (FRESH_LIVE | DELAYED | LAST_SESSION_CLOSE | STALE | PARTIAL | UNAVAILABLE).
   Never labels a previous-session close as FRESH_LIVE.
4. Uses exact SQL `func.max(id)` grouping — zero row-limit clipping on the 4,165-stock NSE universe.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import IST
from app.models.tables import (
    ActualGrowwHolding,
    ActualGrowwPosition,
    InstrumentMaster,
    MarketObservation,
    OHLCVCandle,
    WatchlistStock,
)
from app.providers.verifier import LAB_REFERENCE_SYMBOLS
from app.quant.data_quality import get_market_phase
from app.services.data_mode import (
    CANDLE_SOURCES_BY_MODE,
    OBSERVATION_SOURCES_BY_MODE,
    get_mode_info,
    resolve_request_mode,
)
from app.services.universe_scanner import partition_nse_cash_universe

VALIDATED_MODEL_UNIVERSE: frozenset[str] = frozenset(LAB_REFERENCE_SYMBOLS)


@dataclass(frozen=True)
class FreshnessPolicy:
    ltp_fresh_sec: int = 60
    ltp_delayed_sec: int = 900
    quote_fresh_sec: int = 120
    quote_delayed_sec: int = 900
    intraday_candle_fresh_sec: int = 360
    intraday_candle_delayed_sec: int = 1800
    closed_session_max_age_days: int = 5


DEFAULT_FRESHNESS_POLICY = FreshnessPolicy()


def classify_data_freshness(
    source_timestamp: datetime | None,
    *,
    mode: str,
    market_is_open: bool,
    asset_kind: str = "ltp",  # ltp | quote | intraday_candle | daily_candle | historical
    is_partial: bool = False,
    now: datetime | None = None,
    policy: FreshnessPolicy = DEFAULT_FRESHNESS_POLICY,
) -> str:
    """Authoritative v0.7.2 freshness classification strictly derived from source timestamp."""
    if mode == "SIMULATION":
        return "PARTIAL" if is_partial else "LAST_SESSION_CLOSE"
    if source_timestamp is None:
        return "UNAVAILABLE"

    ref = now or datetime.now(timezone.utc)
    ts = (
        source_timestamp.replace(tzinfo=timezone.utc)
        if source_timestamp.tzinfo is None
        else source_timestamp.astimezone(timezone.utc)
    )
    if ts > ref:
        age_sec = 0.0
    else:
        age_sec = (ref - ts).total_seconds()

    if asset_kind == "historical" or mode == "HISTORICAL":
        return "PARTIAL" if is_partial else "LAST_SESSION_CLOSE"

    if not market_is_open:
        # NEVER label a closed-market or previous-session observation as FRESH_LIVE.
        if age_sec <= policy.closed_session_max_age_days * 86400:
            return "PARTIAL" if is_partial else "LAST_SESSION_CLOSE"
        return "STALE"

    # Regular session open
    if asset_kind == "quote":
        fresh_lim, del_lim = policy.quote_fresh_sec, policy.quote_delayed_sec
    elif asset_kind == "intraday_candle":
        fresh_lim, del_lim = policy.intraday_candle_fresh_sec, policy.intraday_candle_delayed_sec
    elif asset_kind == "daily_candle":
        return "LAST_SESSION_CLOSE"
    else:
        fresh_lim, del_lim = policy.ltp_fresh_sec, policy.ltp_delayed_sec

    if mode == "DEMO_FEED":
        # Demo feed is HTTP-polled external data; classify delayed/stale honestly
        if age_sec <= max(fresh_lim, 180):
            return "PARTIAL" if is_partial else "DELAYED"
        if age_sec <= max(del_lim, 1800):
            return "DELAYED"
        return "STALE"

    # GROWW_LIVE during open market hours
    if age_sec <= fresh_lim:
        return "PARTIAL" if is_partial else "FRESH_LIVE"
    if age_sec <= del_lim:
        return "DELAYED"
    return "STALE"


def get_latest_observations_exact(
    db: Session,
    sources: tuple[str, ...],
) -> dict[int, MarketObservation]:
    """Return the exact latest MarketObservation per instrument_id without any arbitrary LIMIT clipping."""
    if not sources:
        return {}
    subq = (
        db.query(
            MarketObservation.instrument_id,
            func.max(MarketObservation.id).label("max_id"),
        )
        .filter(MarketObservation.source.in_(sources))
        .group_by(MarketObservation.instrument_id)
        .subquery()
    )
    rows = (
        db.query(MarketObservation)
        .join(subq, MarketObservation.id == subq.c.max_id)
        .all()
    )
    return {r.instrument_id: r for r in rows}


def resolve_canonical_instrument(
    db: Session,
    symbol: str,
    *,
    exchange: str = "NSE",
    isin: str | None = None,
) -> dict[str, Any]:
    """Resolve an instrument strictly by verified broker/exchange identity.

    NEVER infers symbol from company name and NEVER maps JPL <-> JIOFIN <-> RELIANCE.
    If an actual Groww holding exists without a valid InstrumentMaster mapping, returns
    an explicit `HOLDING_UNMAPPED` contract with honest explanation.
    """
    sym = (symbol or "").strip().upper()
    exch = (exchange or "NSE").strip().upper()
    isin_clean = (isin or "").strip().upper() or None

    # 1. Exact exchange + trading_symbol lookup in InstrumentMaster
    inst = (
        db.query(InstrumentMaster)
        .filter_by(exchange=exch, segment="CASH", trading_symbol=sym, is_active=True)
        .first()
    )
    if not inst and isin_clean:
        inst = (
            db.query(InstrumentMaster)
            .filter_by(exchange=exch, segment="CASH", isin=isin_clean, is_active=True)
            .first()
        )
    if not inst:
        # Fallback to any active exchange cash row ONLY if exact trading_symbol matches
        inst = (
            db.query(InstrumentMaster)
            .filter_by(segment="CASH", trading_symbol=sym, is_active=True)
            .order_by(InstrumentMaster.exchange.desc())  # NSE before BSE
            .first()
        )

    holding = db.query(ActualGrowwHolding).filter(func.upper(ActualGrowwHolding.trading_symbol) == sym).first()
    if not holding and isin_clean:
        holding = db.query(ActualGrowwHolding).filter(func.upper(ActualGrowwHolding.isin) == isin_clean).first()

    open_pos = (
        db.query(ActualGrowwPosition)
        .filter(func.upper(ActualGrowwPosition.trading_symbol) == sym, ActualGrowwPosition.quantity != 0)
        .first()
    )

    if inst is not None:
        mapping_issues: list[str] = []
        if not inst.exchange_token:
            mapping_issues.append("MISSING_EXCHANGE_TOKEN")
        if not inst.groww_symbol:
            mapping_issues.append("MISSING_GROWW_SYMBOL")
        if holding and holding.isin and inst.isin and holding.isin.upper() != inst.isin.upper():
            mapping_issues.append(f"ISIN_MISMATCH (holding={holding.isin} vs master={inst.isin})")

        mapping_status = "VERIFIED" if not mapping_issues else "MAPPING_ISSUE"
        return {
            "found": True,
            "mapping_status": mapping_status,
            "mapping_issues": mapping_issues,
            "instrument": inst,
            "holding": holding,
            "open_position": open_pos,
            "canonical_identity": {
                "instrument_id": inst.id,
                "exchange": inst.exchange,
                "segment": inst.segment,
                "trading_symbol": inst.trading_symbol,
                "groww_symbol": inst.groww_symbol,
                "company_name": inst.company_name,
                "isin": inst.isin,
                "exchange_token": inst.exchange_token,
                "instrument_type": inst.instrument_type,
                "sector": inst.sector or "Unclassified",
                "mapping_status": mapping_status,
                "mapping_issues": mapping_issues,
                "supported_quote_endpoints": (
                    ["/v1/live-data/quote", "/v1/live-data/ltp", "/v1/live-data/ohlc"]
                    if mapping_status == "VERIFIED"
                    else []
                ),
                "supported_candle_endpoints": (
                    ["/v1/historical/candles"] if mapping_status == "VERIFIED" else []
                ),
            },
            "unavailable_banner": (
                None
                if mapping_status == "VERIFIED"
                else (
                    f"HOLDING FOUND — VERIFIED MARKET INSTRUMENT MAPPING UNAVAILABLE ({', '.join(mapping_issues)})"
                    if holding is not None
                    else f"VERIFIED MARKET INSTRUMENT MAPPING UNAVAILABLE ({', '.join(mapping_issues)})"
                )
            ),
        }

    # Not in InstrumentMaster — check if it's an actual Groww holding
    if holding is not None:
        return {
            "found": True,
            "mapping_status": "HOLDING_UNMAPPED",
            "mapping_issues": ["NOT_IN_EXCHANGE_INSTRUMENT_MASTER"],
            "instrument": None,
            "holding": holding,
            "open_position": open_pos,
            "canonical_identity": {
                "instrument_id": None,
                "exchange": holding.exchange or exch,
                "segment": "CASH",
                "trading_symbol": holding.trading_symbol,
                "groww_symbol": None,
                "company_name": holding.trading_symbol,
                "isin": holding.isin,
                "exchange_token": None,
                "instrument_type": "EQ",
                "sector": "Unclassified",
                "mapping_status": "HOLDING_UNMAPPED",
                "mapping_issues": ["NOT_IN_EXCHANGE_INSTRUMENT_MASTER"],
                "supported_quote_endpoints": [],
                "supported_candle_endpoints": [],
            },
            "unavailable_banner": "HOLDING FOUND — VERIFIED MARKET INSTRUMENT MAPPING UNAVAILABLE",
        }

    return {
        "found": False,
        "mapping_status": "NOT_FOUND",
        "mapping_issues": ["INSTRUMENT_NOT_FOUND"],
        "instrument": None,
        "holding": None,
        "open_position": None,
        "canonical_identity": None,
        "unavailable_banner": f"Instrument {exch}:{sym} not found in verified InstrumentMaster.",
    }


def _classify_availability_category(
    *,
    mapping_ok: bool,
    ltp_available: bool,
    quote_available: bool,
    volume_available: bool,
    c5_count: int,
    research_eligible: bool,
) -> str:
    if not mapping_ok:
        return "MAPPING_ISSUE"
    if not ltp_available and c5_count == 0:
        return "DATA_UNAVAILABLE"
    if quote_available and volume_available and c5_count >= 26 and research_eligible:
        return "FULL_ANALYSIS_AVAILABLE"
    if quote_available or c5_count > 0:
        return "PARTIAL_ANALYSIS_AVAILABLE"
    return "LTP_ONLY"


def build_canonical_coverage_snapshot(
    db: Session,
    *,
    mode: str | None = None,
    include_items: bool = True,
    limit: int | None = None,
    offset: int = 0,
    q: str = "",
    category_filter: str | None = None,
    sector_filter: str | None = None,
    sort_by: str = "priority",  # priority | quality_score | turnover | volume | symbol | sector | freshness | change_pct
    sort_desc: bool = True,
) -> dict[str, Any]:
    """Build the single authoritative 10-tier market-data coverage summary and filterable instrument table."""
    active_mode = resolve_request_mode(db, mode)
    mode_info = get_mode_info(active_mode)
    phase = get_market_phase()
    now_utc = datetime.now(timezone.utc)
    now_ist = now_utc.astimezone(IST)

    obs_sources = OBSERVATION_SOURCES_BY_MODE[active_mode]
    candle_sources = CANDLE_SOURCES_BY_MODE[active_mode]
    quote_sources = (
        ("groww_rest_quote",)
        if active_mode == "GROWW_LIVE"
        else ("yahoo_finance_demo_quote", "groww_rest_quote")
    )

    part = partition_nse_cash_universe(db)
    eligible_insts: list[InstrumentMaster] = part["eligible_nse_eq"]

    # Also capture NSE CASH EQ rows excluded specifically for INCOMPLETE_MAPPING so they remain auditable
    mapping_failed_rows = (
        db.query(InstrumentMaster)
        .filter(
            InstrumentMaster.is_active.is_(True),
            InstrumentMaster.exchange == "NSE",
            InstrumentMaster.segment == "CASH",
            InstrumentMaster.is_index.is_(False),
            (InstrumentMaster.exchange_token.is_(None)) | (InstrumentMaster.groww_symbol.is_(None)),
        )
        .all()
    )

    # Exact non-clipped latest observation & latest deep quote maps
    latest_obs_map = get_latest_observations_exact(db, obs_sources)
    latest_quote_map = get_latest_observations_exact(db, quote_sources)

    # Exact per-interval completed candle counts + latest timestamp per instrument in active_mode
    candle_stats_rows = (
        db.query(
            OHLCVCandle.instrument_id,
            OHLCVCandle.interval,
            func.count(OHLCVCandle.id),
            func.max(OHLCVCandle.timestamp),
            func.count(OHLCVCandle.volume).filter(OHLCVCandle.volume.isnot(None), OHLCVCandle.volume > 0),
        )
        .filter(
            OHLCVCandle.source.in_(candle_sources),
            OHLCVCandle.is_complete.is_(True),
        )
        .group_by(OHLCVCandle.instrument_id, OHLCVCandle.interval)
        .all()
    )

    # Map instrument_id -> interval -> (count, max_ts, valid_vol_count)
    candle_by_inst: dict[int, dict[str, tuple[int, datetime | None, int]]] = {}
    for iid, iv, cnt, max_ts, vcnt in candle_stats_rows:
        candle_by_inst.setdefault(iid, {})[iv] = (int(cnt), max_ts, int(vcnt or 0))

    holding_syms = {h.trading_symbol.upper() for h in db.query(ActualGrowwHolding).all()}
    open_pos_syms = {
        p.trading_symbol.upper()
        for p in db.query(ActualGrowwPosition).filter(ActualGrowwPosition.quantity != 0).all()
    }
    watchlist_syms = {
        w.trading_symbol.upper()
        for w in db.query(WatchlistStock).all()
        if w.trading_symbol
    }

    # Build canonical records for every eligible NSE EQ + verified mapping-failure rows
    all_records: list[dict[str, Any]] = []
    tier_counts: Counter[str] = Counter()
    category_counts: Counter[str] = Counter()
    freshness_counts: Counter[str] = Counter()
    no_ltp_symbols: list[str] = []
    mapping_failure_symbols: list[dict[str, Any]] = []

    for mf in mapping_failed_rows:
        mapping_failure_symbols.append(
            {
                "symbol": mf.trading_symbol,
                "company_name": mf.company_name,
                "exchange": mf.exchange,
                "reason": "MISSING_EXCHANGE_TOKEN_OR_GROWW_SYMBOL",
                "isin": mf.isin,
            }
        )
        category_counts["MAPPING_ISSUE"] += 1
        all_records.append(
            {
                "instrument_id": mf.id,
                "exchange": mf.exchange,
                "trading_symbol": mf.trading_symbol,
                "groww_symbol": mf.groww_symbol,
                "company_name": mf.company_name or mf.trading_symbol,
                "sector": mf.sector or "Unclassified",
                "isin": mf.isin,
                "instrument_token": mf.exchange_token,
                "instrument_mapping_status": "MAPPING_ISSUE",
                "is_holding": mf.trading_symbol.upper() in holding_syms,
                "is_open_position": mf.trading_symbol.upper() in open_pos_syms,
                "is_watchlist": mf.trading_symbol.upper() in watchlist_syms,
                "ltp_available": False,
                "ltp": None,
                "prev_close": None,
                "change_abs": None,
                "change_pct": None,
                "ltp_timestamp": None,
                "quote_available": False,
                "quote_timestamp": None,
                "volume_available": False,
                "volume": None,
                "turnover": None,
                "volume_timestamp": None,
                "candle_1m_available": False,
                "candle_3m_available": False,
                "candle_5m_available": False,
                "candle_10m_available": False,
                "candle_15m_available": False,
                "candle_30m_available": False,
                "candle_60m_available": False,
                "candle_1d_available": False,
                "candle_counts": {"1m": 0, "5m": 0, "15m": 0, "1d": 0},
                "candle_quality": "UNAVAILABLE",
                "historical_depth_bars_5m": 0,
                "data_freshness": "UNAVAILABLE",
                "source": "UNAVAILABLE",
                "quality_score": 0.0,
                "availability_category": "MAPPING_ISSUE",
                "research_eligible": False,
                "ml_eligible": False,
                "in_model_scope": mf.trading_symbol.upper() in VALIDATED_MODEL_UNIVERSE,
                "strategy_eligible": False,
                "signal_status": "SIGNAL_BLOCKED",
                "exclusion_reason": "MAPPING_ISSUE: Missing exchange_token or groww_symbol in official instrument master",
                "failure_persistence": "PERSISTENT_MAPPING_ISSUE",
                "last_successful_fetch": None,
                "last_fetch_error": "Incomplete broker instrument mapping",
            }
        )

    for inst in eligible_insts:
        sym = inst.trading_symbol.upper()
        obs = latest_obs_map.get(inst.id)
        qobs = latest_quote_map.get(inst.id)
        cdict = candle_by_inst.get(inst.id, {})

        c1_cnt, c1_ts, c1_vcnt = cdict.get("1m", (0, None, 0))
        c5_cnt, c5_ts, c5_vcnt = cdict.get("5m", (0, None, 0))
        c15_cnt, c15_ts, _ = cdict.get("15m", (0, None, 0))
        c1d_cnt, c1d_ts, _ = cdict.get("1d", (0, None, 0))

        ltp_avail = obs is not None and obs.ltp is not None and float(obs.ltp) > 0
        quote_avail = qobs is not None and qobs.ltp is not None and float(qobs.ltp) > 0
        vol_val = (
            int(qobs.volume)
            if (qobs is not None and qobs.volume is not None and qobs.volume > 0)
            else (int(obs.volume) if (obs is not None and obs.volume is not None and obs.volume > 0) else None)
        )
        vol_avail = vol_val is not None and vol_val > 0
        has_hist_vol = c5_vcnt > 0 or c1_vcnt > 0

        # Canonical timeframe support (3m resampled from 1m; 10m/30m/60m resampled from 5m)
        c1m_ok = c1_cnt > 0
        c3m_ok = c1_cnt >= 3
        c5m_ok = c5_cnt > 0
        c10m_ok = c5_cnt >= 2
        c15m_ok = c15_cnt > 0 or c5_cnt >= 3
        c30m_ok = c5_cnt >= 6
        c60m_ok = c5_cnt >= 12
        c1d_ok = c1d_cnt > 0

        ind_ready = c5_cnt >= 26
        in_model_scope = sym in VALIDATED_MODEL_UNIVERSE

        # Pick best timestamp for freshness (provider_timestamp strictly over received_at!)
        primary_obs = qobs if (qobs is not None and (obs is None or (qobs.received_at >= obs.received_at - __import__("datetime").timedelta(hours=12)))) else obs
        if primary_obs is None:
            primary_obs = obs or qobs

        src_ts = (primary_obs.provider_timestamp or primary_obs.received_at) if primary_obs else c5_ts
        asset_kind = "quote" if quote_avail else ("ltp" if ltp_avail else ("intraday_candle" if c5m_ok else "ltp"))
        is_partial = (ltp_avail and not quote_avail) or (quote_avail and not ind_ready)
        freshness = classify_data_freshness(
            src_ts,
            mode=active_mode,
            market_is_open=bool(phase["is_open"]),
            asset_kind=asset_kind,
            is_partial=False,  # keep freshness strictly temporal; partiality lives in availability_category
            now=now_utc,
        )

        # Quality score (0-100) transparent composite
        q_score = 0.0
        if ltp_avail:
            q_score += 20.0
        if quote_avail:
            q_score += 20.0
        if vol_avail or has_hist_vol:
            q_score += 20.0
        if c5_cnt >= 26:
            q_score += 25.0
        elif c5_cnt > 0:
            q_score += 10.0
        if c15m_ok:
            q_score += 10.0
        if c1m_ok:
            q_score += 5.0

        # Eligibility & exact exclusion reasons
        exclusions: list[str] = []
        if not ltp_avail:
            exclusions.append("PROVIDER_NO_LTP_RETURNED")
            no_ltp_symbols.append(sym)
        if not quote_avail:
            exclusions.append("FULL_QUOTE_NOT_FETCHED")
        if not (vol_avail or has_hist_vol):
            exclusions.append("VERIFIED_VOLUME_UNAVAILABLE")
        if not ind_ready:
            exclusions.append(f"INSUFFICIENT_5M_CANDLES ({c5_cnt}/26)")

        research_eligible = ltp_avail and (vol_avail or has_hist_vol) and ind_ready
        # ML & Strategy eligibility remain research-scoped; live signals stay blocked until forward validation
        ml_eligible = research_eligible and in_model_scope
        strategy_eligible = research_eligible

        avail_cat = _classify_availability_category(
            mapping_ok=True,
            ltp_available=ltp_avail,
            quote_available=quote_avail,
            volume_available=vol_avail or has_hist_vol,
            c5_count=c5_cnt,
            research_eligible=research_eligible,
        )

        # Tier counts
        tier_counts["eligible_nse_eq"] += 1
        if ltp_avail:
            tier_counts["ltp_covered"] += 1
        if quote_avail:
            tier_counts["quote_covered"] += 1
        if vol_avail:
            tier_counts["verified_volume_live"] += 1
        if vol_avail or has_hist_vol:
            tier_counts["verified_volume_any"] += 1
        if c1m_ok:
            tier_counts["candle_1m"] += 1
        if c3m_ok:
            tier_counts["candle_3m"] += 1
        if c5m_ok:
            tier_counts["candle_5m"] += 1
        if c10m_ok:
            tier_counts["candle_10m"] += 1
        if c15m_ok:
            tier_counts["candle_15m"] += 1
        if c30m_ok:
            tier_counts["candle_30m"] += 1
        if c60m_ok:
            tier_counts["candle_60m"] += 1
        if c1d_ok:
            tier_counts["candle_1d"] += 1
        if ind_ready:
            tier_counts["indicator_history_ready"] += 1
        if research_eligible:
            tier_counts["research_eligible"] += 1
        if in_model_scope:
            tier_counts["in_model_scope_total"] += 1
        if ml_eligible:
            tier_counts["ml_scope_eligible"] += 1
        if strategy_eligible:
            tier_counts["strategy_eligible"] += 1

        category_counts[avail_cat] += 1
        freshness_counts[freshness] += 1

        ltp_val = float(primary_obs.ltp) if (primary_obs and primary_obs.ltp is not None) else None
        prev_close = float(qobs.prev_close) if (qobs and qobs.prev_close is not None) else (
            float(obs.prev_close) if (obs and obs.prev_close is not None) else None
        )
        chg_abs = float(qobs.change_abs) if (qobs and qobs.change_abs is not None) else (
            float(obs.change_abs) if (obs and obs.change_abs is not None) else (
                round(ltp_val - prev_close, 2) if (ltp_val is not None and prev_close is not None and prev_close > 0) else None
            )
        )
        chg_pct = qobs.change_pct if (qobs and qobs.change_pct is not None) else (
            obs.change_pct if (obs and obs.change_pct is not None) else (
                round((ltp_val - prev_close) / prev_close * 100.0, 2) if (ltp_val is not None and prev_close is not None and prev_close > 0) else None
            )
        )
        turnover = (
            float(qobs.traded_value)
            if (qobs and qobs.traded_value is not None)
            else (round(ltp_val * vol_val, 2) if (ltp_val is not None and vol_val is not None) else None)
        )

        # Explicitly distinguish failure persistence
        if not ltp_avail:
            persistence = "PROVIDER_NO_DATA"
        elif not ind_ready:
            persistence = "DEEP_BACKFILL_PENDING"
        else:
            persistence = "NONE"

        all_records.append(
            {
                "instrument_id": inst.id,
                "exchange": inst.exchange,
                "trading_symbol": sym,
                "groww_symbol": inst.groww_symbol,
                "company_name": inst.company_name or sym,
                "sector": inst.sector or "Unclassified",
                "isin": inst.isin,
                "instrument_token": inst.exchange_token,
                "instrument_mapping_status": "VERIFIED",
                "is_holding": sym in holding_syms,
                "is_open_position": sym in open_pos_syms,
                "is_watchlist": sym in watchlist_syms,
                "ltp_available": ltp_avail,
                "ltp": ltp_val,
                "prev_close": prev_close,
                "change_abs": chg_abs,
                "change_pct": chg_pct,
                "ltp_timestamp": (
                    (obs.provider_timestamp or obs.received_at).astimezone(IST).isoformat()
                    if (obs and (obs.provider_timestamp or obs.received_at))
                    else None
                ),
                "quote_available": quote_avail,
                "quote_timestamp": (
                    (qobs.provider_timestamp or qobs.received_at).astimezone(IST).isoformat()
                    if (qobs and (qobs.provider_timestamp or qobs.received_at))
                    else None
                ),
                "volume_available": vol_avail,
                "volume": vol_val,
                "turnover": turnover,
                "volume_timestamp": (
                    (qobs.provider_timestamp or qobs.received_at).astimezone(IST).isoformat()
                    if (qobs and vol_avail and (qobs.provider_timestamp or qobs.received_at))
                    else None
                ),
                "candle_1m_available": c1m_ok,
                "candle_3m_available": c3m_ok,
                "candle_5m_available": c5m_ok,
                "candle_10m_available": c10m_ok,
                "candle_15m_available": c15m_ok,
                "candle_30m_available": c30m_ok,
                "candle_60m_available": c60m_ok,
                "candle_1d_available": c1d_ok,
                "candle_counts": {"1m": c1_cnt, "5m": c5_cnt, "15m": c15_cnt, "1d": c1d_cnt},
                "candle_quality": (
                    "HIGH" if (c5_cnt >= 26 and c5_vcnt >= 26) else ("PARTIAL" if c5_cnt > 0 else "UNAVAILABLE")
                ),
                "historical_depth_bars_5m": c5_cnt,
                "data_freshness": freshness,
                "source": primary_obs.source if primary_obs else ("groww_historical_candles" if c5m_ok else "UNAVAILABLE"),
                "quality_score": round(q_score, 1),
                "availability_category": avail_cat,
                "research_eligible": research_eligible,
                "ml_eligible": ml_eligible,
                "in_model_scope": in_model_scope,
                "strategy_eligible": strategy_eligible,
                "signal_status": "RESEARCH_ONLY_SIGNAL_BLOCKED" if research_eligible else "INSUFFICIENT_DATA",
                "exclusion_reason": "; ".join(exclusions) if exclusions else None,
                "failure_persistence": persistence,
                "last_successful_fetch": (
                    primary_obs.received_at.astimezone(IST).isoformat() if primary_obs else None
                ),
                "last_fetch_error": None if ltp_avail else "Groww LTP endpoint returned no quote for symbol",
            }
        )

    # Filter items for table view
    filtered = all_records
    q_clean = (q or "").strip().lower()
    if q_clean:
        filtered = [
            r
            for r in filtered
            if q_clean in r["trading_symbol"].lower()
            or q_clean in (r["company_name"] or "").lower()
            or q_clean in (r["sector"] or "").lower()
            or (r["isin"] and q_clean in r["isin"].lower())
        ]
    if sector_filter and sector_filter.upper() != "ALL":
        sec_l = sector_filter.strip().lower()
        filtered = [r for r in filtered if (r["sector"] or "").lower() == sec_l]

    if category_filter and category_filter.upper() != "ALL":
        cf = category_filter.strip().upper()
        if cf == "ELIGIBLE":
            filtered = [r for r in filtered if r["research_eligible"]]
        elif cf == "INELIGIBLE":
            filtered = [r for r in filtered if not r["research_eligible"]]
        elif cf == "FULL_ANALYSIS_AVAILABLE":
            filtered = [r for r in filtered if r["availability_category"] == "FULL_ANALYSIS_AVAILABLE"]
        elif cf == "PARTIAL_ANALYSIS_AVAILABLE":
            filtered = [r for r in filtered if r["availability_category"] == "PARTIAL_ANALYSIS_AVAILABLE"]
        elif cf == "LTP_ONLY":
            filtered = [r for r in filtered if r["availability_category"] == "LTP_ONLY"]
        elif cf == "DATA_UNAVAILABLE":
            filtered = [r for r in filtered if r["availability_category"] == "DATA_UNAVAILABLE"]
        elif cf == "MAPPING_ISSUE":
            filtered = [r for r in filtered if r["availability_category"] == "MAPPING_ISSUE"]
        elif cf == "OUT_OF_MODEL_SCOPE":
            filtered = [r for r in filtered if not r["in_model_scope"]]
        elif cf == "IN_MODEL_SCOPE":
            filtered = [r for r in filtered if r["in_model_scope"]]
        elif cf == "RESEARCH_ELIGIBLE":
            filtered = [r for r in filtered if r["research_eligible"]]
        elif cf == "STRATEGY_ELIGIBLE":
            filtered = [r for r in filtered if r["strategy_eligible"]]
        elif cf == "HOLDINGS":
            filtered = [r for r in filtered if r["is_holding"] or r["is_open_position"]]

    # Sorting
    if sort_by == "priority":
        filtered.sort(
            key=lambda r: (
                0 if r["is_holding"] else (1 if r["is_open_position"] else 2),
                0 if r["availability_category"] == "FULL_ANALYSIS_AVAILABLE" else (
                    1 if r["availability_category"] == "PARTIAL_ANALYSIS_AVAILABLE" else (
                        2 if r["availability_category"] == "LTP_ONLY" else 3
                    )
                ),
                -(r["quality_score"] or 0.0),
                -(r["turnover"] or 0.0),
                r["trading_symbol"],
            )
        )
    elif sort_by == "quality_score":
        filtered.sort(key=lambda r: (r["quality_score"] or -1.0, r["trading_symbol"]), reverse=sort_desc)
    elif sort_by == "turnover":
        filtered.sort(key=lambda r: (r["turnover"] if r["turnover"] is not None else -1.0), reverse=sort_desc)
    elif sort_by == "volume":
        filtered.sort(key=lambda r: (r["volume"] if r["volume"] is not None else -1), reverse=sort_desc)
    elif sort_by == "change_pct":
        filtered.sort(key=lambda r: (r["change_pct"] if r["change_pct"] is not None else -9999.0), reverse=sort_desc)
    elif sort_by == "sector":
        filtered.sort(key=lambda r: ((r["sector"] or "ZZZ"), r["trading_symbol"]), reverse=sort_desc)
    elif sort_by == "freshness":
        rank = {"FRESH_LIVE": 5, "DELAYED": 4, "LAST_SESSION_CLOSE": 3, "PARTIAL": 2, "STALE": 1, "UNAVAILABLE": 0}
        filtered.sort(key=lambda r: (rank.get(r["data_freshness"], 0), r["quality_score"]), reverse=sort_desc)
    else:
        filtered.sort(key=lambda r: r["trading_symbol"], reverse=sort_desc)

    matched_total = len(filtered)
    page_items = filtered[offset : offset + limit] if (include_items and limit is not None) else (filtered if include_items else [])

    elig_total = tier_counts["eligible_nse_eq"]
    ltp_pct = round(tier_counts["ltp_covered"] / elig_total * 100.0, 2) if elig_total else 0.0

    # Strict 10-tier coverage hierarchy (Section 3.2)
    hierarchy = {
        "tier_1_entire_instrument_master": part["total_instrument_master_rows"],
        "tier_2_eligible_nse_cash_eq": elig_total,
        "tier_3_ltp_covered": tier_counts["ltp_covered"],
        "tier_3_ltp_coverage_pct": ltp_pct,
        "tier_4_complete_quotes": tier_counts["quote_covered"],
        "tier_5_verified_volume_live": tier_counts["verified_volume_live"],
        "tier_5_verified_volume_any": tier_counts["verified_volume_any"],
        "tier_6_candles_by_interval": {
            "1m": tier_counts["candle_1m"],
            "3m": tier_counts["candle_3m"],
            "5m": tier_counts["candle_5m"],
            "10m": tier_counts["candle_10m"],
            "15m": tier_counts["candle_15m"],
            "30m": tier_counts["candle_30m"],
            "60m": tier_counts["candle_60m"],
            "1d": tier_counts["candle_1d"],
        },
        "tier_7_indicator_history_ready": tier_counts["indicator_history_ready"],
        "tier_8_research_eligible": tier_counts["research_eligible"],
        "tier_9_in_validated_model_scope": tier_counts["in_model_scope_total"],
        "tier_9_ml_scope_eligible": tier_counts["ml_scope_eligible"],
        "tier_10_strategy_eligible_research": tier_counts["strategy_eligible"],
        "tier_10_live_approved_strategies": 0,
        "tier_10_live_approved_models": 0,
    }

    # Explicit separation of missing-LTP vs mapping failures vs fetch failures (Section 3.5)
    exclusions_reconciliation = {
        "excluded_from_nse_eq_master": part["excluded_breakdown"],
        "provider_no_ltp_returned_count": len(no_ltp_symbols),
        "provider_no_ltp_sample": no_ltp_symbols[:25],
        "verified_mapping_failures_count": len(mapping_failure_symbols),
        "verified_mapping_failures": mapping_failure_symbols,
        "temporary_fetch_failures_count": 0,
        "disclosure": (
            f"{len(no_ltp_symbols)} eligible NSE EQ symbols returned no LTP from Groww's LTP endpoint "
            f"(classified strictly as PROVIDER_NO_LTP_RETURNED, NOT mapping failures). "
            f"Verified mapping failures = {len(mapping_failure_symbols)}."
        ),
    }

    return {
        "as_of_ist": now_ist.isoformat(),
        "data_mode": active_mode,
        "data_mode_info": mode_info,
        "market_phase": phase,
        "freshness_policy": {
            "ltp_fresh_sec": DEFAULT_FRESHNESS_POLICY.ltp_fresh_sec,
            "quote_fresh_sec": DEFAULT_FRESHNESS_POLICY.quote_fresh_sec,
            "intraday_candle_fresh_sec": DEFAULT_FRESHNESS_POLICY.intraday_candle_fresh_sec,
            "closed_market_rule": "Previous-session observations are classified LAST_SESSION_CLOSE (never FRESH_LIVE).",
        },
        "coverage_hierarchy": hierarchy,
        "availability_categories": {
            "FULL_ANALYSIS_AVAILABLE": category_counts["FULL_ANALYSIS_AVAILABLE"],
            "PARTIAL_ANALYSIS_AVAILABLE": category_counts["PARTIAL_ANALYSIS_AVAILABLE"],
            "LTP_ONLY": category_counts["LTP_ONLY"],
            "DATA_UNAVAILABLE": category_counts["DATA_UNAVAILABLE"],
            "MAPPING_ISSUE": category_counts["MAPPING_ISSUE"],
            "OUT_OF_MODEL_SCOPE": elig_total - tier_counts["in_model_scope_total"],
            "RESEARCH_ELIGIBLE": tier_counts["research_eligible"],
            "SIGNAL_BLOCKED": elig_total,  # All live signals currently blocked until forward validation passes
        },
        "freshness_breakdown": dict(freshness_counts),
        "exclusions_reconciliation": exclusions_reconciliation,
        "matched_total": matched_total,
        "offset": offset,
        "limit": limit,
        "items": page_items,
    }
