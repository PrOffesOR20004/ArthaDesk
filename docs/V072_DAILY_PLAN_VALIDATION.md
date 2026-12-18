# ArthaDesk v0.7.2 — Daily Trading Plan Validation

- **Release:** `ArthaDesk v0.7.2 — Reliability and Operational Hardening`
- **Timestamp (IST):** `2026-12-18 22:30 IST` (NSE Regular Cash Market CLOSED — next valid NSE trading day `2026-12-21 09:15 IST`)
- **Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent Read-Only Broker Connection · Real Order Execution Disabled)
- **Zero-Fabrication Rule:** All figures below come verbatim from live PostgreSQL 17, Groww Read-Only API records, `pytest` (`90/90`), and Headless Chrome CDP QA (`32` routes × `4` viewports).


## 1. What Was Inspected & Changed
- **Root Cause:** Previous `get_daily_trading_plan` only displayed 5 top gainers and 5 top losers (`universe_stage=1`), with no full-market coverage table, no per-stock research summaries, and no holiday/weekend session-date distinction.
- **Implemented:** `backend/app/services/daily_plan_service.py`, `GET /api/v1/market/daily-plan` (supporting `q`, `category`, `sector`, `sort_by`, `sort_desc`, `limit`, `offset`), and full rebuild of `frontend/src/app/daily-plan/page.tsx`.

## 2. Verified Live Features
- **Session Awareness (`2026-12-18 22:30 IST` Friday Closed):** `completed_session_date="2026-12-18"`, `next_valid_trading_date="2026-12-21"` (skips Sat/Sun; NSE holidays like Christmas `2026-12-25` verified in unit test), `plan_mode="CLOSED_EOD_ARCHIVE_AND_NEXT_SESSION_PREP"`, explicit `LAST_SESSION_CLOSE` disclosure.
- **8 Availability Categories:** `Full Analysis: 25`, `Partial Analysis: 31`, `LTP Only: 3,932`, `Data Unavailable: 177`, `Mapping Issue: 1`, `Out of Model Scope: 4,154`, `Research Eligible: 25`, `Signal Blocked: 4,165`.
- **Market Overview (12 Items):** NIFTY 50, NIFTY BANK, NIFTY MIDCAP SELECT, Session Direction, and Market Breadth carry verified source/timestamp/freshness; India VIX, Overnight Developments, Corporate Announcements, Corporate Results, Global Context, GIFT NIFTY, and Commodities/Currency explicitly display **`NOT AVAILABLE — VERIFIED DATA SOURCE NOT CONFIGURED`**.
- **Per-Stock Research Summaries & Curated Watchlist:** Expandable drawer on every stock row shows structure, trend, momentum, RVOL, volatility, S/R, PDH/PDL, VWAP, bullish/bearish scenarios, invalidation, reasons to avoid & missing evidence. Curated Bullish/Bearish Watchlists preserved as a clearly labelled `WATCH — CONFIRMATION REQUIRED` subset.
- **Tests:** `test_daily_plan_calendar_and_unconfigured_sources`, live `GET /api/v1/market/daily-plan` (`200 OK`), Chrome CDP QA (`1440px`/`1024px`/`820px`/`390px` `PASS`).
- **Readiness:** `PRODUCTION-READY` (research briefing; unconfigured macro/news feeds remain explicitly disclosed as unavailable).
