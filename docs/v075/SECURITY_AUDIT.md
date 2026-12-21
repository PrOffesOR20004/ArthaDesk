# ArthaDesk v0.7.5 — Security & Read-Only Financial Safety Audit

- **Date:** 2026-12-21 22:22 IST
- **Status:** **Passed (Local Private Deployment) · 0 Real Secrets Leaked**

## Audit Checklist
| Control | Result | Evidence |
|---|---|---|
| `LIVE_ORDER_EXECUTION_ENABLED=false` | **PASS** | Verified in `.env`, `config.py`, `GrowwAPIClient._assert_read_only_http_request`, AI safety guard, UI badges, and pytest |
| Groww Order-Write Blocklist | **PASS** | All non-GET requests (except `POST /v1/token/api/access`) and all `/order/create|modify|cancel`, `/smart-order`, `/gtt` paths raise `LiveExecutionProhibitedError` |
| Tracked Git Secret Scan (`343` files) | **PASS** | `0` real credentials, `0` `.env` files tracked, `0` Groww JWTs or private keys (only 1 synthetic test dummy string `sk-ant-api03-TEST...` inside unit test `test_v074_ai_first_assistant.py`) |
| Credential Storage | **PASS** | Fernet-encrypted backend-only (`broker_connections`), masked in all API responses, never sent to frontend or localStorage |
| CORS & Local Binding | **PASS** | Restricted to localhost / configured `FRONTEND_ORIGIN`; FastAPI bound to `127.0.0.1:8000`, Next.js to `127.0.0.1:3000`, PostgreSQL to `127.0.0.1:5433` |
| Input & Navigation Validation | **PASS** | Pydantic request schemas, SQLAlchemy parameterized queries (0 raw user SQL interpolation), AI router navigation restricted strictly to discovered internal Next.js routes |
| Public Internet Exposure | **BLOCKED (Private Only)** | Single-user local research terminal; do not expose publicly without external TLS reverse proxy & multi-user auth |
