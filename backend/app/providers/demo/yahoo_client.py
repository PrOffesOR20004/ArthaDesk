"""Independent Demo Market Data Provider (Yahoo Finance Chart API v8 — NSE/BSE Delayed Feed).

Strictly separated from GrowwProvider:
- Never overwrites or mixes with official Groww observations, candles, or portfolio records.
- Always tags observations with `source="yahoo_finance_demo_quote"` / `"yahoo_finance_demo_candle"`,
  `data_classification="DELAYED"`, and explicit 15-minute NSE/BSE delay disclosure.
- Never labels delayed data as LIVE and never permits live actionable trade signals.
- Respects rate limits with polite pacing and handles HTTP 429 / network failures cleanly.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from app.config import IST
from app.providers.base import NormalizedCandle, NormalizedQuote, ProviderError
from app.quant.data_quality import get_market_phase

logger = logging.getLogger(__name__)

# Official Yahoo Finance published exchange delay table (help.yahoo.com/kb/SLN2310.html):
# - India | Bombay Stock Exchange (.BO): 15 min delay (ICE Data Services)
# - India | National Stock Exchange of India (.NS): Real-time (ICE Data Services)
# Note: Yahoo's /v8/finance/chart JSON omits `exchangeDataDelayedBy` (`null`), AND ArthaDesk uses
# periodic HTTP polling (30/60/120s), NOT a live tick-by-tick exchange WebSocket stream.
YAHOO_EXCHANGE_DELAY_TABLE: dict[str, dict[str, Any]] = {
    "BSE": {
        "documented_delay_minutes": 15,
        "documented_status": "DELAYED_15M",
        "vendor": "ICE Data Services (Yahoo Finance SLN2310)",
        "note": "Yahoo Finance SLN2310 documents BSE (.BO) quotes as 15 minutes delayed.",
    },
    "NSE": {
        "documented_delay_minutes": 0,
        "documented_status": "REALTIME_DOCUMENTED_HTTP_POLLED",
        "vendor": "ICE Data Services (Yahoo Finance SLN2310)",
        "note": (
            "Yahoo Finance SLN2310 lists NSE (.NS) as Real-time (ICE Data Services), but /v8/finance/chart "
            "omits exchangeDataDelayedBy and ArthaDesk uses periodic HTTP polling (not tick-by-tick WebSocket). "
            "Live timeliness is verified per response timestamp during open market hours; off-hours is UNKNOWN."
        ),
    },
}


def classify_yahoo_timeliness(
    *,
    exchange: str,
    is_index: bool,
    meta: dict[str, Any],
    provider_ts: datetime | None,
    retrieval_ts: datetime,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Determine honest LIVE / DELAYED / UNKNOWN timeliness per exchange & actual response timestamp."""
    exch = (exchange or "NSE").upper()
    doc = YAHOO_EXCHANGE_DELAY_TABLE.get(exch, YAHOO_EXCHANGE_DELAY_TABLE["NSE"])
    reported_delay = meta.get("exchangeDataDelayedBy")
    phase = get_market_phase(now or retrieval_ts)

    observed_lag_sec: int | None = None
    if provider_ts is not None:
        pts = provider_ts.replace(tzinfo=timezone.utc) if provider_ts.tzinfo is None else provider_ts.astimezone(timezone.utc)
        rts = retrieval_ts.replace(tzinfo=timezone.utc) if retrieval_ts.tzinfo is None else retrieval_ts.astimezone(timezone.utc)
        observed_lag_sec = max(0, int((rts - pts).total_seconds()))

    # 1. Explicit provider-reported delay in meta takes precedence
    if isinstance(reported_delay, (int, float)) and reported_delay > 0:
        return {
            "data_classification": "DELAYED",
            "delay_minutes": int(reported_delay),
            "documented_delay_minutes": doc["documented_delay_minutes"],
            "documented_delay_status": doc["documented_status"],
            "observed_lag_seconds": observed_lag_sec,
            "is_tick_by_tick": False,
            "disclosure": f"Provider reported {int(reported_delay)}m delay ({doc['vendor']}). DEMO HTTP polling only.",
        }

    # 2. BSE (.BO / ^BSESN) is documented as 15 min delayed by Yahoo SLN2310
    if exch == "BSE":
        return {
            "data_classification": "DELAYED",
            "delay_minutes": 15,
            "documented_delay_minutes": 15,
            "documented_delay_status": "DELAYED_15M",
            "observed_lag_seconds": observed_lag_sec,
            "is_tick_by_tick": False,
            "disclosure": doc["note"],
        }

    # 3. NSE (.NS) and Indian indices: verify actual lag during open market hours; UNKNOWN off-hours
    if phase["is_open"] and observed_lag_sec is not None:
        if observed_lag_sec <= 120:
            return {
                "data_classification": "LIVE",
                "delay_minutes": 0,
                "documented_delay_minutes": 0 if not is_index else None,
                "documented_delay_status": "REALTIME_DOCUMENTED_HTTP_POLLED" if not is_index else "INDEX_TIMELINESS_MEASURED",
                "observed_lag_seconds": observed_lag_sec,
                "is_tick_by_tick": False,
                "disclosure": (
                    f"NSE observation lag measured at {observed_lag_sec}s during open session "
                    f"(Yahoo SLN2310 NSE real-time via periodic HTTP polling — NOT a live tick-by-tick WebSocket; DEMO mode, live orders blocked)."
                ),
            }
        measured_min = max(1, round(observed_lag_sec / 60))
        return {
            "data_classification": "DELAYED",
            "delay_minutes": measured_min,
            "documented_delay_minutes": 0 if not is_index else None,
            "documented_delay_status": "MEASURED_DELAYED_IN_SESSION",
            "observed_lag_seconds": observed_lag_sec,
            "is_tick_by_tick": False,
            "disclosure": (
                f"Observed timestamp lag is ~{measured_min}m ({observed_lag_sec}s) during open session. "
                "Classified DELAYED; DEMO evaluation only."
            ),
        }

    # Outside open market hours: cannot verify live intraday lag for NSE/indices when exchangeDataDelayedBy is null
    return {
        "data_classification": "UNKNOWN",
        "delay_minutes": None,
        "documented_delay_minutes": 0 if (exch == "NSE" and not is_index) else None,
        "documented_delay_status": "REALTIME_DOCUMENTED_UNVERIFIED_OFF_HOURS" if (exch == "NSE" and not is_index) else "UNSPECIFIED_BY_CHART_META",
        "observed_lag_seconds": observed_lag_sec,
        "is_tick_by_tick": False,
        "disclosure": (
            "Exchange is closed (live lag cannot be measured) and Yahoo /v8/finance/chart omits exchangeDataDelayedBy. "
            "Yahoo SLN2310 lists NSE (.NS) as Real-time (ICE Data Services) and BSE (.BO) as 15m delayed; ArthaDesk polls via HTTP (not tick-by-tick)."
        ),
    }

