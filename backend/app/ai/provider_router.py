"""AI Provider Router, Encrypted Configuration Store & Circuit Breaker (Section 10 & 20)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.ai.providers.anthropic_provider import AnthropicProvider
from app.ai.providers.base import AIProviderResult, ProviderHealth
from app.ai.providers.fallback_provider import synthesize_deterministic_response
from app.ai.providers.fcc_provider import FCCProvider
from app.ai.providers.ollama_provider import OllamaProvider
from app.config import get_settings
from app.models.tables import AIProviderConfig
from app.security import decrypt_secret, encrypt_secret


def get_or_create_ai_config(db: Session) -> AIProviderConfig:
    row = db.query(AIProviderConfig).first()
    if row is None:
        s = get_settings()
        row = AIProviderConfig(
            preferred_provider=s.ai_preferred_provider or "auto",
            preferred_model=s.anthropic_model,
            fallback_provider="ollama",
            fallback_model=s.ollama_model,
            anthropic_base_url=s.anthropic_base_url,
            fcc_base_url=s.fcc_base_url or None,
            fcc_model=s.fcc_model or None,
            ollama_base_url=s.ollama_base_url,
            ollama_model=s.ollama_model,
            web_search_enabled=s.ai_web_search_enabled,
            voice_enabled=True,
            voice_auto_speak=False,
            memory_enabled=True,
            response_style="balanced",
            preferred_language="en-IN",
            max_output_tokens=900,
            daily_token_budget=200000,
            tokens_used_today=0,
        )
        db.add(row)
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

    # Optional API keys encrypted backend-only via Fernet (never returned in plaintext!)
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
        "anthropic": AnthropicProvider(
            api_key=anth_key or "",
            base_url=cfg.anthropic_base_url or s.anthropic_base_url,
            model=cfg.preferred_model or s.anthropic_model,
            timeout_sec=s.ai_request_timeout_sec,
        ),
        "fcc": FCCProvider(
            base_url=fcc_url or "",
            api_key=fcc_key or "",
            model=cfg.fcc_model or s.fcc_model,
            timeout_sec=s.ai_request_timeout_sec,
        ),
        "ollama": OllamaProvider(
            base_url=cfg.ollama_base_url or s.ollama_base_url,
            model=cfg.ollama_model or s.ollama_model,
            timeout_sec=s.ai_request_timeout_sec,
        ),
    }
    return cfg, providers


def get_provider_status_summary(db: Session) -> dict[str, Any]:
    """Return exact honest provider status banner (NEVER mislabels Ollama/FCC as Claude)."""
    cfg, providers = _resolve_providers(db)
    health_map: dict[str, ProviderHealth] = {k: p.check_health() for k, p in providers.items()}

    pref = (cfg.preferred_provider or "auto").lower()
    active: ProviderHealth | None = None
    mode = "AI_PROVIDER_NOT_CONFIGURED"

    if pref == "deterministic":
        mode = "DETERMINISTIC_GROUNDED"
    elif pref in health_map and health_map[pref].available:
        active = health_map[pref]
        mode = "LIVE_LLM" if pref == "anthropic" else ("PROXY_LLM" if pref == "fcc" else "LOCAL_LLM")
    elif pref == "auto":
        for cand in ("anthropic", "fcc", "ollama"):
            if health_map[cand].available:
                active = health_map[cand]
                mode = "LIVE_LLM" if cand == "anthropic" else ("PROXY_LLM" if cand == "fcc" else "LOCAL_LLM")
                break
    else:
        # Preferred provider unavailable -> check fallback honestly
        fb = (cfg.fallback_provider or "ollama").lower()
        if fb in health_map and health_map[fb].available:
            active = health_map[fb]
            mode = "FALLBACK_LOCAL_LLM" if fb == "ollama" else "FALLBACK_LLM"

    return {
        "active_provider_id": active.provider_id if active else "deterministic",
        "active_provider_display": active.display_name if active else "AI PROVIDER NOT CONFIGURED (Deterministic Grounded Fallback)",
        "active_model": active.active_model if active else "arthadesk-rules-v0.7.4",
        "connection_status": active.connection_status if active else "NOT_CONFIGURED",
        "mode": mode,
        "banner": {
            "ai_provider": active.display_name if active else "AI PROVIDER NOT CONFIGURED",
            "model": active.active_model if active else "Deterministic Fallback",
            "connection": active.connection_status if active else "NOT_CONFIGURED",
            "mode": mode,
        },
        "settings": {
            "preferred_provider": cfg.preferred_provider,
            "preferred_model": cfg.preferred_model,
            "fallback_provider": cfg.fallback_provider,
            "fallback_model": cfg.fallback_model,
            "anthropic_base_url": cfg.anthropic_base_url,
            "anthropic_key_configured": bool(cfg.anthropic_api_key_encrypted or get_settings().anthropic_api_key),
            "fcc_base_url": cfg.fcc_base_url,
            "fcc_key_configured": bool(cfg.fcc_api_key_encrypted or get_settings().fcc_api_key),
            "fcc_model": cfg.fcc_model,
            "ollama_base_url": cfg.ollama_base_url,
            "ollama_model": cfg.ollama_model,
            "web_search_enabled": cfg.web_search_enabled,
            "voice_enabled": cfg.voice_enabled,
            "voice_auto_speak": cfg.voice_auto_speak,
            "memory_enabled": cfg.memory_enabled,
            "response_style": cfg.response_style,
            "preferred_language": cfg.preferred_language,
            "max_output_tokens": cfg.max_output_tokens,
            "daily_token_budget": cfg.daily_token_budget,
            "tokens_used_today": cfg.tokens_used_today,
        },
        "providers": {k: v.to_dict() for k, v in health_map.items()},
    }


async def route_llm_generation(
    db: Session,
    *,
    system_prompt: str,
    messages: list[dict[str, str]],
    user_message: str,
    intent: str,
    tool_outputs: list[dict[str, Any]],
    rag_snippets: list[dict[str, Any]],
    ui_actions: list[dict[str, Any]],
    force_deterministic: bool = False,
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

    # Budget check (Section 20.3)
    if cfg.daily_token_budget > 0 and cfg.tokens_used_today >= cfg.daily_token_budget:
        return synthesize_deterministic_response(
            user_message=user_message,
            intent=intent,
            tool_outputs=tool_outputs,
            rag_snippets=rag_snippets,
            ui_actions=ui_actions,
            provider_notice=f"Daily token budget reached ({cfg.tokens_used_today:,}/{cfg.daily_token_budget:,}).",
        )

    pref = (cfg.preferred_provider or "auto").lower()
    order: list[str] = []
    if pref == "auto":
        order = ["anthropic", "fcc", "ollama"]
    else:
        order.append(pref)
        fb = (cfg.fallback_provider or "ollama").lower()
        if fb in providers and fb not in order:
            order.append(fb)

    errors: list[str] = []
    for pid in order:
        prov = providers.get(pid)
        if not prov:
            continue
        health = prov.check_health()
        if not health.available:
            errors.append(f"{prov.display_name}: {health.connection_status}")
            continue
        res = await prov.generate(
            system_prompt=system_prompt,
            messages=messages,
            max_tokens=cfg.max_output_tokens or 900,
        )
        if res.ok:
            used = (res.input_tokens or 0) + (res.output_tokens or 0)
            if used > 0:
                cfg.tokens_used_today = int(cfg.tokens_used_today or 0) + used
                db.commit()
            return res
        errors.append(f"{prov.display_name}: {res.error}")

    # Graceful outage degradation (Scenario J)
    notice = "AI PROVIDER NOT CONFIGURED / UNAVAILABLE (" + "; ".join(errors[:2]) + ")" if errors else "AI PROVIDER NOT CONFIGURED"
    return synthesize_deterministic_response(
        user_message=user_message,
        intent=intent,
        tool_outputs=tool_outputs,
        rag_snippets=rag_snippets,
        ui_actions=ui_actions,
        provider_notice=notice,
    )
