"""AI Model Provider Base Interface & Data Contracts (ArthaDesk v0.7.4.1 — FCC-First)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ProviderHealth:
    provider_id: str  # fcc | ollama | anthropic | deterministic
    display_name: str
    configured: bool
    available: bool
    connection_status: str  # CONNECTED | NOT_CONFIGURED | UNREACHABLE | AUTH_FAILED | ERROR
    active_model: str | None = None
    available_models: list[str] = field(default_factory=list)
    base_url: str | None = None
    supports_tools: bool = False
    supports_streaming: bool = False
    detail: str = ""
    # Granular connection states (Section 4.1)
    reachable: bool = False
    health_ok: bool = False
    auth_ok: bool = False
    models_discovered_count: int = 0
    inference_verified: bool = False
    streaming_verified: bool = False
    tools_verified: bool = False
    upstream_provider: str | None = None
    upstream_providers: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "display_name": self.display_name,
            "configured": self.configured,
            "available": self.available,
            "connection_status": self.connection_status,
            "active_model": self.active_model,
            "available_models": self.available_models[:40],
            "models_discovered_count": self.models_discovered_count or len(self.available_models),
            "base_url": self.base_url,
            "supports_tools": self.supports_tools,
            "supports_streaming": self.supports_streaming,
            "detail": self.detail,
            "reachable": self.reachable,
            "health_ok": self.health_ok,
            "auth_ok": self.auth_ok,
            "inference_verified": self.inference_verified,
            "streaming_verified": self.streaming_verified,
            "tools_verified": self.tools_verified,
            "upstream_provider": self.upstream_provider,
            "upstream_providers": self.upstream_providers,
        }


@dataclass
class AIProviderResult:
    ok: bool
    content: str
    provider_id: str
    provider_display: str
    model: str
    mode: str  # FCC_GATEWAY | LOCAL_LLM | LIVE_LLM | DETERMINISTIC_GROUNDED | ERROR
    latency_ms: float = 0.0
    ttft_ms: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    estimated_cost_usd: float | None = None
    refusal: bool = False
    error: str | None = None
    # v0.7.4.1 transparent attribution & tool calling
    gateway: str | None = None
    upstream_provider: str | None = None
    streamed: bool = False
    tool_uses: list[dict[str, Any]] = field(default_factory=list)
    tool_calling_mode: str = "none"  # native | structured_planning | orchestrator_planned | none
    stop_reason: str | None = None
    fallback_occurred: bool = False
    fallback_reason: str | None = None

    def to_usage_dict(self) -> dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "provider_display": self.provider_display,
            "gateway": self.gateway,
            "upstream_provider": self.upstream_provider,
            "model": self.model,
            "mode": self.mode,
            "streamed": self.streamed,
            "tool_calling_mode": self.tool_calling_mode,
            "latency_ms": round(self.latency_ms, 1),
            "ttft_ms": round(self.ttft_ms, 1) if self.ttft_ms is not None else None,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "estimated_cost_usd": self.estimated_cost_usd,
            "fallback_occurred": self.fallback_occurred,
            "fallback_reason": self.fallback_reason,
        }
