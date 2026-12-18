"""Deterministic Grounded Fallback Provider (Scenario J — Provider Unavailable Resilience).

When external LLM providers (Anthropic, FCC, Ollama) are unconfigured or offline,
synthesizes strictly grounded responses directly from verified tool outputs & RAG snippets
while honestly disclosing that no LLM provider is currently active.
Never fabricates facts, predictions, or AI opinions.
"""

from __future__ import annotations

import time
from typing import Any

from app.ai.providers.base import AIProviderResult


def synthesize_deterministic_response(
    *,
    user_message: str,
    intent: str,
    tool_outputs: list[dict[str, Any]],
    rag_snippets: list[dict[str, Any]],
    ui_actions: list[dict[str, Any]],
    provider_notice: str | None = None,
) -> AIProviderResult:
    t0 = time.perf_counter()
    lines: list[str] = []

    if provider_notice:
        lines.append(f"> **AI Provider Status:** {provider_notice} — responding directly from verified ArthaDesk backend tools.")

    if tool_outputs:
        lines.append(f"### Verified ArthaDesk Data ({intent.replace('_', ' ').title()})")
        for item in tool_outputs:
            tname = item.get("tool")
            res = item.get("result") or {}
            if isinstance(res, dict) and res.get("summary"):
                lines.append(f"- **{tname}:** {res['summary']}")
            elif isinstance(res, dict):
                compact = ", ".join(
                    f"`{k}`={v}"
                    for k, v in list(res.items())[:8]
                    if not isinstance(v, (dict, list)) and v is not None
                )
                lines.append(f"- **{tname}:** {compact or 'Completed'}")

    if rag_snippets:
        lines.append("\n### Internal ArthaDesk Knowledge")
        for sn in rag_snippets[:2]:
            lines.append(f"- **{sn.get('source')}**: {sn.get('excerpt', '')[:260]}")

    if ui_actions:
        nav_labels = ", ".join(f"`{a.get('route')}` ({a.get('label')})" for a in ui_actions if a.get("route"))
        if nav_labels:
            lines.append(f"\n**Navigation Ready:** {nav_labels}")

    if not tool_outputs and not rag_snippets:
        lines.append(
            "No live LLM provider (Anthropic Claude, FCC Proxy, or local Ollama) is currently reachable to answer open-ended general questions. "
            "Configure a provider in **Settings → AI Provider Configuration** or start local Ollama, while all deterministic ArthaDesk market, portfolio, risk, and alert tools continue working normally."
        )

    lines.append("\n_Safety note: ArthaDesk is strictly read-only (`LIVE_ORDER_EXECUTION_ENABLED=false`). Real trades are always placed manually in Groww._")

    return AIProviderResult(
        ok=True,
        content="\n".join(lines).strip(),
        provider_id="deterministic",
        provider_display="Deterministic Grounded Engine (No LLM)",
        model="arthadesk-rules-v0.7.4",
        mode="DETERMINISTIC_GROUNDED",
        latency_ms=(time.perf_counter() - t0) * 1000.0,
        estimated_cost_usd=0.0,
    )
