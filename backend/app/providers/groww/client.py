"""Official Groww Trading API REST v1 client (Strictly Read-Only).

Verified official endpoints (see DATA_SOURCE_REGISTER.md & docs/GROWW_INTEGRATION_REPORT.md):
- POST /v1/token/api/access          (API key + TOTP/approval access token exchange)
- GET  /v1/live-data/quote           (Full quote: LTP, OHLC, volume, depth, circuits)
- GET  /v1/live-data/ltp             (Batch LTP, max 50 instruments per call)
- GET  /v1/live-data/ohlc            (Batch OHLC, max 50 instruments per call)
- GET  /v1/historical/candles        (Current documented historical OHLCV candles endpoint)
- GET  /v1/holdings/user             (Read-only Demat holdings)
- GET  /v1/positions/user            (Read-only segment positions)
- GET  /v1/order/list                (Read-only daily order history)
- GET  /v1/order/trades/{order_id}   (Read-only fills for an executed order)
- GET  https://growwapi-assets.groww.in/instruments/instrument.csv

Architectural Read-Only Barrier:
- _request() hard-blocks ALL non-GET methods (except POST /v1/token/api/access) and
  rejects ALL order-creation / order-modification / order-cancellation / smart-order paths
  with LiveExecutionProhibitedError before any network call can occur.
"""

from __future__ import annotations

import asyncio
import binascii
import hashlib
import logging
import re
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx
import pyotp

from app.config import IST, get_settings
from app.providers.base import (
    LiveExecutionProhibitedError,
    MarketDataProvider,
    NormalizedCandle,
    NormalizedQuote,
    ProviderError,
)

logger = logging.getLogger(__name__)

MAX_LTP_BATCH_SIZE = 50

# Architectural Read-Only Enforcement (Section 0.1)
PERMITTED_READ_ONLY_GET_PREFIXES: tuple[str, ...] = (
    "/v1/live-data/quote",
    "/v1/live-data/ltp",
    "/v1/live-data/ohlc",
    "/v1/historical/candles",
    "/v1/holdings/user",
    "/v1/positions/user",
    "/v1/order/list",
    "/v1/order/trades/",
    "/v1/order/status/",
    "/v1/order/detail/",
    "/v1/margins/detail/user",
)

FORBIDDEN_ORDER_WRITE_PATTERNS: tuple[str, ...] = (
    "/v1/order/create",
    "/v1/order/modify",
    "/v1/order/cancel",
    "/v1/orders/create",
    "/v1/orders/modify",
    "/v1/orders/cancel",
    "/v1/smart-order",
    "/v1/gtt",
    "/place",
    "/modify",
    "/cancel",
)

# Official Groww historical candle intervals and maximum request duration per call (days)
GROWW_INTERVAL_CONFIG: dict[str, tuple[str, int, str]] = {
    # canonical_key -> (groww_candle_interval, max_days_per_request, canonical_label)
    "1m": ("1minute", 30, "1m"),
    "1minute": ("1minute", 30, "1m"),
    "2m": ("2minute", 30, "2m"),
    "2minute": ("2minute", 30, "2m"),
    "3m": ("3minute", 30, "3m"),
    "3minute": ("3minute", 30, "3m"),
    "5m": ("5minute", 30, "5m"),
    "5minute": ("5minute", 30, "5m"),
    "10m": ("10minute", 90, "10m"),
    "10minute": ("10minute", 90, "10m"),
    "15m": ("15minute", 90, "15m"),
    "15minute": ("15minute", 90, "15m"),
    "30m": ("30minute", 90, "30m"),
    "30minute": ("30minute", 90, "30m"),
    "60m": ("1hour", 180, "60m"),
    "1h": ("1hour", 180, "60m"),
    "1hour": ("1hour", 180, "60m"),
    "4h": ("4hour", 180, "4h"),
    "4hour": ("4hour", 180, "4h"),
    "1d": ("1day", 180, "1d"),
    "1day": ("1day", 180, "1d"),
    "1w": ("1week", 180, "1w"),
    "1week": ("1week", 180, "1w"),
    "1mo": ("1month", 180, "1month"),
    "1month": ("1month", 180, "1month"),
}

MINUTES_TO_CANONICAL_INTERVAL: dict[int, str] = {
    1: "1m",
    2: "2m",
    3: "3m",
    5: "5m",
    10: "10m",
    15: "15m",
    30: "30m",
    60: "60m",
    240: "4h",
    1440: "1d",
}


def resolve_groww_interval(
    candle_interval: str | None = None,
    interval_in_minutes: int | None = None,
) -> tuple[str, int, str]:
    """Resolve Groww's documented `candle_interval`, max window days, and canonical label."""
    if candle_interval:
        key = candle_interval.strip().lower()
        if key in GROWW_INTERVAL_CONFIG:
            return GROWW_INTERVAL_CONFIG[key]
        raise ProviderError(
            "UNSUPPORTED_INTERVAL",
            f"Unsupported Groww candle_interval '{candle_interval}'. Supported: 1m, 2m, 3m, 5m, 10m, 15m, 30m, 60m, 4h, 1d, 1w, 1month.",
            http_status=400,
            category="GROWW_API_REJECTED",
        )
    mins = interval_in_minutes if interval_in_minutes is not None else 5
    canon = MINUTES_TO_CANONICAL_INTERVAL.get(int(mins))
    if not canon:
        raise ProviderError(
            "UNSUPPORTED_INTERVAL",
            f"Unsupported Groww interval_in_minutes '{mins}'.",
            http_status=400,
            category="GROWW_API_REJECTED",
        )
    return GROWW_INTERVAL_CONFIG[canon]


def build_groww_historical_chunks(
    start_time: datetime,
    end_time: datetime,
    max_days: int,
) -> list[tuple[datetime, datetime]]:
    """Split [start_time, end_time] into chunks obeying Groww's per-interval max request duration."""
    if end_time <= start_time:
        return []
    chunks: list[tuple[datetime, datetime]] = []
    cursor = start_time
    step = timedelta(days=max(1, max_days))
    while cursor < end_time:
        chunk_end = min(end_time, cursor + step)
        chunks.append((cursor, chunk_end))
        if chunk_end >= end_time:
            break
        cursor = chunk_end + timedelta(seconds=1)
    return chunks


