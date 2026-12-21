# ArthaDesk v0.7.5 — Automated Test & Live Browser QA Results

- **Date:** 2026-12-21 22:22 IST
- **Branch:** `feature/v0.7.5-production-repair`

## Summary of Executed Tests
| Suite | Command | Passed | Failed | Skipped | Status |
|---|---|---:|---:|---:|---|
| Backend Full Pytest Suite | `.\backend\.venv\Scripts\pytest.exe backend/tests -q` | **117** | **0** | **0** | **PASS (42.19s)** |
| Frontend React Stability (Vitest) | `pnpm --dir frontend run test` | **3** | **0** | **0** | **PASS (212ms)** |
| Frontend TypeScript Check | `pnpm --dir frontend run typecheck` | **1** | **0** | **0** | **PASS (0 errors)** |
| Next.js Production Build | `pnpm --dir frontend run build` | **37/37 routes** | **0** | **0** | **PASS** |
| Live FastAPI Endpoint Smoke Test | 7 v0.7.5 endpoints + live Groww sync | **8/8 HTTP 200** | **0** | **0** | **PASS** |
| Headless Chrome CDP Browser QA | 5 key routes @ 1440×960 | **5/5** | **0** | **0** | **PASS** |

## New v0.7.5 Regression Test Files Added
1. `frontend/src/__tests__/react_stability.test.tsx` (3 tests: `LiveTickStore` dedup/batching, `DataModeProvider + AppShell` 200-tick + 60s clock + WS reconnect stability, Desk `Load Plan` scroll & populate)
2. `backend/tests/test_v075_groww_reconciliation.py` (4 tests: cross-exchange BSE/NSE ISIN netting & realised P&L dedup, LONG/SHORT/partial exit/MIS-CNC separation, non-destructive preservation on 500/401/malformed payloads + empty valid `[]`, permanent read-only Groww client)
3. `backend/tests/test_v075_position_surveillance.py` (3 tests: HOLD/STOP-LOSS AT RISK/EXIT REVIEW/TARGET REACHED/VWAP, stale-price false-alert suppression + broker disconnect reconciliation, 5m alert deduplication + 6-state delivery tracking)
4. `backend/tests/test_v075_trading_intelligence_and_incidents.py` (5 tests: ORB/retest/failed-breakout/missing-gap detection, DRREDDY 2026-12-21 unapproved-signal & ₹12.27 fee regression, BELRISE 2026-12-21 retrospective replay, 1–2m micro-scalping cost & live-block validation, AI direct navigation resolution)

## Headless Chrome CDP Browser QA Matrix (1440×960)
| Route | Screenshot | Zero React Error Overlay | Horizontal Overflow | Page Errors | Console Errors |
|---|---|---|---|---:|---:|
| `/dashboard` | `v075_qa_dashboard.png` | PASS | 0 | 0 | 0 |
| `/intraday` | `v075_qa_intraday.png` | PASS | 0 | 0 | 0 |
| `/market-open` | `v075_qa_market_open.png` | PASS | 0 | 0 | 0 |
| `/system-health` | `v075_qa_system_health.png` | PASS | 0 | 0 | 0 |
| `/portfolio` | `v075_qa_portfolio.png` | PASS | 0 | 0 | 0 |
