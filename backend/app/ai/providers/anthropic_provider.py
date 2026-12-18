"""Official Anthropic Claude Messages API Provider (Section 10.1).

Uses direct HTTPS JSON calls to `POST /v1/messages` with `anthropic-version: 2023-06-01`.
Never hardcodes credentials; honestly reports NOT_CONFIGURED when no API key is present.
"""

from __future__ import annotations

import time
from typing import Any

import httpx

from app.ai.providers.base import AIProviderResult, ProviderHealth

ANTHROPIC_API_VERSION = "2023-06-01"


class AnthropicProvider:
    provider_id = "anthropic"
    display_name = "Anthropic Claude (Official API)"

    def __init__(self, *, api_key: str, base_url: str = "https://api.anthropic.com", model: str = "claude-sonnet-4-20250514", timeout_sec: float = 35.0):
        self.api_key = (api_key or "").strip()
        self.base_url = (base_url or "https://api.anthropic.com").rstrip("/")
        self.model = (model or "claude-sonnet-4-20250514").strip()
        self.timeout_sec = timeout_sec

    def check_health(self) -> ProviderHealth:
        if not self.api_key:
            return ProviderHealth(
                provider_id=self.provider_id,
                display_name=self.display_name,
                configured=False,
                available=False,
                connection_status="NOT_CONFIGURED",
                active_model=self.model,
                base_url=self.base_url,
                supports_tools=True,
                supports_streaming=True,
                detail="ANTHROPIC_API_KEY not configured in backend environment or encrypted AI Settings.",
            )
        return ProviderHealth(
            provider_id=self.provider_id,
            display_name=self.display_name,
            configured=True,
            available=True,
            connection_status="CONFIGURED",
            active_model=self.model,
            base_url=self.base_url,
            supports_tools=True,
            supports_streaming=True,
            detail="Official Anthropic API key configured on backend (encrypted/env-only).",
        )

    async def generate(
        self,
        *,
        system_prompt: str,
        messages: list[dict[str, str]],
        max_tokens: int = 900,
    ) -> AIProviderResult:
        if not self.api_key:
            return AIProviderResult(
                ok=False,
                content="",
                provider_id=self.provider_id,
                provider_display=self.display_name,
                model=self.model,
                mode="ERROR",
                error="ANTHROPIC_API_KEY_NOT_CONFIGURED",
            )

        t0 = time.perf_counter()
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": ANTHROPIC_API_VERSION,
            "content-type": "application/json",
        }
        payload = {
            "model": self.model,
            "max_tokens": max(128, min(4096, max_tokens)),
            "system": system_prompt,
            "messages": [{"role": m["role"], "content": m["content"]} for m in messages if m.get("role") in ("user", "assistant")],
        }
        try:
            async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
                r = await client.post(f"{self.base_url}/v1/messages", headers=headers, json=payload)
            ms = (time.perf_counter() - t0) * 1000.0
            if r.status_code != 200:
                return AIProviderResult(
                    ok=False,
                    content="",
                    provider_id=self.provider_id,
                    provider_display=self.display_name,
                    model=self.model,
                    mode="ERROR",
                    latency_ms=ms,
                    error=f"Anthropic HTTP {r.status_code}",
                )
            body = r.json()
            blocks = body.get("content") or []
            text_out = "\n".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip()
            usage = body.get("usage") or {}
            in_tok = usage.get("input_tokens")
            out_tok = usage.get("output_tokens")
            stop_reason = body.get("stop_reason")
            # Rough published Sonnet estimate when tokens supplied ($3/MTok in, $15/MTok out)
            est_cost = (
                round((in_tok * 3.0 + out_tok * 15.0) / 1_000_000.0, 6)
                if (isinstance(in_tok, int) and isinstance(out_tok, int))
                else None
            )
            return AIProviderResult(
                ok=bool(text_out),
                content=text_out,
                provider_id=self.provider_id,
                provider_display=self.display_name,
                model=body.get("model") or self.model,
                mode="LIVE_LLM",
                latency_ms=ms,
                input_tokens=in_tok,
                output_tokens=out_tok,
                estimated_cost_usd=est_cost,
                refusal=(stop_reason == "refusal"),
            )
        except Exception as exc:
            return AIProviderResult(
                ok=False,
                content="",
                provider_id=self.provider_id,
                provider_display=self.display_name,
                model=self.model,
                mode="ERROR",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                error=f"Anthropic connection error: {type(exc).__name__}",
            )
