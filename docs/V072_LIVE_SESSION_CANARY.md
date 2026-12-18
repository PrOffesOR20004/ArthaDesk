# ArthaDesk v0.7.2 — Genuine Live-Session End-to-End Canary Report

- **Release:** `ArthaDesk v0.7.2 — Reliability and Operational Hardening`
- **Timestamp (IST):** `2026-12-18 22:30 IST` (NSE Regular Cash Market CLOSED — next valid NSE trading day `2026-12-21 09:15 IST`)
- **Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent Read-Only Broker Connection · Real Order Execution Disabled)
- **Zero-Fabrication Rule:** All figures below come verbatim from live PostgreSQL 17, Groww Read-Only API records, `pytest` (`90/90`), and Headless Chrome CDP QA (`32` routes × `4` viewports).


## 1. Current Canary Status: **`PENDING LIVE SESSION`** (`PENDING`)

- **Reason:** Implementation and verification executed on `2026-12-18 22:09–22:30 IST` (Friday evening — NSE cash market closed). Next regular NSE equity session opens **`2026-12-21 09:15 IST`**.
- **Genuine Regular-Session Events Recorded:** `0`
- **Honest Policy Enforced:** Per Sections 0.2 & 10, synthetic fixtures and after-hours snapshots are **never** counted as genuine live-session canary proof. `LiveSessionCanaryRecorder.record_event(..., require_market_open=True)` rejects off-hours and synthetic/mock ticks (`test_live_session_canary_rejects_offhours_and_synthetic_records_genuine_open` `PASS`).

## 2. Stage-by-Stage Canary Readiness Matrix (`JPL`, `RELIANCE`, `SIEMENS`, `SBIN`, `TCS`)

| Pipeline Stage | Offline / Unit / After-Hours Status | Live Open-Market Canary Status |
|---|---|---|
| Groww API Auth & Token Expiry (`06:00 IST`) | `PASS` (verified read-only) | **`PENDING`** (next open session `2026-12-21`) |
| Canonical Instrument Mapping (`JPL`, `RELIANCE`, `SIEMENS`, `SBIN`, `TCS`) | `PASS` (`5/5` verified ISIN & token) | **`PENDING`** |
| Live Quote Retrieval & Timestamp/Freshness | `PASS` (`LAST_SESSION_CLOSE` verified) | **`PENDING`** |
| Forming → Completed Candle Aggregation & Volume | `PASS` (unit/integration tested) | **`PENDING`** |
| Indicators, Stock Detail, Scanner, Portfolio & Exit Refresh | `PASS` (unit + browser verified) | **`PENDING`** |
| Risk Engine & 6-State Notification Pipeline | `PASS` (unit tested) | **`PENDING`** |

- **Readiness:** `PENDING` (awaiting open NSE regular trading session `09:15–15:30 IST` on `2026-12-21`).
