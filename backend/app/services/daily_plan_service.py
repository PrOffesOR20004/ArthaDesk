"""Comprehensive Full-Market, Session-Aware Daily Trading Plan Service (ArthaDesk v0.7.2 Section 1).

Transforms `/daily-plan` from a 5-symbol watchlist into an authoritative, transparent
NSE market briefing covering:
- A. Market overview (indices, breadth, sectors, and explicitly disclosed unconfigured feeds
     such as India VIX / GIFT NIFTY / overnight corporate announcements / global macro).
- B. Searchable, sortable, paginated full available-market stock briefing across all 4,165+ NSE EQ
     instruments with honest 8-category availability classification (never ranking missing-data
     stocks as weak stocks).
- C. Per-stock research summaries (structure, trend, momentum, RVOL, volatility, S/R, PDH/PDL,
     VWAP position, sector context, bullish/bearish scenarios, confirmation & invalidation levels,
     reasons to avoid, missing evidence, transparent RESEARCH ONLY / SIGNAL BLOCKED labels).
- D. Preserved curated Potential Bullish Watch & Potential Bearish Watch with explicit selection
     rationale, satisfied rules, missing evidence, invalidation, and model/strategy approval disclosure.
- E. Session-aware NSE calendar logic (completed session date, next valid trading session skipping
     weekends/holidays, EOD report archive, never labelling previous-session prices as live).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.config import IST
from app.models.tables import DailyMarketReport, InstrumentMaster, OHLCVCandle
from app.quant.data_quality import (
    CandleBar,
    NSE_HOLIDAYS_2026,
    filter_continuous_session_bars,
    get_market_phase,
)
from app.quant.indicators import (
    compute_adx,
    compute_atr,
    compute_ema,
    compute_macd,
    compute_relative_volume,
    compute_rsi,
    compute_support_resistance,
    compute_vwap,
)
from app.quant.strategies.orb import compute_opening_range_15m
from app.services.coverage_service import (
    VALIDATED_MODEL_UNIVERSE,
    build_canonical_coverage_snapshot,
    classify_data_freshness,
)
from app.services.data_mode import CANDLE_SOURCES_BY_MODE, resolve_request_mode
from app.services.market_service import get_market_overview, get_sector_analysis

UNCONFIGURED_SOURCE_TEXT = "NOT AVAILABLE — VERIFIED DATA SOURCE NOT CONFIGURED"


def _is_nse_trading_day(d: date) -> bool:
    return d.weekday() < 5 and d not in NSE_HOLIDAYS_2026


def _previous_or_current_trading_day(d: date) -> date:
    cur = d
    while not _is_nse_trading_day(cur):
        cur -= timedelta(days=1)
    return cur


def _next_trading_day(d: date) -> date:
    cur = d + timedelta(days=1)
    while not _is_nse_trading_day(cur):
        cur += timedelta(days=1)
    return cur


def _compute_stock_indicators_and_summary(
    db: Session,
    item: dict[str, Any],
    *,
    candle_sources: tuple[str, ...],
    sector_map: dict[str, dict[str, Any]],
    market_is_open: bool,
) -> dict[str, Any]:
    """Compute genuine indicators & transparent research summary strictly from completed candles."""
    iid = item.get("instrument_id")
    sym = item["trading_symbol"]
    if not iid or not item.get("candle_5m_available"):
        return {
            **item,
            "avg_daily_traded_value": None,
            "rvol": None,
            "vwap": None,
            "ema9": None,
            "ema21": None,
            "ema50": None,
            "ema200": None,
            "rsi14": None,
            "macd": None,
            "atr14": None,
            "pdh": None,
            "pdl": None,
            "opening_range": None,
            "research_label": "INSUFFICIENT DATA" if item["availability_category"] != "MAPPING_ISSUE" else "SIGNAL BLOCKED",
            "research_summary": None,
        }

    # Load most recent 260 completed 5m bars (enough for EMA 200 when history exists)
    rows = (
        db.query(OHLCVCandle)
        .filter(
            OHLCVCandle.instrument_id == iid,
            OHLCVCandle.interval == "5m",
            OHLCVCandle.source.in_(candle_sources),
            OHLCVCandle.is_complete.is_(True),
        )
        .order_by(OHLCVCandle.timestamp.desc())
        .limit(260)
        .all()
    )
    rows.reverse()

    raw_bars = [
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
    bars, _ = filter_continuous_session_bars(raw_bars)
    if len(bars) < 26:
        return {
            **item,
            "avg_daily_traded_value": None,
            "rvol": None,
            "vwap": None,
            "ema9": None,
            "ema21": None,
            "ema50": None,
            "ema200": None,
            "rsi14": None,
            "macd": None,
            "atr14": None,
            "pdh": None,
            "pdl": None,
            "opening_range": None,
            "research_label": "INSUFFICIENT DATA",
            "research_summary": None,
        }

    # Group by IST session date for PDH/PDL, ADTV, and current-session VWAP/ORB
    by_day: dict[date, list[CandleBar]] = {}
    for b in bars:
        by_day.setdefault(b.timestamp.astimezone(IST).date(), []).append(b)
    sorted_days = sorted(by_day.keys())
    latest_day = sorted_days[-1]
    latest_day_bars = by_day[latest_day]
    prev_day_bars = by_day[sorted_days[-2]] if len(sorted_days) >= 2 else []

    pdh = round(max(b.high for b in prev_day_bars), 2) if prev_day_bars else None
    pdl = round(min(b.low for b in prev_day_bars), 2) if prev_day_bars else None

    # Average Daily Traded Value across stored complete sessions
    day_tvs: list[float] = []
    for d_bars in by_day.values():
        tv = sum(b.close * (b.volume or 0) for b in d_bars if b.volume and b.volume > 0)
        if tv > 0:
            day_tvs.append(tv)
    adtv = round(sum(day_tvs) / len(day_tvs), 2) if day_tvs else None

    closes = [b.close for b in bars]
    ema9_s = compute_ema(closes, 9)
    ema21_s = compute_ema(closes, 21)
    ema50_s = compute_ema(closes, 50)
    ema200_s = compute_ema(closes, 200)
    rsi_s = compute_rsi(closes, 14)
    macd_p = compute_macd(closes)
    atr_s = compute_atr(bars, 14)
    adx_p = compute_adx(bars, 14)
    vwap_s = compute_vwap(latest_day_bars)
    sr = compute_support_resistance(bars[-80:])
    orb = compute_opening_range_15m(latest_day_bars, target_date=latest_day)
    rvol_obj = compute_relative_volume(bars[-1], bars)

    last_close = closes[-1]
    e9 = round(ema9_s[-1], 2) if ema9_s[-1] is not None else None
    e21 = round(ema21_s[-1], 2) if ema21_s[-1] is not None else None
    e50 = round(ema50_s[-1], 2) if ema50_s[-1] is not None else None
    e200 = round(ema200_s[-1], 2) if (len(closes) >= 200 and ema200_s[-1] is not None) else None
    rsi14 = round(rsi_s[-1], 2) if rsi_s[-1] is not None else None
    macd_v = round(macd_p["macd"][-1], 3) if macd_p["macd"][-1] is not None else None
    macd_sig = round(macd_p["signal"][-1], 3) if macd_p["signal"][-1] is not None else None
    atr14 = round(atr_s[-1], 2) if atr_s[-1] is not None else None
    adx14 = round(adx_p["adx"][-1], 2) if adx_p["adx"][-1] is not None else None
    vwap_v = round(vwap_s[-1], 2) if (vwap_s and vwap_s[-1] is not None) else None
    rvol_v = round(rvol_obj.relative_volume, 2) if (rvol_obj and rvol_obj.available and rvol_obj.relative_volume is not None) else None

    # Classifications
    if e9 is not None and e21 is not None and e50 is not None:
        if last_close > e9 > e21 > e50:
            trend_cls = "BULLISH_ALIGNED"
            structure = "Higher-high / EMA stack bullish alignment"
        elif last_close < e9 < e21 < e50:
            trend_cls = "BEARISH_ALIGNED"
            structure = "Lower-low / EMA stack bearish alignment"
        elif last_close > e21 and e9 >= e21:
            trend_cls = "MILD_BULLISH"
            structure = "Above EMA 21 with short-term upward bias"
        elif last_close < e21 and e9 <= e21:
            trend_cls = "MILD_BEARISH"
            structure = "Below EMA 21 with short-term downward bias"
        else:
            trend_cls = "RANGE_BOUND"
            structure = "Mixed EMA alignment / consolidation structure"
    else:
        trend_cls = "INSUFFICIENT_HISTORY"
        structure = "Insufficient bars for full EMA structure"

    if rsi14 is None:
        mom_cls = "UNAVAILABLE"
    elif rsi14 >= 65:
        mom_cls = "STRONG_BULLISH_MOMENTUM (OVERBOUGHT WATCH)"
    elif rsi14 >= 55:
        mom_cls = "BULLISH_MOMENTUM"
    elif rsi14 <= 35:
        mom_cls = "STRONG_BEARISH_MOMENTUM (OVERSOLD WATCH)"
    elif rsi14 <= 45:
        mom_cls = "BEARISH_MOMENTUM"
    else:
        mom_cls = "NEUTRAL_MOMENTUM"

    atr_pct = round((atr14 / last_close) * 100.0, 2) if (atr14 and last_close > 0) else None
    if atr_pct is None:
        vol_cls = "UNAVAILABLE"
    elif atr_pct >= 0.9:
        vol_cls = f"HIGH_VOLATILITY (ATR {atr_pct}%)"
    elif atr_pct >= 0.35:
        vol_cls = f"NORMAL_INTRADAY_VOLATILITY (ATR {atr_pct}%)"
    else:
        vol_cls = f"LOW_VOLATILITY (ATR {atr_pct}%)"

    if rvol_v is None:
        rvol_status = "UNAVAILABLE (Insufficient historical baseline)"
    elif rvol_v >= 1.5:
        rvol_status = f"EXPANDING ({rvol_v}x baseline)"
    elif rvol_v >= 0.8:
        rvol_status = f"NORMAL ({rvol_v}x baseline)"
    else:
        rvol_status = f"MUTED ({rvol_v}x baseline)"

    vwap_pos = (
        "UNAVAILABLE"
        if vwap_v is None
        else (
            f"ABOVE VWAP (+{round((last_close - vwap_v) / vwap_v * 100.0, 2)}%)"
            if last_close >= vwap_v
            else f"BELOW VWAP ({round((last_close - vwap_v) / vwap_v * 100.0, 2)}%)"
        )
    )

    sec_info = sector_map.get(item.get("sector") or "")
    sector_ctx = (
        f"{item.get('sector')}: {sec_info.get('momentum_state')} ({sec_info.get('avg_change_pct')}% avg, "
        f"{sec_info.get('constituents_covered')}/{sec_info.get('constituents_total')} covered)"
        if sec_info
        else f"{item.get('sector') or 'Unclassified'}: Sector breadth unavailable"
    )

    nearest_res = sr.get("nearest_resistance") or pdh or (orb.orh if orb.is_complete else None)
    nearest_sup = sr.get("nearest_support") or pdl or (orb.orl if orb.is_complete else None)

    bull_confirm = round(max([v for v in [nearest_res, vwap_v, last_close] if v is not None]), 2)
    bear_confirm = round(min([v for v in [nearest_sup, vwap_v, last_close] if v is not None]), 2)
    bull_inval = round(nearest_sup if nearest_sup is not None else (last_close - (atr14 or last_close * 0.008)), 2)
    bear_inval = round(nearest_res if nearest_res is not None else (last_close + (atr14 or last_close * 0.008)), 2)

    avoid_reasons: list[str] = [
        "All 20 intraday strategies and 24 ML models are currently RESEARCH ONLY / economically unapproved (0/20 strategies, 0/24 models approved).",
    ]
    if not market_is_open:
        avoid_reasons.append("NSE regular market is CLOSED; latest prices reflect LAST_SESSION_CLOSE, not live order flow.")
    if adx14 is not None and adx14 < 18:
        avoid_reasons.append(f"Low trend strength (ADX={adx14} < 18) increases whipsaw risk.")
    if rvol_v is not None and rvol_v < 0.8:
        avoid_reasons.append(f"Muted relative volume ({rvol_v}x) lacks institutional participation.")
    if not item.get("in_model_scope"):
        avoid_reasons.append("Instrument is outside the 11-symbol validated ML training universe.")

    missing_evidence: list[str] = []
    if not item.get("candle_1m_available"):
        missing_evidence.append("1-minute candle history not yet ingested for this symbol")
    if e200 is None:
        missing_evidence.append("Insufficient 5m bar depth for EMA 200 (need >= 200 bars)")
    if not market_is_open:
        missing_evidence.append("Next-session pre-open auction IEP/IEQ and live order book unavailable")
    missing_evidence.append("30-session / 100-trade genuine live paper-forward validation pending")

    dq_warnings: list[str] = []
    if item["data_freshness"] != "FRESH_LIVE":
        dq_warnings.append(f"Data freshness is {item['data_freshness']} (session {latest_day.isoformat()}).")
    if item["source"] != "groww_rest_quote":
        dq_warnings.append(f"Primary price source: {item['source']}.")

    # Transparent non-actionable label
    if trend_cls in ("BULLISH_ALIGNED", "BEARISH_ALIGNED") and (rvol_v is None or rvol_v >= 1.0):
        research_label = "WATCH — CONFIRMATION REQUIRED"
    else:
        research_label = "RESEARCH ONLY"

    pdh_pdl_ctx = (
        f"PDH ₹{pdh:,.2f} / PDL ₹{pdl:,.2f} (Last close {'above PDH' if last_close > pdh else ('below PDL' if last_close < pdl else 'inside prior day range')})"
        if (pdh is not None and pdl is not None)
        else "Previous-day high/low unavailable (need >= 2 stored sessions)"
    )

    summary = {
        "research_label": research_label,
        "signal_gate_status": "SIGNAL BLOCKED (0/20 strategies & 0/24 models economically approved)",
        "market_structure": structure,
        "trend_classification": trend_cls,
        "momentum_classification": mom_cls,
        "relative_volume_status": rvol_status,
        "volatility_classification": vol_cls,
        "support_level": nearest_sup,
        "resistance_level": nearest_res,
        "pdh_pdl_context": pdh_pdl_ctx,
        "vwap_position": vwap_pos,
        "sector_context": sector_ctx,
        "bullish_scenario": f"Sustained 5m close above ₹{bull_confirm:,.2f} with RVOL >= 1.5x and VWAP hold (invalidation below ₹{bull_inval:,.2f}).",
        "bearish_scenario": f"Sustained 5m close below ₹{bear_confirm:,.2f} with RVOL >= 1.5x and VWAP rejection (invalidation above ₹{bear_inval:,.2f}).",
        "confirmation_level": bull_confirm if "BULLISH" in trend_cls else bear_confirm,
        "invalidation_level": bull_inval if "BULLISH" in trend_cls else bear_inval,
        "reasons_to_avoid": avoid_reasons,
        "missing_evidence": missing_evidence,
        "data_quality_warnings": dq_warnings,
        "latest_candle_session_ist": latest_day.isoformat(),
    }

    return {
        **item,
        "avg_daily_traded_value": adtv,
        "rvol": rvol_v,
        "vwap": vwap_v,
        "ema9": e9,
        "ema21": e21,
        "ema50": e50,
        "ema200": e200,
        "rsi14": rsi14,
        "macd": macd_v,
        "macd_signal": macd_sig,
        "atr14": atr14,
        "adx14": adx14,
        "pdh": pdh,
        "pdl": pdl,
        "opening_range": orb.to_dict() if orb.is_complete else None,
        "research_label": research_label,
        "research_summary": summary,
    }


def build_comprehensive_daily_plan(
    db: Session,
    *,
    target_date: date | None = None,
    mode: str | None = None,
    q: str = "",
    category: str | None = None,
    sector: str | None = None,
    sort_by: str = "priority",
    sort_desc: bool = True,
    limit: int = 25,
    offset: int = 0,
) -> dict[str, Any]:
    """Build the complete v0.7.2 Daily Trading Plan (full-market briefing + curated watchlist + EOD archive)."""
    active_mode = resolve_request_mode(db, mode)
    phase = get_market_phase()
    now_ist = datetime.now(timezone.utc).astimezone(IST)
    today_ist = now_ist.date()

    # Authoritative session-date resolution: never confuse closed evening/weekend date with live session
    completed_session_date = _previous_or_current_trading_day(today_ist)
    if phase["phase"] in ("PRE_OPEN", "PRE_MARKET") and _is_nse_trading_day(today_ist):
        completed_session_date = _previous_or_current_trading_day(today_ist - timedelta(days=1))
        active_plan_date = today_ist
    elif phase["is_open"]:
        active_plan_date = today_ist
    else:
        active_plan_date = completed_session_date

    s_date = target_date or active_plan_date
    next_valid_session = _next_trading_day(completed_session_date if not phase["is_open"] else today_ist)

    overview = get_market_overview(db, universe_stage=1, mode=active_mode)
    sectors = get_sector_analysis(db, mode=active_mode)
    sector_map = {s["sector"]: s for s in sectors.get("sectors", [])}

    # Authoritative canonical coverage snapshot (same source of truth as Scanner & Daily Ops!)
    cov = build_canonical_coverage_snapshot(
        db,
        mode=active_mode,
        include_items=True,
        q=q,
        category_filter=category,
        sector_filter=sector,
        sort_by=sort_by,
        sort_desc=sort_desc,
        limit=limit,
        offset=offset,
    )

    candle_sources = CANDLE_SOURCES_BY_MODE[active_mode]
    enriched_page_items = [
        _compute_stock_indicators_and_summary(
            db,
            it,
            candle_sources=candle_sources,
            sector_map=sector_map,
            market_is_open=bool(phase["is_open"]),
        )
        for it in cov["items"]
    ]

    # Build per-stock summaries for ALL research-eligible stocks (for curated watchlists & quick drawer)
    elig_cov = build_canonical_coverage_snapshot(
        db,
        mode=active_mode,
        include_items=True,
        category_filter="FULL_ANALYSIS_AVAILABLE",
        sort_by="change_pct",
        sort_desc=True,
        limit=50,
        offset=0,
    )
    eligible_enriched = [
        _compute_stock_indicators_and_summary(
            db,
            it,
            candle_sources=candle_sources,
            sector_map=sector_map,
            market_is_open=bool(phase["is_open"]),
        )
        for it in elig_cov["items"]
    ]

    # Curated Potential Bullish & Bearish Watchlists (strictly from research-eligible stocks with verified data!)
    bullish_curated: list[dict[str, Any]] = []
    bearish_curated: list[dict[str, Any]] = []
    for st in eligible_enriched:
        rs = st.get("research_summary") or {}
        t_cls = rs.get("trend_classification", "")
        chg = st.get("change_pct") or 0.0
        if "BULLISH" in t_cls or chg > 0.35:
            bullish_curated.append(
                {
                    "symbol": st["trading_symbol"],
                    "company_name": st["company_name"],
                    "sector": st["sector"],
                    "ltp": st["ltp"],
                    "change_pct": st["change_pct"],
                    "freshness": st["data_freshness"],
                    "source": st["source"],
                    "timestamp": st["ltp_timestamp"],
                    "in_validated_model_universe": st["in_model_scope"],
                    "strategy_model_approved": False,
                    "label": "WATCH — CONFIRMATION REQUIRED",
                    "why_selected": f"Trend={t_cls}, VWAP={rs.get('vwap_position')}, RSI={st.get('rsi14')}",
                    "rules_satisfied": [
                        f"Verified Groww 5m history ({st['historical_depth_bars_5m']} bars)",
                        f"Trend bias: {t_cls}",
                    ],
                    "missing_evidence": rs.get("missing_evidence", []),
                    "invalidation_condition": f"Break below ₹{rs.get('invalidation_level')}",
                }
            )
        elif "BEARISH" in t_cls or chg < -0.35:
            bearish_curated.append(
                {
                    "symbol": st["trading_symbol"],
                    "company_name": st["company_name"],
                    "sector": st["sector"],
                    "ltp": st["ltp"],
                    "change_pct": st["change_pct"],
                    "freshness": st["data_freshness"],
                    "source": st["source"],
                    "timestamp": st["ltp_timestamp"],
                    "in_validated_model_universe": st["in_model_scope"],
                    "strategy_model_approved": False,
                    "label": "WATCH — CONFIRMATION REQUIRED",
                    "why_selected": f"Trend={t_cls}, VWAP={rs.get('vwap_position')}, RSI={st.get('rsi14')}",
                    "rules_satisfied": [
                        f"Verified Groww 5m history ({st['historical_depth_bars_5m']} bars)",
                        f"Trend bias: {t_cls}",
                    ],
                    "missing_evidence": rs.get("missing_evidence", []),
                    "invalidation_condition": f"Break above ₹{rs.get('invalidation_level')}",
                }
            )

    bullish_curated.sort(key=lambda x: x["change_pct"] if x["change_pct"] is not None else -999, reverse=True)
    bearish_curated.sort(key=lambda x: x["change_pct"] if x["change_pct"] is not None else 999)

    # Section 1.2A: Structured Market Overview items (every item has value, source, timestamp, freshness, status)
    idx_by_sym = {i["symbol"]: i for i in overview.get("indices", [])}
    breadth = overview.get("breadth", {})

    def _idx_brief(sym_key: str, display: str) -> dict[str, Any]:
        ix = idx_by_sym.get(sym_key)
        if ix and ix.get("available"):
            val_str = f"{ix['value']:,.2f} ({ix['change_pct']:+.2f}%)" if ix.get("change_pct") is not None else f"{ix['value']:,.2f}"
            return {
                "key": sym_key,
                "label": display,
                "value": ix["value"],
                "change_pct": ix.get("change_pct"),
                "summary": val_str,
                "source": ix.get("provider_name") or ix.get("source"),
                "timestamp": ix.get("timestamp") or ix.get("retrieved_at"),
                "freshness": ix.get("freshness_status") or "LAST_SESSION_CLOSE",
                "availability_status": "AVAILABLE",
            }
        return {
            "key": sym_key,
            "label": display,
            "value": None,
            "change_pct": None,
            "summary": UNCONFIGURED_SOURCE_TEXT,
            "source": "UNCONFIGURED",
            "timestamp": None,
            "freshness": "UNAVAILABLE",
            "availability_status": "UNAVAILABLE",
        }

    def _unconfigured_item(key: str, label: str) -> dict[str, Any]:
        return {
            "key": key,
            "label": label,
            "value": None,
            "summary": UNCONFIGURED_SOURCE_TEXT,
            "source": "UNCONFIGURED",
            "timestamp": None,
            "freshness": "UNAVAILABLE",
            "availability_status": "UNAVAILABLE",
        }

    nifty_item = _idx_brief("NIFTY", "NIFTY 50")
    prev_dir = (
        "BULLISH CLOSE"
        if (nifty_item.get("change_pct") is not None and nifty_item["change_pct"] > 0.25)
        else (
            "BEARISH CLOSE"
            if (nifty_item.get("change_pct") is not None and nifty_item["change_pct"] < -0.25)
            else ("FLAT / MIXED CLOSE" if nifty_item.get("change_pct") is not None else "UNAVAILABLE")
        )
    )

    market_overview_items = [
        nifty_item,
        _idx_brief("BANKNIFTY", "NIFTY BANK"),
        _idx_brief("MIDCPNIFTY", "NIFTY MIDCAP SELECT"),
        _unconfigured_item("INDIA_VIX", "India VIX"),
        {
            "key": "PREV_SESSION_DIRECTION",
            "label": f"Session Direction ({completed_session_date.isoformat()})",
            "value": nifty_item.get("change_pct"),
            "summary": f"{prev_dir} · Regime: {overview.get('regime', {}).get('regime', 'UNCERTAIN')}",
            "source": nifty_item["source"],
            "timestamp": nifty_item["timestamp"],
            "freshness": nifty_item["freshness"],
            "availability_status": "AVAILABLE" if nifty_item["availability_status"] == "AVAILABLE" else "UNAVAILABLE",
        },
        {
            "key": "MARKET_BREADTH",
            "label": "Market Breadth (Advancing / Declining)",
            "value": breadth.get("ad_ratio"),
            "summary": (
                f"Adv {breadth.get('advancing')} · Dec {breadth.get('declining')} · Unch {breadth.get('unchanged')} "
                f"(A/D {breadth.get('ad_ratio')}, {breadth.get('covered_count')}/{breadth.get('universe_total')} Stage-1)"
                if breadth.get("data_available")
                else "DATA UNAVAILABLE"
            ),
            "source": overview.get("data_mode_info", {}).get("provider_name"),
            "timestamp": overview.get("latest_data_timestamp"),
            "freshness": "FRESH_LIVE" if phase["is_open"] else "LAST_SESSION_CLOSE",
            "availability_status": "AVAILABLE" if breadth.get("data_available") else "UNAVAILABLE",
        },
        _unconfigured_item("OVERNIGHT_DEVELOPMENTS", "Overnight Developments & Global News"),
        _unconfigured_item("CORPORATE_ANNOUNCEMENTS", "Major Corporate Announcements (NSE Filings)"),
        _unconfigured_item("CORPORATE_RESULTS", "Corporate Results & Earnings Calendar"),
        _unconfigured_item("GLOBAL_CONTEXT", "Global Market Context (US/Asia Futures)"),
        _unconfigured_item("GIFT_NIFTY", "GIFT NIFTY"),
        _unconfigured_item("COMMODITIES_CURRENCY", "Commodities (Crude/Gold) & USD/INR"),
    ]

    # EOD reports archive
    report = db.query(DailyMarketReport).filter_by(session_date=s_date).first()
    archived_reports = (
        db.query(DailyMarketReport)
        .order_by(DailyMarketReport.session_date.desc())
        .limit(10)
        .all()
    )

    session_context = {
        "evaluated_at_ist": now_ist.isoformat(),
        "display_session_date": s_date.isoformat(),
        "completed_session_date": completed_session_date.isoformat(),
        "next_valid_trading_date": next_valid_session.isoformat(),
        "market_state_label": phase["display_label"],
        "is_market_open": bool(phase["is_open"]),
        "plan_mode": (
            "LIVE_INTRADAY_SESSION_PLAN"
            if phase["is_open"]
            else ("PRE_MARKET_PREPARATION" if phase["phase"] in ("PRE_OPEN", "PRE_MARKET") else "CLOSED_EOD_ARCHIVE_AND_NEXT_SESSION_PREP")
        ),
        "price_freshness_disclosure": (
            "Market is OPEN — live observations carry provider source timestamps."
            if phase["is_open"]
            else f"NSE regular market is CLOSED ({phase['display_label']}). All prices represent LAST_SESSION_CLOSE ({completed_session_date.isoformat()}), NOT live ticks. Next valid NSE trading session: {next_valid_session.isoformat()} 09:15 IST."
        ),
    }

    return {
        "data_mode": active_mode,
        "data_mode_info": overview["data_mode_info"],
        "session_date": s_date.isoformat(),
        "session_context": session_context,
        "market_phase": phase,
        "provider_status": overview["provider_status"],
        # Section 1.1 & 3: Canonical coverage summary (identical across Daily Plan, Scanner & Daily Ops)
        "coverage_hierarchy": cov["coverage_hierarchy"],
        "availability_categories": cov["availability_categories"],
        "exclusions_reconciliation": cov["exclusions_reconciliation"],
        # Section 1.2A: Market overview & sector performance
        "market_overview_items": market_overview_items,
        "sector_performance": sectors.get("sectors", []),
        # Section 1.2B & C: Searchable, sortable, paginated full-market stock briefing + research summaries
        "universe_briefing": {
            "matched_total": cov["matched_total"],
            "offset": offset,
            "limit": limit,
            "sort_by": sort_by,
            "sort_desc": sort_desc,
            "category_filter": category or "ALL",
            "sector_filter": sector or "ALL",
            "search_query": q,
            "items": enriched_page_items,
        },
        # Section 1.3: Preserved curated watchlists with full rationale
        "curated_watchlist": {
            "bullish_watch": bullish_curated[:8],
            "bearish_watch": bearish_curated[:8],
            "disclosure": "Curated watchlist is a filtered subset of research-eligible equities — NOT a substitute for full-market coverage and NOT live trade recommendations (0/20 strategies & 0/24 models approved).",
        },
        # Backward-compatible 4-stage workflow object (preserved for existing clients & EOD form)
        "workflow_stages": {
            "pre_market": {
                "title": "Pre-Market Briefing (Before 09:15 IST)",
                "nifty_snapshot": idx_by_sym.get("NIFTY"),
                "banknifty_snapshot": idx_by_sym.get("BANKNIFTY"),
                "global_and_vix_note": UNCONFIGURED_SOURCE_TEXT,
                "bullish_watchlist": [x["symbol"] for x in bullish_curated[:5]],
                "bearish_watchlist": [x["symbol"] for x in bearish_curated[:5]],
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
                "session_date": s_date.isoformat(),
                "lessons_recorded": report.lessons_recorded if report else None,
                "stocks_scanned_count": cov["coverage_hierarchy"]["tier_3_ltp_covered"],
                "archived_reports": [
                    {
                        "session_date": r.session_date.isoformat(),
                        "stocks_scanned_count": r.stocks_scanned_count,
                        "lessons_preview": (r.lessons_recorded or "")[:140],
                    }
                    for r in archived_reports
                ],
            },
        },
    }
