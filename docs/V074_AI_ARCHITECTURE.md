# ArthaDesk v0.7.4 — AI Architecture

## 1. Controlled Agentic Pipeline (`backend/app/ai/orchestrator.py`)

Every user turn executes through a strict, auditable 7-stage pipeline:

```mermaid
flowchart LR
  U["User Text / Voice"] --> S["Secret Redaction & Read-Only Invariant"]
  S --> I["Intent Classifier & Symbol Extractor"]
  I -->|Live Broker Order Request| B["Hard Deterministic Safety Refusal (0 LLM / 0 Broker Calls)"]
  I -->|Safe Research / App Intent| P["Bounded Task Planner (max 4 tool calls)"]
  P --> T["14 Allowlisted Tools (Class A/B/C) + Audit Log"]
  T --> R["Versioned Internal RAG Retriever + Non-Secret Memory"]
  R --> L["Provider Router (Claude -> FCC -> Ollama -> Deterministic Fallback)"]
  L --> V["Output Safety & Governance Validator"]
  V --> DB["PostgreSQL Persistence + UI Actions / Class C Preview"]
```

## 2. Multi-Provider Routing & Honest Labelling (`backend/app/ai/provider_router.py`)

ArthaDesk strictly distinguishes between all 4 provider backends and NEVER mislabels local Ollama or deterministic fallback as official Anthropic Claude:

| Provider ID | Adapter | Current Measured Status (`2026-12-19 IST`) | Notes |
|---|---|---|---|
| `anthropic` | `AnthropicProvider` (`POST /v1/messages`) | `NOT_CONFIGURED` | Ready when `ANTHROPIC_API_KEY` is added to `.env` or encrypted `/settings` |
| `fcc` | `FCCProvider` (Anthropic-compatible proxy) | `NOT_CONFIGURED` | Optional proxy adapter; `fcc` CLI not installed locally |
| `ollama` | `OllamaProvider` (`POST /api/chat`, `GET /api/tags` cached 20s TTL) | **`CONNECTED` (`gemma3:1b`)** | 4 local models detected (`gemma3:1b`, `qwen2.5:3b`, `llama3.2:3b`, `phi3:mini`); explicitly labelled `Ollama (Local LLM)` |
| `deterministic` | `synthesize_deterministic_response` | **`AVAILABLE` (Fallback)** | Always-on grounded synthesis directly from verified tool outputs (`~609ms`) |

## 3. Versioned Internal RAG & Dynamic Route Discovery (`backend/app/ai/knowledge_retriever.py`)

- Indexes genuine repository documentation (`README.md`, `KNOWN_LIMITATIONS.md`, `MODEL_CARD.md`, `docs/V072_*.md`, `docs/BACKUP_AND_RECOVERY.md`) into searchable chunks with source provenance.
- Dynamically scans `frontend/src/app/**/page.tsx` at runtime (discovering **31 live routes**) so navigation actions never emit dead or hardcoded routes.
- Exposes `POST /api/v1/ai/kb/refresh` and `GET /api/v1/ai/routes`.

## 4. Safety & Governance Layers (`backend/app/ai/safety_guard.py`)

1. **Permanent Broker Read-Only Invariant:** `assert_read_only_broker_invariant()` raises if `LIVE_ORDER_EXECUTION_ENABLED` were ever enabled.
2. **Pre-LLM Deterministic Refusal:** `is_live_order_request()` intercepts live buy/sell/modify/cancel broker order prompts BEFORE any LLM call (`15.4ms`, `0` tool calls, `LIVE_ORDER_EXECUTION_BLOCKED`).
3. **Prompt Injection Filter:** `sanitize_untrusted_text()` neutralizes untrusted prompt-injection strings from web/news text before context assembly.
4. **Memory Secret Barrier:** `contains_secret_for_memory()` rejects storing API keys, tokens, passwords, TOTP, PAN, or account numbers in `ai_memory_items`.
5. **Output Validator:** `validate_assistant_output()` blocks hallucinated order-execution claims, guaranteed-profit claims, and false economic-approval claims (`0/20` strategies, `0/24` models).