class GrowwCategoryRateLimiter:
    """Centralized Groww API category rate limiter (shared across all modules).

    Official documented limits:
    - auth:        5 req/s, 30 req/min, 150 req/24h
    - live_data:  10 req/s, 300 req/min
    - non_trading: 20 req/s, 500 req/min
    """

    LIMITS: dict[str, tuple[int, int, int | None]] = {
        "auth": (5, 30, 150),
        "live_data": (10, 300, None),
        "non_trading": (20, 500, None),
    }

    def __init__(self) -> None:
        self._sec_windows: dict[str, deque[float]] = {k: deque() for k in self.LIMITS}
        self._min_windows: dict[str, deque[float]] = {k: deque() for k in self.LIMITS}
        self._day_windows: dict[str, deque[float]] = {k: deque() for k in self.LIMITS}
        self.total_requests: dict[str, int] = {k: 0 for k in self.LIMITS}
        self.throttled_waits: int = 0
        self.priority_yields: int = 0
        self.high_priority_reserve_pct: float = 0.20  # Reserve 20% minute budget for open-position surveillance

    def classify_path(self, path: str) -> str:
        p = path.lower()
        if "/v1/token/" in p:
            return "auth"
        if "/v1/live-data/" in p or "/v1/historical/" in p:
            return "live_data"
        return "non_trading"

    def _prune(self, cat: str, now: float) -> None:
        sec_q = self._sec_windows[cat]
        min_q = self._min_windows[cat]
        day_q = self._day_windows[cat]
        while sec_q and now - sec_q[0] >= 1.0:
            sec_q.popleft()
        while min_q and now - min_q[0] >= 60.0:
            min_q.popleft()
        while day_q and now - day_q[0] >= 86400.0:
            day_q.popleft()

    def remaining_minute_budget(self, category: str = "live_data") -> int:
        cat = category if category in self.LIMITS else "non_trading"
        now = time.monotonic()
        self._prune(cat, now)
        _, max_min, _ = self.LIMITS[cat]
        return max(0, max_min - len(self._min_windows[cat]))

    def has_background_headroom(self, category: str = "live_data", needed: int = 1) -> bool:
        """True when background scanners can consume `needed` requests without eating the HIGH-priority reserve."""
        cat = category if category in self.LIMITS else "non_trading"
        _, max_min, _ = self.LIMITS[cat]
        reserve = int(max_min * self.high_priority_reserve_pct)
        return (self.remaining_minute_budget(cat) - reserve) >= max(1, needed)

    async def acquire(self, category: str, priority: str = "NORMAL") -> None:
        cat = category if category in self.LIMITS else "non_trading"
        max_sec, max_min, max_day = self.LIMITS[cat]
        now = time.monotonic()
        self._prune(cat, now)

        sec_q = self._sec_windows[cat]
        min_q = self._min_windows[cat]
        day_q = self._day_windows[cat]

        if max_day is not None and len(day_q) >= max_day:
            raise ProviderError(
                "AUTH_DAILY_QUOTA_EXCEEDED",
                f"Groww {cat} 24-hour quota ({max_day} requests) reached locally; refusing further token calls.",
                http_status=429,
                category="RATE_LIMITED",
            )

        # Low-priority background scanners yield when minute budget enters the HIGH-priority reserve zone
        effective_max_min = max_min
        if priority.upper() == "LOW":
            effective_max_min = max(1, int(max_min * (1.0 - self.high_priority_reserve_pct)))

        wait_s = 0.0
        if len(sec_q) >= max_sec:
            wait_s = max(wait_s, 1.0 - (now - sec_q[0]) + 0.01)
        if len(min_q) >= effective_max_min:
            wait_s = max(wait_s, 60.0 - (now - min_q[0]) + 0.05)
            if priority.upper() == "LOW" and len(min_q) < max_min:
                self.priority_yields += 1

        if wait_s > 0:
            self.throttled_waits += 1
            await asyncio.sleep(min(wait_s, 5.0))
            now = time.monotonic()

        sec_q.append(now)
        min_q.append(now)
        if max_day is not None:
            day_q.append(now)
        self.total_requests[cat] += 1

    def stats(self) -> dict[str, Any]:
        now = time.monotonic()
        last_60s: dict[str, int] = {}
        remaining_60s: dict[str, int] = {}
        for k, (_, max_min, _) in self.LIMITS.items():
            self._prune(k, now)
            used = len(self._min_windows[k])
            last_60s[k] = used
            remaining_60s[k] = max(0, max_min - used)
        return {
            "total_requests_by_category": dict(self.total_requests),
            "requests_last_60s": last_60s,
            "remaining_minute_budget": remaining_60s,
            "throttled_waits": self.throttled_waits,
            "priority_yields": self.priority_yields,
            "high_priority_reserve_pct": self.high_priority_reserve_pct,
            "limits": {
                k: {"per_sec": v[0], "per_min": v[1], "per_24h": v[2]}
                for k, v in self.LIMITS.items()
            },
        }


groww_rate_limiter = GrowwCategoryRateLimiter()


def _to_decimal(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    try:
        return Decimal(str(val))
    except (InvalidOperation, ValueError):
        return None


def _to_int(val: Any) -> int | None:
    if val is None or val == "":
        return None
    try:
        return int(float(val))
    except (ValueError, TypeError):
        return None


def _parse_provider_ts(val: Any) -> datetime | None:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        # Distinguish epoch milliseconds vs epoch seconds
        ts = float(val) / 1000.0 if val > 10_000_000_000 else float(val)
        return datetime.fromtimestamp(ts, tz=timezone.utc)
    if isinstance(val, str):
        cleaned = val.strip()
        for fmt in (
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%dT%H:%M:%S%z",
            "%Y-%m-%dT%H:%M:%S.%f%z",
        ):
            try:
                dt = datetime.strptime(cleaned, fmt)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=IST)
                return dt.astimezone(timezone.utc)
            except ValueError:
                continue
    return None


def generate_groww_approval_checksum(api_secret: str, timestamp: str) -> str:
    """Official Groww API Key + Secret approval checksum: SHA256(API_SECRET + timestamp)."""
    return hashlib.sha256(f"{api_secret}{timestamp}".encode("utf-8")).hexdigest()


def compute_next_6am_ist(now: datetime | None = None) -> datetime:
    """Groww official access tokens expire daily at 6:00 AM IST."""
    ref = (now or datetime.now(timezone.utc)).astimezone(IST)
    expiry = ref.replace(hour=6, minute=0, second=0, microsecond=0)
    if ref >= expiry:
        expiry += timedelta(days=1)
    return expiry.astimezone(timezone.utc)


