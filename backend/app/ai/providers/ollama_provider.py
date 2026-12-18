"""Optional Local Ollama Provider (Section 10.3).

Auto-detects installed local models via `GET /api/tags` and calls `POST /api/chat`.
Explicitly labels responses as local Ollama — never claims proprietary Claude capabilities.
"""

from __future__ import annotations

import time
import httpx

from app.ai.providers.base import AIProviderResult, ProviderHealth

PREFERRED_LOCAL_ORDER = ("gemma3:1b", "qwen2.5:3b", "llama3.2:3b", "phi3:mini")

_TAGS_CACHE: dict[str, tuple[float, bool, list[str], str]] = {}
_TAGS_CACHE_TTL_SEC = 20.0


class OllamaProvider:
    provider_id = "ollama"
    display_name = "Ollama (Local LLM)"

    def __init__(self, *, base_url: str = "http://127.0.0.1:11434", model: str = "gemma3:1b", timeout_sec: float = 55.0):
        self.base_url = (base_url or "http://127.0.0.1:11434").strip().rstrip("/")
        self.model = (model or "gemma3:1b").strip()
        self.timeout_sec = timeout_sec

    def _list_models(self, force_refresh: bool = False) -> tuple[bool, list[str], str]:
        now = time.monotonic()
        cached = _TAGS_CACHE.get(self.base_url)
        if not force_refresh and cached and (now - cached[0]) < _TAGS_CACHE_TTL_SEC:
            return cached[1], cached[2], cached[3]
        try:
            r = httpx.get(f"{self.base_url}/api/tags", timeout=4.0)
            if r.status_code != 200:
                res = (False, [], f"Ollama returned HTTP {r.status_code}")
            else:
                models = [str(m.get("name")) for m in (r.json().get("models") or []) if m.get("name")]
                res = (True, models, f"Local Ollama running ({len(models)} models installed)")
        except Exception as exc:
            res = (False, [], f"Ollama unreachable at {self.base_url} ({type(exc).__name__})")
        _TAGS_CACHE[self.base_url] = (now, res[0], res[1], res[2])
        return res

    def _resolve_model(self, installed: list[str]) -> str:
        if self.model in installed:
            return self.model
        for pref in PREFERRED_LOCAL_ORDER:
            if pref in installed:
                return pref
        return installed[0] if installed else self.model

    def check_health(self) -> ProviderHealth:
        ok, models, detail = self._list_models()
        chosen = self._resolve_model(models) if ok else self.model
        return ProviderHealth(
            provider_id=self.provider_id,
            display_name=self.display_name,
            configured=bool(self.base_url),
            available=ok and len(models) > 0,
            connection_status="CONNECTED" if (ok and models) else "UNREACHABLE",
            active_model=chosen if (ok and models) else None,
            available_models=models,
            base_url=self.base_url,
            supports_tools=False,  # ArthaDesk orchestrator executes allowlisted tools deterministically!
            supports_streaming=True,
            detail=detail,
        )

    async def generate(
        self,
        *,
        system_prompt: str,
        messages: list[dict[str, str]],
        max_tokens: int = 900,
    ) -> AIProviderResult:
        ok, installed, detail = self._list_models()
        if not ok or not installed:
            return AIProviderResult(
                ok=False,
                content="",
                provider_id=self.provider_id,
                provider_display=self.display_name,
                model=self.model,
                mode="ERROR",
                error=detail,
            )

        chosen = self._resolve_model(installed)
        t0 = time.perf_counter()
        chat_messages = [{"role": "system", "content": system_prompt}] + [
            {"role": m["role"], "content": m["content"]}
            for m in messages
            if m.get("role") in ("user", "assistant")
        ]
        payload = {
            "model": chosen,
            "messages": chat_messages,
            "stream": False,
            "options": {
                "num_ctx": 2048,
                "num_predict": max(128, min(380, max_tokens)),
                "temperature": 0.2,
            },
        }
        try:
            async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
                r = await client.post(f"{self.base_url}/api/chat", json=payload)
            ms = (time.perf_counter() - t0) * 1000.0
            if r.status_code != 200:
                return AIProviderResult(
                    ok=False,
                    content="",
                    provider_id=self.provider_id,
                    provider_display=self.display_name,
                    model=chosen,
                    mode="ERROR",
                    latency_ms=ms,
                    error=f"Ollama HTTP {r.status_code}",
                )
            body = r.json()
            text_out = str((body.get("message") or {}).get("content") or "").strip()
            return AIProviderResult(
                ok=bool(text_out),
                content=text_out,
                provider_id=self.provider_id,
                provider_display=self.display_name,
                model=chosen,
                mode="LOCAL_LLM",
                latency_ms=ms,
                input_tokens=body.get("prompt_eval_count"),
                output_tokens=body.get("eval_count"),
                estimated_cost_usd=0.0,
            )
        except Exception as exc:
            return AIProviderResult(
                ok=False,
                content="",
                provider_id=self.provider_id,
                provider_display=self.display_name,
                model=chosen,
                mode="ERROR",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                error=f"Ollama generation error: {type(exc).__name__}",
            )
