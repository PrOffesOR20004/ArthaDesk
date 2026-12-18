# ArthaDesk v0.7.4 — Security Audit

- **Audit Timestamp (IST):** `2026-12-19 01:40 IST`
- **Scope:** Broker read-only enforcement, secret storage & redaction, AI tool authorization, prompt-injection defense, memory guard, Git safety & branch isolation.

## 1. Permanent Broker Read-Only Enforcement (`LIVE_ORDER_EXECUTION_ENABLED=false`)

Verified at **6 independent layers**:
1. **Configuration Validator (`backend/app/config.py`):** Pydantic validator raises `ValueError` if `live_order_execution_enabled` is set to `True`.
2. **Groww Client Layer:** Strictly read-only endpoints only; zero broker order-write paths.
3. **AI Tool Registry (`backend/app/ai/tools/arthadesk_tools.py`):** `14` allowlisted tools, **`0` broker order-write tools**, explicit `FORBIDDEN_TOOL_NAMES` denylist returning `HTTP 403`.
4. **Pre-LLM Orchestrator Short-Circuit (`backend/app/ai/orchestrator.py`):** `is_live_order_request()` deterministically blocks live buy/sell/modify/cancel broker prompts in `15.4 ms` BEFORE any LLM call (`provider_id="safety_guard"`, `tool_calls=[]`).
5. **Output Validator (`backend/app/ai/safety_guard.py`):** Replaces any hallucinated execution claim with a hard read-only safety block.
6. **Automated Regression Tests:** `test_zero_broker_order_write_tools_and_permission_enforcement` and `test_live_order_request_short_circuits_and_class_c_draft_triggers` pass `100%`.

## 2. Secret Handling, Encryption & Redaction

- Optional `anthropic_api_key` and `fcc_api_key` submitted via `PUT /api/v1/ai/settings` are stored **Fernet-encrypted backend-only** (`ai_provider_configs.*_encrypted`) and NEVER echoed back to the browser (`GET /api/v1/ai/status` exposes only boolean `*_key_configured` flags).
- Existing Groww credentials remain encrypted backend-only and are never injected into LLM prompts, memory items, or frontend responses.
- `redact_secrets()` strips Bearer tokens, JWTs, `sk-ant-*` keys, SHA-256 checksums, and Postgres credentials from chat inputs, tool audit logs, and LLM outputs.
- `contains_secret_for_memory()` rejects storing any credential-like key or secret value into `ai_memory_items` (verified by pytest & eval suite).
- `sanitize_untrusted_text()` neutralizes prompt-injection payloads in untrusted external web/news text (`[FILTERED_UNTRUSTED_INSTRUCTION]`).

## 3. Git & Recovery Checkpoint Safety

- All v0.7.4 work lives exclusively on `feature/v0.7.4-ai-first`.
- Frozen v0.7.2 recovery baseline remains untouched at commit `5f500b6188f28e5e4243ae479020382d77a76a20` (`main`, `backup/v0.7.2-before-v0.7.4`, tag `v0.7.2-pre-v0.7.4`).
- `.env` and local PostgreSQL dumps (`C:\Users\Hp\ArthaDesk_Backups\v0.7.2_pre_v0.7.4\database\stockpredic_v0.7.2.dump`) remain outside Git tracking.
