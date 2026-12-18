# ArthaDesk v0.7.1 — Alerting & Risk Notification Lifecycle Validation

- **Timestamp (IST):** `2026-12-18 19:10 IST`
- **Software Version:** `ArthaDesk v0.7.1`
- **Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent, Architectural & CI Enforced — Read-Only Groww Integration)
- **Instrument Snapshot Hash:** `b63975053b588953`
- **Verification Command:** `pytest test_notification_lifecycle_categories_dedup_and_readonly_guard + Chrome CDP /alerts`
- **Approval / Evidence Status:** `UNIT TESTED` · `INTEGRATION TESTED` · `BROWSER VERIFIED`

---

## 1. Verified Notification Categories & Safeguards

| Test Scenario | Verification Evidence | Result |
|---|---|---|
| Stop Approached (`STOP_APPROACHED`) | `test_notification_lifecycle_categories_dedup_and_readonly_guard` | `PASSED` — persisted with `provider_timestamp`, `delivery_latency_ms`, non-execution disclaimer |
| Data Stale (`DATA_STALE`) | `test_notification_lifecycle_categories_dedup_and_readonly_guard` | `PASSED` — `CRITICAL` priority persisted cleanly |
| WebSocket Disconnect (`WEBSOCKET_DISCONNECT`) | `test_notification_lifecycle_categories_dedup_and_readonly_guard` | `PASSED` — `CRITICAL` priority persisted cleanly |
| Portfolio Reconciliation Failure (`PORTFOLIO_RECONCILIATION_FAILURE`) | `test_notification_lifecycle_categories_dedup_and_readonly_guard` | `PASSED` — symbol-scoped `JPL` alert persisted |
| 15-Minute Cooldown Deduplication | Immediate duplicate dispatch across all 4 categories | `PASSED` (`dispatched=False, deduplicated=True`) |
| Optional Telegram Delivery Failure Safety | `daily_ops.py:537–549` (no-op when unconfigured; logs warning on error without blocking DB persistence) | `UNIT TESTED` |
| Browser Desktop Notification & Sound Controls | `/daily-ops` UI (`Desktop Alerts: DEFAULT`, `Sound: ON`, safe fallback when Notification permission denied or headless) | `BROWSER VERIFIED` |
| Alerts Page Rendering (`/alerts`) | Headless Chrome CDP (`alerts_1440.png`, `0px` overflow, `0` errors) | `BROWSER VERIFIED` |
