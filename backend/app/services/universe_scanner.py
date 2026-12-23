"""Full NSE Cash-Equity Market Scanner & Staged Rolling Universe Discovery (v0.7.0 Section 4).

Dynamically builds the complete eligible NSE CASH EQ universe from InstrumentMaster
(excluding ETFs, bonds, derivatives, suspended/restricted, indices, non-EQ series) —
NEVER hardcoding the market scanner to 55 stocks.

Supports:
- Stage A: Complete stock discovery & search (symbol, company name, ISIN, sector).
- Stage B: Broad-market rolling LTP discovery via official Groww /v1/live-data/ltp (50/batch).
- Stage C-F: Transparent 12-metric coverage reporting across the ENTIRE eligible NSE EQ universe.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import desc, func, or_
from sqlalchemy.orm import Session

from app.config import IST, ROOT_DIR
from app.database import SessionLocal
from app.models.tables import (
    ActualGrowwHolding,
    ActualGrowwPosition,
    BrokerConnection,
    InstrumentMaster,
    MarketObservation,
    OHLCVCandle,
    PaperPosition,
    WatchlistStock,
)
from app.providers.groww.client import (
    GrowwAPIClient,
    MAX_LTP_BATCH_SIZE,
    ProviderError,
    groww_rate_limiter,
)
from app.providers.groww.instruments import is_cash_equity_scanner_eligible
from app.quant.data_quality import CandleBar, get_market_phase
from app.quant.indicators import (
    compute_adx,
    compute_atr,
    compute_ema,
    compute_relative_volume,
    compute_rsi,
    compute_vwap,
)
from app.quant.market_regime import detect_market_regime
from app.security import decrypt_secret
from app.services.data_mode import (
    CANDLE_SOURCES_BY_MODE,
    OBSERVATION_SOURCES_BY_MODE,
    compute_freshness_status,
    resolve_request_mode,
)

logger = logging.getLogger(__name__)
SCANNER_STATE_PATH = ROOT_DIR / "artifacts" / "universe_scanner_state.json"

GROWW_OBS_SOURCES: tuple[str, ...] = ("groww_rest_quote", "groww_rest_ltp", "groww_rest_ohlc", "groww_ws_ltp")
YAHOO_OBS_SOURCES: tuple[str, ...] = ("yahoo_finance_demo_quote", "yahoo_finance_demo_candle")


@dataclass
class AnomalyFunnelConfig:
    """Configurable thresholds for the Three-Stage Full-NSE Anomaly Detection Funnel."""

    min_move_from_open_pct: float = 2.0
    min_velocity_pct_2m: float = 1.0
    velocity_window_seconds: int = 180  # ~2-3 min window for recent scan cycles
    approaching_breakout_pct: float = 0.5
    min_range_expansion_pct: float = 2.5
    max_promoted_shortlist: int = 45
    include_ohlc_in_stage1: bool = True
    # Stage-3 detailed validation gates (filter false breakouts & illiquid spikes)
    min_stage3_traded_value_inr: float = 5_000_000.0  # ₹50L minimum intraday traded value
    max_stage3_spread_pct: float = 0.35
    min_stage3_rvol: float = 1.15
    min_stage3_bars: int = 15

# Verified company name & sector corrections for actual holdings & key NSE stocks
VERIFIED_INSTRUMENT_METADATA_OVERRIDES: dict[str, dict[str, str]] = {
    "JPL": {
        "isin": "INE0BJO01010",
        "company_name": "Jio Platforms Limited",
        "sector": "Telecom & Digital Services",
    },
    "JIOFIN": {
        "isin": "INE758E01017",
        "company_name": "Jio Financial Services Limited",
        "sector": "Financial Services",
    },
    "RELIANCE": {
        "isin": "INE002A01018",
        "company_name": "Reliance Industries Limited",
        "sector": "Energy",
    },
    "SIEMENS": {
        "isin": "INE003A01024",
        "company_name": "Siemens Limited",
        "sector": "Defence & Capital Goods",
    },
    "BBOX": {
        "isin": "INE676A01027",
        "company_name": "Black Box Limited",
        "sector": "IT",
    },
}


def ensure_verified_instrument_metadata(db: Session) -> int:
    """Idempotently enrich verified company_name & sector metadata (e.g. JPL vs JIOFIN) using ISIN match."""
    updated = 0
    for sym, meta in VERIFIED_INSTRUMENT_METADATA_OVERRIDES.items():
        rows = (
            db.query(InstrumentMaster)
            .filter(InstrumentMaster.trading_symbol == sym, InstrumentMaster.segment == "CASH")
            .all()
        )
        for r in rows:
            # Verify ISIN parity when present so we never mislabel an unrelated scrip
            if r.isin and meta.get("isin") and r.isin.strip().upper() != meta["isin"]:
                continue
            changed = False
            if r.company_name != meta["company_name"]:
                r.company_name = meta["company_name"]
                changed = True
            if not r.sector or r.sector == "Unclassified":
                r.sector = meta["sector"]
                changed = True
            if changed:
                updated += 1
    if updated > 0:
        db.commit()
    return updated


def partition_nse_cash_universe(db: Session) -> dict[str, Any]:
    """Classify every InstrumentMaster row into eligible NSE CASH EQ vs documented exclusions."""
    all_rows = db.query(InstrumentMaster).filter(InstrumentMaster.is_active.is_(True)).all()
    eligible: list[InstrumentMaster] = []
    excluded_reasons: Counter[str] = Counter()

    for r in all_rows:
        if r.is_index:
            excluded_reasons["INDEX_NOT_EQUITY"] += 1
            continue
        ok, reason = is_cash_equity_scanner_eligible(
            exchange=r.exchange or "",
            segment=r.segment or "",
            instrument_type=r.instrument_type or "",
            series="",  # instrument_master stores series in instrument_type/buy_allowed after CSV sync
            company_name=r.company_name or "",
            buy_allowed=not bool(getattr(r, "is_halted", False)),
            sell_allowed=not bool(getattr(r, "is_halted", False)),
        )
        if not ok:
            excluded_reasons[reason] += 1
            continue
        if not r.trading_symbol or not r.groww_symbol or not r.exchange_token:
            excluded_reasons["INCOMPLETE_MAPPING"] += 1
            continue
        eligible.append(r)

    return {
        "total_instrument_master_rows": len(all_rows),
        "eligible_nse_eq": eligible,
        "eligible_count": len(eligible),
        "excluded_total": sum(excluded_reasons.values()),
        "excluded_breakdown": dict(sorted(excluded_reasons.items(), key=lambda x: -x[1])),
    }


def search_eligible_universe(
    db: Session,
    *,
    q: str = "",
    sector: str | None = None,
    only_with_live_data: bool = False,
    limit: int = 50,
    offset: int = 0,
    mode: str | None = None,
) -> dict[str, Any]:
    """Stage A: Search the complete eligible NSE CASH EQ universe by symbol, company name, ISIN, or sector."""
    active_mode = resolve_request_mode(db, mode)
    market_phase = get_market_phase()
    obs_sources = OBSERVATION_SOURCES_BY_MODE[active_mode]
    candle_sources = CANDLE_SOURCES_BY_MODE[active_mode]

    part = partition_nse_cash_universe(db)
    eligible = part["eligible_nse_eq"]

    q_clean = (q or "").strip().lower()
    sec_clean = (sector or "").strip().lower()

    # Exact latest observation per instrument in active_mode (zero 5000-row clipping!)
    latest_id_subq = (
        db.query(
            MarketObservation.instrument_id,
            func.max(MarketObservation.id).label("max_id"),
        )
        .filter(MarketObservation.source.in_(obs_sources))
        .group_by(MarketObservation.instrument_id)
        .subquery()
    )
    latest_obs_rows = (
        db.query(MarketObservation)
        .join(latest_id_subq, MarketObservation.id == latest_id_subq.c.max_id)
        .all()
    )
    obs_by_inst: dict[int, MarketObservation] = {o.instrument_id: o for o in latest_obs_rows}

    # Also track latest verified quote (source=groww_rest_quote) separately so LTP-only passes never erase quote/volume visibility!
    quote_id_subq = (
        db.query(
            MarketObservation.instrument_id,
            func.max(MarketObservation.id).label("max_id"),
        )
        .filter(MarketObservation.source.in_(("groww_rest_quote", "yahoo_finance_demo_quote") if active_mode != "GROWW_LIVE" else ("groww_rest_quote",)))
        .group_by(MarketObservation.instrument_id)
        .subquery()
    )
    quote_by_inst: dict[int, MarketObservation] = {
        o.instrument_id: o
        for o in db.query(MarketObservation).join(quote_id_subq, MarketObservation.id == quote_id_subq.c.max_id).all()
    }

    # Completed 1m, 5m, 15m candle counts & historical volume availability by instrument in active_mode
    c5_map = dict(
        db.query(OHLCVCandle.instrument_id, func.count(OHLCVCandle.id))
        .filter(
            OHLCVCandle.interval == "5m",
            OHLCVCandle.source.in_(candle_sources),
            OHLCVCandle.is_complete.is_(True),
        )
        .group_by(OHLCVCandle.instrument_id)
        .all()
    )
    c1_map = dict(
        db.query(OHLCVCandle.instrument_id, func.count(OHLCVCandle.id))
        .filter(
            OHLCVCandle.interval == "1m",
            OHLCVCandle.source.in_(candle_sources),
            OHLCVCandle.is_complete.is_(True),
        )
        .group_by(OHLCVCandle.instrument_id)
        .all()
    )
    c15_map = dict(
        db.query(OHLCVCandle.instrument_id, func.count(OHLCVCandle.id))
        .filter(
            OHLCVCandle.interval == "15m",
            OHLCVCandle.source.in_(candle_sources),
            OHLCVCandle.is_complete.is_(True),
        )
        .group_by(OHLCVCandle.instrument_id)
        .all()
    )
    hist_vol_ids = {
        row[0]
        for row in db.query(OHLCVCandle.instrument_id)
        .filter(
            OHLCVCandle.source.in_(candle_sources),
            OHLCVCandle.volume.isnot(None),
            OHLCVCandle.volume > 0,
        )
        .distinct()
        .all()
    }

    holding_syms = {h.trading_symbol.upper() for h in db.query(ActualGrowwHolding).all()}
    open_pos_syms = {p.trading_symbol.upper() for p in db.query(ActualGrowwPosition).filter(ActualGrowwPosition.quantity != 0).all()}

    filtered: list[tuple[int, InstrumentMaster, MarketObservation | None]] = []
    for inst in eligible:
        obs = obs_by_inst.get(inst.id)
        if only_with_live_data and obs is None:
            continue
        if sec_clean and (inst.sector or "unclassified").lower() != sec_clean:
            continue
        if q_clean:
            hay = f"{inst.trading_symbol} {inst.company_name or ''} {inst.isin or ''} {inst.sector or ''}".lower()
            if q_clean not in hay:
                continue
        # Priority sort: holdings/positions first, then has live quote + volume, then NIFTY50 stage, then alphabetical
        prio = 0
        if inst.trading_symbol in holding_syms or inst.trading_symbol in open_pos_syms:
            prio = 4
        elif obs is not None and (obs.volume or 0) > 0:
            prio = 3
        elif obs is not None:
            prio = 2
        elif (inst.universe_stage or 5) <= 1:
            prio = 1
        filtered.append((prio, inst, obs))

    filtered.sort(key=lambda x: (-x[0], x[1].universe_stage or 5, x[1].trading_symbol))
    total_matched = len(filtered)
    page_items = filtered[offset : offset + max(1, min(limit, 200))]

    rows_out: list[dict[str, Any]] = []
    for _prio, inst, obs in page_items:
        eff_ts = (obs.provider_timestamp or obs.received_at) if obs else None
        fresh = (
            compute_freshness_status(eff_ts, active_mode, market_phase["is_open"])
            if eff_ts is not None
            else "UNAVAILABLE"
        )
        rows_out.append(
            {
                "symbol": inst.trading_symbol,
                "company_name": inst.company_name,
                "exchange": inst.exchange,
                "groww_symbol": inst.groww_symbol,
                "exchange_token": inst.exchange_token,
                "isin": inst.isin,
                "sector": inst.sector or "Unclassified",
                "universe_stage": inst.universe_stage,
                "is_held_in_groww": inst.trading_symbol in holding_syms,
                "has_open_position": inst.trading_symbol in open_pos_syms,
                "ltp": float(obs.ltp) if obs else None,
                "change_pct": obs.change_pct if obs else None,
                "volume": obs.volume if obs else None,
                "traded_value": float(obs.traded_value) if (obs and obs.traded_value) else None,
                "source": obs.source if obs else "UNAVAILABLE",
                "data_classification": obs.data_classification if obs else "UNAVAILABLE",
                "freshness_status": fresh,
                "provider_timestamp": eff_ts.isoformat() if eff_ts else None,
                "received_at": obs.received_at.isoformat() if obs else None,
                "completed_1m_bars": int(c1_map.get(inst.id, 0)),
                "completed_5m_bars": int(c5_map.get(inst.id, 0)),
            }
        )

    # Full transparent 14-metric coverage counts across ENTIRE eligible NSE EQ universe
    eligible_ids = {i.id for i in eligible}
    ltp_covered = sum(1 for eid in eligible_ids if eid in obs_by_inst)
    quote_covered = sum(1 for eid in eligible_ids if eid in quote_by_inst)
    valid_vol_covered = sum(
        1
        for eid in eligible_ids
        if (eid in obs_by_inst and obs_by_inst[eid].volume is not None and obs_by_inst[eid].volume > 0)
        or (eid in quote_by_inst and quote_by_inst[eid].volume is not None and quote_by_inst[eid].volume > 0)
    )
    hist_vol_covered = sum(1 for eid in eligible_ids if eid in hist_vol_ids)
    stale_count = sum(
        1
        for eid in eligible_ids
        if eid in obs_by_inst
        and compute_freshness_status(obs_by_inst[eid].provider_timestamp or obs_by_inst[eid].received_at, active_mode, market_phase["is_open"]) == "STALE"
    )
    c1_covered = sum(1 for eid in eligible_ids if c1_map.get(eid, 0) > 0)
    c5_covered = sum(1 for eid in eligible_ids if c5_map.get(eid, 0) >= 26)
    c15_covered = sum(1 for eid in eligible_ids if c15_map.get(eid, 0) > 0)
    sched_st = universe_rolling_scanner.get_status()
    ltp_cov_pct = round(ltp_covered / part["eligible_count"] * 100.0, 2) if part["eligible_count"] else 0.0
    mapping_failures = int(part["excluded_breakdown"].get("INCOMPLETE_MAPPING", 0)) + int(sched_st.get("last_cycle_missing_from_provider", 0))

    return {
        "data_mode": active_mode,
        "market_phase": market_phase,
        "coverage": {
            "total_instrument_master_rows": part["total_instrument_master_rows"],
            "total_eligible_nse_eq": part["eligible_count"],
            "ltp_covered": ltp_covered,
            "ltp_coverage_pct": ltp_cov_pct,
            "quote_covered": quote_covered,
            "valid_volume_covered": valid_vol_covered,
            "historical_volume_covered": hist_vol_covered,
            "completed_1m_covered": c1_covered,
            "completed_5m_covered": c5_covered,
            "completed_15m_covered": c15_covered,
            "strategy_evaluated_eligible": c5_covered,
            "insufficient_data_count": part["eligible_count"] - c5_covered,
            "data_unavailable_ltp_count": part["eligible_count"] - ltp_covered,
            "stale_count": stale_count,
            "mapping_failures_count": mapping_failures,
            "excluded_total": part["excluded_total"],
            "excluded_breakdown": part["excluded_breakdown"],
            "coverage_tier_status": "FULL_LTP_PARTIAL_DEEP" if ltp_cov_pct >= 95.0 else "PARTIAL_COVERAGE",
        },
        "scheduler": sched_st,
        "total_matched": total_matched,
        "offset": offset,
        "limit": limit,
        "items": rows_out,
    }


async def scan_rolling_groww_ltp_batch(
    db: Session,
    *,
    batch_offset: int = 0,
    batch_size: int = 150,
    prioritize_holdings_and_leaders: bool = True,
) -> dict[str, Any]:
    """Stage B: Rolling broad-market LTP discovery across ALL eligible NSE EQ equities via Groww /v1/live-data/ltp.

    Strictly uses Groww's 50-symbol batch endpoint & centralized rate limiter.
    NEVER fabricates volume (LTP batch leaves volume=None).
    """
    conn = db.query(BrokerConnection).filter_by(provider="groww").first()
    token = decrypt_secret(conn.encrypted_access_token) if conn else ""
    if not token:
        return {"ok": False, "error": "Groww access token unavailable."}

    part = partition_nse_cash_universe(db)
    eligible = list(part["eligible_nse_eq"])

    holding_syms = {h.trading_symbol.upper() for h in db.query(ActualGrowwHolding).all()}
    open_pos_syms = {p.trading_symbol.upper() for p in db.query(ActualGrowwPosition).filter(ActualGrowwPosition.quantity != 0).all()}

    if prioritize_holdings_and_leaders:
        eligible.sort(
            key=lambda i: (
                0 if (i.trading_symbol in holding_syms or i.trading_symbol in open_pos_syms) else 1,
                i.universe_stage or 5,
                i.trading_symbol,
            )
        )
    else:
        eligible.sort(key=lambda i: i.trading_symbol)

    total = len(eligible)
    if total == 0:
        return {"ok": False, "error": "No eligible NSE EQ instruments in InstrumentMaster."}

    start = batch_offset % total
    selected = eligible[start : start + min(batch_size, 500)]
    if len(selected) < min(batch_size, total):
        selected.extend(eligible[0 : min(batch_size, total) - len(selected)])

    client = GrowwAPIClient(access_token=token)
    exch_syms = [f"NSE_{i.trading_symbol}" for i in selected]
    sym_to_inst = {f"NSE_{i.trading_symbol}": i for i in selected}

    ltp_map = await client.get_ltp_batch(exch_syms, segment="CASH")
    now = datetime.now(timezone.utc)
    persisted = 0
    for key, price in ltp_map.items():
        inst = sym_to_inst.get(key)
        if not inst or price is None or price <= 0:
            continue
        db.add(
            MarketObservation(
                instrument_id=inst.id,
                source="groww_rest_ltp",
                data_classification="LIVE",
                quality_status="PARTIAL_LTP_ONLY",
                ltp=price,
                volume=None,  # Critical: /v1/live-data/ltp does NOT supply volume!
                provider_timestamp=now,
                received_at=now,
                raw_metadata={"batch_scan": True, "volume_note": "LTP batch endpoint does not return volume."},
            )
        )
        persisted += 1
    db.commit()

    return {
        "ok": True,
        "scanned_at_ist": now.astimezone(IST).isoformat(),
        "total_eligible_nse_eq": total,
        "batch_offset": start,
        "next_batch_offset": (start + len(selected)) % total,
        "requested_symbols": len(selected),
        "ltp_received": len(ltp_map),
        "observations_persisted": persisted,
        "api_batches_used": (len(selected) + MAX_LTP_BATCH_SIZE - 1) // MAX_LTP_BATCH_SIZE,
        "volume_note": "Groww /v1/live-data/ltp provides LTP only (volume kept NULL; verified volume fetched via /v1/live-data/quote).",
    }


def _classify_priority_tiers(
    db: Session,
    eligible: list[InstrumentMaster],
) -> tuple[list[InstrumentMaster], list[InstrumentMaster], list[InstrumentMaster]]:
    """Partition eligible NSE EQ symbols into Tier 1 (holdings/positions/watchlist), Tier 2 (Stage 1 liquid), Tier 3 (rest)."""
    tier1_syms = {h.trading_symbol.upper() for h in db.query(ActualGrowwHolding).all()}
    tier1_syms |= {p.trading_symbol.upper() for p in db.query(ActualGrowwPosition).all()}
    tier1_syms |= {w.trading_symbol.upper() for w in db.query(WatchlistStock).all() if w.trading_symbol}

    t1: list[InstrumentMaster] = []
    t2: list[InstrumentMaster] = []
    t3: list[InstrumentMaster] = []
    for inst in eligible:
        sym = inst.trading_symbol.upper()
        if sym in tier1_syms:
            t1.append(inst)
        elif (inst.universe_stage or 5) <= 1:
            t2.append(inst)
        else:
            t3.append(inst)
    t1.sort(key=lambda i: i.trading_symbol)
    t2.sort(key=lambda i: i.trading_symbol)
    t3.sort(key=lambda i: i.trading_symbol)
    return t1, t2, t3


class UniverseRollingScanner:
    """Automated, rate-limited, persistent rolling scanner across ALL eligible NSE CASH EQ equities (v0.7.1 Section 2)."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()
        self.enabled: bool = True
        self.cycle_interval_seconds: int = 300  # 5m between full automatic market-hours passes
        self.in_flight: bool = False
        self.active_loop_count: int = 0
        self.funnel_config: AnomalyFunnelConfig = AnomalyFunnelConfig()
        self.state: dict[str, Any] = self._load_state()

    def _load_state(self) -> dict[str, Any]:
        default = {
            "total_full_cycles": 0,
            "current_offset": 0,
            "total_eligible_last_run": 0,
            "last_batch_at_ist": None,
            "last_full_cycle_started_at_ist": None,
            "last_full_cycle_completed_at_ist": None,
            "last_full_cycle_duration_sec": None,
            "last_cycle_batches": 0,
            "last_cycle_ohlc_batches": 0,
            "last_cycle_api_requests": 0,
            "last_cycle_succeeded": 0,
            "last_cycle_missing_from_provider": 0,
            "last_cycle_failed_batches": 0,
            "failed_symbols_retry_queue": [],
            "last_deep_quote_at_ist": None,
            "last_deep_quote_succeeded": 0,
            "last_candle_expand_at_ist": None,
            "last_candle_expand_symbols": 0,
            "last_promoted_shortlist": [],
            "last_promoted_count": 0,
            "last_stage3_validated_at_ist": None,
            "last_stage3_validated_count": 0,
            "last_stage3_passed_count": 0,
            "last_stage3_candidates": [],
            "last_error": None,
        }
        try:
            if SCANNER_STATE_PATH.exists():
                loaded = json.loads(SCANNER_STATE_PATH.read_text(encoding="utf-8"))
                default.update(loaded)
        except Exception:
            pass
        return default

    def _save_state(self) -> None:
        try:
            SCANNER_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
            SCANNER_STATE_PATH.write_text(json.dumps(self.state, indent=2), encoding="utf-8")
        except Exception as exc:
            logger.warning("Could not persist universe scanner state: %s", exc)

    def get_status(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "in_flight": self.in_flight,
            "active_loop_count": self.active_loop_count,
            "cycle_interval_seconds": self.cycle_interval_seconds,
            "funnel_config": asdict(self.funnel_config),
            "api_rate_limiter": groww_rate_limiter.stats(),
            **self.state,
        }

    def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._loop(), name="arthadesk_universe_rolling_scanner")

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _loop(self) -> None:
        self.active_loop_count = 1
        try:
            while not self._stop_event.is_set():
                try:
                    phase = get_market_phase()
                    if self.enabled and phase.get("is_open"):
                        db = SessionLocal()
                        try:
                            if resolve_request_mode(db) == "GROWW_LIVE":
                                await self.run_full_universe_ltp_pass(
                                    db,
                                    include_ohlc=self.funnel_config.include_ohlc_in_stage1,
                                )
                                await self.run_deep_quote_pass(
                                    db,
                                    max_symbols=self.funnel_config.max_promoted_shortlist,
                                )
                                await self.expand_groww_candle_coverage(
                                    db, max_new_symbols=18, days_back=5, intervals=("1m", "5m")
                                )
                                self.validate_promoted_candidates(db, mode="GROWW_LIVE")
                        finally:
                            db.close()
                except Exception as exc:
                    self.state["last_error"] = str(exc)[:240]
                    self._save_state()
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=float(self.cycle_interval_seconds))
                except asyncio.TimeoutError:
                    continue
        finally:
            self.active_loop_count = 0

    def detect_stage1_anomalies(
        self,
        db: Session,
        eligible: list[InstrumentMaster],
        *,
        config: AnomalyFunnelConfig | None = None,
        allow_yahoo_backup: bool = True,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        """Stage 1 -> Stage 2 Multi-Trigger Full-NSE Anomaly Detector.

        Evaluates ALL eligible NSE CASH EQ equities (not just NIFTY 50 or top gainers) across:
        1. MOVE_FROM_OPEN (>2% from opening price)
        2. PRICE_VELOCITY_2M (>1% over ~2 minutes)
        3. INTRADAY_HIGH_BREAKOUT (breaking above intraday high)
        4. INTRADAY_LOW_BREAKDOWN (breaking below intraday low)
        5. APPROACHING_BREAKOUT (within 0.5% of intraday high/low — catches setups BEFORE breakout)
        6. UNUSUAL_VOLATILITY (intraday range >= 2.5% of open)

        Strict Provider Priority & Isolation:
        - Primary: Groww live observations (`groww_rest_quote`, `groww_rest_ltp`, `groww_rest_ohlc`, `groww_ws_ltp`).
        - Secondary Backup (only when Groww is missing for an instrument): Yahoo Finance, explicitly tagged
          `source_tier="YAHOO_BACKUP"`, `confidence_downgraded=True`, `live_actionable=False`.
        - Never silently mixes Groww and Yahoo observations for the same instrument.
        """
        cfg = config or self.funnel_config
        max_out = limit if limit is not None else cfg.max_promoted_shortlist
        eligible_by_id = {i.id: i for i in eligible}
        if not eligible_by_id:
            return []

        now_utc = datetime.now(timezone.utc)
        cutoff = now_utc - timedelta(hours=72)
        velocity_cutoff = now_utc - timedelta(seconds=max(60, cfg.velocity_window_seconds))

        # Fetch latest and recent observations per instrument, strictly separated by provider family
        def _load_latest_and_velocity(sources: tuple[str, ...]) -> tuple[dict[int, MarketObservation], dict[int, MarketObservation]]:
            latest_ids_q = (
                db.query(MarketObservation.instrument_id, func.max(MarketObservation.id).label("max_id"))
                .filter(
                    MarketObservation.source.in_(sources),
                    MarketObservation.received_at >= cutoff,
                )
                .group_by(MarketObservation.instrument_id)
                .all()
            )
            vel_ids_q = (
                db.query(MarketObservation.instrument_id, func.min(MarketObservation.id).label("vel_id"))
                .filter(
                    MarketObservation.source.in_(sources),
                    MarketObservation.received_at >= velocity_cutoff,
                )
                .group_by(MarketObservation.instrument_id)
                .all()
            )
            need_ids: set[int] = set()
            latest_map_id: dict[int, int] = {}
            vel_map_id: dict[int, int] = {}
            for iid, mid in latest_ids_q:
                if iid in eligible_by_id:
                    latest_map_id[iid] = mid
                    need_ids.add(mid)
            for iid, vid in vel_ids_q:
                if iid in eligible_by_id:
                    vel_map_id[iid] = vid
                    need_ids.add(vid)
            if not need_ids:
                return {}, {}
            rows = {o.id: o for o in db.query(MarketObservation).filter(MarketObservation.id.in_(list(need_ids))).all()}
            return (
                {iid: rows[mid] for iid, mid in latest_map_id.items() if mid in rows},
                {iid: rows[vid] for iid, vid in vel_map_id.items() if vid in rows},
            )

        groww_latest, groww_vel = _load_latest_and_velocity(GROWW_OBS_SOURCES)
        yahoo_latest: dict[int, MarketObservation] = {}
        yahoo_vel: dict[int, MarketObservation] = {}
        if allow_yahoo_backup:
            yahoo_latest, yahoo_vel = _load_latest_and_velocity(YAHOO_OBS_SOURCES)

        anomalies: list[dict[str, Any]] = []
        for iid, inst in eligible_by_id.items():
            # Strict priority: Groww first, Yahoo backup ONLY if Groww is unavailable for this symbol
            if iid in groww_latest:
                last_o = groww_latest[iid]
                vel_o = groww_vel.get(iid)
                source_tier = "GROWW_PRIMARY"
                confidence_downgraded = False
            elif allow_yahoo_backup and iid in yahoo_latest:
                last_o = yahoo_latest[iid]
                vel_o = yahoo_vel.get(iid)
                source_tier = "YAHOO_BACKUP"
                confidence_downgraded = True
            else:
                continue

            if last_o.ltp is None or float(last_o.ltp) <= 0:
                continue
            ltp = float(last_o.ltp)
            open_p = float(last_o.open_price) if (last_o.open_price is not None and float(last_o.open_price) > 0) else None
            high_p = float(last_o.high_price) if (last_o.high_price is not None and float(last_o.high_price) > 0) else None
            low_p = float(last_o.low_price) if (last_o.low_price is not None and float(last_o.low_price) > 0) else None
            prev_c = float(last_o.prev_close) if (last_o.prev_close is not None and float(last_o.prev_close) > 0) else None

            move_from_open_pct = round((ltp - open_p) / open_p * 100.0, 2) if open_p else None
            move_from_prev_pct = round((ltp - prev_c) / prev_c * 100.0, 2) if prev_c else (
                round(float(last_o.change_pct), 2) if last_o.change_pct is not None else None
            )

            velocity_2m_pct: float | None = None
            if vel_o is not None and vel_o.id != last_o.id and vel_o.ltp is not None and float(vel_o.ltp) > 0:
                v_ref = float(vel_o.ltp)
                velocity_2m_pct = round((ltp - v_ref) / v_ref * 100.0, 2)

            range_pct = round((high_p - low_p) / open_p * 100.0, 2) if (high_p and low_p and open_p and high_p >= low_p) else None

            triggers: list[str] = []
            anomaly_score = 0.0
            direction_bias = "NEUTRAL"

            # 1. Movement from opening price (or prev_close fallback when OHLC absent)
            ref_move = move_from_open_pct if move_from_open_pct is not None else move_from_prev_pct
            if ref_move is not None and abs(ref_move) >= cfg.min_move_from_open_pct:
                triggers.append("MOVE_FROM_OPEN")
                anomaly_score += min(40.0, abs(ref_move) * 6.0)
                direction_bias = "BULLISH" if ref_move > 0 else "BEARISH"

            # 2. Rapid price velocity over ~2 minutes
            if velocity_2m_pct is not None and abs(velocity_2m_pct) >= cfg.min_velocity_pct_2m:
                triggers.append("PRICE_VELOCITY_2M")
                anomaly_score += min(35.0, abs(velocity_2m_pct) * 14.0)
                if direction_bias == "NEUTRAL":
                    direction_bias = "BULLISH" if velocity_2m_pct > 0 else "BEARISH"

            # 3. Intraday High Breakout / Low Breakdown / Approaching Breakout
            if high_p and low_p and high_p > low_p:
                dist_to_high_pct = ((high_p - ltp) / high_p) * 100.0
                dist_to_low_pct = ((ltp - low_p) / low_p) * 100.0
                if dist_to_high_pct <= 0.12 and (ref_move is None or ref_move > 0.3):
                    triggers.append("INTRADAY_HIGH_BREAKOUT")
                    anomaly_score += 22.0
                    direction_bias = "BULLISH"
                elif 0.12 < dist_to_high_pct <= cfg.approaching_breakout_pct and (ref_move is None or ref_move > 0.2):
                    triggers.append("APPROACHING_BREAKOUT")
                    anomaly_score += 18.0
                    if direction_bias == "NEUTRAL":
                        direction_bias = "BULLISH"
                if dist_to_low_pct <= 0.12 and (ref_move is None or ref_move < -0.3):
                    triggers.append("INTRADAY_LOW_BREAKDOWN")
                    anomaly_score += 22.0
                    direction_bias = "BEARISH"
                elif 0.12 < dist_to_low_pct <= cfg.approaching_breakout_pct and (ref_move is None or ref_move < -0.2):
                    triggers.append("APPROACHING_BREAKDOWN")
                    anomaly_score += 16.0
                    if direction_bias == "NEUTRAL":
                        direction_bias = "BEARISH"

            # 4. Unusual intraday volatility / range expansion
            if range_pct is not None and range_pct >= cfg.min_range_expansion_pct:
                triggers.append("UNUSUAL_VOLATILITY")
                anomaly_score += min(20.0, range_pct * 3.5)

            if not triggers:
                continue

            if confidence_downgraded:
                anomaly_score *= 0.65

            eff_ts = last_o.provider_timestamp or last_o.received_at
            anomalies.append({
                "instrument_id": inst.id,
                "symbol": inst.trading_symbol,
                "company_name": inst.company_name,
                "sector": inst.sector or "Unclassified",
                "universe_stage": inst.universe_stage,
                "ltp": round(ltp, 2),
                "open_price": round(open_p, 2) if open_p else None,
                "high_price": round(high_p, 2) if high_p else None,
                "low_price": round(low_p, 2) if low_p else None,
                "reference_price": round(open_p or prev_c or ltp, 2),
                "move_from_open_pct": move_from_open_pct,
                "move_pct": ref_move if ref_move is not None else 0.0,
                "abs_move_pct": abs(ref_move) if ref_move is not None else 0.0,
                "velocity_2m_pct": velocity_2m_pct,
                "range_pct": range_pct,
                "direction_bias": direction_bias,
                "anomaly_triggers": triggers,
                "anomaly_score": round(anomaly_score, 2),
                "source": last_o.source,
                "source_tier": source_tier,
                "data_classification": last_o.data_classification,
                "confidence_downgraded": confidence_downgraded,
                "live_actionable": not confidence_downgraded and last_o.data_classification == "LIVE",
                "observed_at_ist": eff_ts.astimezone(IST).isoformat() if eff_ts else None,
            })

        anomalies.sort(key=lambda a: (0 if a["source_tier"] == "GROWW_PRIMARY" else 1, -a["anomaly_score"], a["symbol"]))
        result = anomalies[:max_out]
        self.state["last_promoted_shortlist"] = result[:25]
        self.state["last_promoted_count"] = len(result)
        return result

    def detect_dynamic_ltp_movers(
        self,
        db: Session,
        eligible: list[InstrumentMaster],
        *,
        limit: int = 35,
    ) -> list[dict[str, Any]]:
        """Stage 1->2 Dynamic Mover & Anomaly Detection (backwards-compatible wrapper over detect_stage1_anomalies)."""
        anomalies = self.detect_stage1_anomalies(db, eligible, allow_yahoo_backup=False, limit=limit)
        if anomalies:
            return anomalies

        # Fallback to basic 1.25% LTP drift when OHLC/velocity triggers haven't fired yet
        eligible_by_id = {i.id: i for i in eligible}
        if not eligible_by_id:
            return []

        cutoff = datetime.now(timezone.utc) - timedelta(hours=72)
        agg_rows = (
            db.query(
                MarketObservation.instrument_id,
                func.min(MarketObservation.id).label("first_id"),
                func.max(MarketObservation.id).label("last_id"),
            )
            .filter(
                MarketObservation.source.in_(GROWW_OBS_SOURCES),
                MarketObservation.received_at >= cutoff,
            )
            .group_by(MarketObservation.instrument_id)
            .all()
        )
        need_ids: set[int] = set()
        for inst_id, fid, lid in agg_rows:
            if inst_id in eligible_by_id:
                need_ids.add(fid)
                need_ids.add(lid)
        if not need_ids:
            return []

        obs_map = {
            o.id: o
            for o in db.query(MarketObservation).filter(MarketObservation.id.in_(list(need_ids))).all()
        }

        movers: list[dict[str, Any]] = []
        for inst_id, fid, lid in agg_rows:
            inst = eligible_by_id.get(inst_id)
            if not inst:
                continue
            last_o = obs_map.get(lid)
            first_o = obs_map.get(fid)
            if not last_o or last_o.ltp is None or float(last_o.ltp) <= 0:
                continue
            ltp = float(last_o.ltp)
            ref = (
                float(last_o.prev_close)
                if (last_o.prev_close is not None and float(last_o.prev_close) > 0)
                else (float(first_o.ltp) if (first_o and first_o.ltp is not None and float(first_o.ltp) > 0) else None)
            )
            if ref is None or ref <= 0:
                continue
            chg_pct = round((ltp - ref) / ref * 100.0, 2)
            if abs(chg_pct) >= 1.25:
                movers.append({
                    "instrument_id": inst.id,
                    "symbol": inst.trading_symbol,
                    "ltp": round(ltp, 2),
                    "reference_price": round(ref, 2),
                    "move_pct": chg_pct,
                    "abs_move_pct": abs(chg_pct),
                    "anomaly_triggers": ["MOVE_FROM_REF"],
                    "source": last_o.source,
                    "source_tier": "GROWW_PRIMARY",
                })
        movers.sort(key=lambda m: m["abs_move_pct"], reverse=True)
        return movers[:limit]

    def build_dynamic_promotion_queue(
        self,
        db: Session,
        eligible: list[InstrumentMaster],
        *,
        max_symbols: int = 55,
    ) -> tuple[list[InstrumentMaster], list[dict[str, Any]]]:
        """5-Tier Priority Dynamic Promotion Queue (Upgraded Stage 2):
        1. Actual open Groww positions, open Paper positions & actual Groww holdings (highest priority)
        2. User watchlists
        3. Stage-1 full-NSE anomalies (emerging movers, approaching breakouts, velocity spikes, breakdowns, volatility)
        4. Core scanner candidates (t1)
        5. Remaining eligible universe (t2)
        """
        by_sym = {i.trading_symbol.upper(): i for i in eligible}
        picked: list[InstrumentMaster] = []
        seen: set[str] = set()

        def _add_sym(sym: str) -> None:
            s = sym.upper().strip()
            if s in seen or s not in by_sym:
                return
            seen.add(s)
            picked.append(by_sym[s])

        # Priority 1: Actual open Groww positions & open Paper positions (active risk protection)
        for p in db.query(ActualGrowwPosition).filter(ActualGrowwPosition.quantity != 0).all():
            _add_sym(p.trading_symbol)
        for pp in db.query(PaperPosition).filter(PaperPosition.is_open.is_(True), PaperPosition.quantity != 0).all():
            _add_sym(pp.trading_symbol)

        # Priority 2: Dynamic Stage-1 full-NSE anomalies (INDEPENDENT of watchlist; catches mid/small-cap movers like BOSCHLTD!)
        movers = self.detect_dynamic_ltp_movers(db, eligible, limit=max(40, self.funnel_config.max_promoted_shortlist))
        for m in movers:
            _add_sym(m["symbol"])

        # Priority 3: Actual Groww holdings & manually selected personal watchlist (optional boost, never a gate)
        for h in db.query(ActualGrowwHolding).all():
            _add_sym(h.trading_symbol)
        for w in db.query(WatchlistStock).all():
            _add_sym(w.trading_symbol)

        # Priority 4 & 5: Core scanner candidates + remaining eligible
        t1, t2, _t3 = _classify_priority_tiers(db, eligible)
        for inst in t1 + t2:
            if len(picked) >= max_symbols:
                break
            _add_sym(inst.trading_symbol)

        return picked[:max_symbols], movers

    async def run_full_universe_ltp_pass(
        self,
        db: Session,
        *,
        max_batches: int | None = None,
        inter_batch_delay_sec: float = 0.22,
        include_ohlc: bool = False,
    ) -> dict[str, Any]:
        """Stage 1: Execute a rate-limited, tiered LTP (+ optional OHLC) pass across ALL eligible NSE CASH EQ equities.

        Accounts transparently for Groww's 50-symbol batch limit:
        - LTP only: ~84 requests for 4,165 stocks.
        - LTP + OHLC: ~168 requests for 4,165 stocks (automatically yields OHLC when shared rate-limiter
          headroom is reserved for HIGH-priority open-position surveillance).
        """
        async with self._lock:
            self.in_flight = True
            started_wall = time.perf_counter()
            started_ist = datetime.now(IST)
            try:
                conn = db.query(BrokerConnection).filter_by(provider="groww").first()
                token = decrypt_secret(conn.encrypted_access_token) if conn else ""
                if not token:
                    self.state["last_error"] = "Groww access token unavailable."
                    self._save_state()
                    return {"ok": False, "error": "Groww access token unavailable."}

                part = partition_nse_cash_universe(db)
                eligible = list(part["eligible_nse_eq"])
                if not eligible:
                    return {"ok": False, "error": "No eligible NSE EQ instruments found."}

                t1, t2, t3 = _classify_priority_tiers(db, eligible)
                ordered = t1 + t2 + t3
                total = len(ordered)
                client = GrowwAPIClient(access_token=token)

                self.state["last_full_cycle_started_at_ist"] = started_ist.isoformat()
                self.state["total_eligible_last_run"] = total
                self.state["last_error"] = None

                total_batches = (total + MAX_LTP_BATCH_SIZE - 1) // MAX_LTP_BATCH_SIZE
                batches_to_run = min(total_batches, max_batches) if max_batches is not None else total_batches

                succeeded = 0
                missing_from_provider = 0
                failed_batches = 0
                ohlc_batches_executed = 0
                api_requests_consumed = 0
                failed_syms: list[str] = []
                tier_counts = {"tier1": len(t1), "tier2": len(t2), "tier3": len(t3)}

                for b_idx in range(batches_to_run):
                    chunk = ordered[b_idx * MAX_LTP_BATCH_SIZE : (b_idx + 1) * MAX_LTP_BATCH_SIZE]
                    exch_syms = [f"NSE_{i.trading_symbol}" for i in chunk]
                    sym_to_inst = {f"NSE_{i.trading_symbol}": i for i in chunk}

                    ltp_map: dict[str, Decimal] = {}
                    ohlc_map: dict[str, dict[str, Decimal | None]] = {}
                    try:
                        ltp_map = await client.get_ltp_batch(exch_syms, segment="CASH")
                        api_requests_consumed += 1
                    except ProviderError as exc:
                        if exc.http_status == 401 or exc.category == "INVALID_OR_EXPIRED_TOKEN":
                            self.state["last_error"] = f"Aborted LTP pass on batch {b_idx+1}: {exc.message[:180]}"
                            self._save_state()
                            return {"ok": False, "error": exc.message, "aborted_on_401": True}
                        # Bounded retry with exponential backoff once; if still failing, bisect into 2 halves
                        if exc.http_status == 429:
                            await asyncio.sleep(2.5)
                        else:
                            await asyncio.sleep(0.5)
                        try:
                            ltp_map = await client.get_ltp_batch(exch_syms, segment="CASH")
                            api_requests_consumed += 1
                        except Exception as exc2:
                            failed_batches += 1
                            self.state["last_error"] = f"Batch {b_idx+1}: {str(exc2)[:180]}"
                            mid = len(exch_syms) // 2
                            for sub in (exch_syms[:mid], exch_syms[mid:]):
                                if not sub:
                                    continue
                                try:
                                    sub_map = await client.get_ltp_batch(sub, segment="CASH")
                                    api_requests_consumed += 1
                                    ltp_map.update(sub_map)
                                except Exception:
                                    failed_syms.extend(s.replace("NSE_", "") for s in sub)

                    # Optional Stage-1 OHLC batch (only when enabled AND shared rate-limiter has background headroom)
                    if include_ohlc and ltp_map and groww_rate_limiter.has_background_headroom("live_data", needed=2):
                        try:
                            ohlc_map = await client.get_ohlc_batch(exch_syms, segment="CASH")
                            ohlc_batches_executed += 1
                            api_requests_consumed += 1
                        except ProviderError as o_exc:
                            if o_exc.http_status == 401 or o_exc.category == "INVALID_OR_EXPIRED_TOKEN":
                                self.state["last_error"] = f"Aborted OHLC pass on batch {b_idx+1}: {o_exc.message[:180]}"
                                self._save_state()
                                return {"ok": False, "error": o_exc.message, "aborted_on_401": True}
                            # Do not exhaust limits retrying OHLC; continue with LTP-only for this batch
                            logger.debug("Stage-1 OHLC batch %d skipped: %s", b_idx + 1, o_exc.message)
                        except Exception:
                            pass

                    now = datetime.now(timezone.utc)
                    batch_obs: list[MarketObservation] = []
                    for key, inst in sym_to_inst.items():
                        price = ltp_map.get(key)
                        if price is not None and price > 0:
                            o_row = ohlc_map.get(key) or {}
                            open_p = o_row.get("open")
                            high_p = o_row.get("high")
                            low_p = o_row.get("low")
                            prev_c = o_row.get("close")
                            chg_abs = (price - prev_c) if (prev_c is not None and prev_c > 0) else None
                            chg_pct = round(float((price - prev_c) / prev_c) * 100.0, 2) if (prev_c is not None and prev_c > 0) else None
                            batch_obs.append(
                                MarketObservation(
                                    instrument_id=inst.id,
                                    source="groww_rest_ohlc" if o_row else "groww_rest_ltp",
                                    data_classification="LIVE",
                                    quality_status="PARTIAL_LTP_OHLC_NO_VOL" if o_row else "PARTIAL_LTP_ONLY",
                                    ltp=price,
                                    open_price=open_p,
                                    high_price=high_p,
                                    low_price=low_p,
                                    prev_close=prev_c,
                                    change_abs=chg_abs,
                                    change_pct=chg_pct,
                                    volume=None,  # Strictly NULL — neither LTP nor OHLC batch provides volume
                                    provider_timestamp=now,
                                    received_at=now,
                                    raw_metadata={
                                        "rolling_scan": True,
                                        "batch_idx": b_idx + 1,
                                        "has_ohlc": bool(o_row),
                                    },
                                )
                            )
                            succeeded += 1
                        else:
                            missing_from_provider += 1

                    if batch_obs:
                        db.add_all(batch_obs)
                        db.commit()

                    self.state["current_offset"] = min(total, (b_idx + 1) * MAX_LTP_BATCH_SIZE) % total
                    self.state["last_batch_at_ist"] = datetime.now(IST).isoformat()
                    if b_idx < batches_to_run - 1 and inter_batch_delay_sec > 0:
                        await asyncio.sleep(inter_batch_delay_sec)

                duration_sec = round(time.perf_counter() - started_wall, 2)
                completed_full = batches_to_run == total_batches
                if completed_full:
                    self.state["total_full_cycles"] = int(self.state.get("total_full_cycles", 0)) + 1
                    self.state["last_full_cycle_completed_at_ist"] = datetime.now(IST).isoformat()
                    self.state["last_full_cycle_duration_sec"] = duration_sec
                self.state["last_cycle_batches"] = batches_to_run
                self.state["last_cycle_ohlc_batches"] = ohlc_batches_executed
                self.state["last_cycle_api_requests"] = api_requests_consumed
                self.state["last_cycle_succeeded"] = succeeded
                self.state["last_cycle_missing_from_provider"] = missing_from_provider
                self.state["last_cycle_failed_batches"] = failed_batches
                self.state["failed_symbols_retry_queue"] = sorted(set(failed_syms))[:200]
                self._save_state()

                return {
                    "ok": True,
                    "completed_full_cycle": completed_full,
                    "total_eligible_nse_eq": total,
                    "tiers": tier_counts,
                    "batches_executed": batches_to_run,
                    "ohlc_batches_executed": ohlc_batches_executed,
                    "api_requests_consumed": api_requests_consumed,
                    "total_batches_for_full_pass": total_batches,
                    "symbols_succeeded": succeeded,
                    "symbols_missing_from_provider": missing_from_provider,
                    "failed_batches": failed_batches,
                    "duration_sec": duration_sec,
                    "coverage_pct": round(succeeded / total * 100.0, 2) if total else 0.0,
                    "completed_at_ist": datetime.now(IST).isoformat(),
                    "volume_note": "Stage-1 LTP/OHLC pass preserves volume=None (never fabricated). Stage-3 deep quotes fetch verified volume.",
                }
            finally:
                self.in_flight = False

    async def run_deep_quote_pass(
        self,
        db: Session,
        *,
        symbols: list[str] | None = None,
        max_symbols: int = 55,
        inter_req_delay_sec: float = 0.22,
    ) -> dict[str, Any]:
        """Stage-2 Deep Analysis: fetch full Groww /v1/live-data/quote (OHLC, prev_close, verified volume, bid/ask)."""
        conn = db.query(BrokerConnection).filter_by(provider="groww").first()
        token = decrypt_secret(conn.encrypted_access_token) if conn else ""
        if not token:
            return {"ok": False, "error": "Groww access token unavailable."}

        part = partition_nse_cash_universe(db)
        eligible = list(part["eligible_nse_eq"])
        by_sym = {i.trading_symbol.upper(): i for i in eligible}

        targets: list[InstrumentMaster] = []
        promoted_movers: list[dict[str, Any]] = []
        if symbols:
            for s in symbols:
                inst = by_sym.get(s.upper().strip())
                if inst:
                    targets.append(inst)
        else:
            targets, promoted_movers = self.build_dynamic_promotion_queue(db, eligible, max_symbols=max_symbols)
            self.state["last_promoted_movers"] = promoted_movers[:15]

        client = GrowwAPIClient(access_token=token)
        succeeded = 0
        with_volume = 0
        failed: list[dict[str, str]] = []
        t0 = time.perf_counter()

        for idx, inst in enumerate(targets):
            try:
                q = await client.get_quote(inst.trading_symbol, exchange="NSE", segment="CASH")
                if q.ltp is not None and q.ltp > 0:
                    db.add(
                        MarketObservation(
                            instrument_id=inst.id,
                            source="groww_rest_quote",
                            data_classification="LIVE",
                            quality_status=q.quality_status or "VALID",
                            ltp=q.ltp,
                            open_price=q.open_price,
                            high_price=q.high_price,
                            low_price=q.low_price,
                            prev_close=q.prev_close,
                            average_price=q.average_price,
                            change_abs=q.change_abs,
                            change_pct=q.change_pct,
                            volume=q.volume,
                            traded_value=q.traded_value,
                            bid_price=q.bid_price,
                            ask_price=q.ask_price,
                            bid_qty=q.bid_qty,
                            ask_qty=q.ask_qty,
                            provider_timestamp=q.provider_timestamp,
                            received_at=q.received_at,
                            raw_metadata=q.raw_metadata or {},
                        )
                    )
                    succeeded += 1
                    if q.volume is not None and q.volume > 0:
                        with_volume += 1
            except Exception as exc:
                failed.append({"symbol": inst.trading_symbol, "error": str(exc)[:140]})
            if (idx + 1) % 10 == 0:
                db.commit()
            if idx < len(targets) - 1 and inter_req_delay_sec > 0:
                await asyncio.sleep(inter_req_delay_sec)

        db.commit()
        self.state["last_deep_quote_at_ist"] = datetime.now(IST).isoformat()
        self.state["last_deep_quote_succeeded"] = succeeded
        self._save_state()

        return {
            "ok": True,
            "requested": len(targets),
            "succeeded": succeeded,
            "verified_volume_count": with_volume,
            "failed_count": len(failed),
            "failed_sample": failed[:10],
            "duration_sec": round(time.perf_counter() - t0, 2),
            "completed_at_ist": datetime.now(IST).isoformat(),
        }

    async def expand_groww_candle_coverage(
        self,
        db: Session,
        *,
        symbols: list[str] | None = None,
        max_new_symbols: int = 15,
        days_back: int = 20,
        intervals: tuple[str, ...] = ("5m", "15m"),
        inter_req_delay_sec: float = 0.25,
    ) -> dict[str, Any]:
        """Incremental, deduplicated Groww historical candle ingestion across priority NSE EQ equities (Section 3.2)."""
        conn = db.query(BrokerConnection).filter_by(provider="groww").first()
        token = decrypt_secret(conn.encrypted_access_token) if conn else ""
        if not token:
            return {"ok": False, "error": "Groww access token unavailable."}

        part = partition_nse_cash_universe(db)
        eligible = list(part["eligible_nse_eq"])
        by_sym = {i.trading_symbol.upper(): i for i in eligible}

        # Identify which instruments already have >= 200 completed Groww 5m candles
        existing_5m = dict(
            db.query(OHLCVCandle.instrument_id, func.count(OHLCVCandle.id))
            .filter(OHLCVCandle.source == "groww_historical_candles", OHLCVCandle.interval == "5m")
            .group_by(OHLCVCandle.instrument_id)
            .all()
        )

        targets: list[InstrumentMaster] = []
        if symbols:
            for s in symbols:
                inst = by_sym.get(s.upper().strip())
                if inst:
                    targets.append(inst)
        else:
            # Dynamic Stage D promotion: refresh candles whenever latest 5m bar is >10m old during live hours
            # (fixes the bug where movers like BOSCHLTD stopped refreshing after 10:00 IST!)
            promoted_queue, promoted_movers = self.build_dynamic_promotion_queue(db, eligible, max_symbols=max_new_symbols * 3)
            self.state["last_promoted_movers"] = promoted_movers[:20]
            today_ist = datetime.now(IST).date()
            now_check = datetime.now(timezone.utc)
            latest_5m_ts = dict(
                db.query(OHLCVCandle.instrument_id, func.max(OHLCVCandle.timestamp))
                .filter(
                    OHLCVCandle.source == "groww_historical_candles",
                    OHLCVCandle.interval == "5m",
                    OHLCVCandle.session_date == today_ist,
                )
                .group_by(OHLCVCandle.instrument_id)
                .all()
            )
            for inst in promoted_queue:
                last_ts = latest_5m_ts.get(inst.id)
                if last_ts is not None and last_ts.tzinfo is None:
                    last_ts = last_ts.replace(tzinfo=timezone.utc)
                stale_today = last_ts is None or (now_check - last_ts) > timedelta(minutes=10)
                if existing_5m.get(inst.id, 0) < 200 or stale_today:
                    targets.append(inst)
                if len(targets) >= max_new_symbols:
                    break

        client = GrowwAPIClient(access_token=token)
        now_utc = datetime.now(timezone.utc)
        start_utc = now_utc - timedelta(days=min(days_back, 28))
        iv_map = {"1m": "1minute", "5m": "5minute", "15m": "15minute"}

        total_inserted = 0
        per_symbol: list[dict[str, Any]] = []
        t0 = time.perf_counter()

        for inst in targets:
            sym_inserted = 0
            sym_err = None
            for iv in intervals:
                g_iv = iv_map.get(iv, "5minute")
                try:
                    existing_ts = {
                        row[0].replace(tzinfo=timezone.utc) if row[0].tzinfo is None else row[0]
                        for row in db.query(OHLCVCandle.timestamp)
                        .filter(
                            OHLCVCandle.instrument_id == inst.id,
                            OHLCVCandle.interval == iv,
                            OHLCVCandle.source == "groww_historical_candles",
                        )
                        .all()
                    }
                    candles = await client.get_historical_candles(
                        inst.trading_symbol,
                        exchange="NSE",
                        segment="CASH",
                        start_time=start_utc,
                        end_time=now_utc,
                        candle_interval=g_iv,
                        groww_symbol=inst.groww_symbol,
                    )
                    new_rows: list[OHLCVCandle] = []
                    for c in candles:
                        ts = c.timestamp.replace(tzinfo=timezone.utc) if c.timestamp.tzinfo is None else c.timestamp
                        if ts in existing_ts:
                            continue
                        existing_ts.add(ts)
                        new_rows.append(
                            OHLCVCandle(
                                instrument_id=inst.id,
                                interval=iv,
                                session_date=ts.astimezone(IST).date(),
                                timestamp=ts,
                                open=c.open,
                                high=c.high,
                                low=c.low,
                                close=c.close,
                                volume=c.volume,
                                volume_source="direct" if c.volume is not None else "unavailable",
                                is_complete=bool(c.is_complete),
                                source="groww_historical_candles",
                                data_classification="HISTORICAL",
                                quality_status=c.quality_status or "VALID",
                            )
                        )
                    if new_rows:
                        db.add_all(new_rows)
                        db.commit()
                        sym_inserted += len(new_rows)
                        total_inserted += len(new_rows)
                except Exception as exc:
                    sym_err = str(exc)[:140]
                if inter_req_delay_sec > 0:
                    await asyncio.sleep(inter_req_delay_sec)
            per_symbol.append({"symbol": inst.trading_symbol, "inserted": sym_inserted, "error": sym_err})

        self.state["last_candle_expand_at_ist"] = datetime.now(IST).isoformat()
        self.state["last_candle_expand_symbols"] = len([x for x in per_symbol if x["inserted"] > 0])
        self._save_state()

        return {
            "ok": True,
            "symbols_targeted": len(targets),
            "total_new_candles_inserted": total_inserted,
            "duration_sec": round(time.perf_counter() - t0, 2),
            "per_symbol": per_symbol,
        }

    def validate_promoted_candidates(
        self,
        db: Session,
        *,
        symbols: list[str] | None = None,
        mode: str | None = None,
        config: AnomalyFunnelConfig | None = None,
    ) -> dict[str, Any]:
        """Stage 3: Detailed multi-factor technical & liquidity validation for promoted Stage-2 stocks.

        Validates ONLY promoted candidates using:
        - Verified volume & relative volume (RVOL)
        - Liquidity (traded value) & bid-ask spread
        - VWAP positioning, EMA 9/21, RSI 14, ADX 14, ATR 14
        - Support/Resistance, breakout candle strength & market regime
        Rejects illiquid spikes, wide spreads, missing volume, and never lets delayed Yahoo backup
        data confirm a live breakout.
        """
        cfg = config or self.funnel_config
        active_mode = resolve_request_mode(db, mode)
        phase = get_market_phase()
        part = partition_nse_cash_universe(db)
        eligible = list(part["eligible_nse_eq"])
        by_sym = {i.trading_symbol.upper(): i for i in eligible}

        promoted_anomalies = self.detect_stage1_anomalies(
            db,
            eligible,
            config=cfg,
            allow_yahoo_backup=(active_mode != "GROWW_LIVE"),
        )
        anomaly_by_sym = {a["symbol"].upper(): a for a in promoted_anomalies}

        if symbols:
            target_syms = [s.upper().strip() for s in symbols if s.upper().strip() in by_sym]
        else:
            target_syms = [a["symbol"].upper() for a in promoted_anomalies]

        # Compute NIFTY market regime from stored 5m candles for context
        nifty_inst = (
            db.query(InstrumentMaster)
            .filter(InstrumentMaster.trading_symbol.in_(("NIFTY", "^NSEI", "NIFTY 50")))
            .first()
        )
        market_regime_label = "UNCERTAIN"
        candle_sources = CANDLE_SOURCES_BY_MODE.get(active_mode, ("groww_historical_candles", "groww_live_canonical"))
        if nifty_inst:
            n_rows = (
                db.query(OHLCVCandle)
                .filter(
                    OHLCVCandle.instrument_id == nifty_inst.id,
                    OHLCVCandle.interval == "5m",
                    OHLCVCandle.source.in_(candle_sources),
                    OHLCVCandle.is_complete.is_(True),
                )
                .order_by(OHLCVCandle.timestamp.desc())
                .limit(80)
                .all()
            )
            n_rows.reverse()
            if len(n_rows) >= 20:
                n_bars = [
                    CandleBar(
                        timestamp=c.timestamp.replace(tzinfo=timezone.utc) if c.timestamp.tzinfo is None else c.timestamp,
                        open=float(c.open), high=float(c.high), low=float(c.low), close=float(c.close),
                        volume=c.volume, interval=c.interval, is_complete=c.is_complete,
                        volume_source=c.volume_source, source=c.source,
                        data_classification=c.data_classification, quality_status=c.quality_status,
                    )
                    for c in n_rows
                ]
                reg = detect_market_regime(n_bars)
                market_regime_label = getattr(reg, "regime", "UNCERTAIN")

        validated: list[dict[str, Any]] = []
        passed_count = 0

        for sym in target_syms:
            inst = by_sym.get(sym)
            if not inst:
                continue
            anom = anomaly_by_sym.get(sym) or {}

            # Strict Groww-first quote lookup; Yahoo backup ONLY when Groww quote absent
            q_obs = (
                db.query(MarketObservation)
                .filter(
                    MarketObservation.instrument_id == inst.id,
                    MarketObservation.source == "groww_rest_quote",
                )
                .order_by(MarketObservation.id.desc())
                .first()
            )
            source_tier = "GROWW_PRIMARY"
            confidence_downgraded = False
            if q_obs is None:
                q_obs = (
                    db.query(MarketObservation)
                    .filter(
                        MarketObservation.instrument_id == inst.id,
                        MarketObservation.source.in_(GROWW_OBS_SOURCES),
                    )
                    .order_by(MarketObservation.id.desc())
                    .first()
                )
            if q_obs is None:
                q_obs = (
                    db.query(MarketObservation)
                    .filter(
                        MarketObservation.instrument_id == inst.id,
                        MarketObservation.source.in_(YAHOO_OBS_SOURCES),
                    )
                    .order_by(MarketObservation.id.desc())
                    .first()
                )
                if q_obs is not None:
                    source_tier = "YAHOO_BACKUP"
                    confidence_downgraded = True

            # Candles: Groww primary first, Yahoo backup ONLY when Groww candles missing
            c_rows = (
                db.query(OHLCVCandle)
                .filter(
                    OHLCVCandle.instrument_id == inst.id,
                    OHLCVCandle.interval == "5m",
                    OHLCVCandle.source.in_(("groww_historical_candles", "groww_live_canonical")),
                    OHLCVCandle.is_complete.is_(True),
                )
                .order_by(OHLCVCandle.timestamp.desc())
                .limit(80)
                .all()
            )
            candle_source_tier = "GROWW_PRIMARY"
            if len(c_rows) < cfg.min_stage3_bars:
                y_rows = (
                    db.query(OHLCVCandle)
                    .filter(
                        OHLCVCandle.instrument_id == inst.id,
                        OHLCVCandle.interval == "5m",
                        OHLCVCandle.source == "yahoo_finance_demo_candle",
                        OHLCVCandle.is_complete.is_(True),
                    )
                    .order_by(OHLCVCandle.timestamp.desc())
                    .limit(80)
                    .all()
                )
                if len(y_rows) > len(c_rows):
                    c_rows = y_rows
                    candle_source_tier = "YAHOO_BACKUP"
                    confidence_downgraded = True
            c_rows.reverse()

            rejection_reasons: list[str] = []
            confirming_factors: list[str] = []

            ltp = float(q_obs.ltp) if (q_obs and q_obs.ltp is not None) else anom.get("ltp")
            volume = q_obs.volume if (q_obs and q_obs.volume is not None) else None
            traded_val = float(q_obs.traded_value) if (q_obs and q_obs.traded_value is not None) else None
            if traded_val is None and ltp and volume and volume > 0:
                traded_val = round(ltp * volume, 2)

            spread_pct: float | None = None
            if q_obs and q_obs.bid_price and q_obs.ask_price and float(q_obs.bid_price) > 0 and float(q_obs.ask_price) >= float(q_obs.bid_price):
                mid = (float(q_obs.bid_price) + float(q_obs.ask_price)) / 2.0
                if mid > 0:
                    spread_pct = round(((float(q_obs.ask_price) - float(q_obs.bid_price)) / mid) * 100.0, 4)

            if volume is None or volume <= 0:
                rejection_reasons.append("MISSING_VERIFIED_VOLUME")
            if traded_val is not None and traded_val < cfg.min_stage3_traded_value_inr:
                rejection_reasons.append(f"ILLIQUID_TRADED_VALUE (₹{traded_val:,.0f} < ₹{cfg.min_stage3_traded_value_inr:,.0f})")
            if spread_pct is not None and spread_pct > cfg.max_stage3_spread_pct:
                rejection_reasons.append(f"WIDE_BID_ASK_SPREAD ({spread_pct:.2f}% > {cfg.max_stage3_spread_pct:.2f}%)")

            # Compute technicals on completed 5m bars
            vwap_val = ema9_val = ema21_val = rsi14_val = adx14_val = atr14_val = rvol_val = None
            support_lvl = resistance_lvl = breakout_body_ratio = None
            vwap_position = "UNAVAILABLE"
            ema_alignment = "UNAVAILABLE"

            if len(c_rows) >= cfg.min_stage3_bars:
                bars = [
                    CandleBar(
                        timestamp=c.timestamp.replace(tzinfo=timezone.utc) if c.timestamp.tzinfo is None else c.timestamp,
                        open=float(c.open), high=float(c.high), low=float(c.low), close=float(c.close),
                        volume=c.volume, interval=c.interval, is_complete=c.is_complete,
                        volume_source=c.volume_source, source=c.source,
                        data_classification=c.data_classification, quality_status=c.quality_status,
                    )
                    for c in c_rows
                ]
                closes = [b.close for b in bars]
                vwap_s = compute_vwap(bars)
                vwap_val = round(vwap_s[-1], 2) if vwap_s and vwap_s[-1] is not None else None
                e9 = compute_ema(closes, 9)
                e21 = compute_ema(closes, 21)
                ema9_val = round(e9[-1], 2) if e9 and e9[-1] is not None else None
                ema21_val = round(e21[-1], 2) if e21 and e21[-1] is not None else None
                rsi_s = compute_rsi(closes, 14)
                rsi14_val = round(rsi_s[-1], 2) if rsi_s and rsi_s[-1] is not None else None
                adx_dict = compute_adx(bars, 14)
                adx_s = adx_dict.get("adx") if isinstance(adx_dict, dict) else adx_dict
                adx14_val = round(adx_s[-1], 2) if adx_s and adx_s[-1] is not None else None
                atr_s = compute_atr(bars, 14)
                atr14_val = round(atr_s[-1], 2) if atr_s and atr_s[-1] is not None else None
                rvol_res = compute_relative_volume(bars[-1], bars[:-1], rolling_fallback_bars=10)
                rvol_val = round(rvol_res.relative_volume, 2) if (rvol_res and rvol_res.relative_volume is not None) else None

                prior = bars[:-1][-20:] if len(bars) >= 5 else bars
                support_lvl = round(min(b.low for b in prior), 2)
                resistance_lvl = round(max(b.high for b in prior), 2)
                last_b = bars[-1]
                bar_range = max(1e-6, last_b.high - last_b.low)
                breakout_body_ratio = round(abs(last_b.close - last_b.open) / bar_range, 2)

                ref_price = ltp or last_b.close
                if vwap_val:
                    vwap_position = "ABOVE_VWAP" if ref_price >= vwap_val else "BELOW_VWAP"
                if ema9_val and ema21_val:
                    ema_alignment = "BULLISH_EMA" if ema9_val > ema21_val else ("BEARISH_EMA" if ema9_val < ema21_val else "FLAT")

                bias = anom.get("direction_bias", "BULLISH")
                if bias == "BULLISH":
                    if vwap_position == "ABOVE_VWAP":
                        confirming_factors.append("ABOVE_VWAP")
                    elif vwap_position == "BELOW_VWAP":
                        rejection_reasons.append("BELOW_VWAP_AGAINST_BULLISH_MOVE")
                    if ema_alignment == "BULLISH_EMA":
                        confirming_factors.append("EMA9_ABOVE_EMA21")
                elif bias == "BEARISH":
                    if vwap_position == "BELOW_VWAP":
                        confirming_factors.append("BELOW_VWAP")
                    elif vwap_position == "ABOVE_VWAP":
                        rejection_reasons.append("ABOVE_VWAP_AGAINST_BEARISH_MOVE")
                    if ema_alignment == "BEARISH_EMA":
                        confirming_factors.append("EMA9_BELOW_EMA21")

                if rvol_val is not None:
                    if rvol_val >= cfg.min_stage3_rvol:
                        confirming_factors.append(f"RVOL_CONFIRMED ({rvol_val:.2f}x)")
                    else:
                        rejection_reasons.append(f"LOW_RELATIVE_VOLUME ({rvol_val:.2f}x < {cfg.min_stage3_rvol:.2f}x)")
                if adx14_val is not None and adx14_val >= 20.0:
                    confirming_factors.append(f"TREND_STRENGTH_ADX ({adx14_val:.1f})")
                if breakout_body_ratio is not None and breakout_body_ratio >= 0.55:
                    confirming_factors.append(f"STRONG_BREAKOUT_CANDLE (body {breakout_body_ratio:.0%})")
            else:
                rejection_reasons.append(f"INSUFFICIENT_5M_CANDLES ({len(c_rows)} < {cfg.min_stage3_bars})")

            if confidence_downgraded:
                rejection_reasons.append("BACKUP_DELAYED_SOURCE_CONFIDENCE_DOWNGRADED")

            # Never treat market-closed or Yahoo-backup as confirmed live breakout
            is_live_market = bool(phase.get("is_open"))
            hard_blocks = [r for r in rejection_reasons if not r.startswith("BACKUP_DELAYED_SOURCE")]
            validation_status = (
                "VALIDATED_FOR_STRATEGY_ENGINE"
                if (not hard_blocks and len(confirming_factors) >= 2 and not confidence_downgraded)
                else ("WATCH_BACKUP_DATA_ONLY" if (not hard_blocks and confidence_downgraded) else "FILTERED_OUT")
            )
            if validation_status == "VALIDATED_FOR_STRATEGY_ENGINE":
                passed_count += 1

            raw_meta = (q_obs.raw_metadata or {}) if q_obs else {}
            validated.append({
                "symbol": sym,
                "company_name": inst.company_name,
                "sector": inst.sector or "Unclassified",
                "direction_bias": anom.get("direction_bias", "NEUTRAL"),
                "anomaly_triggers": anom.get("anomaly_triggers", []),
                "anomaly_score": anom.get("anomaly_score", 0.0),
                "validation_status": validation_status,
                "live_actionable": bool(validation_status == "VALIDATED_FOR_STRATEGY_ENGINE" and is_live_market and active_mode == "GROWW_LIVE"),
                "confidence_downgraded": confidence_downgraded,
                "quote_source": q_obs.source if q_obs else "UNAVAILABLE",
                "quote_source_tier": source_tier,
                "candle_source_tier": candle_source_tier,
                "ltp": round(ltp, 2) if ltp is not None else None,
                "volume": volume,
                "traded_value_inr": traded_val,
                "bid_ask_spread_pct": spread_pct,
                "depth_buy_qty_5": raw_meta.get("depth_buy_qty_5"),
                "depth_sell_qty_5": raw_meta.get("depth_sell_qty_5"),
                "rvol": rvol_val,
                "vwap": vwap_val,
                "vwap_position": vwap_position,
                "ema_9": ema9_val,
                "ema_21": ema21_val,
                "ema_alignment": ema_alignment,
                "rsi_14": rsi14_val,
                "adx_14": adx14_val,
                "atr_14": atr14_val,
                "support": support_lvl,
                "resistance": resistance_lvl,
                "breakout_body_ratio": breakout_body_ratio,
                "market_regime": market_regime_label,
                "confirming_factors": confirming_factors,
                "rejection_reasons": rejection_reasons,
            })

        self.state["last_stage3_validated_at_ist"] = datetime.now(IST).isoformat()
        self.state["last_stage3_validated_count"] = len(validated)
        self.state["last_stage3_passed_count"] = passed_count
        self.state["last_stage3_candidates"] = validated[:25]
        self._save_state()

        return {
            "evaluated_at_ist": datetime.now(IST).isoformat(),
            "data_mode": active_mode,
            "market_phase": phase,
            "market_regime": market_regime_label,
            "promoted_evaluated": len(validated),
            "stage3_passed_count": passed_count,
            "stage3_filtered_count": len(validated) - passed_count,
            "candidates": validated,
        }

    def get_anomaly_funnel_snapshot(self, db: Session, *, mode: str | None = None) -> dict[str, Any]:
        """Unified monitoring snapshot for the 3-Stage NSE Anomaly Funnel & shared API budget."""
        active_mode = resolve_request_mode(db, mode)
        part = partition_nse_cash_universe(db)
        eligible = list(part["eligible_nse_eq"])
        promoted = self.detect_stage1_anomalies(
            db,
            eligible,
            allow_yahoo_backup=(active_mode != "GROWW_LIVE"),
        )
        return {
            "generated_at_ist": datetime.now(IST).isoformat(),
            "data_mode": active_mode,
            "market_phase": get_market_phase(),
            "universe_eligible_nse_eq": part["eligible_count"],
            "stocks_scanned_last_cycle": int(self.state.get("last_cycle_succeeded") or 0),
            "stocks_promoted_stage2": len(promoted),
            "stocks_validated_stage3": int(self.state.get("last_stage3_validated_count") or 0),
            "stocks_passed_stage3": int(self.state.get("last_stage3_passed_count") or 0),
            "last_full_cycle_completed_at_ist": self.state.get("last_full_cycle_completed_at_ist"),
            "last_full_cycle_duration_sec": self.state.get("last_full_cycle_duration_sec"),
            "last_cycle_api_requests": int(self.state.get("last_cycle_api_requests") or 0),
            "last_cycle_ohlc_batches": int(self.state.get("last_cycle_ohlc_batches") or 0),
            "api_rate_limiter": groww_rate_limiter.stats(),
            "funnel_config": asdict(self.funnel_config),
            "promoted_shortlist": promoted[:20],
            "stage3_candidates": self.state.get("last_stage3_candidates") or [],
        }


def detect_intraday_momentum_continuation(
    bars: list[CandleBar],
    *,
    ltp: float | None = None,
) -> dict[str, Any]:
    """Repeated Intraday Momentum & Continuation Detector (Bullish & Bearish).

    Recognizes multi-leg intraday momentum rather than treating the session as one isolated bar:
    - Counts distinct impulse legs (higher-high/higher-low or lower-low/lower-high)
    - Checks consecutive directional candles, VWAP reclaim/hold, EMA 9/21 stack, volume expansion
    - Evaluates pullback/consolidation-high breakout for fresh continuation entries
    - Explicitly flags TOO_EXTENDED_DO_NOT_CHASE when price is >2.5% or >3x ATR from VWAP/EMA9
    """
    if len(bars) < 6:
        return {
            "detected": False,
            "direction": "NEUTRAL",
            "status": "INSUFFICIENT_BARS",
            "momentum_legs": 0,
            "leg_timestamps_ist": [],
            "too_extended": False,
            "later_entry_possible": False,
            "entry_price": None,
            "stop_loss": None,
            "target_price": None,
            "rr_ratio": None,
            "reasons": ["Fewer than 6 completed bars available."],
        }

    closes = [b.close for b in bars]
    vwap_s = compute_vwap(bars)
    vwap_val = vwap_s[-1] if vwap_s and vwap_s[-1] is not None else None
    e9 = compute_ema(closes, 9)
    e21 = compute_ema(closes, 21)
    ema9_val = e9[-1] if e9 and e9[-1] is not None else None
    ema21_val = e21[-1] if e21 and e21[-1] is not None else None
    atr_s = compute_atr(bars, min(14, len(bars) - 1))
    atr_val = atr_s[-1] if atr_s and atr_s[-1] is not None else None

    last_b = bars[-1]
    curr_px = float(ltp) if (ltp is not None and ltp > 0) else last_b.close

    # Count distinct bullish & bearish impulse legs chronologically (zero lookahead!)
    bull_legs: list[str] = []
    bear_legs: list[str] = []
    running_high = bars[0].high
    running_low = bars[0].low
    in_pullback_bull = False
    in_pullback_bear = False

    for i in range(1, len(bars)):
        b = bars[i]
        prev = bars[i - 1]
        is_bull_bar = b.close > b.open
        is_bear_bar = b.close < b.open
        t_ist = b.timestamp.astimezone(IST).strftime("%H:%M")

        if b.high > running_high and is_bull_bar and b.close > prev.close:
            if not bull_legs or in_pullback_bull or (b.close - running_high) / max(1e-6, running_high) >= 0.004:
                bull_legs.append(t_ist)
                in_pullback_bull = False
            running_high = b.high
        elif b.close < prev.close:
            in_pullback_bull = True

        if b.low < running_low and is_bear_bar and b.close < prev.close:
            if not bear_legs or in_pullback_bear or (running_low - b.close) / max(1e-6, running_low) >= 0.004:
                bear_legs.append(t_ist)
                in_pullback_bear = False
            running_low = b.low
        elif b.close > prev.close:
            in_pullback_bear = True

    session_open = bars[0].open
    session_chg_pct = round(((curr_px - session_open) / session_open) * 100.0, 2) if session_open > 0 else 0.0
    direction = "BUY" if (len(bull_legs) >= len(bear_legs) and session_chg_pct >= 0) else "SELL"
    legs = bull_legs if direction == "BUY" else bear_legs

    # Higher-highs / higher-lows over recent 4 bars
    recent4 = bars[-4:]
    hh_hl = all(recent4[j].high >= recent4[j - 1].high and recent4[j].low >= recent4[j - 1].low for j in range(1, len(recent4)))
    ll_lh = all(recent4[j].low <= recent4[j - 1].low and recent4[j].high <= recent4[j - 1].high for j in range(1, len(recent4)))

    # Consolidation breakout check: last 4 prior bars formed tight consolidation, latest bar breaks out
    prior_cons = bars[-5:-1]
    cons_high = max(b.high for b in prior_cons)
    cons_low = min(b.low for b in prior_cons)
    cons_break_up = direction == "BUY" and last_b.close > cons_high and last_b.close > last_b.open
    cons_break_dn = direction == "SELL" and last_b.close < cons_low and last_b.close < last_b.open

    rvol_res = compute_relative_volume(last_b, bars[:-1], rolling_fallback_bars=10)
    rvol_val = round(rvol_res.relative_volume, 2) if (rvol_res and rvol_res.relative_volume is not None) else None

    # Extension check (do NOT chase over-extended stocks!)
    anchor = vwap_val or ema9_val or session_open
    ext_pct = round(((curr_px - anchor) / anchor) * 100.0, 2) if (anchor and anchor > 0) else 0.0
    ext_atr = round(abs(curr_px - anchor) / atr_val, 2) if (anchor and atr_val and atr_val > 0) else 0.0
    too_extended = abs(ext_pct) > 2.5 or ext_atr > 3.0

    reasons: list[str] = []
    if len(legs) >= 2:
        reasons.append(f"Repeated {direction} momentum ({len(legs)} impulse legs: {', '.join(legs[-4:])} IST)")
    if direction == "BUY" and vwap_val and curr_px >= vwap_val:
        reasons.append(f"Holding above VWAP ₹{vwap_val:.2f}")
    elif direction == "SELL" and vwap_val and curr_px <= vwap_val:
        reasons.append(f"Holding below VWAP ₹{vwap_val:.2f}")
    if ema9_val and ema21_val:
        if direction == "BUY" and ema9_val > ema21_val:
            reasons.append("Bullish EMA 9 > EMA 21 stack")
        elif direction == "SELL" and ema9_val < ema21_val:
            reasons.append("Bearish EMA 9 < EMA 21 stack")
    if (direction == "BUY" and hh_hl) or (direction == "SELL" and ll_lh):
        reasons.append("Clean higher-high/higher-low structure" if direction == "BUY" else "Clean lower-low/lower-high structure")
    if cons_break_up or cons_break_dn:
        reasons.append("Fresh consolidation continuation breakout")
    if rvol_val is not None and rvol_val >= 1.2:
        reasons.append(f"Volume expansion ({rvol_val:.2f}x RVOL)")

    # Compute sensible entry/SL/target for continuation
    entry_px = round(curr_px, 2)
    sl_px: float | None = None
    tgt_px: float | None = None
    rr_ratio: float | None = None
    if direction == "BUY":
        sl_cand = min(cons_low, vwap_val) if vwap_val else cons_low
        if sl_cand >= entry_px:
            sl_cand = entry_px - (atr_val * 1.2 if atr_val else entry_px * 0.008)
        sl_px = round(sl_cand, 2)
        risk = max(0.05, entry_px - sl_px)
        tgt_px = round(entry_px + risk * 2.0, 2)
        rr_ratio = round((tgt_px - entry_px) / risk, 2)
    else:
        sl_cand = max(cons_high, vwap_val) if vwap_val else cons_high
        if sl_cand <= entry_px:
            sl_cand = entry_px + (atr_val * 1.2 if atr_val else entry_px * 0.008)
        sl_px = round(sl_cand, 2)
        risk = max(0.05, sl_px - entry_px)
        tgt_px = round(entry_px - risk * 2.0, 2)
        rr_ratio = round((entry_px - tgt_px) / risk, 2)

    if len(legs) >= 2 and too_extended:
        status = "TOO_EXTENDED_DO_NOT_CHASE"
        detected = True
        later_entry = True
        reasons.append(f"Missed initial breakout — extended {ext_pct:+.2f}% ({ext_atr:.1f}x ATR) from VWAP/EMA9; wait for pullback/retest.")
    elif (cons_break_up or cons_break_dn or (len(legs) >= 2 and (hh_hl or ll_lh))) and not too_extended:
        status = "FRESH_CONTINUATION_ENTRY"
        detected = True
        later_entry = True
    elif len(legs) >= 1 and abs(ext_pct) <= 1.2:
        status = "RETEST_FORMING"
        detected = True
        later_entry = True
    else:
        status = "NO_CONTINUATION"
        detected = False
        later_entry = False

    return {
        "detected": detected,
        "direction": direction,
        "status": status,
        "momentum_legs": len(legs),
        "leg_timestamps_ist": legs[-6:],
        "session_change_pct": session_chg_pct,
        "extension_from_anchor_pct": ext_pct,
        "extension_atr": ext_atr,
        "too_extended": too_extended,
        "later_entry_possible": later_entry,
        "rvol": rvol_val,
        "vwap": round(vwap_val, 2) if vwap_val else None,
        "ema_9": round(ema9_val, 2) if ema9_val else None,
        "ema_21": round(ema21_val, 2) if ema21_val else None,
        "entry_price": entry_px,
        "stop_loss": sl_px,
        "target_price": tgt_px,
        "rr_ratio": rr_ratio,
        "reasons": reasons,
    }


def run_missed_opportunity_audit(
    db: Session,
    *,
    session_date_str: str | None = None,
    mode: str | None = None,
    min_move_pct: float = 2.5,
    limit: int = 30,
) -> dict[str, Any]:
    """Section 5: Missed Opportunities & Scanner Pipeline Audit (Classifies misses into A-H)."""
    from datetime import date as _date

    active_mode = resolve_request_mode(db, mode)
    target_date = _date.fromisoformat(session_date_str) if session_date_str else datetime.now(IST).date()
    part = partition_nse_cash_universe(db)
    eligible = list(part["eligible_nse_eq"])
    eligible_by_id = {i.id: i for i in eligible}

    obs_sources = OBSERVATION_SOURCES_BY_MODE.get(active_mode, GROWW_OBS_SOURCES)
    candle_sources = CANDLE_SOURCES_BY_MODE.get(active_mode, ("groww_historical_candles", "groww_live_canonical"))

    # Find latest observation per eligible instrument
    latest_sub = (
        db.query(MarketObservation.instrument_id, func.max(MarketObservation.id).label("max_id"))
        .filter(MarketObservation.source.in_(obs_sources))
        .group_by(MarketObservation.instrument_id)
        .subquery()
    )
    obs_rows = (
        db.query(MarketObservation)
        .join(latest_sub, MarketObservation.id == latest_sub.c.max_id)
        .all()
    )

    promoted_syms = {
        a["symbol"].upper()
        for a in (universe_rolling_scanner.state.get("last_promoted_shortlist") or [])
        if a.get("symbol")
    }
    stage3_by_sym = {
        c["symbol"].upper(): c
        for c in (universe_rolling_scanner.state.get("last_stage3_candidates") or [])
        if c.get("symbol")
    }

    big_movers: list[tuple[float, InstrumentMaster, MarketObservation]] = []
    for o in obs_rows:
        inst = eligible_by_id.get(o.instrument_id)
        if not inst or o.ltp is None or float(o.ltp) <= 0:
            continue
        ltp = float(o.ltp)
        open_p = float(o.open_price) if (o.open_price and float(o.open_price) > 0) else None
        high_p = float(o.high_price) if (o.high_price and float(o.high_price) > 0) else None
        low_p = float(o.low_price) if (o.low_price and float(o.low_price) > 0) else None
        prev_c = float(o.prev_close) if (o.prev_close and float(o.prev_close) > 0) else None
        ref = open_p or prev_c
        move_pct = abs(((ltp - ref) / ref) * 100.0) if (ref and ref > 0) else abs(float(o.change_pct or 0.0))
        range_pct = (((high_p - low_p) / open_p) * 100.0) if (high_p and low_p and open_p) else 0.0
        max_move = round(max(move_pct, range_pct), 2)
        if max_move >= min_move_pct:
            big_movers.append((max_move, inst, o))

    big_movers.sort(key=lambda x: -x[0])
    audit_items: list[dict[str, Any]] = []
    failure_counts: Counter[str] = Counter()

    for max_move, inst, obs in big_movers[:limit]:
        sym = inst.trading_symbol.upper()
        c_rows = (
            db.query(OHLCVCandle)
            .filter(
                OHLCVCandle.instrument_id == inst.id,
                OHLCVCandle.interval == "5m",
                OHLCVCandle.source.in_(candle_sources),
                OHLCVCandle.is_complete.is_(True),
            )
            .order_by(OHLCVCandle.timestamp.desc())
            .limit(80)
            .all()
        )
        c_rows.reverse()
        bars = [
            CandleBar(
                timestamp=r.timestamp.replace(tzinfo=timezone.utc) if r.timestamp.tzinfo is None else r.timestamp,
                open=float(r.open), high=float(r.high), low=float(r.low), close=float(r.close),
                volume=r.volume, interval=r.interval, is_complete=r.is_complete,
                volume_source=r.volume_source, source=r.source,
                data_classification=r.data_classification, quality_status=r.quality_status,
            )
            for r in c_rows
        ]
        cont = detect_intraday_momentum_continuation(bars, ltp=float(obs.ltp))
        was_promoted = sym in promoted_syms
        s3 = stage3_by_sym.get(sym)
        has_volume = bool(obs.volume is not None and obs.volume > 0)
        eff_ts = obs.provider_timestamp or obs.received_at
        fresh = compute_freshness_status(eff_ts, active_mode, get_market_phase().get("is_open", False)) if eff_ts else "UNAVAILABLE"

        # Classify failure honestly (A-H)
        if fresh in ("STALE", "UNAVAILABLE") or not has_volume or len(bars) < 6:
            fail_cls = "B_DATA_MISSING_OR_STALE"
            miss_reason = f"Freshness={fresh}, verified_volume={has_volume}, 5m_bars={len(bars)}."
        elif not was_promoted:
            fail_cls = "D_CANDIDATE_NOT_PROMOTED"
            miss_reason = "Moved strongly in Stage 1 but was not promoted into Stage-2 shortlist."
        elif s3 and s3.get("validation_status") == "FILTERED_OUT":
            fail_cls = "G_REJECTED_BY_RISK_CONTROLS"
            miss_reason = "; ".join(s3.get("rejection_reasons") or ["Filtered in Stage 3."])
        elif cont["status"] == "TOO_EXTENDED_DO_NOT_CHASE":
            fail_cls = "CAPTURED_TOO_EXTENDED"
            miss_reason = "Initial impulse passed; currently too extended (>2.5% / >3x ATR) to chase safely."
        elif cont["status"] in ("FRESH_CONTINUATION_ENTRY", "RETEST_FORMING"):
            fail_cls = "CAPTURED_CONTINUATION_ACTIVE"
            miss_reason = f"Active {cont['status']} with {cont['momentum_legs']} momentum legs."
        else:
            fail_cls = "E_STRATEGY_DID_NOT_RECOGNISE_SETUP"
            miss_reason = "Price moved without meeting structured strategy / continuation entry rules."

        failure_counts[fail_cls] += 1
        audit_items.append({
            "symbol": sym,
            "company_name": inst.company_name,
            "universe_stage": inst.universe_stage,
            "max_intraday_move_pct": max_move,
            "ltp": float(obs.ltp),
            "first_qualifying_time_ist": cont["leg_timestamps_ist"][0] if cont["leg_timestamps_ist"] else None,
            "momentum_legs": cont["momentum_legs"],
            "leg_timestamps_ist": cont["leg_timestamps_ist"],
            "was_scanned": True,
            "anomaly_detected": True,
            "candidate_promoted": was_promoted,
            "buy_signal_generated": cont["direction"] == "BUY" and cont["status"] == "FRESH_CONTINUATION_ENTRY",
            "continuation_status": cont["status"],
            "too_extended": cont["too_extended"],
            "later_entry_possible": cont["later_entry_possible"],
            "failure_classification": fail_cls,
            "why_missed_or_status": miss_reason,
            "data_source": obs.source,
            "data_freshness": fresh,
            "observed_at_ist": eff_ts.astimezone(IST).isoformat() if eff_ts else None,
        })

    return {
        "generated_at_ist": datetime.now(IST).isoformat(),
        "session_date": target_date.isoformat(),
        "data_mode": active_mode,
        "min_move_threshold_pct": min_move_pct,
        "total_big_movers_audited": len(audit_items),
        "failure_breakdown": dict(failure_counts),
        "items": audit_items,
    }


universe_rolling_scanner = UniverseRollingScanner()
