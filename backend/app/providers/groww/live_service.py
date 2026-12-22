"""Exclusive GROWW_LIVE Real-Time Feed, REST Quote Snapshot, Volume-Delta & Candle Reconciliation Service (v0.6.2).

Enforces Sections 5, 6, 7 & 11:
- Single backend Groww live data runner active ONLY when active_data_mode == GROWW_LIVE.
- ZERO Yahoo fallback and ZERO Yahoo-to-Groww mixing.
- Connects official GrowwFeed WebSocket (equities via subscribe_ltp + indices via subscribe_index_value).
- Fetches verified volume, bid/ask, day OHLC via rate-limited GET /v1/live-data/quote.
- Tracks cumulative volume deltas cleanly (detects resets/negative deltas; preserves NULL separately from 0).
- Reconciles live Groww candles against GET /v1/historical/candles via canonical candle_engine.
- On disconnect or expired token: exposes GROWW DISCONNECTED / DATA UNAVAILABLE and never substitutes stale prices.
"""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app import database
from app.config import IST
from app.models.tables import (
    ActualGrowwHolding,
    ActualGrowwPosition,
    BrokerConnection,
    DataQualityLog,
    InstrumentMaster,
    MarketIndexSnapshot,
    MarketObservation,
    OHLCVCandle,
    ProviderHealthLog,
)
from app.providers.base import ProviderError
from app.providers.groww.client import GrowwAPIClient, groww_rate_limiter
from app.providers.groww.feed import groww_feed_manager, stream_hub
from app.providers.groww.instruments import SUPPORTED_INDICES
from app.quant.candle_engine import (
    CanonicalCandle,
    build_provisional_candles_from_ticks,
    reconcile_live_vs_historical_candles,
    resample_canonical_candles,
)
from app.quant.data_quality import CandleBar, get_market_phase
from app.security import decrypt_secret
from app.services.data_mode import get_active_data_mode

logger = logging.getLogger(__name__)

GROWW_CORE_UNIVERSE_11: tuple[str, ...] = (
    "SIEMENS",
    "RELIANCE",
    "TCS",
    "HDFCBANK",
    "INFY",
    "SBIN",
    "ICICIBANK",
    "BHARTIARTL",
    "LT",
    "AXISBANK",
    "ITC",
    "BELRISE",
    "DRREDDY",
)


def compute_cumulative_volume_delta(
    prev_cumulative: int | None,
    curr_cumulative: int | None,
) -> dict[str, Any]:
    """Verify cumulative volume snapshot semantics without fabricating volume.

    Preserves NULL (None) strictly separate from genuine zero-volume (0).
    Flags resets / negative deltas as anomalous rather than inventing positive volume.
    """
    if curr_cumulative is None:
        return {
            "delta": None,
            "status": "MISSING_SNAPSHOT",
            "valid": False,
            "note": "Current cumulative volume is NULL (unavailable from provider).",
        }
    if curr_cumulative < 0:
        return {
            "delta": None,
            "status": "NEGATIVE_VOLUME_INVALID",
            "valid": False,
            "note": f"Invalid negative cumulative volume {curr_cumulative}.",
        }
    if prev_cumulative is None:
        return {
            "delta": None,
            "status": "BASELINE_ONLY",
            "valid": True,
            "note": "First cumulative snapshot recorded; delta available on subsequent observation.",
        }
    diff = curr_cumulative - prev_cumulative
    if diff < 0:
        return {
            "delta": None,
            "status": "RESET_OR_NEGATIVE_DELTA",
            "valid": False,
            "note": f"Cumulative volume decreased ({prev_cumulative} -> {curr_cumulative}); reset or out-of-order snapshot.",
        }
    return {
        "delta": diff,
        "status": "ZERO_DELTA" if diff == 0 else "VALID_POSITIVE_DELTA",
        "valid": True,
        "note": "No new volume traded in interval." if diff == 0 else f"+{diff} shares traded.",
    }