YAHOO_CHART_BASE_URL = "https://query1.finance.yahoo.com/v8/finance/chart"
DEFAULT_DEMO_WATCHLIST = [
    "RELIANCE",
    "TCS",
    "HDFCBANK",
    "INFY",
    "ICICIBANK",
    "SBIN",
    "ITC",
    "BHARTIARTL",
    "LT",
    "AXISBANK",
]

# Official NSE/BSE index symbol mapping to Yahoo Finance tickers
YAHOO_INDEX_TICKER_MAP: dict[tuple[str, str], str] = {
    ("NSE", "NIFTY"): "^NSEI",
    ("NSE", "BANKNIFTY"): "^NSEBANK",
    ("NSE", "FINNIFTY"): "^CNXFIN",
    ("NSE", "MIDCPNIFTY"): "^NSEMDCP50",
    ("BSE", "SENSEX"): "^BSESN",
}

INTERVAL_TO_YAHOO: dict[str, tuple[str, str, int]] = {
    # interval_label -> (yahoo_interval, default_range, minutes)
    "1m": ("1m", "5d", 1),
    "5m": ("5m", "5d", 5),
    "15m": ("15m", "1mo", 15),
    "1d": ("1d", "3mo", 1440),
}


def map_to_yahoo_ticker(trading_symbol: str, exchange: str = "NSE", is_index: bool = False) -> str:
    sym = trading_symbol.strip().upper()
    exch = exchange.strip().upper()
    if is_index or (exch, sym) in YAHOO_INDEX_TICKER_MAP:
        mapped = YAHOO_INDEX_TICKER_MAP.get((exch, sym))
        if mapped:
            return mapped
    if sym.startswith("^") or sym.endswith(".NS") or sym.endswith(".BO"):
        return sym
    suffix = ".BO" if exch == "BSE" else ".NS"
    return f"{sym}{suffix}"


