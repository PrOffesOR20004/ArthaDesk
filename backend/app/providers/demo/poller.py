"""Continuous Market-Session-Aware Demo Feed Poller (Single-Loop, Non-Overlapping, Truthful Statuses).

Guarantees:
- Single asyncio background task (active_loop_count <= 1; never spawns duplicate polling loops).
- Non-overlapping asyncio.Lock preventing concurrent refresh pileups.
- Configurable refresh interval: 30s, 60s (default), or 120s + ON/OFF toggle.
- Uses the single authoritative Asia/Kolkata exchange-session service (get_market_phase):
  * Automatically polls only when DEMO_FEED is active, enabled=True, and exchange is open.
  * Pauses cleanly with zero outbound provider requests outside market hours (CLOSED_OVERNIGHT,
    PRE_OPEN, POST_CLOSE, MARKET_CLOSED weekend/holiday) and resumes automatically when the next session opens.
- Truthful separated statuses (NEVER displays vague "CONNECTED" as proof of new market data):
  * provider_health:    API_REACHABLE | RATE_LIMITED | PROVIDER_ERROR | NOT_YET_POLLED
  * observation_status: NEW_OBSERVATION_RECEIVED | OBSERVATION_UNCHANGED | DATA_STALE | MARKET_CLOSED | NO_OBSERVATIONS_YET
  * data_freshness:     FRESH_POLLED | DELAYED | LAST_SESSION_CLOSE | STALE | UNAVAILABLE
- Tracks separately: last_successful_retrieval_at, latest_observation_at, last_price_change_at,
  last_new_observation_at, next_scheduled_refresh_at, cumulative & per-cycle new/unchanged counts.
- Records full per-cycle & per-symbol audit fields (scheduled_trigger_time, actual_request_time,
  response_time, provider_observation_timestamp, prev/new LTP, prev/new volume, NEW/UNCHANGED, HTTP status).
- Broadcasts DEMO_FEED_UPDATE over WebSocket hub ONLY when genuinely new observations or candles arrive.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections import deque
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from sqlalchemy.orm import Session

from app import database
from app.config import IST
from app.models.tables import (
    InstrumentMaster,
    MarketIndexSnapshot,
    MarketObservation,
    OHLCVCandle,
    ProviderHealthLog,
)
from app.providers.base import ProviderError
from app.providers.demo.yahoo_client import (
    DEFAULT_DEMO_WATCHLIST,
    YAHOO_EXCHANGE_DELAY_TABLE,
    DemoMarketDataProvider,
)
from app.providers.groww.feed import stream_hub
from app.providers.groww.instruments import SUPPORTED_INDICES
from app.quant.data_quality import get_market_phase
from app.services.data_mode import get_active_data_mode

logger = logging.getLogger(__name__)

ALLOWED_INTERVALS = (30, 60, 120)


class DemoFeedPoller:
    """Single-instance continuous Demo Feed scheduler with truthful health separation & full cycle audit."""

    def __init__(self, now_fn: Callable[[], datetime] | None = None) -> None:
        self._now_fn = now_fn or (lambda: datetime.now(timezone.utc))
        self.enabled: bool = True
        self.interval_seconds: int = 60
        self.watchlist: list[str] = list(DEFAULT_DEMO_WATCHLIST)
        self.include_indices: bool = True

        self._task: asyncio.Task | None = None
        self._cycle_lock = asyncio.Lock()
        self._stop_event = asyncio.Event()
        self._in_flight: bool = False
        self._active_loop_count: int = 0

        # Truthful separated health & observation telemetry (NEVER conflates API reachability with new ticks!)
        self.provider_health: str = "NOT_YET_POLLED"  # API_REACHABLE | RATE_LIMITED | PROVIDER_ERROR | NOT_YET_POLLED
        self.observation_status: str = "NO_OBSERVATIONS_YET"  # NEW_OBSERVATION_RECEIVED | OBSERVATION_UNCHANGED | DATA_STALE | MARKET_CLOSED | NO_OBSERVATIONS_YET
        self.feed_status: str = "AWAITING_SESSION_OPEN"  # Truthful top-level status (NEVER vague CONNECTED)

        # Strictly separated timestamps
        self.last_successful_retrieval_at: datetime | None = None
        self.latest_observation_at: datetime | None = None
        self.last_new_observation_at: datetime | None = None
        self.last_price_change_at: datetime | None = None
        self.next_scheduled_refresh_at: datetime | None = None

        self.last_error: str | None = None
        self.consecutive_failures: int = 0
        self.backoff_until: datetime | None = None

        # Per-cycle & cumulative counters
        self.last_cycle_refreshed: int = 0
        self.last_cycle_new: int = 0
        self.last_cycle_unchanged: int = 0
        self.last_cycle_price_changed: int = 0
        self.last_cycle_failed: int = 0
        self.cumulative_new_observations: int = 0
        self.cumulative_unchanged_observations: int = 0
        self.total_cycles_executed: int = 0
        self.automatic_cycles_executed: int = 0
        self.recent_cycles: deque[dict[str, Any]] = deque(maxlen=25)

    def _now(self) -> datetime:
        return self._now_fn()

    def configure(
        self,
        *,
        enabled: bool | None = None,
        interval_seconds: int | None = None,
        watchlist: list[str] | None = None,
    ) -> dict[str, Any]:
        if interval_seconds is not None:
            if interval_seconds not in ALLOWED_INTERVALS:
                raise ValueError(f"interval_seconds must be one of {ALLOWED_INTERVALS}")
            self.interval_seconds = interval_seconds
        if enabled is not None:
            self.enabled = bool(enabled)
            if not self.enabled:
                self.next_scheduled_refresh_at = None
                self.feed_status = "PAUSED_DISABLED"
        if watchlist is not None and len(watchlist) > 0:
            self.watchlist = [s.strip().upper() for s in watchlist if s.strip()][:25]
        return self.get_status()

    def start(self) -> None:
        """Start the single background polling loop idempotently (guarantees active_loop_count <= 1)."""
        if self._task is not None and not self._task.done():
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._loop(), name="arthadesk_demo_feed_poller")

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        self._active_loop_count = 0

    def _compute_backoff_seconds(self, retry_after_hint: int | None = None) -> int:
        if retry_after_hint and retry_after_hint > 0:
            return min(300, retry_after_hint)
        return min(300, 15 * (2 ** min(self.consecutive_failures, 4)))

    @staticmethod
    def _extract_retry_after(message: str) -> int | None:
        m = re.search(r"Retry-After:\s*(\d+)", message or "")
        return int(m.group(1)) if m else None

    def _compute_data_freshness(self, now: datetime, market_is_open: bool) -> str:
        if self.latest_observation_at is None:
            return "UNAVAILABLE"
        obs_ts = (
            self.latest_observation_at.replace(tzinfo=timezone.utc)
            if self.latest_observation_at.tzinfo is None
            else self.latest_observation_at.astimezone(timezone.utc)
        )
        age_sec = max(0.0, (now - obs_ts).total_seconds())
        if market_is_open:
            if age_sec <= 180:
                return "FRESH_POLLED"
            if age_sec <= 1800:
                return "DELAYED"
            return "STALE"
        return "LAST_SESSION_CLOSE" if age_sec <= 4 * 86400 else "STALE"

    async def _loop(self) -> None:
        self._active_loop_count = 1
        try:
            while not self._stop_event.is_set():
                now = self._now()
                phase = get_market_phase(now)
                db = database.SessionLocal()
                try:
                    active_mode = get_active_data_mode(db)
                except Exception:
                    active_mode = "GROWW_LIVE"
                finally:
                    db.close()

                if not self.enabled:
                    self.next_scheduled_refresh_at = None
                    self.feed_status = "PAUSED_DISABLED"
                    await asyncio.sleep(5)
                    continue

                if active_mode != "DEMO_FEED":
                    self.next_scheduled_refresh_at = None
                    await asyncio.sleep(5)
                    continue

                if not phase["is_open"]:
                    # Market closed: preserve last valid observations, emit ZERO outbound requests, wait safely for next session
                    self.observation_status = "MARKET_CLOSED"
                    self.feed_status = "MARKET_CLOSED"
                    self.next_scheduled_refresh_at = None
                    await asyncio.sleep(15)
                    continue

                if self.backoff_until and now < self.backoff_until:
                    self.next_scheduled_refresh_at = self.backoff_until
                    wait_s = min(10.0, max(1.0, (self.backoff_until - now).total_seconds()))
                    await asyncio.sleep(wait_s)
                    continue

                scheduled_time = self.next_scheduled_refresh_at or now
                db = database.SessionLocal()
                try:
                    await self.run_cycle(
                        db,
                        force_when_closed=False,
                        trigger_source="AUTOMATIC_SCHEDULER",
                        scheduled_trigger_time=scheduled_time,
                    )
                except Exception as exc:
                    logger.warning("Demo poller cycle error: %s", exc)
                finally:
                    db.close()

                # Schedule next poll cleanly on configured interval (30s / 60s / 120s)
                next_ts = self._now() + timedelta(seconds=self.interval_seconds)
                self.next_scheduled_refresh_at = next_ts
                while self._now() < next_ts and not self._stop_event.is_set():
                    if not self.enabled:
                        self.next_scheduled_refresh_at = None
                        break
                    await asyncio.sleep(1)
        except asyncio.CancelledError:
            raise
        finally:
            self._active_loop_count = 0

    async def run_cycle(
        self,
        db: Session,
        *,
        force_when_closed: bool = False,
        include_5m_candles: bool = True,
        provider: DemoMarketDataProvider | None = None,
        trigger_source: str = "MANUAL_TRIGGER",
        scheduled_trigger_time: datetime | None = None,
    ) -> dict[str, Any]:
        """Run one non-overlapping polling cycle comparing against prior stored demo observations."""
        if self._cycle_lock.locked():
            return {
                "skipped": True,
                "reason": "OVERLAPPING_CYCLE_PREVENTED",
                "in_flight": True,
                "feed_status": self.feed_status,
            }

        async with self._cycle_lock:
            self._in_flight = True
            request_time = self._now()
            sched_time = scheduled_trigger_time or request_time
            phase = get_market_phase(request_time)

            if not phase["is_open"] and not force_when_closed:
                self.observation_status = "MARKET_CLOSED"
                self.feed_status = "MARKET_CLOSED"
                self._in_flight = False
                return {
                    "skipped": True,
                    "reason": "MARKET_CLOSED",
                    "market_phase": phase,
                    "provider_health": self.provider_health,
                    "observation_status": "MARKET_CLOSED",
                    "feed_status": "MARKET_CLOSED",
                    "trigger_source": trigger_source,
                    "scheduled_trigger_time": sched_time.isoformat(),
                    "request_time": request_time.isoformat(),
                }

            client = provider or DemoMarketDataProvider(pace_seconds=0.12)
            targets: list[tuple[str, str, bool]] = []
            if self.include_indices:
                for sym, _name, exch in SUPPORTED_INDICES:
                    targets.append((sym, exch, True))
            for sym in self.watchlist:
                targets.append((sym, "NSE", False))

            refreshed = 0
            new_count = 0
            unchanged_count = 0
            price_changed_count = 0
            failed_count = 0
            rate_limited = False
            symbol_records: list[dict[str, Any]] = []
            errors: list[dict[str, Any]] = []
            max_obs_ts: datetime | None = self.latest_observation_at
            candles_added_total = 0

            for sym, exch, is_idx in targets:
                inst = (
                    db.query(InstrumentMaster)
                    .filter_by(exchange=exch, segment="CASH", trading_symbol=sym)
                    .first()
                )
                if not inst:
                    failed_count += 1
                    errors.append({"symbol": sym, "error": "Instrument missing from InstrumentMaster"})
                    continue

                prev_obs = (
                    db.query(MarketObservation)
                    .filter_by(instrument_id=inst.id, source="yahoo_finance_demo_quote")
                    .order_by(MarketObservation.received_at.desc())
                    .first()
                )
                prev_ltp = str(prev_obs.ltp) if prev_obs else None
                prev_vol = prev_obs.volume if prev_obs else None
                prev_ts = (
                    (
                        prev_obs.provider_timestamp.replace(tzinfo=timezone.utc)
                        if prev_obs.provider_timestamp.tzinfo is None
                        else prev_obs.provider_timestamp.astimezone(timezone.utc)
                    )
                    if (prev_obs and prev_obs.provider_timestamp)
                    else None
                )

                try:
                    quote, candles, _report = await client.fetch_symbol_data(
                        trading_symbol=sym,
                        exchange=exch,
                        interval="5m",
                        range_override="5d" if include_5m_candles else "1d",
                        is_index=is_idx,
                    )
                    refreshed += 1
                    q_ts = (
                        quote.provider_timestamp.replace(tzinfo=timezone.utc)
                        if (quote.provider_timestamp and quote.provider_timestamp.tzinfo is None)
                        else quote.provider_timestamp
                    )
                    if q_ts and (max_obs_ts is None or q_ts > max_obs_ts):
                        max_obs_ts = q_ts

                    # Strictly determine if price/value changed and/or observation is genuinely NEW vs UNCHANGED
                    price_changed = prev_obs is not None and prev_obs.ltp != quote.ltp
                    genuinely_new = (
                        prev_obs is None
                        or (q_ts is not None and prev_ts is not None and q_ts > prev_ts)
                        or price_changed
                        or (quote.volume is not None and prev_vol != quote.volume)
                    )
                    if price_changed:
                        price_changed_count += 1

                    if genuinely_new:
                        new_count += 1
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
                                provider_timestamp=q_ts,
                                received_at=quote.received_at or self._now(),
                                raw_metadata=quote.raw_metadata,
                            )
                        )
                        if is_idx:
                            db.add(
                                MarketIndexSnapshot(
                                    symbol=sym,
                                    exchange=exch,
                                    value=quote.ltp,
                                    open_value=quote.open_price,
                                    high_value=quote.high_price,
                                    low_value=quote.low_price,
                                    prev_close=quote.prev_close,
                                    change_abs=quote.change_abs,
                                    change_pct=quote.change_pct,
                                    source=quote.source,
                                    data_classification=quote.data_classification,
                                    provider_timestamp=q_ts,
                                )
                            )
                    else:
                        unchanged_count += 1

                    if include_5m_candles and candles:
                        existing_ts = {
                            (
                                r[0].replace(tzinfo=timezone.utc)
                                if r[0].tzinfo is None
                                else r[0].astimezone(timezone.utc)
                            )
                            for r in db.query(OHLCVCandle.timestamp)
                            .filter_by(instrument_id=inst.id, interval="5m", source="yahoo_finance_demo_candle")
                            .all()
                        }
                        new_bars: list[OHLCVCandle] = []
                        for c in candles:
                            ts_u = (
                                c.timestamp.replace(tzinfo=timezone.utc)
                                if c.timestamp.tzinfo is None
                                else c.timestamp.astimezone(timezone.utc)
                            )
                            if ts_u in existing_ts:
                                continue
                            existing_ts.add(ts_u)
                            new_bars.append(
                                OHLCVCandle(
                                    instrument_id=inst.id,
                                    interval="5m",
                                    session_date=ts_u.astimezone(IST).date(),
                                    timestamp=ts_u,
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
                        if new_bars:
                            db.add_all(new_bars)
                            candles_added_total += len(new_bars)

                    symbol_records.append(
                        {
                            "symbol": sym,
                            "exchange": exch,
                            "http_status": 200,
                            "prev_ltp": prev_ltp,
                            "new_ltp": str(quote.ltp),
                            "prev_volume": prev_vol,
                            "new_volume": quote.volume,
                            "prev_obs_ts": prev_ts.astimezone(IST).isoformat() if prev_ts else None,
                            "new_obs_ts": q_ts.astimezone(IST).isoformat() if q_ts else None,
                            "timeliness_classification": quote.data_classification,
                            "changed": genuinely_new,
                            "price_changed": price_changed,
                            "status": "NEW_OBSERVATION" if genuinely_new else "UNCHANGED",
                        }
                    )
                except ProviderError as exc:
                    failed_count += 1
                    errors.append(
                        {
                            "symbol": sym,
                            "exchange": exch,
                            "http_status": exc.http_status,
                            "category": exc.category,
                            "error": exc.message,
                        }
                    )
                    if exc.http_status == 429 or exc.category == "RATE_LIMITED":
                        rate_limited = True
                        retry_hint = self._extract_retry_after(exc.message)
                        backoff_s = self._compute_backoff_seconds(retry_hint)
                        self.backoff_until = self._now() + timedelta(seconds=backoff_s)
                        break

            retrieval_time = self._now()
            self.total_cycles_executed += 1
            if trigger_source == "AUTOMATIC_SCHEDULER":
                self.automatic_cycles_executed += 1
            self.last_cycle_refreshed = refreshed
            self.last_cycle_new = new_count
            self.last_cycle_unchanged = unchanged_count
            self.last_cycle_price_changed = price_changed_count
            self.last_cycle_failed = failed_count
            self.cumulative_new_observations += new_count
            self.cumulative_unchanged_observations += unchanged_count
            if max_obs_ts:
                self.latest_observation_at = max_obs_ts
            if new_count > 0:
                self.last_new_observation_at = retrieval_time
            if price_changed_count > 0:
                self.last_price_change_at = retrieval_time

            if refreshed > 0 and not rate_limited:
                self.last_successful_retrieval_at = retrieval_time
                self.provider_health = "API_REACHABLE"
                self.consecutive_failures = 0
                self.backoff_until = None
                self.last_error = errors[0]["error"] if errors else None
                if not phase["is_open"]:
                    self.observation_status = "MARKET_CLOSED"
                    self.feed_status = "MARKET_CLOSED"
                elif max_obs_ts and (retrieval_time - max_obs_ts).total_seconds() > 1800:
                    self.observation_status = "DATA_STALE"
                    self.feed_status = "DATA_STALE"
                elif new_count > 0:
                    self.observation_status = "NEW_OBSERVATION_RECEIVED"
                    self.feed_status = "NEW_OBSERVATION_RECEIVED"
                else:
                    self.observation_status = "OBSERVATION_UNCHANGED"
                    self.feed_status = "OBSERVATION_UNCHANGED"
                cycle_status = "NEW_OBSERVATION" if new_count > 0 else "UNCHANGED"
            else:
                self.consecutive_failures += 1
                if not self.backoff_until:
                    self.backoff_until = retrieval_time + timedelta(seconds=self._compute_backoff_seconds())
                self.last_error = errors[0]["error"] if errors else "Demo provider cycle failed."
                self.provider_health = "RATE_LIMITED" if rate_limited else "PROVIDER_ERROR"
                self.feed_status = self.provider_health
                cycle_status = "RATE_LIMITED" if rate_limited else "ERROR"

            cycle_record = {
                "cycle_number": self.total_cycles_executed,
                "trigger_source": trigger_source,
                "scheduled_trigger_time": sched_time.isoformat(),
                "request_time": request_time.isoformat(),
                "retrieval_time": retrieval_time.isoformat(),
                "latest_observation_time": max_obs_ts.isoformat() if max_obs_ts else None,
                "market_phase": phase["phase"],
                "market_display_label": phase["display_label"],
                "market_is_open": phase["is_open"],
                "status": cycle_status,
                "provider_health": self.provider_health,
                "observation_status": self.observation_status,
                "feed_status": self.feed_status,
                "refreshed_count": refreshed,
                "new_observations_count": new_count,
                "unchanged_observations_count": unchanged_count,
                "price_changed_count": price_changed_count,
                "failed_count": failed_count,
                "candles_inserted_new": candles_added_total,
                "errors": errors[:5],
                "symbols": symbol_records,
            }
            self.recent_cycles.appendleft(cycle_record)

            db.add(
                ProviderHealthLog(
                    provider="yahoo_finance_demo",
                    component="demo_poller",
                    status="HEALTHY" if refreshed > 0 else "DOWN",
                    message=(
                        f"Cycle #{self.total_cycles_executed} [{trigger_source} · {cycle_status}]: "
                        f"{refreshed} refreshed ({new_count} new, {unchanged_count} unchanged, "
                        f"{price_changed_count} price-changed, {failed_count} failed, {candles_added_total} new 5m bars)."
                    ),
                )
            )
            db.commit()

            # Broadcast live update to connected frontend tabs ONLY when genuinely new observations/candles arrive
            if new_count > 0 or candles_added_total > 0:
                try:
                    await stream_hub.broadcast(
                        {
                            "type": "DEMO_FEED_UPDATE",
                            "payload": {
                                "cycle_number": self.total_cycles_executed,
                                "trigger_source": trigger_source,
                                "retrieval_time": retrieval_time.isoformat(),
                                "latest_observation_time": max_obs_ts.isoformat() if max_obs_ts else None,
                                "new_observations_count": new_count,
                                "unchanged_observations_count": unchanged_count,
                                "price_changed_count": price_changed_count,
                                "candles_inserted_new": candles_added_total,
                                "provider_health": self.provider_health,
                                "observation_status": self.observation_status,
                                "feed_status": self.feed_status,
                            },
                        }
                    )
                except Exception:
                    pass

            self._in_flight = False
            return cycle_record

    def get_status(self) -> dict[str, Any]:
        now = self._now()
        phase = get_market_phase(now)
        secs_next = (
            max(0, int((self.next_scheduled_refresh_at - now).total_seconds()))
            if self.next_scheduled_refresh_at
            else None
        )
        freshness = self._compute_data_freshness(now, phase["is_open"])

        effective_obs_status = self.observation_status
        effective_feed_status = self.feed_status
        if not self.enabled:
            effective_feed_status = "PAUSED_DISABLED"
        elif not phase["is_open"]:
            effective_obs_status = "MARKET_CLOSED"
            if effective_feed_status not in ("RATE_LIMITED", "PROVIDER_ERROR"):
                effective_feed_status = "MARKET_CLOSED"
        elif freshness == "STALE" and effective_feed_status not in ("RATE_LIMITED", "PROVIDER_ERROR"):
            effective_obs_status = "DATA_STALE"
            effective_feed_status = "DATA_STALE"

        return {
            "enabled": self.enabled,
            "interval_seconds": self.interval_seconds,
            "allowed_intervals": list(ALLOWED_INTERVALS),
            "provider_name": DemoMarketDataProvider.PROVIDER_NAME,
            "exchange_delay_table": YAHOO_EXCHANGE_DELAY_TABLE,
            "delay_disclosure": (
                "Yahoo Finance SLN2310 lists BSE (.BO) as 15m delayed and NSE (.NS) as Real-time (ICE Data Services), "
                "but /v8/finance/chart omits exchangeDataDelayedBy and ArthaDesk polls via HTTP (30/60/120s, not tick-by-tick WebSocket)."
            ),
            # Truthful separated status fields (NEVER vague "CONNECTED")
            "provider_health": self.provider_health,
            "observation_status": effective_obs_status,
            "data_freshness": freshness,
            "feed_status": effective_feed_status,
            "market_phase": phase,
            # Strictly separated timestamps
            "last_successful_retrieval_at": (
                self.last_successful_retrieval_at.isoformat() if self.last_successful_retrieval_at else None
            ),
            "latest_observation_at": (
                self.latest_observation_at.isoformat() if self.latest_observation_at else None
            ),
            "last_new_observation_at": (
                self.last_new_observation_at.isoformat() if self.last_new_observation_at else None
            ),
            "last_price_change_at": (
                self.last_price_change_at.isoformat() if self.last_price_change_at else None
            ),
            "next_scheduled_refresh_at": (
                self.next_scheduled_refresh_at.isoformat() if self.next_scheduled_refresh_at else None
            ),
            "next_refresh_countdown_sec": secs_next,
            "seconds_until_next_refresh": secs_next,
            # Counts
            "last_cycle_refreshed": self.last_cycle_refreshed,
            "last_cycle_new": self.last_cycle_new,
            "last_cycle_unchanged": self.last_cycle_unchanged,
            "last_cycle_price_changed": self.last_cycle_price_changed,
            "last_cycle_failed": self.last_cycle_failed,
            "cumulative_new_observations": self.cumulative_new_observations,
            "cumulative_unchanged_observations": self.cumulative_unchanged_observations,
            "total_cycles_executed": self.total_cycles_executed,
            "automatic_cycles_executed": self.automatic_cycles_executed,
            "active_loop_count": self._active_loop_count,
            "in_flight": self._in_flight,
            "backoff_until": self.backoff_until.isoformat() if self.backoff_until else None,
            "last_error": self.last_error,
            "watchlist": self.watchlist,
            "recent_cycles": list(self.recent_cycles)[:10],
        }


demo_feed_poller = DemoFeedPoller()
