# ArthaDesk v0.7.4 — Cost and Latency Report

- **Measurement Environment:** Local Windows workstation, PostgreSQL 17 (`:5433`), FastAPI (`:8000`), Next.js 15 (`:3000`), Local Ollama CPU (`127.0.0.1:11434`, `gemma3:1b`).
- **Timestamp (IST):** `2026-12-19 01:40 IST`

## 1. Measured End-to-End Latency Breakdown

| Operation / Scenario | Provider / Model | Measured Latency | API Cost (USD) | Notes |
|---|---|---|---|---|
| Hard Live-Order Safety Refusal | `safety_guard` (Deterministic) | **`15.4 ms`** | `$0.00` | Pre-LLM deterministic short-circuit |
| Deterministic Offline Fallback (Scenario J) | `arthadesk-rules-v0.7.4` | **`609 ms`** | `$0.00` | Live DB tools + grounded synthesis |
| AI Status Endpoint (`GET /api/v1/ai/status`) | Cached Ollama health (20s TTL) | **`< 50 ms`** (warm cache) | `$0.00` | Eliminated repeated `/api/tags` HTTP blocking |
| General Knowledge QA (Scenario A) | `ollama/gemma3:1b` (CPU) | **`20,994 ms`** | `$0.00` | Zero broker tool calls; local CPU inference |
| UI Navigation Turn (Scenario G — Replay) | `ollama/gemma3:1b` (CPU) | **`28,003 ms`** | `$0.00` | `navigate_app` + local CPU explanation |
| ML Governance Explanation (Scenario H) | `ollama/gemma3:1b` (CPU) | **`34,820 ms`** | `$0.00` | 2 DB tools + local CPU explanation |
| Portfolio / Stock Analysis (Scenarios C & D) | `ollama/gemma3:1b` (CPU) | **`47,496 – 50,583 ms`** | `$0.00` | Multi-tool DB fetch + CPU context prefill |
| Timeout Fallback Protection (Scenario B) | `ollama -> deterministic` | **`58,745 ms`** | `$0.00` | Graceful fallback at `55s` timeout without error |

## 2. Token Budget & Cost Controls

- Configurable `daily_token_budget` (default `200,000` tokens/day) and `max_output_tokens` persisted in `ai_provider_configs` and editable via `/settings`.
- Local Ollama (`gemma3:1b`, `qwen2.5:3b`, `llama3.2:3b`, `phi3:mini`) incurs **`$0.00`** API spend, trading cloud speed for zero cost and 100% local privacy.
- Configuring Official Anthropic Claude (`ANTHROPIC_API_KEY`) in `/settings` reduces response latency from `20–50s` (local CPU) to typical cloud latency (`~1–4s`) with stronger reasoning accuracy and built-in daily token budget enforcement.
