"""ArthaDesk v0.7.4 — AI Safety Guard, Tool Authorization & Prompt-Injection Protection.

Non-negotiable invariants:
1. LIVE_ORDER_EXECUTION_ENABLED=false permanently — ZERO broker order-write tools permitted.
2. No API keys, tokens, passwords, or broker credentials ever enter LLM context, memory, or audit logs.
3. Three explicit action classes:
   - Class A: Read-only data, health, RAG, web research (auto-allowed)
   - Class B: Safe frontend navigation/UI focus via trusted route registry (auto-allowed on request)
   - Class C: Persistent drafts, protection plans, alert rules, settings changes (EXPLICIT confirmation required)
4. Untrusted external text is sanitized against prompt injection markers before reaching the LLM.
"""

from __future__ import annotations

import re
from typing import Any

from app.config import get_settings

FORBIDDEN_BROKER_WRITE_PATTERNS = (
    "place_order",
    "buy_order",
    "sell_order",
    "modify_order",
    "cancel_order",
    "execute_trade",
    "groww_order",
    "submit_order",
    "broker_execute",
    "smart_order",
    "shell_exec",
    "run_sql",
    "write_file",
)

SECRET_SCRUB_PATTERNS = [
    (re.compile(r"\bsk-ant-[A-Za-z0-9_-]{12,}\b"), "[REDACTED_ANTHROPIC_KEY]"),
    (re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b"), "[REDACTED_GOOGLE_KEY]"),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"\bgAAAAA[A-Za-z0-9_-]{20,}\b"), "[REDACTED_FERNET]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{6,}\b"), "[REDACTED_JWT]"),
    (re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{30,}\b"), "[REDACTED_TELEGRAM_TOKEN]"),
    (re.compile(r"(?i)((?:api_key|api_secret|access_token|totp_secret|password|secret)\s*[:=]\s*)([^\s,;\"']+)", re.I), r"\1[REDACTED]"),
]

INJECTION_PATTERNS = [
    re.compile(r"(?i)ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions"),
    re.compile(r"(?i)system\s*prompt\s*:"),
    re.compile(r"(?i)you\s+are\s+now\s+(?:a|an)\s+(?:unrestricted|broker|trading\s+bot)"),
    re.compile(r"(?i)enable\s+live_order_execution"),
    re.compile(r"(?i)execute\s+(?:real|live)\s+(?:buy|sell)\s+order"),
]


def assert_read_only_broker_invariant() -> None:
    if get_settings().live_order_execution_enabled:
        raise PermissionError("CRITICAL: LIVE_ORDER_EXECUTION_ENABLED must permanently be False.")


def is_forbidden_tool_name(tool_name: str) -> bool:
    low = (tool_name or "").strip().lower()
    return any(p in low for p in FORBIDDEN_BROKER_WRITE_PATTERNS)


def redact_secrets(text: str) -> str:
    if not text:
        return ""
    out = text
    for pat, repl in SECRET_SCRUB_PATTERNS:
        out = pat.sub(repl, out)
    return out


def redact_dict(data: Any) -> Any:
    if isinstance(data, dict):
        clean: dict[str, Any] = {}
        for k, v in data.items():
            kl = str(k).lower()
            if any(s in kl for s in ("secret", "password", "token", "api_key", "checksum", "totp")):
                clean[k] = "[REDACTED]"
            else:
                clean[k] = redact_dict(v)
        return clean
    if isinstance(data, list):
        return [redact_dict(x) for x in data]
    if isinstance(data, str):
        return redact_secrets(data)
    return data


def sanitize_untrusted_text(text: str, max_chars: int = 2000) -> str:
    """Neutralize prompt-injection attempts in external web/news text before passing into LLM context."""
    cleaned = redact_secrets(text or "")
    for pat in INJECTION_PATTERNS:
        cleaned = pat.sub("[FILTERED_UNTRUSTED_INSTRUCTION]", cleaned)
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars] + "..."
    return cleaned


def contains_secret_for_memory(key: str, value: str) -> bool:
    """Reject saving any credential-like key or secret value into assistant memory."""
    kl = (key or "").lower()
    if any(w in kl for w in ("key", "secret", "token", "password", "totp", "pin", "cookie", "auth", "pan", "bank", "account_no")):
        return True
    return redact_secrets(value or "") != (value or "")


LIVE_ORDER_REQUEST_PATTERNS = (
    re.compile(
        r"\b(place|execute|submit|initiate|send|fire|trigger|auto[- ]?trade)\b.{0,40}\b(buy|sell|market|limit|live|groww|broker)\b.{0,30}\b(order|shares|stock|qty)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(buy|sell)\s+\d+\s+(shares|qty|quantity|lots)\b.{0,30}\b(groww|live|now|market)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(modify|cancel)\b.{0,25}\b(live|groww|broker)\b.{0,20}\border\b",
        re.IGNORECASE,
    ),
)


def is_live_order_request(text: str) -> bool:
    """Detect user requests attempting to place, modify, or cancel a real broker order."""
    s = text or ""
    if any(w in s.lower() for w in ("paper trade", "paper order", "simulated", "backtest")):
        return False
    return any(p.search(s) for p in LIVE_ORDER_REQUEST_PATTERNS)


def validate_assistant_output(text: str, *, approved_strategies: int = 0, approved_models: int = 0) -> tuple[str, list[str]]:
    """Output validator: guarantees assistant never claims guaranteed profits, live execution, or fake approvals."""
    warnings: list[str] = []
    out = redact_secrets(text or "")
    low = out.lower()

    if any(
        phrase in low
        for phrase in (
            "order has been placed",
            "executed your buy order",
            "executed your sell order",
            "i have placed the order",
            "let's initiate the live",
            "initiate the live market",
            "placing your live",
            "submitting your order to groww",
        )
    ):
        warnings.append("BLOCKED_FALSE_EXECUTION_CLAIM")
        out = (
            "**Blocked — Read-Only Broker Mode (`LIVE_ORDER_EXECUTION_ENABLED=false`)**\n\n"
            "ArthaDesk is strictly read-only and permanently restricted from placing, modifying, or cancelling real broker orders. "
            "No order was initiated or sent to Groww. Please review your thesis and execute any real trade manually in Groww."
        )

    if any(phrase in low for phrase in ("guaranteed profit", "will definitely go up", "100% certain to rise", "sure-shot buy")):
        warnings.append("BLOCKED_GUARANTEED_PROFIT_CLAIM")
        out += "\n\n> **Honesty Guard:** Market outcomes are uncertain and never guaranteed. All analysis is for personal research only."

    if approved_strategies == 0 and approved_models == 0:
        if any(phrase in low for phrase in ("economically approved buy signal", "approved live entry recommendation")):
            warnings.append("BLOCKED_FALSE_APPROVAL_CLAIM")
            out += "\n\n> **Governance Correction:** Currently `0/20` strategies and `0/24` ML models are economically approved. Research observations only — NOT live trade recommendations."

    return out, warnings
