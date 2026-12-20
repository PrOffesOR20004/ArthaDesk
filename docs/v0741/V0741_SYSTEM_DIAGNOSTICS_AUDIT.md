# ArthaDesk v0.7.4.1 — System Diagnostics & Antigravity Repair Handoff Audit

- **Verification Level:** `IMPLEMENTED · UNIT TESTED · INTEGRATION TESTED`
- **Endpoints Verified (`HTTP 200`):** `GET /api/v1/ai/diagnostics`, `POST /api/v1/ai/diagnostics/repair-prompt`

## 1. Live Service-by-Service Registry (`18` Core Services Tracked)
Live `GET /api/v1/ai/diagnostics` returned `overall_status=DEGRADED` honestly (never falsely green when ML models are drift-blocked or market is closed):
- **PASS:** FastAPI Backend, PostgreSQL 17 (`12,855` instruments), Broker Read-Only Safety Barrier, Proactive Monitor Worker, FCC Server Gateway (`803` models), FCC Upstream NVIDIA NIM (`66` models), FCC Upstream OpenRouter (`730` models), Local Ollama Fallback.
- **DEGRADED:** Whole-Market NSE Coverage (`177` no-LTP, `TATAMOTORS` mapping issue), ML Model Registry (`12/24` `DRIFT_BLOCKED`), Strategy Engine (`0/20` economically validated), FCC Port `8082` binding audit (`0.0.0.0:8082` observed on host), Groww Token (`EXPIRED` past Sunday 06:00 IST daily expiry).
- **PENDING:** Groww Live Session Canary & Forward Validation (`0/30` sessions) — NSE Weekend Close.
- **NOT_CONFIGURED:** Official Anthropic Direct API (optional), Remote VAPID Web Push, External Telegram/Email Dispatch.

## 2. Antigravity Repair Handoff Workflow
- Zero arbitrary shell/filesystem/code-mutation tools exist in ArthaDesk AI.
- Live Scenario `S6_antigravity_handoff_fcc` executed `get_system_diagnostics` + `generate_antigravity_fix_prompt`, returning `antigravity_prompt_present=True` with structured finding ID, classification, verified endpoint, exact evidence, safety constraints, and a one-click **`Copy Fix Prompt for Antigravity`** button in `ArthaDeskAI.tsx`.
