"""Standard structured strategy result contract (Spec §24)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

ALLOWED_STATES = {
    "WATCH",
    "DEVELOPING",
    "PENDING",
    "POTENTIAL BUY",
    "POTENTIAL SELL",
    "CONFIRMED BY RULES",
    "INVALIDATED",
    "NO TRADE",
}


@dataclass
class StrategyResult:
    instrument: str
    exchange: str
    strategy_code: str
    strategy_version: str
    direction: str  # BUY / SELL / NEUTRAL
    state: str      # Must be in ALLOWED_STATES
    timeframe: str
    signal_timestamp: str | None
    entry_reference: float | None = None
    stop_loss: float | None = None
    stop_method: str | None = None
    target_1: float | None = None
    target_2: float | None = None
    confirmations_passed: list[str] = field(default_factory=list)
    confirmations_failed: list[str] = field(default_factory=list)
    confirmations_pending: list[str] = field(default_factory=list)
    regime: str = "UNCERTAIN"
    supporting_evidence: list[str] = field(default_factory=list)
    contradictory_evidence: list[str] = field(default_factory=list)
    data_source: str = "unknown"
    data_freshness: str = "UNKNOWN"
    invalidation_reason: str | None = None
    status_banner: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.state not in ALLOWED_STATES:
            raise ValueError(f"Invalid strategy state '{self.state}'; allowed: {ALLOWED_STATES}")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
