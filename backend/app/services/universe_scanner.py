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
    WatchlistStock,
)
from app.providers.groww.client import GrowwAPIClient, MAX_LTP_BATCH_SIZE, ProviderError
from app.providers.groww.instruments import is_cash_equity_scanner_eligible
from app.quant.data_quality import get_market_phase
from app.security import decrypt_secret
from app.services.data_mode import (
    CANDLE_SOURCES_BY_MODE,
    OBSERVATION_SOURCES_BY_MODE,
    compute_freshness_status,
    resolve_request_mode,
)

logger = logging.getLogger(__name__)
SCANNER_STATE_PATH = ROOT_DIR / "artifacts" / "universe_scanner_state.json"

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
            "last_cycle_succeeded": 0,
            "last_cycle_missing_from_provider": 0,
            "last_cycle_failed_batches": 0,
            "failed_symbols_retry_queue": [],
            "last_deep_quote_at_ist": None,
            "last_deep_quote_succeeded": 0,
            "last_candle_expand_at_ist": None,
            "last_candle_expand_symbols": 0,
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
                                await self.run_full_universe_ltp_pass(db)
                                await self.run_deep_quote_pass(db, max_symbols=50)
                                await self.expand_groww_candle_coverage(
                                    db, max_new_symbols=18, days_back=5, intervals=("1m", "5m")
                                )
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

    def detect_dynamic_ltp_movers(
        self,
        db: Session,
        eligible: list[InstrumentMaster],
        *,
        limit: int = 35,
    ) -> list[dict[str, Any]]:
        """Stage C/D Dynamic Mover Detection: rank biggest % movers from Stage B LTP observations.

        Uses ONLY genuine observed prices (latest LTP vs earliest recent LTP / prev_close).
        NEVER infers or fabricates volume from LTP-only observations.
        """
        eligible_by_id = {i.id: i for i in eligible}
        if not eligible_by_id:
            return []

        # Grab latest observation and earliest observation in last 72h per instrument
        cutoff = datetime.now(timezone.utc) - timedelta(hours=72)
        agg_rows = (
            db.query(
                MarketObservation.instrument_id,
                func.min(MarketObservation.id).label("first_id"),
                func.max(MarketObservation.id).label("last_id"),
            )
            .filter(
                MarketObservation.source.in_(("groww_rest_ltp", "groww_rest_quote", "groww_ws_ltp")),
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
                    "source": last_o.source,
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
        """5-Tier Priority Dynamic Promotion Queue (Section 5):
        1. Actual open positions & holdings
        2. User watchlists
        3. Strong emerging market movers from Stage B LTP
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

        # Priority 1: Actual open Groww positions & actual Groww holdings
        for p in db.query(ActualGrowwPosition).filter(ActualGrowwPosition.quantity != 0).all():
            _add_sym(p.trading_symbol)
        for h in db.query(ActualGrowwHolding).all():
            _add_sym(h.trading_symbol)

        # Priority 2: User watchlists
        for w in db.query(WatchlistStock).all():
            _add_sym(w.trading_symbol)

        # Priority 3: Dynamic emerging movers from Stage B LTP
        movers = self.detect_dynamic_ltp_movers(db, eligible, limit=30)
        for m in movers:
            _add_sym(m["symbol"])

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
    ) -> dict[str, Any]:
        """Execute a rate-limited, tiered LTP pass across ALL eligible NSE CASH EQ equities."""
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
                failed_syms: list[str] = []
                tier_counts = {"tier1": len(t1), "tier2": len(t2), "tier3": len(t3)}

                for b_idx in range(batches_to_run):
                    chunk = ordered[b_idx * MAX_LTP_BATCH_SIZE : (b_idx + 1) * MAX_LTP_BATCH_SIZE]
                    exch_syms = [f"NSE_{i.trading_symbol}" for i in chunk]
                    sym_to_inst = {f"NSE_{i.trading_symbol}": i for i in chunk}

                    ltp_map: dict[str, Decimal] = {}
                    try:
                        ltp_map = await client.get_ltp_batch(exch_syms, segment="CASH")
                    except ProviderError as exc:
                        if exc.http_status == 401 or exc.category == "INVALID_OR_EXPIRED_TOKEN":
                            self.state["last_error"] = f"Aborted LTP pass on batch {b_idx+1}: {exc.message[:180]}"
                            self._save_state()
                            return {"ok": False, "error": exc.message, "aborted_on_401": True}
                        # Bounded retry with backoff once; if still failing (e.g. malformed symbol), bisect into 2 halves
                        if exc.http_status == 429:
                            await asyncio.sleep(2.5)
                        else:
                            await asyncio.sleep(0.5)
                        try:
                            ltp_map = await client.get_ltp_batch(exch_syms, segment="CASH")
                        except Exception as exc2:
                            failed_batches += 1
                            self.state["last_error"] = f"Batch {b_idx+1}: {str(exc2)[:180]}"
                            # Split batch in half to isolate any single bad ticker without losing 49 good ones
                            mid = len(exch_syms) // 2
                            for sub in (exch_syms[:mid], exch_syms[mid:]):
                                if not sub:
                                    continue
                                try:
                                    sub_map = await client.get_ltp_batch(sub, segment="CASH")
                                    ltp_map.update(sub_map)
                                except Exception:
                                    failed_syms.extend(s.replace("NSE_", "") for s in sub)

                    now = datetime.now(timezone.utc)
                    batch_obs: list[MarketObservation] = []
                    for key, inst in sym_to_inst.items():
                        price = ltp_map.get(key)
                        if price is not None and price > 0:
                            batch_obs.append(
                                MarketObservation(
                                    instrument_id=inst.id,
                                    source="groww_rest_ltp",
                                    data_classification="LIVE",
                                    quality_status="PARTIAL_LTP_ONLY",
                                    ltp=price,
                                    volume=None,  # Strictly NULL — LTP batch never provides volume
                                    provider_timestamp=now,
                                    received_at=now,
                                    raw_metadata={"rolling_scan": True, "batch_idx": b_idx + 1},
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
                    "total_batches_for_full_pass": total_batches,
                    "symbols_succeeded": succeeded,
                    "symbols_missing_from_provider": missing_from_provider,
                    "failed_batches": failed_batches,
                    "duration_sec": duration_sec,
                    "coverage_pct": round(succeeded / total * 100.0, 2) if total else 0.0,
                    "completed_at_ist": datetime.now(IST).isoformat(),
                    "volume_note": "LTP pass preserves volume=None (never fabricated). Run deep quote pass for verified volume.",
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
            # Dynamic Stage D promotion: prioritize open positions -> watchlists -> emerging LTP movers -> core
            promoted_queue, promoted_movers = self.build_dynamic_promotion_queue(db, eligible, max_symbols=max_new_symbols * 2)
            self.state["last_promoted_movers"] = promoted_movers[:15]
            today_ist = datetime.now(IST).date()
            # Identify instruments missing today's completed 5m candles (or < 50 total) so movers always get fresh bars!
            today_5m = dict(
                db.query(OHLCVCandle.instrument_id, func.count(OHLCVCandle.id))
                .filter(
                    OHLCVCandle.source == "groww_historical_candles",
                    OHLCVCandle.interval == "5m",
                    OHLCVCandle.session_date == today_ist,
                )
                .group_by(OHLCVCandle.instrument_id)
                .all()
            )
            for inst in promoted_queue:
                if existing_5m.get(inst.id, 0) < 200 or today_5m.get(inst.id, 0) == 0:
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


universe_rolling_scanner = UniverseRollingScanner()
