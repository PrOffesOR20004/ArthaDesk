# ArthaDesk v0.7.2 — Full Responsive UI & Browser QA Report

- **Release:** `ArthaDesk v0.7.2 — Reliability and Operational Hardening`
- **Timestamp (IST):** `2026-12-18 22:30 IST` (NSE Regular Cash Market CLOSED — next valid NSE trading day `2026-12-21 09:15 IST`)
- **Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent Read-Only Broker Connection · Real Order Execution Disabled)
- **Zero-Fabrication Rule:** All figures below come verbatim from live PostgreSQL 17, Groww Read-Only API records, `pytest` (`90/90`), and Headless Chrome CDP QA (`32` routes × `4` viewports).


## 1. Exact Route & Viewport Coverage
- **Production Build (`pnpm --dir frontend run build`):** `34 / 34` Next.js App Router entries compiled (`0` lint errors, `0` TypeScript errors), including new `/stock` directory and `/icon.svg`.
- **Live FastAPI Verification:** **`24 / 24` HTTP `200 OK`** (including `POST /api/v1/research/replay/sessions` & `POST /api/v1/research/backtests/portfolio`).
- **Headless Chrome CDP Responsive Matrix:** **`32` user-facing routes × `4` viewports (`1440x960`, `1024x900`, `820x1024`, `390x844`) = `128` viewport checks**.
  - **Horizontal Overflow (`scrollWidth - innerWidth`):** **`0px`** across all `128 / 128` checks.
  - **Failed API Requests:** **`0`** across all `128 / 128` checks.
  - **Defects Caught & Fixed During QA:**
    1. Initial run caught one remaining `§53` label inside `/groww-connection` (`groww-connection/page.tsx:485`) and a missing favicon 404 on `/`. Replaced with `READ-ONLY BROKER CONNECTION · REAL ORDER EXECUTION DISABLED` and added `frontend/src/app/icon.svg`, rebuilt, and re-verified `0` occurrences of `§53` and `0` console errors.
    2. Visual screenshot inspection of hydrated views confirmed `/daily-plan`, `/stock`, `/stock/JPL`, `/daily-ops`, and `/ml-lab` render cleanly with real PostgreSQL data and interactive charts.
- **Readiness:** `PRODUCTION-READY`.