class GrowwLiveFeedService:
    """Centralized single-backend coordinator for exclusive GROWW_LIVE ingestion & reconciliation."""

    def __init__(self) -> None:
        self.enabled: bool = True
        self.poll_interval_seconds: int = 60
        self._task: asyncio.Task | None = None
        self._stop_event = asyncio.Event()
        self._cycle_lock = asyncio.Lock()

        self.live_status: str = "IDLE"  # GROWW_LIVE_ACTIVE | GROWW_DISCONNECTED | MARKET_CLOSED | INACTIVE_NON_GROWW_MODE | IDLE
        self.last_quote_refresh_at: datetime | None = None
        self.last_provider_timestamp: datetime | None = None
        self.last_reconciliation_at: datetime | None = None
        self.reconciliation_status: str = "PENDING"  # VERIFIED | DIVERGENT | PENDING
        self.reconciliation_summary: dict[str, Any] = {}
        self.last_cycle_symbols_refreshed: int = 0
        self.last_cycle_symbols_failed: int = 0
        self.last_error: str | None = None
        self.volume_anomalies_count: int = 0
        self.candle_quality_status: str = "UNVERIFIED"
        self.volume_quality_status: str = "UNVERIFIED"

        # Per-symbol cumulative volume tracker & live observation buffer for provisional candle construction
        self._prev_cum_volume: dict[str, tuple[datetime, int | None]] = {}
        self._live_obs_buffer: dict[str, deque[dict[str, Any]]] = {}
        self.recent_cycles: deque[dict[str, Any]] = deque(maxlen=20)

    def _resolve_active_token(self, db: Session) -> tuple[str, BrokerConnection | None]:
        conn = db.query(BrokerConnection).filter_by(provider="groww").first()
        if not conn:
            return "", None
        tok = decrypt_secret(conn.encrypted_access_token)
        return (tok or "").strip(), conn

    def _collect_target_instruments(self, db: Session) -> list[InstrumentMaster]:
        """Collect instruments with open Groww intraday positions at HIGHEST priority,
        followed by actual Groww holdings, 11-stock core universe, and benchmark indices.

        Open positions are NEVER filtered out by scanner, liquidity, or excluded_stocks rules.
        """
        open_pos_syms = [
            p.trading_symbol.upper()
            for p in db.query(ActualGrowwPosition).filter(ActualGrowwPosition.quantity != 0).all()
        ]
        holding_syms = [h.trading_symbol.upper() for h in db.query(ActualGrowwHolding).all()]
        eq_syms = list(dict.fromkeys([*open_pos_syms, *holding_syms, *GROWW_CORE_UNIVERSE_11]))
        idx_syms = [s for s, _name, _exch in SUPPORTED_INDICES]

        rows = (
            db.query(InstrumentMaster)
            .filter(
                InstrumentMaster.segment == "CASH",
                InstrumentMaster.trading_symbol.in_(eq_syms + idx_syms),
            )
            .all()
        )
        idx_exch_map = {s: ex for s, _name, ex in SUPPORTED_INDICES}
        picked: dict[tuple[str, bool], InstrumentMaster] = {}
        for r in rows:
            if r.is_index:
                expected_exch = idx_exch_map.get(r.trading_symbol)
                if expected_exch and r.exchange == expected_exch:
                    picked[(r.trading_symbol, True)] = r
            else:
                if r.exchange == "NSE":
                    picked[(r.trading_symbol, False)] = r
                elif (r.trading_symbol, False) not in picked:
                    picked[(r.trading_symbol, False)] = r

        ordered: list[InstrumentMaster] = []
        for sym in eq_syms:
            if (sym, False) in picked:
                ordered.append(picked[(sym, False)])
        for sym in idx_syms:
            if (sym, True) in picked:
                ordered.append(picked[(sym, True)])
        return ordered

    def ensure_open_positions_subscribed(self, db: Session) -> dict[str, Any]:
        """Immediately subscribe any open ActualGrowwPosition symbols to GrowwFeed at highest priority."""
        open_pos_syms = list(
            dict.fromkeys(
                p.trading_symbol.upper()
                for p in db.query(ActualGrowwPosition).filter(ActualGrowwPosition.quantity != 0).all()
            )
        )
        if not open_pos_syms:
            return {"subscribed": [], "newly_added": [], "count": 0, "reason": "No open intraday positions."}

        rows = (
            db.query(InstrumentMaster)
            .filter(
                InstrumentMaster.segment == "CASH",
                InstrumentMaster.trading_symbol.in_(open_pos_syms),
            )
            .all()
        )
        picked: dict[str, InstrumentMaster] = {}
        for r in rows:
            if r.exchange == "NSE":
                picked[r.trading_symbol.upper()] = r
            elif r.trading_symbol.upper() not in picked:
                picked[r.trading_symbol.upper()] = r

        missing_from_ws = [
            inst
            for sym, inst in picked.items()
            if inst.exchange_token and str(inst.exchange_token) not in groww_feed_manager.subscriptions
        ]
        if not missing_from_ws:
            return {
                "subscribed": list(picked.keys()),
                "newly_added": [],
                "count": len(picked),
                "ws_status": groww_feed_manager.status,
            }

        sub_items = [
            {
                "exchange": inst.exchange,
                "segment": inst.segment,
                "exchange_token": inst.exchange_token,
                "trading_symbol": inst.trading_symbol,
                "is_index": False,
                "priority": "OPEN_POSITION",
            }
            for inst in missing_from_ws
            if inst.exchange_token
        ]
        groww_feed_manager.subscribe(sub_items)

        token, conn = self._resolve_active_token(db)
        if token and conn and conn.entitlement_live_data:
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                loop = None
            res = groww_feed_manager.start_live_feed(token, sub_items, loop=loop)
            return {
                "subscribed": list(picked.keys()),
                "newly_added": [i.trading_symbol for i in missing_from_ws],
                "count": len(picked),
                "ws_result": res,
            }
        return {
            "subscribed": list(picked.keys()),
            "newly_added": [i.trading_symbol for i in missing_from_ws],
            "count": len(picked),
            "ws_status": groww_feed_manager.status,
        }

    def ensure_websocket_connected(self, db: Session) -> dict[str, Any]:
        """Connect single backend GrowwFeed WebSocket for active universe + indices."""
        mode = get_active_data_mode(db)
        if mode != "GROWW_LIVE":
            self.live_status = "INACTIVE_NON_GROWW_MODE"
            return {"connected": False, "reason": f"Active data mode is {mode}, not GROWW_LIVE."}

        token, conn = self._resolve_active_token(db)
        if not token or not conn or not conn.entitlement_live_data:
            self.live_status = "GROWW_DISCONNECTED"
            self.last_error = "Groww access token missing or live market-data entitlement not verified."
            return {"connected": False, "reason": self.last_error}

        targets = self._collect_target_instruments(db)
        sub_list = [
            {
                "exchange": inst.exchange,
                "segment": inst.segment,
                "exchange_token": inst.exchange_token,
                "trading_symbol": inst.trading_symbol,
                "is_index": bool(inst.is_index),
            }
            for inst in targets
            if inst.exchange_token
        ]
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        res = groww_feed_manager.start_live_feed(token, sub_list, loop=loop)
        if res.get("connected"):
            self.live_status = "GROWW_LIVE_ACTIVE"
            self.last_error = None
        else:
            self.live_status = "GROWW_DISCONNECTED"
            self.last_error = res.get("error")
        return res

    async def refresh_live_quotes_once(
        self,
        db: Session,
        *,
        force_when_closed: bool = False,
        symbols_override: list[str] | None = None,
    ) -> dict[str, Any]:
        """Fetch genuine Groww REST /v1/live-data/quote snapshots (NEVER falls back to Yahoo)."""
        active_mode = get_active_data_mode(db)
        if active_mode != "GROWW_LIVE" and not force_when_closed:
            self.live_status = "INACTIVE_NON_GROWW_MODE"
            return {"skipped": True, "reason": f"Active data mode is {active_mode}."}

        token, conn = self._resolve_active_token(db)
        if not token or not conn:
            self.live_status = "GROWW_DISCONNECTED"
            self.last_error = "Groww token unavailable."
            return {"skipped": True, "reason": self.last_error}

        now = datetime.now(timezone.utc)
        phase = get_market_phase(now)
        if not phase["is_open"] and not force_when_closed:
            self.live_status = "MARKET_CLOSED"
            return {"skipped": True, "reason": "MARKET_CLOSED", "market_phase": phase}

        async with self._cycle_lock:
            client = GrowwAPIClient(access_token=token)
            targets = self._collect_target_instruments(db)
            if symbols_override:
                wanted = {s.strip().upper() for s in symbols_override}
                targets = [t for t in targets if t.trading_symbol in wanted]

            refreshed = 0
            failed = 0
            vol_valid = 0
            vol_missing = 0
            vol_anomalies = 0
            errors: list[dict[str, Any]] = []
            max_prov_ts: datetime | None = self.last_provider_timestamp

            for inst in targets:
                try:
                    q = await client.get_quote(inst.trading_symbol, inst.exchange, inst.segment)
                    refreshed += 1
                    prov_ts = q.provider_timestamp or q.received_at
                    if prov_ts and (max_prov_ts is None or prov_ts > max_prov_ts):
                        max_prov_ts = prov_ts

                    # Cumulative volume delta audit (equities only; indices legitimately have volume=None)
                    vol_delta_info: dict[str, Any] | None = None
                    if not inst.is_index:
                        prev_entry = self._prev_cum_volume.get(inst.trading_symbol)
                        prev_v = prev_entry[1] if (prev_entry and prev_entry[0].astimezone(IST).date() == now.astimezone(IST).date()) else None
                        vol_delta_info = compute_cumulative_volume_delta(prev_v, q.volume)
                        if q.volume is not None:
                            self._prev_cum_volume[inst.trading_symbol] = (now, q.volume)
                        if vol_delta_info["valid"] and q.volume is not None:
                            vol_valid += 1
                        elif q.volume is None:
                            vol_missing += 1
                        else:
                            vol_anomalies += 1
                            self.volume_anomalies_count += 1

                    # Persist genuine Groww MarketObservation (strictly groww_rest_quote)
                    db.add(
                        MarketObservation(
                            instrument_id=inst.id,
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
                            source="groww_rest_quote",
                            data_classification="LIVE",
                            quality_status=q.quality_status,
                            raw_metadata=q.raw_metadata or {},
                        )
                    )

                    if inst.is_index:
                        db.add(
                            MarketIndexSnapshot(
                                symbol=inst.trading_symbol,
                                exchange=inst.exchange,
                                value=q.ltp,
                                open_value=q.open_price,
                                high_value=q.high_price,
                                low_value=q.low_price,
                                prev_close=q.prev_close,
                                change_abs=q.change_abs,
                                change_pct=q.change_pct,
                                provider_timestamp=q.provider_timestamp,
                                recorded_at=q.received_at,
                                source="groww_rest_quote",
                                data_classification="LIVE",
                            )
                        )
                    else:
                        # Buffer genuine Groww live observation for canonical live candle construction
                        buf = self._live_obs_buffer.setdefault(inst.trading_symbol, deque(maxlen=500))
                        buf.append(
                            {
                                "provider_timestamp": prov_ts,
                                "received_at": q.received_at,
                                "ltp": float(q.ltp),
                                "volume_delta": vol_delta_info["delta"] if (vol_delta_info and vol_delta_info["valid"]) else None,
                            }
                        )
                except ProviderError as exc:
                    failed += 1
                    errors.append({"symbol": inst.trading_symbol, "code": exc.code, "message": exc.message})
                    if exc.category == "INVALID_OR_EXPIRED_TOKEN":
                        self.live_status = "GROWW_DISCONNECTED"
                        self.last_error = exc.message
                        conn.status = "EXPIRED"
                        conn.last_error = exc.message
                        db.commit()
                        return {
                            "ok": False,
                            "status": "GROWW_DISCONNECTED",
                            "error": exc.message,
                            "refreshed": refreshed,
                            "failed": failed,
                        }
                except Exception as exc:
                    failed += 1
                    errors.append({"symbol": inst.trading_symbol, "error": str(exc)})

            db.commit()
            self.last_quote_refresh_at = datetime.now(timezone.utc)
            self.last_provider_timestamp = max_prov_ts
            self.last_cycle_symbols_refreshed = refreshed
            self.last_cycle_symbols_failed = failed
            self.volume_quality_status = (
                "VERIFIED" if (vol_valid > 0 and vol_anomalies == 0)
                else ("WARNING" if vol_anomalies > 0 else ("UNAVAILABLE" if vol_missing > 0 else "UNVERIFIED"))
            )
            if refreshed > 0:
                self.live_status = "GROWW_LIVE_ACTIVE" if phase["is_open"] else "MARKET_CLOSED"
                self.last_error = None
                # Notify frontend WebSocket clients
                try:
                    await stream_hub.broadcast(
                        {
                            "type": "GROWW_LIVE_QUOTE_REFRESH",
                            "data_mode": "GROWW_LIVE",
                            "refreshed": refreshed,
                            "failed": failed,
                            "retrieved_at": self.last_quote_refresh_at.isoformat(),
                            "latest_provider_timestamp": max_prov_ts.isoformat() if max_prov_ts else None,
                        }
                    )
                except Exception:
                    pass
            else:
                self.live_status = "GROWW_DISCONNECTED"
                self.last_error = errors[0]["message"] if (errors and "message" in errors[0]) else "All Groww live quote requests failed."

            cycle_record = {
                "executed_at": self.last_quote_refresh_at.isoformat(),
                "refreshed": refreshed,
                "failed": failed,
                "volume_valid": vol_valid,
                "volume_missing": vol_missing,
                "volume_anomalies": vol_anomalies,
                "status": self.live_status,
                "errors": errors[:5],
            }
            self.recent_cycles.appendleft(cycle_record)
            return cycle_record

    async def reconcile_live_candles_with_historical(
        self,
        db: Session,
        symbols: list[str] | None = None,
        interval: str = "5m",
    ) -> dict[str, Any]:
        """Reconcile live Groww canonical candles against official GET /v1/historical/candles."""
        token, _conn = self._resolve_active_token(db)
        if not token:
            return {"ok": False, "error": "Groww token missing."}

        client = GrowwAPIClient(access_token=token)
        target_syms = [s.upper() for s in (symbols or ["SIEMENS", "RELIANCE", "TCS"])]
        now = datetime.now(timezone.utc)
        per_symbol: dict[str, Any] = {}
        total_compared = 0
        total_divergent = 0

        for sym in target_syms:
            inst = db.query(InstrumentMaster).filter_by(exchange="NSE", segment="CASH", trading_symbol=sym).first()
            if not inst:
                continue
            interval_map = {
                "1m": "1minute",
                "1minute": "1minute",
                "5m": "5minute",
                "5minute": "5minute",
                "15m": "15minute",
                "15minute": "15minute",
            }
            groww_iv = interval_map.get(interval.lower(), "5minute")
            norm_iv = "1m" if groww_iv == "1minute" else ("15m" if groww_iv == "15minute" else "5m")
            try:
                hist_norm = await client.get_historical_candles(
                    sym,
                    start_time=now - timedelta(days=2),
                    end_time=now,
                    candle_interval=groww_iv,
                    exchange=inst.exchange,
                    segment=inst.segment,
                    groww_symbol=inst.groww_symbol,
                )
            except Exception as exc:
                per_symbol[sym] = {"ok": False, "error": str(exc)}
                continue

            hist_bars = [
                CandleBar(
                    timestamp=c.timestamp,
                    open=float(c.open),
                    high=float(c.high),
                    low=float(c.low),
                    close=float(c.close),
                    volume=c.volume,
                    interval=c.interval,
                    is_complete=c.is_complete,
                    volume_source=c.volume_source,
                    source="groww_historical_candles",
                )
                for c in hist_norm
                if c.is_complete and c.quality_status == "VALID"
            ]
            hist_canonical = resample_canonical_candles(
                hist_bars,
                symbol=sym,
                exchange=inst.exchange,
                source_interval=norm_iv,
                target_timeframe=norm_iv,
                provider="groww_historical_candles",
                reference_now_utc=now,
            )

            # Build provisional live candles from buffered live Groww observations (or latest DB live quotes)
            tick_list = list(self._live_obs_buffer.get(sym, []))
            if not tick_list:
                db_obs = (
                    db.query(MarketObservation)
                    .filter_by(instrument_id=inst.id, source="groww_rest_quote")
                    .order_by(MarketObservation.received_at.desc())
                    .limit(120)
                    .all()
                )
                db_obs.reverse()
                prev_v: int | None = None
                for r in db_obs:
                    d = compute_cumulative_volume_delta(prev_v, r.volume)
                    if r.volume is not None:
                        prev_v = r.volume
                    p_ts = r.provider_timestamp or r.received_at
                    if p_ts.tzinfo is None:
                        p_ts = p_ts.replace(tzinfo=timezone.utc)
                    r_ts = r.received_at.replace(tzinfo=timezone.utc) if r.received_at.tzinfo is None else r.received_at
                    tick_list.append(
                        {
                            "provider_timestamp": p_ts,
                            "received_at": r_ts,
                            "ltp": float(r.ltp),
                            "volume_delta": d["delta"] if d["valid"] else None,
                        }
                    )

            provisional_all, tick_audit = build_provisional_candles_from_ticks(
                symbol=sym,
                exchange=inst.exchange,
                ticks=tick_list,
                timeframe=interval,
                provider="groww_live_canonical",
                reference_now_utc=now,
            )
            live_completed = [b for b in provisional_all if b.is_complete]
            rec = reconcile_live_vs_historical_candles(live_completed, hist_canonical)
            compared = rec["matched_count"] + rec["corrected_count"] + rec["unreliable_count"]
            total_compared += compared
            total_divergent += rec["unreliable_count"]
            per_symbol[sym] = {
                "ok": True,
                "live_observations": len(tick_list),
                "tick_audit": tick_audit,
                "live_completed_bars": len(live_completed),
                "live_forming_bars": sum(1 for b in provisional_all if not b.is_complete),
                "historical_completed_bars": len(hist_canonical),
                "historical_audit": client.last_historical_audit,
                "reconciliation": {
                    "total_live_evaluated": rec["total_live_evaluated"],
                    "matched_count": rec["matched_count"],
                    "corrected_count": rec["corrected_count"],
                    "unreliable_count": rec["unreliable_count"],
                    "discrepancies_sample": rec["discrepancies"][:5],
                },
            }

        self.last_reconciliation_at = datetime.now(timezone.utc)
        if total_compared == 0:
            self.reconciliation_status = "PENDING"
            self.candle_quality_status = "HISTORICAL_VERIFIED_AWAITING_LIVE_BAR_CLOSE"
        elif total_divergent == 0:
            self.reconciliation_status = "VERIFIED"
            self.candle_quality_status = "VERIFIED"
        else:
            self.reconciliation_status = "DIVERGENT"
            self.candle_quality_status = "UNRELIABLE_RECONCILIATION_DIVERGENCE"

        self.reconciliation_summary = {
            "reconciled_at": self.last_reconciliation_at.isoformat(),
            "status": self.reconciliation_status,
            "total_compared_bars": total_compared,
            "total_divergent_bars": total_divergent,
            "per_symbol": per_symbol,
        }
        db.add(
            DataQualityLog(
                trading_symbol=",".join(target_syms[:5]),
                source="groww_live_reconciliation",
                issue_type="GROWW_LIVE_VS_HISTORICAL_RECONCILIATION",
                severity="INFO" if total_divergent == 0 else "WARNING",
                details=f"status={self.reconciliation_status}, compared={total_compared}, divergent={total_divergent}",
                signal_disabled=total_divergent > 0,
            )
        )
        db.commit()
        return self.reconciliation_summary

    def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._loop(), name="arthadesk_groww_live_service")

    async def stop(self) -> None:
        self._stop_event.set()
        groww_feed_manager.stop_live_feed("Application shutdown")
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None

    async def _loop(self) -> None:
        """Background GROWW_LIVE coordinator: connects WS + polls verified REST quotes during NSE market hours."""
        await asyncio.sleep(2.0)
        while not self._stop_event.is_set():
            try:
                db = database.SessionLocal()
                try:
                    mode = get_active_data_mode(db)
                    if mode == "GROWW_LIVE" and self.enabled:
                        phase = get_market_phase()
                        if phase["is_open"]:
                            if groww_feed_manager.status != "CONNECTED":
                                self.ensure_websocket_connected(db)
                            await self.refresh_live_quotes_once(db, force_when_closed=False)
                        else:
                            self.live_status = "MARKET_CLOSED"
                            if groww_feed_manager.status == "CONNECTED":
                                groww_feed_manager.stop_live_feed("NSE market closed")
                    else:
                        self.live_status = "INACTIVE_NON_GROWW_MODE"
                        if groww_feed_manager.status == "CONNECTED":
                            groww_feed_manager.stop_live_feed(f"Switched to {mode}")
                finally:
                    db.close()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("GrowwLiveFeedService loop error: %s", exc)
                self.last_error = str(exc)

            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=float(self.poll_interval_seconds))
            except asyncio.TimeoutError:
                continue

    def get_status(self) -> dict[str, Any]:
        ws_diag = groww_feed_manager.get_diagnostics()
        phase = get_market_phase()
        return {
            "enabled": self.enabled,
            "live_status": self.live_status,
            "poll_interval_seconds": self.poll_interval_seconds,
            "market_phase": phase,
            "last_quote_refresh_at": self.last_quote_refresh_at.isoformat() if self.last_quote_refresh_at else None,
            "last_provider_timestamp": self.last_provider_timestamp.isoformat() if self.last_provider_timestamp else None,
            "last_reconciliation_at": self.last_reconciliation_at.isoformat() if self.last_reconciliation_at else None,
            "reconciliation_status": self.reconciliation_status,
            "reconciliation_summary": self.reconciliation_summary,
            "candle_quality_status": self.candle_quality_status,
            "volume_quality_status": self.volume_quality_status,
            "volume_anomalies_count": self.volume_anomalies_count,
            "last_cycle_symbols_refreshed": self.last_cycle_symbols_refreshed,
            "last_cycle_symbols_failed": self.last_cycle_symbols_failed,
            "websocket": ws_diag,
            "rate_limiter": groww_rate_limiter.stats(),
            "last_error": self.last_error,
            "recent_cycles": list(self.recent_cycles)[:10],
            "exclusive_isolation_policy": "GROWW LIVE VERIFIED = GROWW ONLY | ZERO YAHOO FALLBACK",
        }


groww_live_service = GrowwLiveFeedService()