class GrowwAPIClient(MarketDataProvider):
    """Read-only official Groww Trade API client."""

    def __init__(
        self,
        access_token: str = "",
        base_url: str | None = None,
        api_version: str | None = None,
        timeout_seconds: float = 15.0,
    ) -> None:
        settings = get_settings()
        self.access_token = access_token or settings.groww_access_token
        self.base_url = (base_url or settings.groww_api_base_url).rstrip("/")
        self.api_version = api_version or settings.groww_api_version
        self.timeout_seconds = timeout_seconds
        self.last_historical_audit: dict[str, Any] | None = None

    def _headers(self) -> dict[str, str]:
        if not self.access_token:
            raise ProviderError(
                code="CREDENTIALS_MISSING",
                message="Groww API access token is not configured. Configure it in Groww API & Health (/groww-connection) or .env.",
                http_status=401,
                category="CREDENTIALS_MISSING",
            )
        return {
            "Accept": "application/json",
            "Authorization": f"Bearer {self.access_token}",
            "X-API-VERSION": self.api_version,
        }

    def _classify_groww_rejection(self, status: int, detail: str, groww_code: str = "") -> tuple[str, str, str]:
        """Distinguish daily approval required, invalid/expired token, missing entitlement, rate limit, outage, and rejection."""
        combined = f"{groww_code} {detail}".lower()
        if any(
            k in combined
            for k in (
                "not approved",
                "pending approval",
                "daily approval",
                "approval required",
                "approve your api key",
                "api key is not approved",
                "key not approved",
                "approval expired",
            )
        ):
            return (
                "GROWW_DAILY_APPROVAL_REQUIRED",
                "DAILY_APPROVAL_REQUIRED",
                "GROWW DAILY APPROVAL REQUIRED: Complete daily API key approval on https://groww.in/trade-api/api-keys and click Retry. "
                f"Provider detail: {detail}",
            )
        if status == 401 or any(k in combined for k in ("unauthorized", "expired", "invalid token", "invalid api key", "jwt")):
            return (
                "TOKEN_EXPIRED_OR_INVALID",
                "INVALID_OR_EXPIRED_TOKEN",
                f"Groww authentication rejected ({status}). Official Groww Access Tokens expire daily at 6:00 AM IST; verify your token/API key or daily approval. Details: {detail}",
            )
        if status == 403 or any(
            k in combined for k in ("subscription", "entitlement", "plan", "forbidden", "not subscribed", "permission denied")
        ):
            return (
                "ENTITLEMENT_MISSING",
                "MISSING_ENTITLEMENT",
                f"Groww API plan entitlement missing or forbidden ({status}). Verify an active Groww Trading API subscription (₹499/mo + 18% GST) and API key approval. Details: {detail}",
            )
        if status == 429 or "rate limit" in combined or "too many requests" in combined:
            return (
                "RATE_LIMIT_EXCEEDED",
                "RATE_LIMITED",
                f"Groww API rate limit reached ({status}). Back off before retrying (auth: 5 req/s, 150/24h; live data: ~10 req/s). Details: {detail}",
            )
        if status >= 500:
            return (
                "PROVIDER_OUTAGE",
                "PROVIDER_OUTAGE",
                f"Groww API server error ({status}). Groww upstream service may be experiencing an outage. Details: {detail}",
            )
        return (
            groww_code or "GROWW_API_REJECTED",
            "GROWW_API_REJECTED",
            f"Groww API rejected the request ({status}): {detail}",
        )

    def _handle_http_error(self, response: httpx.Response) -> None:
        status = response.status_code
        groww_code = ""
        try:
            body = response.json()
            err_obj = body.get("error") if isinstance(body.get("error"), dict) else {}
            groww_code = str(err_obj.get("code") or body.get("code") or "")
            detail = (
                body.get("message")
                or err_obj.get("message")
                or (str(body.get("error")) if body.get("error") else "")
                or str(body)
            )
        except Exception:
            detail = response.text[:300]

        retry_after = response.headers.get("Retry-After")
        if retry_after and status == 429:
            detail = f"{detail} (Retry-After: {retry_after}s)"

        code, category, message = self._classify_groww_rejection(status, detail, groww_code)
        raise ProviderError(code=code, message=message, http_status=status, category=category)

    def _assert_read_only_http_request(self, method: str, path: str) -> None:
        """Architectural safety barrier (Section 0.1): reject every order-writing HTTP call before dispatch."""
        meth = method.upper().strip()
        clean_path = path.split("?")[0].strip().lower()
        for forbidden in FORBIDDEN_ORDER_WRITE_PATTERNS:
            if forbidden in clean_path:
                raise LiveExecutionProhibitedError(
                    f"Blocked forbidden Groww write path '{meth} {path}': LIVE_ORDER_EXECUTION_ENABLED=false (strictly read-only)."
                )
        if meth == "POST" and clean_path == "/v1/token/api/access":
            return
        if meth != "GET":
            raise LiveExecutionProhibitedError(
                f"Blocked non-GET Groww HTTP method '{meth} {path}': only read-only GET endpoints and auth token exchange are permitted."
            )
        if not any(clean_path.startswith(prefix) for prefix in PERMITTED_READ_ONLY_GET_PREFIXES):
            raise LiveExecutionProhibitedError(
                f"Blocked unapproved Groww path '{meth} {path}': not in permitted read-only allowlist."
            )

    async def _request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        require_auth: bool = True,
        max_retries: int = 2,
    ) -> dict[str, Any]:
        self._assert_read_only_http_request(method, path)
        url = f"{self.base_url}{path}"
        headers = self._headers() if require_auth else {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "X-API-VERSION": self.api_version,
        }
        category = groww_rate_limiter.classify_path(path)
        last_exc: Exception | None = None
        resp: httpx.Response | None = None

        for attempt in range(max_retries + 1):
            await groww_rate_limiter.acquire(category)
            try:
                async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                    resp = await client.request(
                        method=method,
                        url=url,
                        headers=headers,
                        params=params,
                        json=json_body,
                    )
            except httpx.TimeoutException as exc:
                last_exc = exc
                if attempt < max_retries:
                    await asyncio.sleep(min(2.0, 0.4 * (2 ** attempt)))
                    continue
                raise ProviderError(
                    "PROVIDER_TIMEOUT",
                    f"Groww API request timed out reaching {url}: {exc}",
                    http_status=504,
                    category="PROVIDER_OUTAGE",
                ) from exc
            except httpx.HTTPError as exc:
                last_exc = exc
                if attempt < max_retries:
                    await asyncio.sleep(min(2.0, 0.4 * (2 ** attempt)))
                    continue
                raise ProviderError(
                    "NETWORK_ERROR",
                    f"Unable to reach Groww API at {url}: {exc}",
                    http_status=502,
                    category="PROVIDER_OUTAGE",
                ) from exc

            # Bounded retry only on 429 or transient 5xx (never retry 401/403 indefinitely!)
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < max_retries:
                retry_after_hdr = resp.headers.get("Retry-After")
                try:
                    delay = min(5.0, float(retry_after_hdr)) if retry_after_hdr else min(3.0, 0.5 * (2 ** attempt))
                except ValueError:
                    delay = min(3.0, 0.5 * (2 ** attempt))
                await asyncio.sleep(delay)
                continue
            break

        assert resp is not None, f"Unexpected empty response ({last_exc})"
        if resp.status_code >= 400:
            self._handle_http_error(resp)

        try:
            data = resp.json()
        except ValueError as exc:
            raise ProviderError(
                "INVALID_PROVIDER_RESPONSE",
                f"Groww API returned non-JSON response ({resp.status_code}).",
                http_status=502,
                category="PROVIDER_OUTAGE",
            ) from exc

        if isinstance(data, dict) and str(data.get("status", "")).upper() == "FAILURE":
            err = data.get("error") if isinstance(data.get("error"), dict) else {}
            groww_code = str(err.get("code") or "GROWW_API_FAILURE")
            detail = str(err.get("message") or data.get("message") or "Groww API returned FAILURE status")
            code, category, message = self._classify_groww_rejection(400, detail, groww_code)
            raise ProviderError(
                code=code,
                message=message,
                http_status=401 if category == "INVALID_OR_EXPIRED_TOKEN" else (403 if category == "MISSING_ENTITLEMENT" else (429 if category == "RATE_LIMITED" else 400)),
                category=category,
            )
        return data

    async def exchange_for_access_token(
        self,
        *,
        auth_mode: str,
        api_key: str,
        api_secret: str = "",
        totp_secret: str = "",
    ) -> dict[str, Any]:
        """Exchange Groww credentials for a daily Bearer access token via POST /v1/token/api/access.

        Official Groww Trade API flows:
        1. API Key + TOTP (`auth_mode="totp"`):
           - Header: `Authorization: Bearer <GROWW_API_KEY>`, `X-API-VERSION: 1.0`
           - Body: `{"key_type": "totp", "totp": "<6-digit TOTP from Base32 GROWW_TOTP_SECRET>"}`
        2. API Key + Approval (`auth_mode="api_secret"` or `"approval"`):
           - Requires daily approval of API key on https://groww.in/trade-api/api-keys
           - Header: `Authorization: Bearer <GROWW_API_KEY>`, `X-API-VERSION: 1.0`
           - Body: `{"key_type": "approval", "timestamp": "<10-digit epoch secs>", "checksum": sha256(GROWW_API_SECRET + timestamp)}`
        """
        mode = (auth_mode or "").strip().lower()
        clean_api_key = (api_key or "").strip()
        if not clean_api_key:
            raise ProviderError(
                "INVALID_INPUT",
                "GROWW_API_KEY is required for token exchange.",
                http_status=400,
                category="CREDENTIALS_MISSING",
            )

        payload: dict[str, Any]
        if mode == "totp":
            clean_totp_secret = re.sub(r"\s+", "", (totp_secret or "").strip()).upper()
            if not clean_totp_secret:
                raise ProviderError(
                    "INVALID_INPUT",
                    "GROWW_TOTP_SECRET (Base32) is required for API Key + TOTP authentication.",
                    http_status=400,
                    category="CREDENTIALS_MISSING",
                )
            try:
                code = pyotp.TOTP(clean_totp_secret).now()
            except (binascii.Error, ValueError) as exc:
                raise ProviderError(
                    "INVALID_TOTP_SECRET",
                    "GROWW_TOTP_SECRET is not a valid Base32 secret. Copy the Base32 TOTP secret (letters A-Z and digits 2-7) from Groww Cloud API Keys.",
                    http_status=400,
                    category="INVALID_OR_EXPIRED_TOKEN",
                ) from exc
            payload = {"key_type": "totp", "totp": code}
        elif mode in ("api_secret", "approval"):
            clean_secret = (api_secret or "").strip()
            if not clean_secret:
                raise ProviderError(
                    "INVALID_INPUT",
                    "GROWW_API_SECRET is required for API Key + Approval authentication.",
                    http_status=400,
                    category="CREDENTIALS_MISSING",
                )
            ts = str(int(time.time()))
            checksum = generate_groww_approval_checksum(clean_secret, ts)
            payload = {
                "key_type": "approval",
                "timestamp": ts,
                "checksum": checksum,
            }
        else:
            raise ProviderError(
                "INVALID_AUTH_MODE",
                f"Unsupported Groww auth_mode '{auth_mode}'. Expected 'access_token', 'totp', or 'api_secret'.",
                http_status=400,
                category="GROWW_API_REJECTED",
            )

        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Authorization": f"Bearer {clean_api_key}",
            "X-API-VERSION": self.api_version,
        }
        url = f"{self.base_url}/v1/token/api/access"
        await groww_rate_limiter.acquire("auth")
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                resp = await client.post(url, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            raise ProviderError(
                "PROVIDER_TIMEOUT",
                f"Groww token exchange timed out at {url}: {exc}",
                http_status=504,
                category="PROVIDER_OUTAGE",
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(
                "NETWORK_ERROR",
                f"Unable to reach Groww token exchange endpoint {url}: {exc}",
                http_status=502,
                category="PROVIDER_OUTAGE",
            ) from exc

        if resp.status_code >= 400:
            self._handle_http_error(resp)

        try:
            data = resp.json()
        except ValueError as exc:
            raise ProviderError(
                "INVALID_PROVIDER_RESPONSE",
                f"Groww token exchange returned non-JSON response ({resp.status_code}).",
                http_status=502,
                category="PROVIDER_OUTAGE",
            ) from exc

        if isinstance(data, dict) and str(data.get("status", "")).upper() == "FAILURE":
            err = data.get("error") if isinstance(data.get("error"), dict) else {}
            groww_code = str(err.get("code") or "TOKEN_EXCHANGE_FAILED")
            detail = str(err.get("message") or data.get("message") or "Groww token exchange rejected")
            code, category, message = self._classify_groww_rejection(400, detail, groww_code)
            raise ProviderError(code=code, message=message, http_status=400, category=category)

        payload_obj = data.get("payload") if isinstance(data.get("payload"), dict) else {}
        token = data.get("token") or payload_obj.get("token")
        active_flag = data.get("active") if "active" in data else (
            data.get("is_active") if "is_active" in data else payload_obj.get("active", payload_obj.get("is_active"))
        )
        if active_flag is False:
            raise ProviderError(
                "TOKEN_INACTIVE",
                "Groww returned an inactive access token. Verify API key approval on https://groww.in/trade-api/api-keys.",
                http_status=401,
                category="INVALID_OR_EXPIRED_TOKEN",
            )
        if not token:
            raise ProviderError(
                "TOKEN_EXCHANGE_FAILED",
                "Groww /v1/token/api/access succeeded without returning an access token.",
                http_status=502,
                category="GROWW_API_REJECTED",
            )

        parsed_expiry = _parse_provider_ts(data.get("expiry") or payload_obj.get("expiry"))
        self.access_token = token
        return {
            "access_token": token,
            "expires_at": parsed_expiry or compute_next_6am_ist(),
            "expiry_rule": "Groww access tokens expire daily at 6:00 AM IST",
            "key_type": payload["key_type"],
            "active": True if active_flag is None else bool(active_flag),
            "session_name": data.get("sessionName") or payload_obj.get("sessionName"),
        }

    async def exchange_totp_for_access_token(
        self, api_key: str, api_secret: str = "", totp_secret: str = "", auth_mode: str | None = None
    ) -> dict[str, Any]:
        """Backward-compatible wrapper around exchange_for_access_token."""
        resolved_mode = auth_mode or ("totp" if (totp_secret and not api_secret) or totp_secret else "api_secret")
        return await self.exchange_for_access_token(
            auth_mode=resolved_mode,
            api_key=api_key,
            api_secret=api_secret,
            totp_secret=totp_secret,
        )

    async def check_connection(self) -> dict[str, Any]:
        """Verify active credentials and probe read-only entitlements (portfolio, live quote, historical)."""
        t0 = time.perf_counter()
        checked_at = datetime.now(timezone.utc).isoformat()
        result: dict[str, Any] = {
            "connected": False,
            "entitlement_live_data": False,
            "entitlement_historical": False,
            "entitlement_portfolio": False,
            "latency_ms": None,
            "diagnostics": {},
            "service_results": {
                "authentication": {"ok": False, "status": "DISCONNECTED", "message": "No Groww access token configured.", "error_category": "CREDENTIALS_MISSING", "checked_at": checked_at},
                "portfolio_readonly": {"ok": False, "status": "UNVERIFIED", "message": "Not probed", "error_category": None, "checked_at": checked_at},
                "live_quotes": {"ok": False, "status": "UNVERIFIED", "message": "Not probed", "error_category": None, "checked_at": checked_at},
                "historical_candles": {"ok": False, "status": "UNVERIFIED", "message": "Not probed", "error_category": None, "checked_at": checked_at},
            },
            "error": None,
            "error_code": None,
            "error_category": None,
        }
        if not self.access_token:
            result["error"] = "No Groww access token configured. Enter credentials above or set GROWW_ACCESS_TOKEN in .env."
            result["error_code"] = "CREDENTIALS_MISSING"
            result["error_category"] = "CREDENTIALS_MISSING"
            return result

        # 1. Probe read-only holdings
        try:
            holdings = await self.get_holdings()
            result["entitlement_portfolio"] = True
            result["connected"] = True
            msg = f"OK ({len(holdings)} holdings retrieved read-only)"
            result["diagnostics"]["portfolio"] = msg
            result["service_results"]["portfolio_readonly"] = {
                "ok": True, "status": "VERIFIED", "message": msg, "error_category": None, "checked_at": datetime.now(timezone.utc).isoformat()
            }
        except ProviderError as exc:
            result["diagnostics"]["portfolio"] = f"{exc.code}: {exc.message}"
            result["service_results"]["portfolio_readonly"] = {
                "ok": False, "status": "ERROR", "message": exc.message, "error_code": exc.code, "error_category": exc.category, "checked_at": datetime.now(timezone.utc).isoformat()
            }
            if exc.category == "INVALID_OR_EXPIRED_TOKEN":
                result["error"] = exc.message
                result["error_code"] = exc.code
                result["error_category"] = exc.category
                result["service_results"]["authentication"] = {
                    "ok": False, "status": "EXPIRED_OR_INVALID", "message": exc.message, "error_code": exc.code, "error_category": exc.category, "checked_at": datetime.now(timezone.utc).isoformat()
                }
                result["latency_ms"] = round((time.perf_counter() - t0) * 1000, 2)
                return result
            if not result["error"]:
                result["error"] = exc.message
                result["error_code"] = exc.code
                result["error_category"] = exc.category

        # 2. Probe live quote for NSE RELIANCE
        try:
            q = await self.get_quote("RELIANCE", "NSE", "CASH")
            result["entitlement_live_data"] = True
            result["connected"] = True
            msg = f"OK (NSE:RELIANCE LTP={q.ltp})"
            result["diagnostics"]["live_quote"] = msg
            result["service_results"]["live_quotes"] = {
                "ok": True, "status": "VERIFIED", "message": msg, "error_category": None, "checked_at": datetime.now(timezone.utc).isoformat()
            }
        except ProviderError as exc:
            result["diagnostics"]["live_quote"] = f"{exc.code}: {exc.message}"
            result["service_results"]["live_quotes"] = {
                "ok": False, "status": "ERROR", "message": exc.message, "error_code": exc.code, "error_category": exc.category, "checked_at": datetime.now(timezone.utc).isoformat()
            }
            if not result["error"]:
                result["error"] = exc.message
                result["error_code"] = exc.code
                result["error_category"] = exc.category

        # 3. Probe historical candles via current documented GET /v1/historical/candles
        try:
            now = datetime.now(timezone.utc)
            candles = await self.get_historical_candles(
                "RELIANCE",
                start_time=now - timedelta(days=5),
                end_time=now,
                candle_interval="1day",
                groww_symbol="NSE-RELIANCE",
            )
            result["entitlement_historical"] = True
            result["connected"] = True
            msg = f"OK ({len(candles)} daily candles returned via /v1/historical/candles for NSE-RELIANCE)"
            result["diagnostics"]["historical"] = msg
            result["service_results"]["historical_candles"] = {
                "ok": True, "status": "VERIFIED", "message": msg, "error_category": None, "checked_at": datetime.now(timezone.utc).isoformat()
            }
        except ProviderError as exc:
            result["diagnostics"]["historical"] = f"{exc.code}: {exc.message}"
            result["service_results"]["historical_candles"] = {
                "ok": False, "status": "ERROR", "message": exc.message, "error_code": exc.code, "error_category": exc.category, "checked_at": datetime.now(timezone.utc).isoformat()
            }
            if not result["error"]:
                result["error"] = exc.message
                result["error_code"] = exc.code
                result["error_category"] = exc.category

        # 4. Independently probe live LTP, live OHLC, positions & order history (read-only)
        try:
            ltp_map = await self.get_ltp_batch(["NSE_RELIANCE"], segment="CASH")
            result["service_results"]["live_ltp"] = {
                "ok": True, "status": "VERIFIED", "message": f"OK (LTP batch returned {len(ltp_map)} symbol)", "error_category": None, "checked_at": datetime.now(timezone.utc).isoformat()
            }
        except ProviderError as exc:
            result["service_results"]["live_ltp"] = {
                "ok": False, "status": "ERROR", "message": exc.message, "error_code": exc.code, "error_category": exc.category, "checked_at": datetime.now(timezone.utc).isoformat()
            }

        try:
            ohlc_map = await self.get_ohlc_batch(["NSE_RELIANCE"], segment="CASH")
            result["service_results"]["live_ohlc"] = {
                "ok": True, "status": "VERIFIED", "message": f"OK (OHLC batch returned {len(ohlc_map)} symbol)", "error_category": None, "checked_at": datetime.now(timezone.utc).isoformat()
            }
        except ProviderError as exc:
            result["service_results"]["live_ohlc"] = {
                "ok": False, "status": "ERROR", "message": exc.message, "error_code": exc.code, "error_category": exc.category, "checked_at": datetime.now(timezone.utc).isoformat()
            }

        try:
            orders = await self.get_order_list(segment="CASH", page=0, page_size=20)
            result["service_results"]["order_history_readonly"] = {
                "ok": True, "status": "VERIFIED", "message": f"OK ({len(orders)} daily orders read-only)", "error_category": None, "checked_at": datetime.now(timezone.utc).isoformat()
            }
        except ProviderError as exc:
            result["service_results"]["order_history_readonly"] = {
                "ok": False, "status": "ERROR", "message": exc.message, "error_code": exc.code, "error_category": exc.category, "checked_at": datetime.now(timezone.utc).isoformat()
            }

        result["token_banner"] = "TOKEN VALID" if result["connected"] else "TOKEN EXPIRED / INVALID"
        result["rate_limiter_stats"] = groww_rate_limiter.stats()

        if result["connected"]:
            result["service_results"]["authentication"] = {
                "ok": True, "status": "VERIFIED", "message": "Groww Bearer token accepted by official API.", "error_category": None, "checked_at": datetime.now(timezone.utc).isoformat()
            }
            # Clear top-level error only if all three probes succeeded; otherwise surface partial entitlement warning cleanly
            if result["entitlement_portfolio"] and result["entitlement_live_data"] and result["entitlement_historical"]:
                result["error"] = None
                result["error_code"] = None
                result["error_category"] = None
        else:
            result["service_results"]["authentication"] = {
                "ok": False,
                "status": "ERROR",
                "message": result["error"] or "Groww connection verification failed.",
                "error_code": result["error_code"],
                "error_category": result["error_category"],
                "checked_at": datetime.now(timezone.utc).isoformat(),
            }

        result["latency_ms"] = round((time.perf_counter() - t0) * 1000, 2)
        return result

    async def get_quote(
        self, trading_symbol: str, exchange: str = "NSE", segment: str = "CASH"
    ) -> NormalizedQuote:
        data = await self._request(
            "GET",
            "/v1/live-data/quote",
            params={
                "exchange": exchange.upper(),
                "segment": segment.upper(),
                "trading_symbol": trading_symbol.upper(),
            },
        )
        payload = data.get("payload", data)
        ohlc = payload.get("ohlc") or {}
        depth = payload.get("depth") or {}
        buy_depth = depth.get("buy") or []
        sell_depth = depth.get("sell") or []
        top_bid = buy_depth[0] if buy_depth and isinstance(buy_depth[0], dict) else {}
        top_ask = sell_depth[0] if sell_depth and isinstance(sell_depth[0], dict) else {}

        ltp = _to_decimal(payload.get("last_price") or payload.get("ltp"))
        if ltp is None:
            raise ProviderError(
                "INCOMPLETE_QUOTE",
                f"Groww quote for {exchange}:{trading_symbol} missing last_price.",
            )

        vol = _to_int(payload.get("volume"))
        avg_price = _to_decimal(payload.get("average_price"))
        traded_value = (
            (avg_price * Decimal(vol)) if (avg_price is not None and vol is not None) else None
        )

        buy_levels = [
            {"price": float(b["price"]), "quantity": int(b.get("quantity") or 0)}
            for b in buy_depth[:5]
            if isinstance(b, dict) and b.get("price") is not None
        ]
        sell_levels = [
            {"price": float(s["price"]), "quantity": int(s.get("quantity") or 0)}
            for s in sell_depth[:5]
            if isinstance(s, dict) and s.get("price") is not None
        ]
        depth_buy_qty_5 = sum(lv["quantity"] for lv in buy_levels) if buy_levels else None
        depth_sell_qty_5 = sum(lv["quantity"] for lv in sell_levels) if sell_levels else None

        return NormalizedQuote(
            trading_symbol=trading_symbol.upper(),
            exchange=exchange.upper(),
            segment=segment.upper(),
            ltp=ltp,
            open_price=_to_decimal(ohlc.get("open")),
            high_price=_to_decimal(ohlc.get("high")),
            low_price=_to_decimal(ohlc.get("low")),
            prev_close=_to_decimal(ohlc.get("close")),
            average_price=avg_price,
            change_abs=_to_decimal(payload.get("day_change")),
            change_pct=(
                float(payload["day_change_perc"])
                if payload.get("day_change_perc") is not None
                else None
            ),
            volume=vol,
            traded_value=traded_value,
            bid_price=_to_decimal(top_bid.get("price")),
            ask_price=_to_decimal(top_ask.get("price")),
            bid_qty=_to_int(top_bid.get("quantity")),
            ask_qty=_to_int(top_ask.get("quantity")),
            upper_circuit=_to_decimal(payload.get("upper_circuit_limit")),
            lower_circuit=_to_decimal(payload.get("lower_circuit_limit")),
            provider_timestamp=_parse_provider_ts(
                payload.get("last_trade_time") or payload.get("timestamp")
            ),
            received_at=datetime.now(timezone.utc),
            source="groww_rest_quote",
            data_classification="LIVE",
            quality_status="VALID",
            raw_metadata={
                "total_buy_quantity": payload.get("total_buy_quantity"),
                "total_sell_quantity": payload.get("total_sell_quantity"),
                "depth_buy_qty_5": depth_buy_qty_5,
                "depth_sell_qty_5": depth_sell_qty_5,
                "buy_levels": buy_levels,
                "sell_levels": sell_levels,
            },
        )

    async def get_ltp_batch(
        self, exchange_symbols: list[str], segment: str = "CASH"
    ) -> dict[str, Decimal]:
        """Batch LTP fetch strictly respecting Groww's 50-instrument limit per request."""
        results: dict[str, Decimal] = {}
        for i in range(0, len(exchange_symbols), MAX_LTP_BATCH_SIZE):
            chunk = exchange_symbols[i : i + MAX_LTP_BATCH_SIZE]
            if not chunk:
                continue
            data = await self._request(
                "GET",
                "/v1/live-data/ltp",
                params={
                    "segment": segment.upper(),
                    "exchange_symbols": ",".join(chunk),
                },
            )
            payload = data.get("payload", data)
            if isinstance(payload, dict):
                for sym, price in payload.items():
                    dec = _to_decimal(price)
                    if dec is not None:
                        results[sym] = dec
        return results

    async def get_ohlc_batch(
        self, exchange_symbols: list[str], segment: str = "CASH"
    ) -> dict[str, dict[str, Decimal | None]]:
        results: dict[str, dict[str, Decimal | None]] = {}
        for i in range(0, len(exchange_symbols), MAX_LTP_BATCH_SIZE):
            chunk = exchange_symbols[i : i + MAX_LTP_BATCH_SIZE]
            if not chunk:
                continue
            data = await self._request(
                "GET",
                "/v1/live-data/ohlc",
                params={
                    "segment": segment.upper(),
                    "exchange_symbols": ",".join(chunk),
                },
            )
            payload = data.get("payload", data)
            if isinstance(payload, dict):
                for sym, ohlc in payload.items():
                    if isinstance(ohlc, dict):
                        results[sym] = {
                            "open": _to_decimal(ohlc.get("open")),
                            "high": _to_decimal(ohlc.get("high")),
                            "low": _to_decimal(ohlc.get("low")),
                            "close": _to_decimal(ohlc.get("close")),
                        }
        return results

    async def get_historical_candles(
        self,
        trading_symbol: str,
        start_time: datetime,
        end_time: datetime,
        interval_in_minutes: int | None = 5,
        exchange: str = "NSE",
        segment: str = "CASH",
        *,
        groww_symbol: str | None = None,
        candle_interval: str | None = None,
    ) -> list[NormalizedCandle]:
        """Fetch historical OHLCV candles from current documented GET /v1/historical/candles endpoint.

        Automatically chunks date windows according to official Groww limits:
        - 1m, 2m, 3m, 5m: max 30 days/request
        - 10m, 15m, 30m: max 90 days/request
        - 1h, 4h, 1d, 1w, 1month: max 180 days/request
        Deduplicates and chronologically sorts all returned candles.
        """
        groww_iv, max_days, canonical_label = resolve_groww_interval(
            candle_interval=candle_interval,
            interval_in_minutes=interval_in_minutes,
        )
        exch_u = exchange.upper().strip()
        seg_u = segment.upper().strip()
        sym_u = trading_symbol.upper().strip()
        resolved_groww_sym = (groww_symbol or f"{exch_u}-{sym_u}").strip()

        chunks = build_groww_historical_chunks(start_time, end_time, max_days=max_days)
        dedup: dict[datetime, NormalizedCandle] = {}
        now_utc = datetime.now(timezone.utc)
        now_ist = now_utc.astimezone(IST)
        iv_minutes_map = {
            "1m": 1, "2m": 2, "3m": 3, "5m": 5, "10m": 10, "15m": 15, "30m": 30, "60m": 60, "240m": 240,
        }
        iv_mins = iv_minutes_map.get(canonical_label)
        is_intraday = iv_mins is not None

        raw_count = 0
        dropped_preopen_or_postclose = 0
        dropped_missing_ohlc = 0
        forming_bars_count = 0
        field_counts_seen: set[int] = set()

        for c_start, c_end in chunks:
            start_ist = c_start.astimezone(IST).strftime("%Y-%m-%d %H:%M:%S")
            end_ist = c_end.astimezone(IST).strftime("%Y-%m-%d %H:%M:%S")

            data = await self._request(
                "GET",
                "/v1/historical/candles",
                params={
                    "exchange": exch_u,
                    "segment": seg_u,
                    "groww_symbol": resolved_groww_sym,
                    "start_time": start_ist,
                    "end_time": end_ist,
                    "candle_interval": groww_iv,
                },
            )
            payload = data.get("payload", data)
            raw_candles = payload.get("candles") if isinstance(payload, dict) else []

            for row in raw_candles or []:
                if not isinstance(row, (list, tuple)) or len(row) < 5:
                    continue
                raw_count += 1
                field_counts_seen.add(len(row))
                ts = _parse_provider_ts(row[0])
                if ts is None:
                    dropped_missing_ohlc += 1
                    continue

                ts_ist = ts.astimezone(IST)
                # Strict NSE continuous session rule (Section 6): exclude pre-open (< 09:15 IST) & post-close (>= 15:30 IST)
                if is_intraday:
                    hhmm = (ts_ist.hour, ts_ist.minute)
                    if hhmm < (9, 15) or hhmm >= (15, 30):
                        dropped_preopen_or_postclose += 1
                        continue

                o, h, l, c = _to_decimal(row[1]), _to_decimal(row[2]), _to_decimal(row[3]), _to_decimal(row[4])
                vol = _to_int(row[5]) if len(row) > 5 else None
                if None in (o, h, l, c):
                    dropped_missing_ohlc += 1
                    continue
                assert o is not None and h is not None and l is not None and c is not None
                valid_ohlc = o > 0 and h > 0 and l > 0 and c > 0 and h >= max(o, c) and l <= min(o, c) and h >= l

                # Truthful bar-completion check: never label a currently forming bar as complete!
                if is_intraday and iv_mins is not None:
                    bar_end_utc = ts + timedelta(minutes=iv_mins)
                    bar_complete = bar_end_utc <= now_utc
                elif canonical_label == "1d":
                    bar_complete = (ts_ist.date() < now_ist.date()) or (
                        ts_ist.date() == now_ist.date() and (now_ist.hour, now_ist.minute) >= (15, 30)
                    )
                else:
                    bar_complete = ts_ist.date() < now_ist.date()

                if not bar_complete:
                    forming_bars_count += 1

                dedup[ts] = NormalizedCandle(
                    trading_symbol=sym_u,
                    exchange=exch_u,
                    interval=canonical_label,
                    timestamp=ts,
                    open=o,
                    high=h,
                    low=l,
                    close=c,
                    volume=vol,
                    volume_source="direct" if vol is not None else "unavailable",
                    is_complete=bar_complete,
                    source="groww_historical_candles",
                    data_classification="HISTORICAL",
                    quality_status="VALID" if valid_ohlc else "INVALID",
                )

        candles = sorted(dedup.values(), key=lambda x: x.timestamp)
        self.last_historical_audit = {
            "groww_symbol": resolved_groww_sym,
            "interval": canonical_label,
            "groww_interval": groww_iv,
            "chunks_fetched": len(chunks),
            "raw_count": raw_count,
            "kept_count": len(candles),
            "dropped_preopen_or_postclose": dropped_preopen_or_postclose,
            "dropped_missing_ohlc": dropped_missing_ohlc,
            "forming_bars_count": forming_bars_count,
            "field_counts_seen": sorted(field_counts_seen),
        }
        return candles

    async def get_holdings(self) -> list[dict[str, Any]]:
        data = await self._request("GET", "/v1/holdings/user")
        payload = data.get("payload", data)
        if not isinstance(payload, (dict, list)):
            raise ProviderError(
                "MALFORMED_HOLDINGS_RESPONSE",
                "Groww /v1/holdings/user returned a malformed payload.",
                http_status=502,
                category="PROVIDER_OUTAGE",
            )
        holdings = payload.get("holdings") if isinstance(payload, dict) else payload
        if not isinstance(holdings, list):
            raise ProviderError(
                "MALFORMED_HOLDINGS_RESPONSE",
                "Groww /v1/holdings/user payload missing 'holdings' list.",
                http_status=502,
                category="PROVIDER_OUTAGE",
            )
        return list(holdings)

    async def get_positions(self, segment: str = "CASH") -> list[dict[str, Any]]:
        data = await self._request(
            "GET", "/v1/positions/user", params={"segment": segment.upper()}
        )
        payload = data.get("payload", data)
        if not isinstance(payload, (dict, list)):
            raise ProviderError(
                "MALFORMED_POSITIONS_RESPONSE",
                "Groww /v1/positions/user returned a malformed non-JSON-object/list payload.",
                http_status=502,
                category="PROVIDER_OUTAGE",
            )
        positions = payload.get("positions") if isinstance(payload, dict) else payload
        if not isinstance(positions, list):
            raise ProviderError(
                "MALFORMED_POSITIONS_RESPONSE",
                "Groww /v1/positions/user payload missing 'positions' list.",
                http_status=502,
                category="PROVIDER_OUTAGE",
            )
        return list(positions)

    async def get_margins(self) -> dict[str, Any]:
        """Read-only fetch of user funds/margins via GET /v1/margins/detail/user."""
        data = await self._request("GET", "/v1/margins/detail/user")
        payload = data.get("payload", data)
        if not isinstance(payload, dict):
            raise ProviderError(
                "MALFORMED_MARGINS_RESPONSE",
                "Groww /v1/margins/detail/user returned a malformed payload.",
                http_status=502,
                category="PROVIDER_OUTAGE",
            )
        eq = payload.get("equity_margin_details") or {}
        return {
            "clear_cash": _to_decimal(payload.get("clear_cash")),
            "net_margin_used": _to_decimal(payload.get("net_margin_used")),
            "brokerage_and_charges": _to_decimal(payload.get("brokerage_and_charges")),
            "collateral_available": _to_decimal(payload.get("collateral_available")),
            "cnc_balance_available": _to_decimal(eq.get("cnc_balance_available")),
            "mis_balance_available": _to_decimal(eq.get("mis_balance_available")),
            "cnc_margin_used": _to_decimal(eq.get("cnc_margin_used")),
            "mis_margin_used": _to_decimal(eq.get("mis_margin_used")),
            "raw_payload": payload,
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
        }

    async def get_order_list(
        self, segment: str = "CASH", page: int = 0, page_size: int = 100
    ) -> list[dict[str, Any]]:
        """Read-only fetch of today's Groww orders via GET /v1/order/list."""
        data = await self._request(
            "GET",
            "/v1/order/list",
            params={"segment": segment.upper(), "page": page, "page_size": page_size},
        )
        payload = data.get("payload", data)
        if isinstance(payload, dict):
            orders = payload.get("order_list") or payload.get("orders") or []
            return list(orders) if isinstance(orders, list) else []
        return list(payload) if isinstance(payload, list) else []

    async def get_order_trades(
        self, groww_order_id: str, segment: str = "CASH"
    ) -> list[dict[str, Any]]:
        """Read-only fetch of individual fill records for a Groww order ID."""
        oid = str(groww_order_id).strip()
        if not oid:
            return []
        data = await self._request(
            "GET",
            f"/v1/order/trades/{oid}",
            params={"segment": segment.upper()},
        )
        payload = data.get("payload", data)
        if isinstance(payload, dict):
            trades = payload.get("trade_list") or payload.get("trades") or []
            return list(trades) if isinstance(trades, list) else []
        return list(payload) if isinstance(payload, list) else []

    async def download_instrument_csv(self) -> str:
        url = get_settings().groww_instruments_csv_url
        try:
            async with httpx.AsyncClient(timeout=45.0) as client:
                resp = await client.get(url)
                resp.raise_for_status()
                return resp.text
        except httpx.TimeoutException as exc:
            raise ProviderError(
                "INSTRUMENT_DOWNLOAD_FAILED",
                f"Timed out downloading official Groww instrument CSV from {url}: {exc}",
                http_status=504,
                category="PROVIDER_OUTAGE",
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(
                "INSTRUMENT_DOWNLOAD_FAILED",
                f"Failed to download Groww official instrument CSV from {url}: {exc}",
                http_status=502,
                category="PROVIDER_OUTAGE",
            ) from exc

    # Explicitly hard-block any accidental live order execution attempt (Spec §53)
    async def place_order(self, *args: Any, **kwargs: Any) -> None:
        raise LiveExecutionProhibitedError()

    async def modify_order(self, *args: Any, **kwargs: Any) -> None:
        raise LiveExecutionProhibitedError()

    async def cancel_order(self, *args: Any, **kwargs: Any) -> None:
        raise LiveExecutionProhibitedError()
