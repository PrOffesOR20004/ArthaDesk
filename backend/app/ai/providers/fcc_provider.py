"""FCC Server Primary AI Gateway Adapter (ArthaDesk v0.7.4.1 — Section 4.1).

Verified contract against running FCC Server (Claude Code Proxy v2.1.0):
- `GET  /health`      -> `{"status": "healthy"}`
- `GET  /v1/models`   -> Authenticated model discovery (`x-api-key`), returns `ModelsListResponse`
- `POST /v1/messages` -> Always returns Anthropic-style SSE (`text/event-stream`) with native tool calling
- Explicit `provider_id/provider_model` routing (e.g. `nvidia_nim/...`, `open_router/...`,
  `claude-3-freecc-no-thinking/nvidia_nim/...`).

Never labels FCC as official Anthropic Claude; always attributes `Gateway: FCC Server` plus actual
upstream provider (NVIDIA NIM / OpenRouter) and exact returned model ID. Never exposes FCC admin
endpoints or secrets to the browser.
"""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.ai.providers.base import AIProviderResult, ProviderHealth

UPSTREAM_DISPLAY_NAMES: dict[str, str] = {
    "nvidia_nim": "NVIDIA NIM",
    "open_router": "OpenRouter",
    "gemini": "Google Gemini",
    "deepseek": "DeepSeek",
    "mistral": "Mistral",
    "groq": "Groq",
    "cerebras": "Cerebras",
    "ollama": "Ollama (via FCC)",
}

# Measured empirically on live FCC Server (v0.7.4.1 benchmark)
DEFAULT_TASK_PROFILES: dict[str, list[str]] = {
    "FAST_CHAT": [
        "claude-3-freecc-no-thinking/nvidia_nim/nvidia/nemotron-3.5-lightning-30b-a3b",
        "open_router/openrouter/free",
    ],
    "GENERAL_REASONING": [
        "nvidia_nim/nvidia/nemotron-3.5-lightning-30b-a3b",
        "open_router/openrouter/free",
    ],
    "COMPLEX_REASONING": [
        "nvidia_nim/nvidia/nemotron-3.5-lightning-30b-a3b",
        "open_router/openrouter/free",
    ],
    "QUANT_EXPLANATION": [
        "nvidia_nim/nvidia/nemotron-3.5-lightning-30b-a3b",
        "open_router/openrouter/free",
    ],
    "CODE_DIAGNOSTICS": [
        "nvidia_nim/nvidia/nemotron-3.5-lightning-30b-a3b",
        "open_router/openrouter/free",
    ],
    "WEB_RESEARCH_SYNTHESIS": [
        "nvidia_nim/nvidia/nemotron-3.5-lightning-30b-a3b",
        "open_router/openrouter/free",
    ],
    "TOOL_USE": [
        "nvidia_nim/nvidia/nemotron-3.5-lightning-30b-a3b",
        "open_router/openrouter/free",
    ],
}

# Lightweight TTL cache for health & model discovery
_HEALTH_CACHE: dict[str, tuple[float, ProviderHealth]] = {}
_MODELS_CACHE: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_RUNTIME_VERIFIED: dict[str, dict[str, bool]] = {}
_CACHE_TTL_SEC = 30.0


def parse_upstream_from_model_ref(model_ref: str) -> tuple[str, str]:
    """Extract canonical upstream provider display name and underlying model ID."""
    ref = (model_ref or "").strip()
    if ref.startswith("claude-3-freecc-no-thinking/"):
        ref = ref.split("/", 1)[1]
    elif ref.startswith("anthropic/"):
        ref = ref.split("/", 1)[1]
    if "/" in ref:
        prov, rest = ref.split("/", 1)
        if prov in UPSTREAM_DISPLAY_NAMES:
            return UPSTREAM_DISPLAY_NAMES[prov], rest
    return "FCC Server — upstream provider not reported", ref or "unknown"


