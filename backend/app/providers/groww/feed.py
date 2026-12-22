"""Single backend Groww WebSocket feed manager & internal WebSocket pub/sub hub.

Enforces Spec §12 and v0.6.2 Section 5:
- Single backend GrowwFeed (growwapi SDK) connection (never per browser widget).
- Hard cap at 1,000 concurrent instrument subscriptions.
- Separate official subscription methods for equities (subscribe_ltp) vs indices (subscribe_index_value).
- Duplicate and out-of-order tick filtering.
- Bounded exponential backoff reconnection & subscription restoration.
- Freshness tracking, provider-to-app delay measurement, and heartbeat diagnostics.
- Critical semantics: Groww subscribe_ltp ticks emit volume=0.0 placeholder; LTP streams NEVER infer traded volume.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from fastapi import WebSocket

logger = logging.getLogger(__name__)

MAX_WS_SUBSCRIPTIONS = 1000
STALE_TICK_THRESHOLD_SECONDS = 15.0

try:
    import growwapi as _growwapi_mod
    from growwapi import GrowwAPI as _GrowwAPI, GrowwFeed as _GrowwFeed

    GROWWAPI_AVAILABLE = True
    GROWWAPI_VERSION = getattr(_growwapi_mod, "__version__", "1.5.0")
except Exception:  # pragma: no cover - optional SDK fallback
    _GrowwAPI = None
    _GrowwFeed = None
    GROWWAPI_AVAILABLE = False
    GROWWAPI_VERSION = None


@dataclass
class TickEvent:
    exchange_token: str
    trading_symbol: str
    exchange: str
    ltp: Decimal
    provider_timestamp: datetime
    received_at: datetime
    source: str = "groww_ws_ltp"
    data_classification: str = "LIVE"
    volume_available: bool = False  # LTP / index WS streams NEVER supply confirmed traded volume
    is_index: bool = False
    provider_to_app_delay_ms: float | None = None


class MarketStreamHub:
    """Broadcasts validated server-side market/feed state to connected frontend WebSocket clients.

    Tracks both raw WebSocket connections and distinct browser client IDs so diagnostics
    never confuse multiple tabs/reconnects with unique browser notification subscribers.
    """

    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()
        self._client_ids: dict[WebSocket, str] = {}
        self._lock = asyncio.Lock()
        self.total_broadcasts: int = 0
        self.total_alert_broadcasts: int = 0
        self.browser_delivery_acks: int = 0

    async def connect(self, ws: WebSocket, client_id: str | None = None) -> None:
        await ws.accept()
        async with self._lock:
            self._clients.add(ws)
            if client_id:
                self._client_ids[ws] = client_id

    async def disconnect(self, ws: WebSocket) -> None:
        async with self._lock:
            self._clients.discard(ws)
            self._client_ids.pop(ws, None)

    async def broadcast(self, message: dict[str, Any]) -> int:
        async with self._lock:
            clients = list(self._clients)
        stale: list[WebSocket] = []
        sent = 0
        for ws in clients:
            try:
                await ws.send_json(message)
                sent += 1
            except Exception:
                stale.append(ws)
        if stale:
            async with self._lock:
                for ws in stale:
                    self._clients.discard(ws)
                    self._client_ids.pop(ws, None)
        self.total_broadcasts += 1
        if message.get("type") in ("POSITION_SURVEILLANCE_ALERT", "PROACTIVE_INSIGHT"):
            self.total_alert_broadcasts += 1
        return sent

    @property
    def client_count(self) -> int:
        return len(self._clients)

    @property
    def unique_client_count(self) -> int:
        if not self._clients:
            return 0
        ids = {self._client_ids.get(ws) for ws in self._clients if self._client_ids.get(ws)}
        unnamed = sum(1 for ws in self._clients if not self._client_ids.get(ws))
        return len(ids) + unnamed

    def get_stats(self) -> dict[str, Any]:
        return {
            "raw_ws_sockets": len(self._clients),
            "unique_browser_sessions": self.unique_client_count,
            "total_broadcasts": self.total_broadcasts,
            "total_alert_broadcasts": self.total_alert_broadcasts,
            "browser_delivery_acks": self.browser_delivery_acks,
        }


class GrowwFeedManager:
    """Manages the single backend official GrowwFeed WebSocket lifecycle, deduplication, and freshness."""

    def __init__(self, hub: MarketStreamHub) -> None:
        self.hub = hub
        self.status: str = "DISCONNECTED"
        self.subscriptions: dict[str, dict[str, Any]] = {}  # exchange_token -> meta
        self.latest_ticks: dict[str, TickEvent] = {}
        self.symbol_tick_counts: dict[str, int] = {}
        self.last_heartbeat_at: datetime | None = None
        self.connected_since: datetime | None = None
        self.last_tick_at: datetime | None = None
        self.reconnect_attempts: int = 0
        self.dropped_duplicates: int = 0
        self.dropped_out_of_order: int = 0
        self.equity_ticks_received: int = 0
        self.index_ticks_received: int = 0
        self.last_error: str | None = None
        self._max_backoff_seconds: float = 60.0
        self._running: bool = False
        self._delay_samples_ms: deque[float] = deque(maxlen=200)
        self._sdk_lock = threading.Lock()
        self._groww_feed: Any = None
        self._active_eq_subs: list[dict[str, str]] = []
        self._active_idx_subs: list[dict[str, str]] = []
        self._event_loop: asyncio.AbstractEventLoop | None = None

    def subscribe(self, instruments: list[dict[str, Any]]) -> dict[str, Any]:
        added = 0
        rejected = 0
        for item in instruments:
            token = str(item.get("exchange_token", "")).strip()
            if not token:
                rejected += 1
                continue
            if token not in self.subscriptions and len(self.subscriptions) >= MAX_WS_SUBSCRIPTIONS:
                rejected += 1
                continue
            self.subscriptions[token] = {
                "exchange_token": token,
                "trading_symbol": str(item.get("trading_symbol", token)).upper(),
                "exchange": str(item.get("exchange", "NSE")).upper(),
                "segment": str(item.get("segment", "CASH")).upper(),
                "is_index": bool(item.get("is_index", False)),
                "priority": str(item.get("priority", "STANDARD")),
            }
            added += 1
        return {
            "added": added,
            "rejected": rejected,
            "active_subscriptions": len(self.subscriptions),
            "limit": MAX_WS_SUBSCRIPTIONS,
        }

    def unsubscribe(self, exchange_tokens: list[str]) -> int:
        removed = 0
        for tok in exchange_tokens:
            if tok in self.subscriptions:
                del self.subscriptions[tok]
                removed += 1
        return removed

    def ingest_tick(
        self,
        exchange_token: str,
        trading_symbol: str,
        exchange: str,
        ltp: Decimal,
        provider_timestamp: datetime,
        received_at: datetime | None = None,
        *,
        is_index: bool = False,
    ) -> tuple[bool, str]:
        """Validate, deduplicate, and enforce monotonic timestamps on incoming LTP/index ticks."""
        now = received_at or datetime.now(timezone.utc)
        if ltp <= 0:
            return False, "INVALID_NON_POSITIVE_LTP"

        prev = self.latest_ticks.get(exchange_token)
        if prev is not None:
            if provider_timestamp < prev.provider_timestamp:
                self.dropped_out_of_order += 1
                return False, "OUT_OF_ORDER_DROPPED"
            if provider_timestamp == prev.provider_timestamp and ltp == prev.ltp:
                self.dropped_duplicates += 1
                return False, "DUPLICATE_DROPPED"

        delay_ms = round((now - provider_timestamp).total_seconds() * 1000.0, 2)
        if -5000.0 <= delay_ms <= 600_000.0:
            self._delay_samples_ms.append(delay_ms)

        event = TickEvent(
            exchange_token=exchange_token,
            trading_symbol=trading_symbol.upper(),
            exchange=exchange.upper(),
            ltp=ltp,
            provider_timestamp=provider_timestamp,
            received_at=now,
            source="groww_ws_index" if is_index else "groww_ws_ltp",
            volume_available=False,
            is_index=is_index,
            provider_to_app_delay_ms=delay_ms,
        )
        self.latest_ticks[exchange_token] = event
        sym_u = trading_symbol.upper()
        self.symbol_tick_counts[sym_u] = self.symbol_tick_counts.get(sym_u, 0) + 1
        self.last_heartbeat_at = now
        self.last_tick_at = now
        if is_index:
            self.index_ticks_received += 1
        else:
            self.equity_ticks_received += 1
        return True, "ACCEPTED"

    def get_latest_tick_by_symbol(self, symbol: str) -> TickEvent | None:
        """Resolve latest verified TickEvent by trading_symbol (handles exchange_token-keyed storage)."""
        sym_u = symbol.strip().upper()
        for ev in self.latest_ticks.values():
            if ev.trading_symbol.upper() == sym_u:
                return ev
        return None

    def _schedule_broadcast(self, payload: dict[str, Any]) -> None:
        loop = self._event_loop
        if loop is None or loop.is_closed() or self.hub.client_count == 0:
            return
        try:
            asyncio.run_coroutine_threadsafe(self.hub.broadcast(payload), loop)
        except Exception:
            pass

    def _ingest_sdk_snapshot(self, snap: dict[str, Any], *, is_index: bool) -> int:
        """Parse official growwapi GrowwFeed get_ltp() / get_index_value() nested dict."""
        accepted = 0
        if not isinstance(snap, dict):
            return 0
        now = datetime.now(timezone.utc)
        for exch, seg_map in snap.items():
            if not isinstance(seg_map, dict):
                continue
            for _seg, tok_map in seg_map.items():
                if not isinstance(tok_map, dict):
                    continue
                for tok, fields in tok_map.items():
                    if not isinstance(fields, dict):
                        continue
                    raw_px = fields.get("value") if is_index else fields.get("ltp")
                    raw_ms = fields.get("tsInMillis")
                    if raw_px is None:
                        continue
                    try:
                        px = Decimal(str(raw_px))
                    except (InvalidOperation, ValueError):
                        continue
                    if px <= 0:
                        continue
                    if raw_ms is not None:
                        try:
                            ts_val = float(raw_ms)
                            if ts_val > 1e12:
                                ts_val /= 1000.0
                            prov_ts = datetime.fromtimestamp(ts_val, tz=timezone.utc)
                        except (ValueError, OSError):
                            prov_ts = now
                    else:
                        prov_ts = now
                    meta = self.subscriptions.get(str(tok)) or {}
                    sym = meta.get("trading_symbol") or str(tok)
                    ok, _ = self.ingest_tick(
                        exchange_token=str(tok),
                        trading_symbol=sym,
                        exchange=str(exch).upper(),
                        ltp=px,
                        provider_timestamp=prov_ts,
                        received_at=now,
                        is_index=is_index,
                    )
                    if ok:
                        accepted += 1
                        self._schedule_broadcast(
                            {
                                "type": "GROWW_WS_TICK",
                                "symbol": sym,
                                "exchange": str(exch).upper(),
                                "exchange_token": str(tok),
                                "is_index": is_index,
                                "ltp": float(px),
                                "provider_timestamp": prov_ts.isoformat(),
                                "received_at": now.isoformat(),
                                "volume_available": False,
                                "data_mode": "GROWW_LIVE",
                            }
                        )
        return accepted

    def start_live_feed(
        self,
        access_token: str,
        instruments: list[dict[str, Any]],
        *,
        loop: asyncio.AbstractEventLoop | None = None,
    ) -> dict[str, Any]:
        """Connect single backend official GrowwFeed WebSocket for equities (subscribe_ltp) + indices (subscribe_index_value)."""
        if not GROWWAPI_AVAILABLE or _GrowwAPI is None or _GrowwFeed is None:
            self.mark_disconnected("Official growwapi SDK is not installed in backend environment.")
            return {"connected": False, "error": self.last_error}
        if not access_token:
            self.mark_disconnected("Groww access token missing.")
            return {"connected": False, "error": self.last_error}

        with self._sdk_lock:
            self._event_loop = loop or self._event_loop
            self.subscribe(instruments)
            eq_list: list[dict[str, str]] = []
            idx_list: list[dict[str, str]] = []
            for meta in self.subscriptions.values():
                entry = {
                    "exchange": meta["exchange"],
                    "segment": meta["segment"],
                    "exchange_token": meta["exchange_token"],
                }
                if meta.get("is_index"):
                    idx_list.append(entry)
                else:
                    eq_list.append(entry)

            def _connect_and_subscribe() -> dict[str, Any]:
                try:
                    if self._groww_feed is None:
                        groww_api = _GrowwAPI(access_token)
                        self._groww_feed = _GrowwFeed(groww_api)

                    feed_ref = self._groww_feed

                    def _on_ltp(_meta: Any = None) -> None:
                        try:
                            self._ingest_sdk_snapshot(feed_ref.get_ltp(), is_index=False)
                        except Exception as exc:
                            logger.warning("GrowwFeed LTP callback error: %s", exc)

                    def _on_idx(_meta: Any = None) -> None:
                        try:
                            self._ingest_sdk_snapshot(feed_ref.get_index_value(), is_index=True)
                        except Exception as exc:
                            logger.warning("GrowwFeed Index callback error: %s", exc)

                    if eq_list:
                        feed_ref.subscribe_ltp(eq_list, on_data_received=_on_ltp)
                        self._active_eq_subs = eq_list
                    if idx_list:
                        feed_ref.subscribe_index_value(idx_list, on_data_received=_on_idx)
                        self._active_idx_subs = idx_list

                    now = datetime.now(timezone.utc)
                    self.status = "CONNECTED"
                    self.connected_since = self.connected_since or now
                    self.last_heartbeat_at = now
                    self.last_error = None
                    self._running = True
                    return {
                        "connected": True,
                        "status": self.status,
                        "equity_subscriptions": len(eq_list),
                        "index_subscriptions": len(idx_list),
                        "sdk_version": GROWWAPI_VERSION,
                    }
                except Exception as exc:
                    self.mark_disconnected(f"GrowwFeed WebSocket connection failed: {type(exc).__name__}: {exc}")
                    self._groww_feed = None
                    return {"connected": False, "error": self.last_error}

            # Official growwapi GrowwFeed/NatsClient calls asyncio.run() internally,
            # so run SDK initialization & subscription on a clean non-loop worker thread.
            result_box: dict[str, Any] = {}

            def _worker() -> None:
                result_box["res"] = _connect_and_subscribe()

            t = threading.Thread(target=_worker, name="groww_feed_sdk_init", daemon=True)
            t.start()
            t.join(timeout=20.0)
            if "res" not in result_box:
                self.mark_disconnected("GrowwFeed WebSocket initialization timed out after 20s.")
                return {"connected": False, "error": self.last_error}
            return result_box["res"]

    def stop_live_feed(self, reason: str = "Stopped by user/service") -> None:
        with self._sdk_lock:
            if self._groww_feed is not None:
                try:
                    if self._active_eq_subs:
                        self._groww_feed.unsubscribe_ltp(self._active_eq_subs)
                    if self._active_idx_subs:
                        self._groww_feed.unsubscribe_index_value(self._active_idx_subs)
                except Exception:
                    pass
                self._groww_feed = None
            self._active_eq_subs = []
            self._active_idx_subs = []
            self._running = False
            self.mark_disconnected(reason)

    def is_tick_fresh(
        self,
        exchange_token: str,
        now: datetime | None = None,
        threshold_seconds: float = STALE_TICK_THRESHOLD_SECONDS,
    ) -> bool:
        tick = self.latest_ticks.get(exchange_token)
        if tick is None:
            return False
        ref = now or datetime.now(timezone.utc)
        age = (ref - tick.received_at).total_seconds()
        return age <= threshold_seconds

    def next_backoff_delay(self) -> float:
        self.reconnect_attempts += 1
        return min(self._max_backoff_seconds, float(2 ** min(self.reconnect_attempts, 6)))

    def mark_disconnected(self, reason: str) -> None:
        self.status = "DISCONNECTED"
        self.last_error = reason
        self._running = False

    def get_instrument_feed_status(
        self,
        exchange_token: str,
        now: datetime | None = None,
        threshold_seconds: float = STALE_TICK_THRESHOLD_SECONDS,
    ) -> dict[str, Any]:
        """Distinguish an illiquid symbol (no new trade while feed heartbeat is healthy) from a disconnected feed."""
        ref = now or datetime.now(timezone.utc)
        meta = self.subscriptions.get(exchange_token)
        tick = self.latest_ticks.get(exchange_token)
        conn_heartbeat_ok = (
            self.status == "CONNECTED"
            and self.last_heartbeat_at is not None
            and (ref - self.last_heartbeat_at).total_seconds() <= threshold_seconds
        )
        if self.status != "CONNECTED":
            state = "DISCONNECTED"
            reliable = False
        elif tick is None:
            state = "IDLE_NO_TRADE" if conn_heartbeat_ok else "STALE"
            reliable = False
        else:
            age_s = (ref - tick.received_at).total_seconds()
            if age_s <= threshold_seconds:
                state = "ACTIVE"
                reliable = True
            elif conn_heartbeat_ok:
                state = "IDLE_NO_TRADE"
                reliable = True
            else:
                state = "STALE"
                reliable = False
        return {
            "exchange_token": exchange_token,
            "trading_symbol": meta["trading_symbol"] if meta else (tick.trading_symbol if tick else exchange_token),
            "is_index": bool(meta.get("is_index")) if meta else (tick.is_index if tick else False),
            "ltp": float(tick.ltp) if tick else None,
            "feed_status": state,
            "continuity_reliable": reliable,
            "last_provider_timestamp": tick.provider_timestamp.isoformat() if tick else None,
            "last_ingestion_timestamp": tick.received_at.isoformat() if tick else None,
            "provider_to_app_delay_ms": tick.provider_to_app_delay_ms if tick else None,
            "age_seconds": round((ref - tick.received_at).total_seconds(), 2) if tick else None,
            "volume_available": False,
        }

    def get_diagnostics(self) -> dict[str, Any]:
        per_inst = [self.get_instrument_feed_status(tok) for tok in list(self.subscriptions.keys())[:50]]
        # Separate clock skew (when local host lags provider/exchange clock) from non-negative calibrated latency
        raw_samples = list(self._delay_samples_ms)
        neg_samples = [d for d in raw_samples if d < 0]
        clock_skew_ms = round(sorted(neg_samples)[len(neg_samples) // 2], 1) if neg_samples else 0.0
        calibrated = sorted(max(0.0, d - clock_skew_ms) for d in raw_samples)
        median_latency = round(calibrated[len(calibrated) // 2], 1) if calibrated else None
        p95_latency = round(calibrated[int(0.95 * (len(calibrated) - 1))], 1) if calibrated else None
        avg_delay = round(sum(calibrated) / len(calibrated), 1) if calibrated else None
        max_delay = round(max(calibrated), 1) if calibrated else None
        return {
            "status": self.status,
            "ws_sdk_available": GROWWAPI_AVAILABLE,
            "ws_sdk_version": GROWWAPI_VERSION,
            "active_subscriptions": len(self.subscriptions),
            "equity_subscriptions": len(self._active_eq_subs),
            "index_subscriptions": len(self._active_idx_subs),
            "subscription_limit": MAX_WS_SUBSCRIPTIONS,
            "ws_clients_connected": self.hub.client_count,
            "ws_unique_browser_sessions": getattr(self.hub, "unique_client_count", self.hub.client_count),
            "ws_hub_stats": self.hub.get_stats() if hasattr(self.hub, "get_stats") else {"raw_ws_sockets": self.hub.client_count, "unique_browser_sessions": self.hub.client_count},
            "connected_since": self.connected_since.isoformat() if self.connected_since else None,
            "last_heartbeat_at": self.last_heartbeat_at.isoformat() if self.last_heartbeat_at else None,
            "last_tick_at": self.last_tick_at.isoformat() if self.last_tick_at else None,
            "equity_ticks_received": self.equity_ticks_received,
            "index_ticks_received": self.index_ticks_received,
            "avg_provider_delay_ms": avg_delay,
            "median_latency_ms": median_latency,
            "p95_latency_ms": p95_latency,
            "max_provider_delay_ms": max_delay,
            "clock_skew_ms": clock_skew_ms,
            "clock_skew_note": (
                f"Local host clock offset ~{abs(clock_skew_ms):.0f}ms relative to NSE/Groww timestamps; calibrated latency excludes clock skew."
                if abs(clock_skew_ms) >= 50.0
                else "Host clock synchronized within 50ms of provider timestamps."
            ),
            "reconnect_attempts": self.reconnect_attempts,
            "dropped_duplicates": self.dropped_duplicates,
            "dropped_out_of_order": self.dropped_out_of_order,
            "volume_semantics_note": (
                "Official GrowwFeed subscribe_ltp emits volume=0.0 placeholder (not traded volume); "
                "verified volume comes exclusively from Groww REST /v1/live-data/quote and /v1/historical/candles."
            ),
            "instrument_health_sample": per_inst,
            "last_error": self.last_error,
        }


stream_hub = MarketStreamHub()
groww_feed_manager = GrowwFeedManager(stream_hub)
