"""AI Provider Router, FCC-First Gateway, Streaming, Encrypted Config & Failover (v0.7.4.1 — Section 4.1)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.ai.providers.anthropic_provider import AnthropicProvider
from app.ai.providers.base import AIProviderResult, ProviderHealth
from app.ai.providers.fallback_provider import synthesize_deterministic_response
from app.ai.providers.fcc_provider import (
    DEFAULT_TASK_PROFILES,
    FCCProvider,
    parse_upstream_from_model_ref,
)
from app.ai.providers.ollama_provider import OllamaProvider
from app.config import get_settings
from app.models.tables import AIProviderConfig
from app.security import decrypt_secret, encrypt_secret

# Complex tasks should NOT silently degrade to tiny 1B local models that hallucinate financial nuance
_SMALL_LOCAL_RESTRICTED_PROFILES = frozenset({"COMPLEX_REASONING", "QUANT_EXPLANATION", "CODE_DIAGNOSTICS"})


def get_or_create_ai_config(db: Session) -> AIProviderConfig:
    row = db.query(AIProviderConfig).first()
    s = get_settings()
    if row is None:
        row = AIProviderConfig(
            preferred_provider=s.ai_preferred_provider or "fcc",
            preferred_model=s.fcc_model,
            fallback_provider="ollama",
            fallback_model=s.ollama_model,
            anthropic_base_url=s.anthropic_base_url,
            fcc_base_url=s.fcc_base_url or "http://127.0.0.1:8082",
            fcc_model=s.fcc_model or "nvidia_nim/nvidia/nemotron-3.5-lightning-30b-a3b",
            ollama_base_url=s.ollama_base_url,
            ollama_model=s.ollama_model,
            web_search_enabled=s.ai_web_search_enabled,
            voice_enabled=True,
            voice_auto_speak=False,
            memory_enabled=True,
            response_style="quick",
            preferred_language="en-IN",
            max_output_tokens=750,
            daily_token_budget=250000,
            tokens_used_today=0,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
    else:
        # Seamless upgrade from v0.7.4 rows where fcc_base_url was unset -> adopt .env FCC_BASE_URL automatically
        changed = False
        if not row.fcc_base_url and s.fcc_base_url:
            row.fcc_base_url = s.fcc_base_url
            changed = True
        if not row.fcc_model and s.fcc_model:
            row.fcc_model = s.fcc_model
            changed = True
        if changed:
            row.updated_at = datetime.now(timezone.utc)
            db.commit()
            db.refresh(row)
    return row


def update_ai_config(db: Session, patch: dict[str, Any]) -> AIProviderConfig:
    row = get_or_create_ai_config(db)
    plain_fields = (
        "preferred_provider",
        "preferred_model",
        "fallback_provider",
        "fallback_model",
        "anthropic_base_url",
        "fcc_base_url",
        "fcc_model",
        "ollama_base_url",
        "ollama_model",
        "web_search_enabled",
        "voice_enabled",
        "voice_auto_speak",
        "memory_enabled",
        "response_style",
        "preferred_language",
        "max_output_tokens",
        "daily_token_budget",
    )
    for k in plain_fields:
        if k in patch and patch[k] is not None:
            setattr(row, k, patch[k])

    if "anthropic_api_key" in patch and patch["anthropic_api_key"] is not None:
        val = str(patch["anthropic_api_key"]).strip()
        row.anthropic_api_key_encrypted = encrypt_secret(val) if val else None
    if "fcc_api_key" in patch and patch["fcc_api_key"] is not None:
        val = str(patch["fcc_api_key"]).strip()
        row.fcc_api_key_encrypted = encrypt_secret(val) if val else None

    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return row


def _resolve_providers(db: Session) -> tuple[AIProviderConfig, dict[str, Any]]:
    cfg = get_or_create_ai_config(db)
    s = get_settings()

    anth_key = decrypt_secret(cfg.anthropic_api_key_encrypted) if cfg.anthropic_api_key_encrypted else s.anthropic_api_key
    fcc_key = decrypt_secret(cfg.fcc_api_key_encrypted) if cfg.fcc_api_key_encrypted else s.fcc_api_key
    fcc_url = cfg.fcc_base_url or s.fcc_base_url

    providers = {
        "fcc": FCCProvider(
            base_url=fcc_url or "",
            api_key=fcc_key or "",
            model=cfg.fcc_model or s.fcc_model,
            fast_model=s.fcc_fast_model,
            secondary_model=s.fcc_secondary_model,
            timeout_sec=s.ai_request_timeout_sec,
        ),
        "ollama": OllamaProvider(
            base_url=cfg.ollama_base_url or s.ollama_base_url,
            model=cfg.ollama_model or s.ollama_model,
            timeout_sec=s.ai_request_timeout_sec,
        ),
        "anthropic": AnthropicProvider(
            api_key=anth_key or "",
            base_url=cfg.anthropic_base_url or s.anthropic_base_url,
            model=cfg.preferred_model if (cfg.preferred_model and "claude" in cfg.preferred_model and "/" not in cfg.preferred_model) else s.anthropic_model,
            timeout_sec=s.ai_request_timeout_sec,
        ),
    }
    return cfg, providers


def discover_fcc_models(db: Session, *, force_refresh: bool = False) -> dict[str, Any]:
    """Return live models discovered from FCC `/v1/models` with upstream provider attribution."""
    _, providers = _resolve_providers(db)
    fcc: FCCProvider = providers["fcc"]
    ok, items, detail = fcc.discover_models(force_refresh=force_refresh)
    by_upstream: dict[str, int] = {}
    for it in items:
        up = it["upstream_provider"]
        by_upstream[up] = by_upstream.get(up, 0) + 1
    return {
        "ok": ok,
        "base_url": fcc.base_url or None,
        "total_discovered": len(items),
        "by_upstream": by_upstream,
        "task_profiles": DEFAULT_TASK_PROFILES,
        "models": items[:120],
        "detail": detail,
    }


def get_provider_status_summary(db: Session, *, force_refresh: bool = False) -> dict[str, Any]:
    """Return exact honest FCC-first provider status banner (NEVER mislabels FCC/Ollama as Claude)."""
    cfg, providers = _resolve_providers(db)
    s = get_settings()
    health_map: dict[str, ProviderHealth] = {
        "fcc": providers["fcc"].check_health(force_refresh=force_refresh),
        "ollama": providers["ollama"].check_health(),
        "anthropic": providers["anthropic"].check_health(),
    }

    pref = (cfg.preferred_provider or "fcc").lower()
    active: ProviderHealth | None = None
    mode = "AI_PROVIDER_NOT_CONFIGURED"

    if pref == "deterministic":
        mode = "DETERMINISTIC_GROUNDED"
    elif pref in health_map and health_map[pref].available:
        active = health_map[pref]
        mode = "FCC_GATEWAY" if pref == "fcc" else ("LOCAL_LLM" if pref == "ollama" else "LIVE_LLM")
    elif pref in ("auto", "fcc"):
        # FCC-first priority order (official Anthropic API is NOT required!)
        for cand in ("fcc", "ollama", "anthropic"):
            if health_map[cand].available:
                active = health_map[cand]
                mode = "FCC_GATEWAY" if cand == "fcc" else ("LOCAL_LLM" if cand == "ollama" else "LIVE_LLM")
                break
    else:
        fb = (cfg.fallback_provider or "ollama").lower()
        if fb in health_map and health_map[fb].available:
            active = health_map[fb]
            mode = "FALLBACK_LOCAL_LLM" if fb == "ollama" else "FALLBACK_LLM"

    banner_provider = active.display_name if active else "AI PROVIDER NOT CONFIGURED"
    banner_model = active.active_model if active else "Deterministic Fallback"
    if active and active.provider_id == "fcc" and active.active_model:
        up, clean_m = parse_upstream_from_model_ref(active.active_model)
        banner_provider = f"FCC Server ({up})"
        banner_model = clean_m

    return {
        "active_provider_id": active.provider_id if active else "deterministic",
        "active_provider_display": banner_provider,
        "active_model": banner_model,
        "gateway": "FCC Server" if (active and active.provider_id == "fcc") else None,
        "upstream_provider": active.upstream_provider if active else None,
        "connection_status": active.connection_status if active else "NOT_CONFIGURED",
        "mode": mode,
        "task_profiles": DEFAULT_TASK_PROFILES,
        "portfolio_context_sharing_enabled": s.fcc_share_portfolio_context,
        "banner": {
            "ai_provider": banner_provider,
            "model": banner_model,
            "connection": active.connection_status if active else "NOT_CONFIGURED",
            "mode": mode,
        },
        "settings": {
            "preferred_provider": cfg.preferred_provider,
            "preferred_model": cfg.preferred_model,
            "fallback_provider": cfg.fallback_provider,
            "fallback_model": cfg.fallback_model,
            "anthropic_base_url": cfg.anthropic_base_url,
            "anthropic_key_configured": bool(cfg.anthropic_api_key_encrypted or s.anthropic_api_key),
            "fcc_base_url": cfg.fcc_base_url,
            "fcc_key_configured": bool(cfg.fcc_api_key_encrypted or s.fcc_api_key),
            "fcc_model": cfg.fcc_model or s.fcc_model,
            "fcc_fast_model": s.fcc_fast_model,
            "fcc_secondary_model": s.fcc_secondary_model,
            "ollama_base_url": cfg.ollama_base_url,
            "ollama_model": cfg.ollama_model,
            "web_search_enabled": cfg.web_search_enabled,
            "voice_enabled": cfg.voice_enabled,
            "voice_auto_speak": cfg.voice_auto_speak,
            "memory_enabled": cfg.memory_enabled,
            "response_style": cfg.response_style or "quick",
            "preferred_language": cfg.preferred_language,
            "max_output_tokens": cfg.max_output_tokens,
            "daily_token_budget": cfg.daily_token_budget,
            "tokens_used_today": cfg.tokens_used_today,
        },
        "providers": {k: v.to_dict() for k, v in health_map.items()},
    }


def _provider_execution_order(cfg: AIProviderConfig, task_profile: str) -> list[str]:
    pref = (cfg.preferred_provider or "fcc").lower()
    if pref == "deterministic":
        return []
    if pref in ("auto", "fcc"):
        order = ["fcc", "ollama", "anthropic"]
    else:
        order = [pref]
        fb = (cfg.fallback_provider or "ollama").lower()
        if fb not in order:
            order.append(fb)
        if "fcc" not in order:
            order.append("fcc")

    # Section 4.1: Do not silently fall back to tiny 1B Ollama for complex reasoning tasks
    ollama_model = (cfg.ollama_model or "").lower()
    if task_profile in _SMALL_LOCAL_RESTRICTED_PROFILES and ("1b" in ollama_model or "mini" in ollama_model) and pref != "ollama":
        order = [p for p in order if p != "ollama"]
    return order


def _record_usage(db: Session, cfg: AIProviderConfig, res: AIProviderResult) -> None:
    used = (res.input_tokens or 0) + (res.output_tokens or 0)
    if used > 0:
        cfg.tokens_used_today = int(cfg.tokens_used_today or 0) + used
        db.commit()


async def route_llm_generation(
    db: Session,
    *,
    system_prompt: str,
    messages: list[dict[str, Any]],
    user_message: str,
    intent: str,
    tool_outputs: list[dict[str, Any]],
    rag_snippets: list[dict[str, Any]],
    ui_actions: list[dict[str, Any]],
    force_deterministic: bool = False,
    task_profile: str = "GENERAL_REASONING",
    tools: list[dict[str, Any]] | None = None,
    override_model: str | None = None,
) -> AIProviderResult:
    cfg, providers = _resolve_providers(db)

    if force_deterministic or (cfg.preferred_provider or "").lower() == "deterministic":
        return synthesize_deterministic_response(
            user_message=user_message,
            intent=intent,
            tool_outputs=tool_outputs,
            rag_snippets=rag_snippets,
            ui_actions=ui_actions,
            provider_notice="Deterministic Grounded Mode selected (LLM disabled).",
        )

    if cfg.daily_token_budget > 0 and cfg.tokens_used_today >= cfg.daily_token_budget:
        return synthesize_deterministic_response(
            user_message=user_message,
            intent=intent,
            tool_outputs=tool_outputs,
            rag_snippets=rag_snippets,
            ui_actions=ui_actions,
            provider_notice=f"Daily token budget reached ({cfg.tokens_used_today:,}/{cfg.daily_token_budget:,}).",
        )

    order = _provider_execution_order(cfg, task_profile)
    errors: list[str] = []
    for pid in order:
        prov = providers.get(pid)
        if not prov:
            continue
        health = prov.check_health()
        if not health.available:
            errors.append(f"{prov.display_name}: {health.connection_status}")
            continue
        if pid == "fcc":
            res = await prov.generate(
                system_prompt=system_prompt,
                messages=messages,
                max_tokens=cfg.max_output_tokens or 750,
                tools=tools,
                task_profile=task_profile,
                override_model=override_model,
            )
        else:
            plain_msgs = [
                {"role": m["role"], "content": m["content"] if isinstance(m["content"], str) else str(m["content"])}
                for m in messages
                if m.get("role") in ("user", "assistant")
            ]
            res = await prov.generate(
                system_prompt=system_prompt,
                messages=plain_msgs,
                max_tokens=cfg.max_output_tokens or 750,
            )
        if res.ok:
            if errors and not res.fallback_occurred:
                res.fallback_occurred = True
                res.fallback_reason = "; ".join(errors[:2])
            _record_usage(db, cfg, res)
            return res
        errors.append(f"{prov.display_name}: {res.error}")

    notice = (
        "AI PROVIDER UNAVAILABLE (" + "; ".join(errors[:2]) + ")"
        if errors
        else "AI PROVIDER NOT CONFIGURED"
    )
    det = synthesize_deterministic_response(
        user_message=user_message,
        intent=intent,
        tool_outputs=tool_outputs,
        rag_snippets=rag_snippets,
        ui_actions=ui_actions,
        provider_notice=notice,
    )
    det.fallback_occurred = True
    det.fallback_reason = notice
    return det


async def stream_llm_generation(
    db: Session,
    *,
    system_prompt: str,
    messages: list[dict[str, Any]],
    user_message: str,
    intent: str,
    tool_outputs: list[dict[str, Any]],
    rag_snippets: list[dict[str, Any]],
    ui_actions: list[dict[str, Any]],
    force_deterministic: bool = False,
    task_profile: str = "GENERAL_REASONING",
    override_model: str | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Stream real tokens via FCC Server SSE (primary -> secondary failover -> fallback)."""
    cfg, providers = _resolve_providers(db)

    if force_deterministic or (cfg.preferred_provider or "").lower() == "deterministic":
        res = synthesize_deterministic_response(
            user_message=user_message,
            intent=intent,
            tool_outputs=tool_outputs,
            rag_snippets=rag_snippets,
            ui_actions=ui_actions,
            provider_notice="Deterministic Grounded Mode selected (LLM disabled).",
        )
        yield {"type": "text_delta", "text": res.content}
        yield {"type": "done", "result": res}
        return

    order = _provider_execution_order(cfg, task_profile)
    errors: list[str] = []

    for pid in order:
        prov = providers.get(pid)
        if not prov:
            continue
        health = prov.check_health()
        if not health.available:
            errors.append(f"{prov.display_name}: {health.connection_status}")
            continue

        if pid == "fcc":
            fcc: FCCProvider = prov
            candidates = fcc.resolve_task_candidates(task_profile=task_profile, override_model=override_model)
            for idx, cand in enumerate(candidates):
                emitted_any = False
                final_res: AIProviderResult | None = None
                async for ev in fcc.stream_generate_single(
                    model_ref=cand,
                    system_prompt=system_prompt,
                    messages=messages,
                    max_tokens=cfg.max_output_tokens or 750,
                ):
                    if ev["type"] == "text_delta":
                        emitted_any = True
                        yield ev
                    elif ev["type"] == "done":
                        final_res = ev["result"]
                if final_res and final_res.ok:
                    if idx > 0 and errors:
                        final_res.fallback_occurred = True
                        final_res.fallback_reason = "; ".join(errors[:2])
                    _record_usage(db, cfg, final_res)
                    yield {"type": "done", "result": final_res}
                    return
                errors.append(f"{cand}: {final_res.error if final_res else 'empty'}")
                if emitted_any:
                    break
        else:
            plain_msgs = [
                {"role": m["role"], "content": m["content"] if isinstance(m["content"], str) else str(m["content"])}
                for m in messages
                if m.get("role") in ("user", "assistant")
            ]
            res = await prov.generate(
                system_prompt=system_prompt,
                messages=plain_msgs,
                max_tokens=cfg.max_output_tokens or 750,
            )
            if res.ok:
                if errors:
                    res.fallback_occurred = True
                    res.fallback_reason = "; ".join(errors[:2])
                _record_usage(db, cfg, res)
                yield {"type": "text_delta", "text": res.content}
                yield {"type": "done", "result": res}
                return
            errors.append(f"{prov.display_name}: {res.error}")

    notice = "AI PROVIDER UNAVAILABLE (" + "; ".join(errors[:2]) + ")" if errors else "AI PROVIDER NOT CONFIGURED"
    det = synthesize_deterministic_response(
        user_message=user_message,
        intent=intent,
        tool_outputs=tool_outputs,
        rag_snippets=rag_snippets,
        ui_actions=ui_actions,
        provider_notice=notice,
    )
    det.fallback_occurred = True
    det.fallback_reason = notice
    yield {"type": "text_delta", "text": det.content}
    yield {"type": "done", "result": det}
