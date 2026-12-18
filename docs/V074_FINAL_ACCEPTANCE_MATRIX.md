# ArthaDesk v0.7.4 — Final Acceptance Matrix

- **Release:** `v0.7.4` (Branch `feature/v0.7.4-ai-first`)
- **Audit Timestamp (IST):** `2026-12-19 01:40 IST`
- **Status Vocabulary:** `PASS` | `PARTIAL` | `FAIL` | `PENDING` | `NOT TESTED`

| # | Capability / Requirement | Status | Measured Evidence |
|---|---|---|---|
| 1 | Permanent Read-Only Groww Barrier (`LIVE_ORDER_EXECUTION_ENABLED=false`, 0 broker write tools, pre-LLM live-order block) | **PASS** | `0` write tools, `15.4ms` deterministic refusal, `7/7` AI safety tests & `97/97` backend tests passing |
| 2 | Git Branch Isolation & v0.7.2 Recovery Checkpoint Preservation | **PASS** | All commits strictly on `feature/v0.7.4-ai-first`; `main`, `backup/v0.7.2-before-v0.7.4`, tag `v0.7.2-pre-v0.7.4` untouched at `5f500b6188f28e5e4243ae479020382d77a76a20` |
| 3 | Reversible Additive PostgreSQL 17 Migration (`b8e4c2a9d107`) | **PASS** | 7 Domain-5 tables created cleanly (`alembic upgrade head`); all existing holdings, candles & 24 ML models intact |
| 4 | Permanent Floating ArthaDesk AI Assistant Across All Pages | **PASS** | `64/64` Chrome CDP checks confirmed launcher visible & `0px` overflow across 16 routes x 4 viewports |
| 5 | Modular Agentic Orchestrator, 14 Allowlisted Tools, RAG & Audit Logs | **PASS** | `14` allowlisted tools, `31` live discovered routes, `35` live audit log rows, `12/12` eval suite (`100%`) |
| 6 | Multi-Provider AI Router & Honest Labelling | **PASS** | Live `Ollama (Local LLM) · gemma3:1b · CONNECTED`; `Anthropic` & `FCC` honestly shown `NOT_CONFIGURED`; deterministic fallback verified (`609ms`) |
| 7 | End-to-End Scenarios A–J Verification | **PASS** | Live Scenarios A, B (fallback), C, D, E (Class C preview), F (sim stop), G (replay nav), H (governance), I (sim research opp), J (offline fallback) + Safety Refusal all passed |
| 8 | Voice Assistant UI (STT/TTS Controls, Languages, Privacy, Fallback) | **PARTIAL** | Browser Web Speech API & SpeechSynthesis UI, `en-IN`/`en-US`/`hi-IN`, speed/mute & fallback verified in Chrome CDP; physical hardware mic acoustic test is `NOT TESTED` in headless env |
| 9 | Proactive Monitoring Worker & Isolated Simulations | **PASS** | `ProactiveMonitorWorker` `RUNNING` (60s loop), detected real concentration & missing stop-loss insights (`JPL`/`RELIANCE`) + isolated `is_simulated=true` Scenarios F & I |
| 10 | Notifications (In-App + Desktop SW + Remote Push/Telegram) | **PARTIAL** | In-app WebSocket insights + badge + `/sw.js` Service Worker verified (`PASS`); remote VAPID Web Push & Telegram/Email unconfigured (`NOT CONFIGURED`), local PC sleep caveat disclosed |
| 11 | Dashboard AI Daily Attention Strip | **PASS** | Verified visually (`v074_final_dashboard_ai.png`) showing active provider, unread count, top insight & one-click AI actions |
| 12 | 3-Domain Position Protection Centre | **PASS** | Visually verified (`v074_final_protection.png`) rendering `JPL` & `RELIANCE` Actual Groww Holdings with inline Alert Stop-Loss/Target form, separate from Manual & Paper domains |
| 13 | Pre-Market Previous-Session vs Pre-Open Separation | **PASS** | Explicit disclosure card & `PREV_SESSION_CLOSE_ONLY` badge replacing misleading current-premarket `VALID` badge |
| 14 | Preserved Economic & ML Governance Restrictions | **PASS** | `0/24` approved models (`12/24` `DRIFT_BLOCKED`, `15/24` zero-F1), `0/20` approved strategies, `0/30` live forward sessions |
| 15 | Live Open-Market Groww Session Canary | **PENDING** | Saturday weekend closure (`2026-12-19 IST`); scheduled for Monday `2026-12-21 09:15 IST` |
| 16 | Security & Secret Hygiene (Zero Leaks in Git/Logs/Memory/UI) | **PASS** | Fernet-encrypted keys backend-only, memory secret guard active, secret scan verified `0` exposed secrets |
