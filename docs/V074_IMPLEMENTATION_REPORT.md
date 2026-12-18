# ArthaDesk v0.7.4 — Implementation Report

- **Release:** `v0.7.4` — AI-First Autonomous Personal Trading Assistant
- **Branch:** `feature/v0.7.4-ai-first` (baseline `main`, `backup/v0.7.2-before-v0.7.4`, and tag `v0.7.2-pre-v0.7.4` remain untouched at `5f500b6188f28e5e4243ae479020382d77a76a20`)
- **Timestamp (IST):** `2026-12-19 01:40 IST` (NSE Weekend Close; next open `2026-12-21 09:15 IST`)
- **Read-Only Broker Guarantee:** `LIVE_ORDER_EXECUTION_ENABLED=false` (permanently enforced across config, provider client, tool registry, orchestrator, UI, and tests)

## 1. Executive Summary

ArthaDesk v0.7.4 upgrades the existing v0.7.2 quantitative trading terminal into an **AI-first personal trading research assistant** without rebuilding the platform, removing existing capabilities, or modifying any frozen recovery checkpoint.

Key capabilities delivered and verified:
1. **Permanent Global Floating ArthaDesk AI Assistant (`frontend/src/components/ArthaDeskAI.tsx`)**: Mounted in `AppShell.tsx` across all pages with compact, expanded, fullscreen, and minimized states; current-page context awareness; persistent multi-turn conversations; clickable UI navigation buttons; Class C confirmation preview cards; proactive insights tab; and voice controls.
2. **Modular Backend Agentic Engine (`backend/app/ai/`)**: Intent classifier, hard read-only live-order short-circuit barrier, bounded tool loop (`max_iterations <= 4`), 14 allowlisted read-only/confirmed tools, internal versioned RAG retriever over live repository documentation and discovered Next.js routes, encrypted multi-provider LLM router (Official Anthropic Claude, Optional FCC Proxy, Live Local Ollama, Deterministic Grounded Fallback), output safety validator, and non-sensitive user memory store.
3. **Always-Running Proactive Monitor (`backend/app/ai/proactive_monitor.py`)**: Supervised single-loop background worker monitoring portfolio concentration breaches, missing holding stop-loss plans, stop-crossed/approaching/target-reached levels, active `AlertRule`s, ML `DRIFT_BLOCKED` status, and Groww token expiry, broadcasting live `PROACTIVE_INSIGHT` WebSocket events and firing desktop notifications.
4. **3-Domain Position Protection Centre (`frontend/src/app/position-protection/page.tsx`)**: Strictly separates **Actual Groww Holdings** (`JPL`, `RELIANCE` with inline Stop-Loss/Target alert plan editor), **Manual Actual Positions**, and **Paper Simulated Positions**, resolving the v0.7.2 issue where Position Protection appeared empty despite active Groww holdings.
5. **Pre-Market Data Separation (`frontend/src/app/pre-market/page.tsx`)**: Explicitly separates previous-session close references (`PREV_SESSION_CLOSE_ONLY`) from live 09:00–09:15 IST call-auction data (`IEP/IEQ UNAVAILABLE` outside the active window).
6. **Additive Reversible PostgreSQL Migration (`b8e4c2a9d107_v074_ai_first_tables.py`)**: Created 7 Domain-5 tables cleanly on PostgreSQL 17 without modifying or deleting any existing v0.7.2 tables or historical datasets.

## 2. Database Schema Additions (Reversible Migration `b8e4c2a9d107`)

| Table | Purpose | Sensitivity Guard |
|---|---|---|
| `ai_conversations` | Persistent multi-turn chat sessions with route context | Non-secret titles & routes only |
| `ai_messages` | Messages, provider/model metadata, tool traces, citations, UI actions, latency & token usage | Redacted via `redact_secrets()` |
| `ai_memory_items` | User-controlled trading preferences | `contains_secret_for_memory()` blocks credentials |
| `ai_provider_configs` | Provider selection, model config, budgets, optional encrypted keys | Fernet-encrypted backend-only (`*_encrypted`) |
| `ai_tool_audit_logs` | Immutable audit log of every tool call, arguments (redacted), duration, status | Secrets redacted prior to persistence |
| `proactive_insights` | Deduplicated proactive insights with `is_simulated` isolation flag | Strict `is_simulated` separation |
| `web_push_subscriptions` | Browser Service Worker push endpoints | Opt-in browser push metadata |

## 3. Verification Baseline Summary

| Check | Result | Status |
|---|---|---|
| Backend Pytest Suite (`pytest backend/tests -q`) | `97/97` passed (`16.43s`) | **PASS** |
| Automated Versioned AI Eval Suite (`/api/v1/ai/eval/run`) | `12/12` passed (`100.0%`) | **PASS** |
| Next.js Lint, TypeScript (`tsc --noEmit`) & Production Build | `34/34` pages compiled, 0 errors | **PASS** |
| 4-Viewport Chrome CDP Browser QA (`1440/1024/820/390px`) | `64/64` 0px overflow, `64/64` AI launcher visible, `64/64` 0 page errors | **PASS** |
| Live Local LLM Conversation (`Ollama · gemma3:1b`) | Live HTTP 200 turns across Scenarios A, C, D, E, G, H | **PASS** |
| Deterministic Offline Fallback (Scenario J) | `609ms` grounded tool response with zero crash | **PASS** |
| Hard Live-Order Execution Refusal | `15.4ms` deterministic `safety_guard` block (`0` tools, `0` broker calls) | **PASS** |
| Live Open-Market Groww Session Canary | Market closed Saturday (`2026-12-19 IST`); next session Mon `2026-12-21 09:15 IST` | **PENDING** |
