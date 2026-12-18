# Live Readiness Checklist (`docs/LIVE_READINESS_CHECKLIST.md`)

**Date:** 2026-12-18 (IST)  
**Overall Trading-System Status:** **`RESEARCH` (Manual Groww Live Readiness Blocked Pending Paid Groww Market-Data Entitlement & 30-Session Paper Forward Validation)**

| # | Readiness Requirement | Status | Evidence / Remaining Action |
| :---: | :--- | :---: | :--- |
| 1 | Permanent Read-Only Broker Barrier (`LIVE_ORDER_EXECUTION_ENABLED=false`) | **PASS** | Config validator, HTTP path allowlist/denylist in `GrowwAPIClient._request()`, and CI test `test_ci_read_only_broker_enforcement_and_no_order_write_paths` passing. |
| 2 | Daily Masked Groww Auth & `TOKEN VALID` / `TOKEN EXPIRED / INVALID` Banner | **PASS** | Fernet backend-only storage, zero `localStorage`, secret log redaction, live `06:00 AM IST` expiry verified. |
| 3 | Current Groww Historical Endpoint (`GET /v1/historical/candles`) + `30d`/`90d`/`180d` Chunking | **PASS (UNIT)** / **BLOCKED (LIVE 403)** | Code & unit tests verified against current official Groww spec; live call blocked until Groww paid plan (`₹499/mo + 18% GST`) is activated. |
| 4 | Official Groww Instrument Master CSV Sync & Cash-Equity Filter | **PASS (LIVE)** | `155,715` scanned → `12,853` NSE/BSE CASH imported; ETF/derivative/non-EQ/suspended filter & strict symbol resolver unit-tested. |
| 5 | Live Groww Quote / LTP / OHLC / `GrowwFeed` WebSocket Verification | **BLOCKED BY GROWW FREE PLAN** | Returns `HTTP 403 MISSING_ENTITLEMENT` on Free Plan. |
| 6 | Canonical Multi-Timeframe Candle Engine (`1m, 3m, 5m, 10m, 15m, 30m, 60m, 1d`) | **PASS** | NSE `09:15 IST` anchoring, cumulative volume delta checks, live-vs-historical reconciliation & quality-score ML gate tested (`3m/10m/30m/60m` verified live on `SIEMENS`). |
| 7 | Feature Manifest Parity (`ENTRY=33`, `EXIT=42`) & Slippage Consistency (`5 bps` one-way) | **PASS** | All 12 `.joblib` bundles match exact manifest; `dict_to_vector_strict()` rejects missing/NaN features; exact `5 bps` one-way (`10 bps` round-trip) verified. |
| 8 | ML Statistical OOS Validation & Leakage Audit | **PASS (`STATISTICALLY VALIDATED`)** | All 12 models beat naive Brier on untouched purged/embargoed OOS (`ENTRY_LONG` XGB AUC `0.7194`, `ENTRY_SHORT` LR AUC `0.7050`, `EXIT_REVERSAL` XGB AUC `0.5538`). |
| 9 | ML Economic Validation & `EXIT_REVERSAL` `62%/65%/68%` Audit | **NOT VALIDATED (`INSUFFICIENT EVIDENCE`)** | `ENTRY_LONG` takes `0` OOS trades at `p>=0.52`; `ENTRY_SHORT` LR's `9` trades are 100% concentrated in `SIEMENS`; `EXIT_REVERSAL` `62/65/68%` triggered only `1` warning. |
| 10 | 4-Scenario `SIEMENS.NS` Replay with Terminal `CLOSED` State | **PASS** | All 4 independent scenarios verified live with exact per-fill accounting and zero post-close exit actions. |
| 11 | Paper Forward Validation (`>= 30` sessions & `>= 100` completed trades) | **IN PROGRESS (`1/30` sessions, `0/100` trades)** | `3` initial live `DEMO_FEED` predictions logged immutably; requires 30 genuine live Groww sessions post-subscription. |
| 12 | Automated Tests, Build, Lint & Chrome CDP Multi-Viewport QA | **PASS** | `52 / 52` pytest passing, `0` TS/lint errors, `30 / 30` Next.js routes built, `29 / 29` web routes HTTP `200`, `0` overflows, `0` console/API errors. |