def _is_fcc_inline_upstream_error(text: str) -> bool:
    """Detect FCC's HTTP-200 SSE inline upstream error text so failover triggers cleanly."""
    t = (text or "").strip()
    if not t:
        return False
    return (
        t.startswith("Upstream provider ")
        or "Category: api_error" in t
        or "Category: invalid_request_error" in t
        or "Category: rate_limit_error" in t
        or "Mapped message: Provider API request failed." in t
    )


class FCCProvider:
    provider_id = "fcc"
    display_name = "FCC Server Gateway"

    def __init__(
        self,
        *,
        base_url: str = "http://127.0.0.1:8082",
        api_key: str = "",
        model: str = "nvidia_nim/nvidia/nemotron-3.5-lightning-30b-a3b",
        fast_model: str = "claude-3-freecc-no-thinking/nvidia_nim/nvidia/nemotron-3.5-lightning-30b-a3b",
        secondary_model: str = "open_router/openrouter/free",
        timeout_sec: float = 38.0,
    ):
        self.base_url = (base_url or "").strip().rstrip("/")
        self.api_key = (api_key or "").strip()
        self.model = (model or "nvidia_nim/nvidia/nemotron-3.5-lightning-30b-a3b").strip()
        self.fast_model = (fast_model or self.model).strip()
        self.secondary_model = (secondary_model or "open_router/openrouter/free").strip()
        self.timeout_sec = timeout_sec

    def _headers(self) -> dict[str, str]:
        h = {
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
            "accept": "text/event-stream",
        }
        if self.api_key:
            h["x-api-key"] = self.api_key
        return h

    def resolve_task_candidates(self, task_profile: str = "GENERAL_REASONING", override_model: str | None = None) -> list[str]:
        """Return ordered candidate model refs for a task profile (primary -> secondary failover)."""
        candidates: list[str] = []
        if override_model and override_model.strip():
            candidates.append(override_model.strip())
        elif task_profile == "FAST_CHAT" and self.fast_model:
            candidates.append(self.fast_model)
        elif self.model:
            candidates.append(self.model)

        for m in DEFAULT_TASK_PROFILES.get(task_profile, DEFAULT_TASK_PROFILES["GENERAL_REASONING"]):
            if m not in candidates:
                candidates.append(m)
        if self.secondary_model and self.secondary_model not in candidates:
            candidates.append(self.secondary_model)
        return candidates

    def discover_models(self, force_refresh: bool = False) -> tuple[bool, list[dict[str, Any]], str]:
        """Discover live model IDs through FCC's authenticated `GET /v1/models` endpoint."""
        if not self.base_url:
            return False, [], "FCC_BASE_URL not configured."
        now = time.monotonic()
        cached = _MODELS_CACHE.get(self.base_url)
        if not force_refresh and cached and (now - cached[0]) < 60.0:
            return True, cached[1], f"{len(cached[1])} models cached from FCC /v1/models"

        try:
            r = httpx.get(f"{self.base_url}/v1/models", headers=self._headers(), timeout=5.0)
            if r.status_code == 401:
                return False, [], "FCC authentication failed (HTTP 401 on /v1/models — check FCC_API_KEY)."
            if r.status_code != 200:
                return False, [], f"FCC /v1/models returned HTTP {r.status_code}."
            data = (r.json() or {}).get("data") or []
            parsed: list[dict[str, Any]] = []
            for item in data:
                mid = str(item.get("id") or "").strip()
                if not mid:
                    continue
                up_name, clean_model = parse_upstream_from_model_ref(mid)
                parsed.append(
                    {
                        "id": mid,
                        "upstream_provider": up_name,
                        "underlying_model": clean_model,
                        "owned_by": item.get("owned_by", "free-claude-code"),
                        "no_thinking_variant": mid.startswith("claude-3-freecc-no-thinking/"),
                    }
                )
            _MODELS_CACHE[self.base_url] = (now, parsed)
            return True, parsed, f"Discovered {len(parsed)} models from FCC /v1/models"
        except Exception as exc:
            return False, [], f"FCC model discovery failed: {type(exc).__name__}"

    def check_health(self, force_refresh: bool = False) -> ProviderHealth:
        if not self.base_url:
            return ProviderHealth(
                provider_id=self.provider_id,
                display_name=self.display_name,
                configured=False,
                available=False,
                connection_status="NOT_CONFIGURED",
                active_model=None,
                base_url=None,
                supports_tools=True,
                supports_streaming=True,
                detail="FCC_BASE_URL is not configured.",
            )

        now = time.monotonic()
        cached = _HEALTH_CACHE.get(self.base_url)
        if not force_refresh and cached and (now - cached[0]) < _CACHE_TTL_SEC:
            return cached[1]

        reachable = False
        health_ok = False
        auth_ok = False
        models_list: list[str] = []
        models_count = 0
        upstreams: list[dict[str, Any]] = []
        detail = ""

        try:
            rh = httpx.get(f"{self.base_url}/health", timeout=2.5)
            reachable = True
            health_ok = rh.status_code == 200 and (rh.json().get("status") == "healthy")
            if not health_ok:
                detail = f"FCC /health returned HTTP {rh.status_code}"
        except Exception as exc:
            detail = f"FCC Server unreachable at {self.base_url} ({type(exc).__name__})."

        if health_ok:
            m_ok, discovered, m_detail = self.discover_models(force_refresh=force_refresh)
            auth_ok = m_ok
            models_count = len(discovered)
            # Extract distinct configured upstream providers seen in discovered model catalog
            seen_up: dict[str, int] = {}
            for m in discovered:
                up = m["upstream_provider"]
                seen_up[up] = seen_up.get(up, 0) + 1
            upstreams = [
                {"provider": up, "models_discovered": cnt, "status": "DISCOVERED_VIA_FCC"}
                for up, cnt in sorted(seen_up.items())
            ]
            # Expose concise representative model list (prefer non-redundant direct refs)
            models_list = [
                self.model,
                self.fast_model,
                self.secondary_model,
            ] + [m["id"] for m in discovered[:25] if m["id"] not in (self.model, self.fast_model, self.secondary_model)]
            detail = m_detail if m_ok else m_detail

        ver = _RUNTIME_VERIFIED.get(self.base_url, {})
        primary_up, _ = parse_upstream_from_model_ref(self.model)
        conn_status = (
            "CONNECTED"
            if (health_ok and auth_ok)
            else ("AUTH_FAILED" if (health_ok and not auth_ok) else "UNREACHABLE")
        )
        health = ProviderHealth(
            provider_id=self.provider_id,
            display_name=self.display_name,
            configured=True,
            available=health_ok and auth_ok,
            connection_status=conn_status,
            active_model=self.model if (health_ok and auth_ok) else None,
            available_models=models_list[:30],
            models_discovered_count=models_count,
            base_url=self.base_url,
            supports_tools=True,
            supports_streaming=True,
            detail=detail,
            reachable=reachable,
            health_ok=health_ok,
            auth_ok=auth_ok,
            inference_verified=bool(ver.get("inference")),
            streaming_verified=bool(ver.get("streaming")),
            tools_verified=bool(ver.get("tools")),
            upstream_provider=primary_up if (health_ok and auth_ok) else None,
            upstream_providers=upstreams,
        )
        _HEALTH_CACHE[self.base_url] = (now, health)
        return health

    async def stream_generate_single(
        self,
        *,
        model_ref: str,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        max_tokens: int = 700,
        temperature: float = 0.2,
    ) -> AsyncIterator[dict[str, Any]]:
        """Stream real Anthropic-style SSE events from FCC `POST /v1/messages`.

        Yields events:
        - `{"type": "text_delta", "text": "..."}`
        - `{"type": "done", "result": AIProviderResult}`
        """
        t0 = time.perf_counter()
        up_name, clean_model = parse_upstream_from_model_ref(model_ref)
        if not self.base_url:
            yield {
                "type": "done",
                "result": AIProviderResult(
                    ok=False,
                    content="",
                    provider_id=self.provider_id,
                    provider_display=f"FCC Server ({up_name})",
                    gateway="FCC Server",
                    upstream_provider=up_name,
                    model=clean_model,
                    mode="ERROR",
                    error="FCC_BASE_URL_NOT_CONFIGURED",
                ),
            }
            return

        payload: dict[str, Any] = {
            "model": model_ref,
            "max_tokens": max(2400, min(4096, max_tokens)),
            "temperature": temperature,
            "stream": True,
            "system": system_prompt,
            "messages": messages,
        }
        if tools:
            payload["tools"] = tools

        ttft_ms: float | None = None
        text_parts: list[str] = []
        tool_uses: list[dict[str, Any]] = []
        current_tool: dict[str, Any] | None = None
        usage: dict[str, Any] = {}
        stop_reason: str | None = None
        returned_model: str | None = None
        error_detail: str | None = None
        buffered_prefix: list[str] = []
        prefix_checked = False

        try:
            async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
                async with client.stream(
                    "POST",
                    f"{self.base_url}/v1/messages",
                    headers=self._headers(),
                    json=payload,
                ) as r:
                    if r.status_code != 200:
                        raw_err = (await r.aread()).decode("utf-8", errors="replace")[:260]
                        yield {
                            "type": "done",
                            "result": AIProviderResult(
                                ok=False,
                                content="",
                                provider_id=self.provider_id,
                                provider_display=f"FCC Server ({up_name})",
                                gateway="FCC Server",
                                upstream_provider=up_name,
                                model=clean_model,
                                mode="ERROR",
                                latency_ms=(time.perf_counter() - t0) * 1000.0,
                                error=f"FCC HTTP {r.status_code}: {raw_err}",
                            ),
                        }
                        return

                    event_type = None
                    async for line in r.aiter_lines():
                        if not line:
                            continue
                        if line.startswith("event:"):
                            event_type = line.split(":", 1)[1].strip()
                            continue
                        if not line.startswith("data:"):
                            continue
                        raw = line.split(":", 1)[1].strip()
                        if raw == "[DONE]":
                            break
                        try:
                            ev = json.loads(raw)
                        except Exception:
                            continue
                        etype = ev.get("type") or event_type

                        if etype == "error":
                            error_detail = json.dumps(ev.get("error") or ev)[:300]
                        elif etype == "message_start":
                            msg = ev.get("message") or {}
                            returned_model = msg.get("model") or returned_model
                            if isinstance(msg.get("usage"), dict):
                                usage.update(msg["usage"])
                        elif etype == "content_block_start":
                            cb = ev.get("content_block") or {}
                            if cb.get("type") == "tool_use":
                                if ttft_ms is None:
                                    ttft_ms = (time.perf_counter() - t0) * 1000.0
                                current_tool = {
                                    "id": cb.get("id") or f"tool_{len(tool_uses) + 1}",
                                    "name": cb.get("name") or "",
                                    "input_raw": "",
                                }
                        elif etype == "content_block_delta":
                            delta = ev.get("delta") or {}
                            dtype = delta.get("type")
                            if dtype == "text_delta" and delta.get("text"):
                                chunk = str(delta["text"])
                                if ttft_ms is None:
                                    ttft_ms = (time.perf_counter() - t0) * 1000.0
                                text_parts.append(chunk)
                                # Buffer first ~32 chars to intercept FCC inline HTTP-200 error messages before streaming to UI
                                if not prefix_checked:
                                    buffered_prefix.append(chunk)
                                    joined_pre = "".join(buffered_prefix)
                                    if len(joined_pre) >= 28:
                                        prefix_checked = True
                                        if not _is_fcc_inline_upstream_error(joined_pre):
                                            yield {"type": "text_delta", "text": joined_pre}
                                else:
                                    yield {"type": "text_delta", "text": chunk}
                            elif dtype == "input_json_delta" and current_tool is not None:
                                current_tool["input_raw"] += str(delta.get("partial_json") or "")
                        elif etype == "content_block_stop":
                            if current_tool is not None:
                                try:
                                    parsed_in = json.loads(current_tool["input_raw"] or "{}")
                                except Exception:
                                    parsed_in = {}
                                if not isinstance(parsed_in, dict):
                                    parsed_in = {}
                                tool_uses.append(
                                    {
                                        "id": current_tool["id"],
                                        "name": current_tool["name"],
                                        "input": parsed_in,
                                    }
                                )
                                current_tool = None
                        elif etype == "message_delta":
                            d = ev.get("delta") or {}
                            if d.get("stop_reason"):
                                stop_reason = str(d["stop_reason"])
                            if isinstance(ev.get("usage"), dict):
                                usage.update(ev["usage"])

            full_text = "".join(text_parts).strip()
            # Flush short responses that finished under 28 chars
            if not prefix_checked and buffered_prefix:
                joined_pre = "".join(buffered_prefix)
                if not _is_fcc_inline_upstream_error(joined_pre):
                    yield {"type": "text_delta", "text": joined_pre}

            total_ms = (time.perf_counter() - t0) * 1000.0
            if _is_fcc_inline_upstream_error(full_text):
                error_detail = full_text[:280]
                full_text = ""

            ok = (not error_detail) and (bool(full_text) or bool(tool_uses))
            actual_model = returned_model or clean_model
            cost_val = usage.get("cost")
            est_cost = float(cost_val) if isinstance(cost_val, (int, float)) else None

            if ok:
                ver = _RUNTIME_VERIFIED.setdefault(self.base_url, {})
                ver["inference"] = True
                ver["streaming"] = True
                if tool_uses:
                    ver["tools"] = True

            yield {
                "type": "done",
                "result": AIProviderResult(
                    ok=ok,
                    content=full_text,
                    provider_id=self.provider_id,
                    provider_display=f"FCC Server ({up_name})",
                    gateway="FCC Server",
                    upstream_provider=up_name,
                    model=actual_model,
                    mode="FCC_GATEWAY" if ok else "ERROR",
                    latency_ms=total_ms,
                    ttft_ms=ttft_ms,
                    input_tokens=usage.get("input_tokens"),
                    output_tokens=usage.get("output_tokens"),
                    estimated_cost_usd=est_cost,
                    streamed=ok,
                    tool_uses=tool_uses,
                    tool_calling_mode="native" if (tools and tool_uses) else ("native_ready" if tools else "none"),
                    stop_reason=stop_reason,
                    error=error_detail or (None if ok else f"Empty response (stop_reason={stop_reason})"),
                ),
            }
        except Exception as exc:
            yield {
                "type": "done",
                "result": AIProviderResult(
                    ok=False,
                    content="",
                    provider_id=self.provider_id,
                    provider_display=f"FCC Server ({up_name})",
                    gateway="FCC Server",
                    upstream_provider=up_name,
                    model=clean_model,
                    mode="ERROR",
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                    error=f"FCC stream error: {type(exc).__name__}",
                ),
            }

    async def generate(
        self,
        *,
        system_prompt: str,
        messages: list[dict[str, Any]],
        max_tokens: int = 700,
        tools: list[dict[str, Any]] | None = None,
        task_profile: str = "GENERAL_REASONING",
        override_model: str | None = None,
    ) -> AIProviderResult:
        """Execute FCC generation with automatic primary -> secondary upstream failover."""
        candidates = self.resolve_task_candidates(task_profile=task_profile, override_model=override_model)
        errors: list[str] = []
        for idx, cand in enumerate(candidates):
            final_res: AIProviderResult | None = None
            async for ev in self.stream_generate_single(
                model_ref=cand,
                system_prompt=system_prompt,
                messages=messages,
                tools=tools,
                max_tokens=max_tokens,
            ):
                if ev["type"] == "done":
                    final_res = ev["result"]
            if final_res and final_res.ok:
                if idx > 0 and errors:
                    final_res.fallback_occurred = True
                    final_res.fallback_reason = f"Primary FCC upstream failed ({'; '.join(errors)}); failed over to {final_res.upstream_provider}/{final_res.model}."
                return final_res
            err_msg = final_res.error if final_res else "No response"
            errors.append(f"{cand}: {err_msg}")

        return AIProviderResult(
            ok=False,
            content="",
            provider_id=self.provider_id,
            provider_display="FCC Server Gateway",
            gateway="FCC Server",
            upstream_provider=None,
            model=self.model,
            mode="ERROR",
            error="; ".join(errors) or "All FCC upstream candidates failed",
        )
