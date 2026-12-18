# ArthaDesk v0.7.0 — Final Implementation Report

**Version:** `0.7.0`  
**Date:** `2026-12-18 IST`  
**Safety Barrier:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent, Architectural Read-Only Enforcement)  
**Active Live Source:** `GROWW_LIVE` (Exclusive — Zero Yahoo Fallback, Zero Source Mixing)

---

## 1. Executive Summary

ArthaDesk v0.7.0 unifies the existing FastAPI + PostgreSQL 17 + Next.js 15 quantitative research platform into a coherent, personal institutional-grade Indian equity (NSE/BSE) trading intelligence terminal without rebuilding from scratch or breaking any existing routes.

Key verified outcomes:
- **Personal Trading Terminal (`/`, `/dashboard`)**: Unified 7-section home workspace with a **Large Live Interactive TradingView Candlestick Chart** (contextually defaulting to the user's actual Groww holding `JPL`, 8 timeframes `1m`–`1d`, IST time axis, EMA 9/21/50, VWAP, ORH/ORL, PDH/PDL, live WebSocket forming-bar updates), 6-card portfolio KPI strip, Groww live index pulse, clickable holdings/positions, single-source opportunities tabs, concentration risk panel, expandable technical diagnostics, and alerts.
- **Full NSE Cash-Equity Market Scanner (`/scanner`)**: Dynamically classifies all `12,855` `instrument_master` rows into **`4,165` eligible active NSE `CASH` `EQ`** equities (`8,690` excluded across Non-NSE `8,461`, ETFs/Funds `197`, Indices `31`, Incomplete Mapping `1`), with rolling Groww `/v1/live-data/ltp` 50-symbol batch discovery (`143` live LTP covered in live verification) and zero fabricated volume.
- **5-Ledger Portfolio Accounting (`/portfolio`)**: Strictly separates Actual Demat Holdings (`2` — `Jio Platforms Limited (JPL)` `INE0BJO01010` and `Reliance Industries Limited (RELIANCE)` `INE002A01018`), Open Intraday Positions (`0`), Closed Groww Today Positions (`1` — `Black Box Limited (BBOX)` `qty=0`, `-₹38.20` gross before charges), Manual & CSV FIFO Tradebook, and Isolated Paper Simulator (`0` open, `12` closed, `₹99,771.83` virtual cash). Flags **BOTH** single-stock concentration breaches (`JPL 53.42%` cost / `59.72%` market AND `RELIANCE 46.58%` cost / `40.28%` market vs `25%` limit).
- **24 Active ML Artifacts (`12` Preserved Yahoo + `12` New Pure-Groww)**: Strict provider isolation (`groww_historical_candles` vs `yahoo_finance_demo`), exact `33`-feature (ENTRY) / `42`-feature (EXIT_REVERSAL) manifest parity, and explicit separation of `OOS STATISTICALLY VALIDATED` vs `ECONOMICALLY VALIDATED` (`0/24` economically approved — blocked from automated live recommendations).
- **All 20 Intraday Strategies Verified on Genuine Groww 5m Candles**: Fixed 2 real runtime bugs (`compute_relative_volume` and `compute_adx` in `intraday_suite.py`) and backtested all 20 strategies with full NSE + Groww statutory costs, IPFT, and 5 bps one-way slippage (`1` net-positive strategy `orb_breakout_v1` at `+₹1,763.84` net; `18` net-negative strategies honestly disclosed as `NOT ECONOMICALLY VALIDATED` / `INSUFFICIENT EVIDENCE`).
- **One Authoritative Central Candidate & Risk Decision Engine (`/api/v1/candidates`)**: Consumed across `/dashboard`, `/scanner`, `/buy-opportunities`, `/sell-opportunities`, and `/api/v1/assistant/context` (read-only AI Companion snapshot), guaranteeing zero cross-page contradiction and preserving Actual Holdings Exit Monitoring even when `0` new short candidates qualify.

---

## 2. Verification Summary (Exact Evidence Terminology)

| Subsystem | Verification Evidence | Status |
|---|---|---|
| Backend Automated Suite (`pytest`) | `73 / 73 PASSED` (`0` failed, `0` skipped, `23.57s`) | `UNIT TESTED` / `INTEGRATION TESTED` |
| Frontend Lint & TypeScript (`tsc --noEmit`) | `0` lint errors, `0` TS errors | `IMPLEMENTED` / `INTEGRATION TESTED` |
| Frontend Production Build (`next build`) | `32 / 32` routes compiled cleanly | `IMPLEMENTED` |
| Live FastAPI Endpoints (`13` routes) | `13 / 13` returned HTTP `200 OK` | `END-TO-END TESTED` |
| Headless Chrome CDP Visual & Chart QA | `19 / 19` viewports (`1440px`, `820px`, `390px`) — `0px` overflow, `0` console errors, `0` failed requests, `7` canvases / `1,788–3,106` non-blank samples on all chart pages | `BROWSER VERIFIED` |
| Groww API Live Connectivity | Auth, Holdings (`2`), Positions (`1` closed), Order List (`2`), Order Trades (`200 OK`), REST LTP (`143` NSE EQ), Historical Candles (`88,193` rows), WebSocket (`GrowwFeed` `3,279+` ticks in v0.6.2) | `LIVE PROVIDER VERIFIED` |
| Pure-Groww ML Entry Models (`8` models) | Beat naive Brier on untouched OOS (`AUC 0.618–0.671`), `0` live forward sessions | `OOS STATISTICALLY VALIDATED` (`INSUFFICIENT EVIDENCE` economically) |
| Pure-Groww ML Exit Reversal Models (`4` models) | OOS `AUC 0.514–0.544`, failed Brier/AUC gate | `REJECTED` / `MODEL NOT VALIDATED` |
| Live Order Execution | Permanently disabled (`LIVE_ORDER_EXECUTION_ENABLED=false`) + CI test guard | `BLOCKED` (By Design) |

---

## 3. Architectural Changes in v0.7.0

### Backend
- `backend/app/services/universe_scanner.py` — Full NSE cash-equity partitioner, ISIN-verified metadata enrichment (`JPL` vs `JIOFIN`), search across all `4,165` eligible NSE EQ stocks, and rolling 50-symbol Groww `/v1/live-data/ltp` scanner.
- `backend/app/services/candidate_service.py` — One Authoritative Central Candidate & Risk Decision Engine + Section 19 Read-Only AI Companion Context (`build_ai_companion_context`).
- `backend/app/api/v070_terminal.py` — Exposes `/api/v1/scanner/universe`, `/api/v1/scanner/scan-batch`, `/api/v1/candidates`, `/api/v1/dashboard/home`, and `/api/v1/assistant/context`.
- `backend/app/services/portfolio_service.py` — 5-Ledger accounting, `display_name` with verified company names, `open_positions` vs `closed_positions`, gross today realised P&L disclosure, cost + market weights, and multi-breach `concentration_risk.breached_holdings`.
- `backend/app/providers/groww/feed.py` — Separated host-vs-exchange `clock_skew_ms` from non-negative calibrated latency (`median_latency_ms`, `p95_latency_ms`, `avg_provider_delay_ms >= 0.0`).
- `backend/app/services/market_service.py` — Eliminated `FRESH_LIVE · Never` defect, required genuine `volume > 0` for Most Active, and added `<50%` / `<2` constituent `PROVISIONAL` / `INSUFFICIENT COVERAGE` guard in Sector Analyser.
- `backend/app/quant/ml/trainer.py` & `inference.py` — Added strict `candle_source` filtering in `load_verified_symbol_bars()`, provider-scoped active-model preservation, and separated `statistical_status` from `economic_status`.
- `backend/app/quant/strategies/intraday_suite.py` — Fixed `compute_relative_volume` argument signature and `compute_adx` dict-index lookup affecting 15 intraday strategies.
- `backend/tests/test_v070_complete_terminal_and_validation.py` — Added 8 comprehensive v0.7.0 integration & controlled dynamic live-update propagation tests (`65` -> `73` passing tests).

### Frontend
- `frontend/src/components/PersonalDashboard.tsx`, `frontend/src/app/dashboard/page.tsx`, `frontend/src/app/page.tsx` — Unified 7-section Institutional Personal Trading Dashboard with fast parallel first-paint and large interactive live Groww candlestick chart.
- `frontend/src/components/CandlestickChart.tsx` — Rebuilt with IST (`Asia/Kolkata`) time-axis formatting, ISO + epoch timestamp parsing, client-side EMA 9/21/50 & session VWAP calculation when not pre-supplied, live crosshair OHLCV readout, Fit-to-Screen control, `ResizeObserver`, and incremental `livePrice` forming-candle updates.
- `frontend/src/components/AppShell.tsx` — Clean 5-group institutional sidebar (`HOME`, `MARKETS`, `TRADING`, `RESEARCH`, `SYSTEM`), full-universe global search (`/api/v1/scanner/universe`), and entitlement-aware top bar (removed obsolete Free Plan banner).
- `frontend/src/app/scanner/page.tsx` — Upgraded to Full NSE Cash-Equity Market Scanner (`4,165` eligible universe, 12-metric coverage bar, rolling batch scan button).
- `frontend/src/app/portfolio/page.tsx` — 5-Ledger strip, dual concentration breach alert banner, Open vs Closed Today Positions split, verified company names & ISINs.
- `frontend/src/app/groww-connection/page.tsx` — Dedicated Groww Live Market-Data Health & Calibrated Latency Centre (`88,193` historical bars, clock skew vs latency), collapsed separate Research/Demo Yahoo monitor, and entitlement-aware subscription status bar.
- `frontend/src/app/buy-opportunities/page.tsx`, `frontend/src/app/sell-opportunities/page.tsx`, `frontend/src/app/stock/[symbol]/page.tsx` — Wired to `/api/v1/candidates` and live WebSocket `liveTicks`.
