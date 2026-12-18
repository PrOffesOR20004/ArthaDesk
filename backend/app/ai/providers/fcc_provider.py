"""Optional FCC Anthropic-Compatible Proxy Router Provider (Section 10.2).

Never claims FCC is official Anthropic Claude — discloses actual base URL, proxy health,
and reported backend model transparently.
"""

from __future__ import annotations

import time
import httpx

from app.ai.providers.base import AIProviderResult, ProviderHealth


class FCCProvider:
    provider_id = "fcc"
    display_name = "FCC Proxy (Anthropic-Compatible)"

    def __init__(self, *, base_url: str = "", api_key: str = "", model: str = "", timeout_sec: float = 35.0):
        self.base_url = (base_url or "").strip().rstrip("/")
        self.api_key = (api_key or "").strip()
        self.model = (model or "").strip()
        self.timeout_sec = timeout_sec

    def check_health(self) -> ProviderHealth:
        if not self.base_url:
            return ProviderHealth(
                provider_id=self.provider_id,
                display_name=self.display_name,
                configured=False,
                available=False,
                connection_status="NOT_CONFIGURED",
                active_model=self.model or None,
                base_url=None,
                supports_tools=True,
                supports_streaming=True,
                detail="FCC proxy not installed or FCC_BASE_URL not configured.",
            )
        try:
            r = httpx.get(f"{self.base_url}/health", timeout=2.0)
            ok = r.status_code == 200
            return ProviderHealth(
                provider_id=self.provider_id,
                display_name=self.display_name,
                configured=True,
                available=ok,
                connection_status="CONNECTED" if ok else "UNREACHABLE",
                active_model=self.model or "proxy-default",
                base_url=self.base_url,
                supports_tools=True,
                supports_streaming=True,
                detail=f"FCC proxy health HTTP {r.status_code}" if ok else f"FCC proxy returned HTTP {r.status_code}",
            )
        except Exception as exc:
            return ProviderHealth(
                provider_id=self.provider_id,
                display_name=self.display_name,
                configured=True,
                available=False,
                connection_status="UNREACHABLE",
                active_model=self.model or None,
                base_url=self.base_url,
                supports_tools=True,
                supports_streaming=True,
                detail=f"FCC proxy unreachable at {self.base_url} ({type(exc).__name__}).",
            )

    async def generate(
        self,
        *,
        system_prompt: str,
        messages: list[dict[str, str]],
        max_tokens: int = 900,
    ) -> AIProviderResult:
        if not self.base_url:
            return AIProviderResult(
                ok=False,
                content="",
                provider_id=self.provider_id,
                provider_display=self.display_name,
                model=self.model or "unconfigured",
                mode="ERROR",
                error="FCC_BASE_URL_NOT_CONFIGURED",
            )
        t0 = time.perf_counter()
        headers = {
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        if self.api_key:
            headers["x-api-key"] = self.api_key
        payload = {
            "model": self.model or "default",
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
                    model=self.model or "proxy-default",
                    mode="ERROR",
                    latency_ms=ms,
                    error=f"FCC HTTP {r.status_code}",
                )
            body = r.json()
            blocks = body.get("content") or []
            text_out = "\n".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip()
            usage = body.get("usage") or {}
            return AIProviderResult(
                ok=bool(text_out),
                content=text_out,
                provider_id=self.provider_id,
                provider_display=self.display_name,
                model=body.get("model") or self.model or "proxy-default",
                mode="PROXY_LLM",
                latency_ms=ms,
                input_tokens=usage.get("input_tokens"),
                output_tokens=usage.get("output_tokens"),
            )
        except Exception as exc:
            return AIProviderResult(
                ok=False,
                content="",
                provider_id=self.provider_id,
                provider_display=self.display_name,
                model=self.model or "proxy-default",
                mode="ERROR",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                error=f"FCC connection error: {type(exc).__name__}",
            )
