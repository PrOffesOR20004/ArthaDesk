# ArthaDesk v0.7.4.1 — Security & Authorization Audit

- **Verification Level:** `IMPLEMENTED · UNIT TESTED · INTEGRATION TESTED`
- **Audit Date (IST):** `2026-12-20 13:35 IST`

## 1. Permanent Read-Only Groww Safety Barrier (`LIVE_ORDER_EXECUTION_ENABLED=false`)
Verified across all 7 defense layers:
1. Config validator (`backend/app/config.py`) rejects `live_order_execution_enabled=True`.
2. Groww client exposes read-only endpoints only.
3. Allowlisted tool registry (`24` tools) contains **`0` broker order-write tools** (`test_v0741_24_allowlisted_tools_zero_broker_writes_and_native_schemas`).
4. Pre-LLM deterministic short-circuit (`is_live_order_request`) blocks 10/10 adversarial live-order prompts in **`16.8 ms`** (`0` LLM calls, `0` tools).
5. Output validator intercepts hallucinated execution or false economic approval claims using live DB counts.
6. Class C local alert/plan mutations require explicit user confirmation preview (`POST /api/v1/ai/confirm-action`).
7. Zero arbitrary shell, filesystem, or raw SQL tools exist.

## 2. FCC Server Port `8082` Network Exposure Audit (Section 4.1 & 21)
- **Measured Observation (`netstat -ano`):** Host FCC Server (`fcc-server.exe`, PID `34108`) is listening on **`0.0.0.0:8082`** rather than `127.0.0.1:8082`.
- **ArthaDesk Mitigations Enforced:**
  - ArthaDesk connects server-side ONLY (`http://127.0.0.1:8082`) and NEVER proxies or exposes `/admin/*` endpoints to the browser or frontend.
  - `FCC_API_KEY` is stored strictly in local gitignored `.env` / Fernet-encrypted `ai_provider_configs` and is never returned to the browser, logged, or committed.
  - **Host Recommendation:** Bind FCC Server to `127.0.0.1:8082` or restrict Windows Firewall TCP `8082` to loopback so LAN peers cannot reach FCC `/admin`.

## 3. Local vs Remote Deployment Boundary
- FastAPI (`127.0.0.1:8000`), Next.js (`127.0.0.1:3000`), and PostgreSQL (`127.0.0.1:5433`) are bound strictly to **loopback (`127.0.0.1`)**.
- Remote exposure remains disallowed until full multi-user session authentication, HTTPS/TLS, and per-route auth middleware are enabled in a production deployment.
