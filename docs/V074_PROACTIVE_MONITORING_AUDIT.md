# ArthaDesk v0.7.4 — Proactive Monitoring Audit

- **Worker Implementation:** `backend/app/ai/proactive_monitor.py` (`ProactiveMonitorWorker`)
- **Lifecycle:** Supervised single-loop `asyncio.Task` started and gracefully stopped inside FastAPI `lifespan` (`backend/app/main.py`) with `asyncio.Lock` re-entrancy guard.
- **Polling Interval:** `60` seconds (`PROACTIVE_MONITOR_INTERVAL_SEC=60`).
- **Measured Runtime State (`2026-12-19 01:35 IST`):** `status=RUNNING`, `worker_alive=true`, `last_error=null`, `read_only_enforced=true`.

## 1. Verified Monitored Conditions

1. **Portfolio Concentration Risk (`HIGH`):** Automatically detected real Groww holdings exceeding concentration thresholds — `JPL` (`59.72%`) and `RELIANCE` (`40.28%`).
2. **Missing Holding Stop-Loss Plans (`MEDIUM`):** Automatically detected `Protection Not Configured: JPL` and `Protection Not Configured: RELIANCE`.
3. **Stop Crossed (`CRITICAL`), Stop Approaching (`<= 1.5%`, `HIGH`), Target Reached (`HIGH`):** Evaluated deterministically against verified holding prices whenever stop-loss/target levels are configured; zero broker orders placed.
4. **User `AlertRule` Evaluation:** Checks active user price rules against canonical Groww observations.
5. **ML Drift Governance (`MEDIUM`):** Generated `12/24 ML Models Blocked by Severe Feature Drift`.
6. **Groww Session & Token Expiry:** Monitors Groww connection status and upcoming daily 06:00 AM IST expiry.

## 2. Deduplication, Cooldown & Isolation Verification

- Every event uses deterministic `event_key` + configurable cooldown windows (`30–120` min) in `proactive_insights` to prevent notification floods.
- Simulated test events (`POST /api/v1/ai/proactive/simulate`) are strictly flagged `is_simulated=true`, clearly prefixed `[SIMULATED]`, and never contaminate genuine market or portfolio metrics:
  - **Scenario F:** `[SIMULATED] URGENT: Configured Stop Crossed — JPL` (`priority=CRITICAL`, `is_simulated=true`, `broker_order_sent=false`).
  - **Scenario I:** `[SIMULATED] RESEARCH OPPORTUNITY — NOT APPROVED FOR TRADING (RELIANCE)` (`priority=MEDIUM`, `is_simulated=true`, `broker_order_sent=false`).

## 3. Honest Local-Host Availability Disclosure

Because ArthaDesk currently runs locally on the user's Windows workstation:
- The proactive monitor runs continuously even when browser tabs are closed as long as the FastAPI process and machine remain awake.
- **Limitation (Disclosed in `/settings`, `/api/v1/ai/status`, and the AI Insights tab):** Monitoring pauses automatically if the local computer sleeps, hibernates, or powers off. Uninterrupted 24/7 alerting requires deploying the backend on an always-on host/VPS.