def _dec(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    try:
        d = Decimal(str(round(float(val), 4)))
        return d
    except (InvalidOperation, ValueError, TypeError):
        return None


@dataclass
class DemoCandleValidationReport:
    symbol: str
    exchange: str
    yahoo_ticker: str
    interval: str
    raw_bars: int = 0
    valid_bars: int = 0
    dropped_null_ohlc: int = 0
    dropped_non_positive: int = 0
    dropped_invalid_ohlc: int = 0
    dropped_duplicates: int = 0
    dropped_post_close_settlement: int = 0
    zero_volume_bars: int = 0
    gap_count: int = 0
    chronological_ok: bool = True
    first_bar_ist: str | None = None
    last_bar_ist: str | None = None
    exchange_timezone: str | None = None
    currency: str | None = None
    delay_minutes: int | None = None
    data_classification: str = "UNKNOWN"
    documented_delay_status: str = "UNKNOWN"
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "exchange": self.exchange,
            "yahoo_ticker": self.yahoo_ticker,
            "interval": self.interval,
            "raw_bars": self.raw_bars,
            "valid_bars": self.valid_bars,
            "dropped_null_ohlc": self.dropped_null_ohlc,
            "dropped_non_positive": self.dropped_non_positive,
            "dropped_invalid_ohlc": self.dropped_invalid_ohlc,
            "dropped_duplicates": self.dropped_duplicates,
            "dropped_post_close_settlement": self.dropped_post_close_settlement,
            "zero_volume_bars": self.zero_volume_bars,
            "gap_count": self.gap_count,
            "chronological_ok": self.chronological_ok,
            "first_bar_ist": self.first_bar_ist,
            "last_bar_ist": self.last_bar_ist,
            "exchange_timezone": self.exchange_timezone,
            "currency": self.currency,
            "delay_minutes": self.delay_minutes,
            "data_classification": self.data_classification,
            "documented_delay_status": self.documented_delay_status,
            "warnings": self.warnings,
        }


