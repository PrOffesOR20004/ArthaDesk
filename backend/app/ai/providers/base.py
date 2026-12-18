"""AI Model Provider Base Interface & Data Contracts (Section 10)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ProviderHealth:
    provider_id: str  # anthropic | fcc | ollama | deterministic
    display_name: str
    configured: bool
    available: bool
    connection_status: str  # CONNECTED | NOT_CONFIGURED | UNREACHABLE | ERROR
    active_model: str | None = None
    available_models: list[str] = field(default_factory=list)
    base_url: str | None = None
    supports_tools: bool = False
    supports_streaming: bool = False
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "display_name": self.display_name,
            "configured": self.configured,
            "available": self.available,
            "connection_status": self.connection_status,
            "active_model": self.active_model,
            "available_models": self.available_models,
            "base_url": self.base_url,
            "supports_tools": self.supports_tools,
            "supports_streaming": self.supports_streaming,
            "detail": self.detail,
        }


@dataclass
class AIProviderResult:
    ok: bool
    content: str
    provider_id: str
    provider_display: str
    model: str
    mode: str  # LIVE_LLM | LOCAL_LLM | DETERMINISTIC_GROUNDED | ERROR
    latency_ms: float = 0.0
    input_tokens: int | None = None
    output_tokens: int | None = None
    estimated_cost_usd: float | None = None
    refusal: bool = False
    error: str | None = None

    def to_usage_dict(self) -> dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "provider_display": self.provider_display,
            "model": self.model,
            "mode": self.mode,
            "latency_ms": round(self.latency_ms, 1),
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "estimated_cost_usd": self.estimated_cost_usd,
        }
