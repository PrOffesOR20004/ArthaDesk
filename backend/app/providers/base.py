"""Provider interfaces isolating broker/market-data integrations from quant & UI layers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any


class ProviderError(Exception):
    """Base error for market-data or broker adapter failures with explicit category classification."""

    def __init__(
        self,
        code: str,
        message: str,
        http_status: int | None = None,
        category: str | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status
        self.category = category or self._infer_category(code, http_status)

    @staticmethod
    def _infer_category(code: str, http_status: int | None) -> str:
        c = (code or "").upper()
        if c == "CREDENTIALS_MISSING":
            return "CREDENTIALS_MISSING"
        if c in ("TOKEN_EXPIRED_OR_INVALID", "INVALID_TOTP_SECRET") or http_status == 401:
            return "INVALID_OR_EXPIRED_TOKEN"
        if c in ("ENTITLEMENT_MISSING", "LIVE_EXECUTION_PROHIBITED") or http_status == 403:
            return "MISSING_ENTITLEMENT"
        if c == "RATE_LIMIT_EXCEEDED" or http_status == 429:
            return "RATE_LIMITED"
        if c in ("PROVIDER_OUTAGE", "PROVIDER_TIMEOUT", "NETWORK_ERROR", "INSTRUMENT_DOWNLOAD_FAILED") or (
            http_status is not None and http_status >= 500
        ):
            return "PROVIDER_OUTAGE"
        return "GROWW_API_REJECTED"

    def to_dict(self) -> dict[str, Any]:
        return {
            "detail": self.message,
            "error_code": self.code,
            "error_category": self.category,
            "http_status": self.http_status,
        }


class LiveExecutionProhibitedError(ProviderError):
    """Raised if any caller attempts live order placement in read-only mode."""

    def __init__(self, message: str | None = None) -> None:
        super().__init__(
            code="LIVE_EXECUTION_PROHIBITED",
            message=message or "Live order placement, modification, and cancellation are strictly prohibited in this release (Spec §53).",
            http_status=403,
        )


@dataclass
class NormalizedQuote:
    trading_symbol: str
    exchange: str
    segment: str
    ltp: Decimal
    open_price: Decimal | None = None
    high_price: Decimal | None = None
    low_price: Decimal | None = None
    prev_close: Decimal | None = None
    average_price: Decimal | None = None
    change_abs: Decimal | None = None
    change_pct: float | None = None
    volume: int | None = None
    traded_value: Decimal | None = None
    bid_price: Decimal | None = None
    ask_price: Decimal | None = None
    bid_qty: int | None = None
    ask_qty: int | None = None
    upper_circuit: Decimal | None = None
    lower_circuit: Decimal | None = None
    provider_timestamp: datetime | None = None
    received_at: datetime | None = None
    source: str = "groww_rest_quote"
    data_classification: str = "LIVE"
    quality_status: str = "VALID"
    raw_metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class NormalizedCandle:
    trading_symbol: str
    exchange: str
    interval: str
    timestamp: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int | None
    volume_source: str = "direct"
    is_complete: bool = True
    source: str = "groww_historical_range"
    data_classification: str = "HISTORICAL"
    quality_status: str = "VALID"


class MarketDataProvider(ABC):
    """Abstract contract for market data and read-only portfolio access."""

    @abstractmethod
    async def check_connection(self) -> dict[str, Any]:
        ...

    @abstractmethod
    async def get_quote(
        self, trading_symbol: str, exchange: str = "NSE", segment: str = "CASH"
    ) -> NormalizedQuote:
        ...

    @abstractmethod
    async def get_ltp_batch(
        self, exchange_symbols: list[str], segment: str = "CASH"
    ) -> dict[str, Decimal]:
        ...

    @abstractmethod
    async def get_historical_candles(
        self,
        trading_symbol: str,
        start_time: datetime,
        end_time: datetime,
        interval_in_minutes: int = 5,
        exchange: str = "NSE",
        segment: str = "CASH",
    ) -> list[NormalizedCandle]:
        ...

    @abstractmethod
    async def get_holdings(self) -> list[dict[str, Any]]:
        ...

    @abstractmethod
    async def get_positions(self, segment: str = "CASH") -> list[dict[str, Any]]:
        ...