class DemoMarketDataProvider:
    """External free NSE/BSE demo market-data provider backed by Yahoo Finance Chart API v8 (HTTP polled)."""

    PROVIDER_NAME = "Yahoo Finance (NSE/BSE Demo Feed)"
    DELAY_MINUTES: int | None = None  # Per-exchange: BSE .BO = 15m (SLN2310); NSE .NS = real-time documented, HTTP-polled & lag-checked
    DEFAULT_HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ArthaDesk-Demo/0.3",
        "Accept": "application/json",
    }

    def __init__(self, timeout_seconds: float = 15.0, pace_seconds: float = 0.15) -> None:
        self.timeout_seconds = timeout_seconds
        self.pace_seconds = pace_seconds

    async def _fetch_chart_json(
        self, yahoo_ticker: str, yahoo_interval: str, yahoo_range: str
    ) -> dict[str, Any]:
        url = f"{YAHOO_CHART_BASE_URL}/{yahoo_ticker}"
        params = {"interval": yahoo_interval, "range": yahoo_range, "includePrePost": "false"}
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds, headers=self.DEFAULT_HEADERS
            ) as client:
                resp = await client.get(url, params=params)
        except httpx.TimeoutException as exc:
            raise ProviderError(
                "DEMO_PROVIDER_TIMEOUT",
                f"Demo provider (Yahoo Finance) timed out fetching {yahoo_ticker}: {exc}",
                http_status=504,
                category="PROVIDER_OUTAGE",
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(
                "DEMO_PROVIDER_NETWORK_ERROR",
                f"Unable to reach demo provider (Yahoo Finance) for {yahoo_ticker}: {exc}",
                http_status=502,
                category="PROVIDER_OUTAGE",
            ) from exc

        if resp.status_code == 429:
            retry_after = resp.headers.get("Retry-After")
            suffix = f" (Retry-After: {retry_after}s)" if retry_after else ""
            raise ProviderError(
                "RATE_LIMIT_EXCEEDED",
                f"Demo provider (Yahoo Finance) rate limit reached (429) for {yahoo_ticker}{suffix}. Pause before retrying.",
                http_status=429,
                category="RATE_LIMITED",
            )
        if resp.status_code == 404:
            raise ProviderError(
                "DEMO_SYMBOL_NOT_FOUND",
                f"Demo provider (Yahoo Finance) has no chart data for ticker {yahoo_ticker} (404).",
                http_status=404,
                category="GROWW_API_REJECTED",
            )
        if resp.status_code >= 500:
            raise ProviderError(
                "DEMO_PROVIDER_OUTAGE",
                f"Demo provider (Yahoo Finance) returned server error {resp.status_code} for {yahoo_ticker}.",
                http_status=resp.status_code,
                category="PROVIDER_OUTAGE",
            )
        if resp.status_code >= 400:
            raise ProviderError(
                "DEMO_PROVIDER_REJECTED",
                f"Demo provider (Yahoo Finance) rejected request ({resp.status_code}) for {yahoo_ticker}.",
                http_status=resp.status_code,
                category="GROWW_API_REJECTED",
            )

        try:
            payload = resp.json()
        except ValueError as exc:
            raise ProviderError(
                "DEMO_INVALID_JSON",
                f"Demo provider returned non-JSON payload for {yahoo_ticker}.",
                http_status=502,
                category="PROVIDER_OUTAGE",
            ) from exc

        chart = payload.get("chart") or {}
        if chart.get("error"):
            err = chart["error"]
            raise ProviderError(
                str(err.get("code") or "DEMO_CHART_ERROR"),
                f"Demo provider chart error for {yahoo_ticker}: {err.get('description') or err}",
                http_status=400,
                category="GROWW_API_REJECTED",
            )
        results = chart.get("result") or []
        if not results:
            raise ProviderError(
                "DEMO_EMPTY_RESULT",
                f"Demo provider returned empty result set for {yahoo_ticker}.",
                http_status=404,
                category="GROWW_API_REJECTED",
            )
        return results[0]

    def parse_chart_payload(
        self,
        result: dict[str, Any],
        trading_symbol: str,
        exchange: str = "NSE",
        interval: str = "5m",
        is_index: bool = False,
    ) -> tuple[NormalizedQuote, list[NormalizedCandle], DemoCandleValidationReport]:
        """Parse and strictly validate Yahoo Finance chart JSON into NormalizedQuote + NormalizedCandles."""
        sym = trading_symbol.strip().upper()
        exch = exchange.strip().upper()
        meta = result.get("meta") or {}
        yahoo_ticker = str(meta.get("symbol") or map_to_yahoo_ticker(sym, exch, is_index=is_index))
        received_at = datetime.now(timezone.utc)

        _, _, interval_minutes = INTERVAL_TO_YAHOO.get(interval, ("5m", "5d", 5))
        report = DemoCandleValidationReport(
            symbol=sym,
            exchange=exch,
            yahoo_ticker=yahoo_ticker,
            interval=interval,
            exchange_timezone=meta.get("exchangeTimezoneName"),
            currency=meta.get("currency"),
            delay_minutes=self.DELAY_MINUTES,
        )

        timestamps = result.get("timestamp") or []
        indicators = (result.get("indicators") or {}).get("quote") or [{}]
        quote_block = indicators[0] if indicators else {}
        opens = quote_block.get("open") or []
        highs = quote_block.get("high") or []
        lows = quote_block.get("low") or []
        closes = quote_block.get("close") or []
        volumes = quote_block.get("volume") or []

        report.raw_bars = len(timestamps)
        seen_ts: set[int] = set()
        raw_candles: list[NormalizedCandle] = []

        for idx, raw_t in enumerate(timestamps):
            if raw_t is None:
                continue
            ts_int = int(raw_t)
            if ts_int in seen_ts:
                report.dropped_duplicates += 1
                continue
            seen_ts.add(ts_int)

            o_raw = opens[idx] if idx < len(opens) else None
            h_raw = highs[idx] if idx < len(highs) else None
            l_raw = lows[idx] if idx < len(lows) else None
            c_raw = closes[idx] if idx < len(closes) else None
            v_raw = volumes[idx] if idx < len(volumes) else None

            if None in (o_raw, h_raw, l_raw, c_raw):
                report.dropped_null_ohlc += 1
                continue

            o, h, l, c = _dec(o_raw), _dec(h_raw), _dec(l_raw), _dec(c_raw)
            if None in (o, h, l, c):
                report.dropped_null_ohlc += 1
                continue
            assert o is not None and h is not None and l is not None and c is not None

            if min(o, h, l, c) <= Decimal("0"):
                report.dropped_non_positive += 1
                continue

            # Strict OHLC geometry invariant: High >= max(O, C), Low <= min(O, C), High >= Low
            tol = Decimal("0.01")
            if h < l or h + tol < max(o, c) or l - tol > min(o, c):
                report.dropped_invalid_ohlc += 1
                continue

            # Clamp tiny 1-paise float rounding drift if within tolerance
            if h < max(o, c):
                h = max(o, c)
            if l > min(o, c):
                l = min(o, c)

            ts_utc = datetime.fromtimestamp(ts_int, tz=timezone.utc)
            ts_ist = ts_utc.astimezone(IST)
            vol = int(v_raw) if (v_raw is not None and v_raw >= 0) else None

            # Yahoo emits a synthetic zero-volume post-close settlement bar at 15:30:00 IST on intraday feeds
            if interval_minutes < 1440 and ts_ist.hour == 15 and ts_ist.minute == 30 and (vol is None or vol == 0):
                report.dropped_post_close_settlement += 1
                continue

            if vol is None or vol == 0:
                report.zero_volume_bars += 1

            vol_source = "direct" if (vol is not None and (vol > 0 or is_index)) else "unavailable"
            raw_candles.append(
                NormalizedCandle(
                    trading_symbol=sym,
                    exchange=exch,
                    interval=interval,
                    timestamp=ts_utc,
                    open=o,
                    high=h,
                    low=l,
                    close=c,
                    volume=vol if vol_source == "direct" else None,
                    volume_source=vol_source,
                    is_complete=True,
                    source="yahoo_finance_demo_candle",
                    data_classification="DELAYED",
                    quality_status="VALID",
                )
            )

        # Sort chronologically and detect intraday gaps within the same session
        raw_candles.sort(key=lambda bar: bar.timestamp)
        for i in range(1, len(raw_candles)):
            prev_ist = raw_candles[i - 1].timestamp.astimezone(IST)
            curr_ist = raw_candles[i].timestamp.astimezone(IST)
            if curr_ist.date() == prev_ist.date() and interval_minutes < 1440:
                delta_min = (curr_ist - prev_ist).total_seconds() / 60.0
                if delta_min > interval_minutes * 1.5:
                    report.gap_count += 1

        report.valid_bars = len(raw_candles)
        report.chronological_ok = all(
            raw_candles[i].timestamp > raw_candles[i - 1].timestamp for i in range(1, len(raw_candles))
        )
        if raw_candles:
            report.first_bar_ist = raw_candles[0].timestamp.astimezone(IST).isoformat()
            report.last_bar_ist = raw_candles[-1].timestamp.astimezone(IST).isoformat()
        if report.zero_volume_bars > 0 and not is_index:
            report.warnings.append(
                f"{report.zero_volume_bars} bars had zero/missing volume and were tagged volume_source='unavailable'."
            )
        if report.gap_count > 0:
            report.warnings.append(f"Detected {report.gap_count} intraday timestamp gap(s).")

        # Build NormalizedQuote from verified meta + latest session candle
        ltp = _dec(meta.get("regularMarketPrice")) or (raw_candles[-1].close if raw_candles else None)
        if ltp is None or ltp <= Decimal("0"):
            raise ProviderError(
                "DEMO_INCOMPLETE_QUOTE",
                f"Demo provider quote for {exch}:{sym} missing valid positive price.",
                http_status=502,
                category="PROVIDER_OUTAGE",
            )

        # Use true `previousClose` (NOT `chartPreviousClose` which is the start of the multi-day range!)
        prev_close = _dec(meta.get("previousClose"))
        if prev_close is None and len(raw_candles) >= 2:
            # Derive prior session close from candles belonging to previous date
            latest_date = raw_candles[-1].timestamp.astimezone(IST).date()
            prior_bars = [b for b in raw_candles if b.timestamp.astimezone(IST).date() < latest_date]
            if prior_bars:
                prev_close = prior_bars[-1].close
        if prev_close is None:
            prev_close = _dec(meta.get("chartPreviousClose"))

        change_abs = (ltp - prev_close) if prev_close is not None else None
        change_pct = (
            round(float((ltp - prev_close) / prev_close * Decimal("100")), 2)
            if (prev_close is not None and prev_close > 0)
            else None
        )

        # Compute today's open/high/low from latest session candles or meta
        day_open = None
        if raw_candles:
            latest_date = raw_candles[-1].timestamp.astimezone(IST).date()
            today_bars = [b for b in raw_candles if b.timestamp.astimezone(IST).date() == latest_date]
            if today_bars:
                day_open = today_bars[0].open
        day_high = _dec(meta.get("regularMarketDayHigh"))
        day_low = _dec(meta.get("regularMarketDayLow"))
        reg_vol = meta.get("regularMarketVolume")
        volume = int(reg_vol) if (reg_vol is not None and reg_vol >= 0) else None
        traded_value = (ltp * Decimal(volume)) if (volume is not None and volume > 0) else None

        reg_time = meta.get("regularMarketTime")
        provider_ts = (
            datetime.fromtimestamp(int(reg_time), tz=timezone.utc)
            if reg_time
            else (raw_candles[-1].timestamp if raw_candles else received_at)
        )

        timeliness = classify_yahoo_timeliness(
            exchange=exch,
            is_index=is_index,
            meta=meta,
            provider_ts=provider_ts,
            retrieval_ts=received_at,
        )
        data_cls = timeliness["data_classification"]  # LIVE | DELAYED | UNKNOWN
        report.delay_minutes = timeliness["delay_minutes"]
        report.data_classification = data_cls
        report.documented_delay_status = timeliness["documented_delay_status"]
        for bar in raw_candles:
            bar.data_classification = data_cls

        quote = NormalizedQuote(
            trading_symbol=sym,
            exchange=exch,
            segment="CASH",
            ltp=ltp,
            open_price=day_open,
            high_price=day_high,
            low_price=day_low,
            prev_close=prev_close,
            average_price=ltp,
            change_abs=change_abs,
            change_pct=change_pct,
            volume=volume,
            traded_value=traded_value,
            provider_timestamp=provider_ts,
            received_at=received_at,
            source="yahoo_finance_demo_quote",
            data_classification=data_cls,
            quality_status="VALID",
            raw_metadata={
                "data_mode": "DEMO_FEED",
                "provider_label": "DEMO",
                "provider_name": self.PROVIDER_NAME,
                "yahoo_ticker": yahoo_ticker,
                "exchange_name": meta.get("exchangeName"),
                "full_exchange_name": meta.get("fullExchangeName"),
                "exchange_data_delayed_by": meta.get("exchangeDataDelayedBy"),
                "exchange_timezone": meta.get("exchangeTimezoneName") or "Asia/Kolkata",
                "currency": meta.get("currency") or "INR",
                "interval": interval,
                "delay_minutes": timeliness["delay_minutes"],
                "documented_delay_minutes": timeliness["documented_delay_minutes"],
                "documented_delay_status": timeliness["documented_delay_status"],
                "observed_lag_seconds": timeliness["observed_lag_seconds"],
                "is_tick_by_tick": False,
                "delay_disclosure": timeliness["disclosure"],
                "is_live_actionable": False,
            },
        )
        return quote, raw_candles, report

    async def fetch_symbol_data(
        self,
        trading_symbol: str,
        exchange: str = "NSE",
        interval: str = "5m",
        range_override: str | None = None,
        is_index: bool = False,
    ) -> tuple[NormalizedQuote, list[NormalizedCandle], DemoCandleValidationReport]:
        if interval not in INTERVAL_TO_YAHOO:
            raise ProviderError(
                "UNSUPPORTED_INTERVAL",
                f"Interval '{interval}' unsupported by DemoMarketDataProvider. Supported: {list(INTERVAL_TO_YAHOO.keys())}",
                http_status=400,
                category="GROWW_API_REJECTED",
            )
        y_iv, default_range, _ = INTERVAL_TO_YAHOO[interval]
        y_range = range_override or default_range
        ticker = map_to_yahoo_ticker(trading_symbol, exchange, is_index=is_index)
        result = await self._fetch_chart_json(ticker, y_iv, y_range)
        if self.pace_seconds > 0:
            await asyncio.sleep(self.pace_seconds)
        return self.parse_chart_payload(
            result, trading_symbol=trading_symbol, exchange=exchange, interval=interval, is_index=is_index
        )
