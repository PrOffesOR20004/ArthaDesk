# ArthaDesk v0.7.5 — Baseline Forensic Audit & Root Cause Analysis

- **Audited Commit:** `v0.7.4.1-pre-v0.7.5 (f1aaad6542d068e27b29df048ff19e15149a6be0)`
- **Timestamp:** 2026-12-21 22:22 IST

## Confirmed Production Defects & Exact Root Causes

### 1. React `Maximum update depth exceeded` — `DataModeProvider` (`dataMode.tsx:224`) & `AppShell` (`AppShell.tsx:135`)
- **Root Cause:**
  1. `DataModeProvider` stored high-frequency `liveTicks` inside root app context state and passed an **unmemoized context object literal** (`value={{ ... }}`) on every state change.
  2. Every incoming `GROWW_WS_TICK` frame invoked `setLiveTicks((prev) => ({ ...prev, ... }))` unconditionally (no equality check, no batching), forcing `AppShellInner`, `PersonalDashboard`, `ArthaDeskAI`, and every page to re-render synchronously on every tick.
  3. `AppShellInner` held `istClock` state directly in the root wrapper around `{children}`, re-rendering the entire application every 1,000 ms.
  4. `PersonalDashboard` passed an inline unmemoized `levels={{ ... }}` object literal to `CandlestickChart`, whose `useEffect` depended on `levels` and called `setCrosshairBar(...)` on every parent re-render — destroying and recreating the LightweightCharts instance on every clock/tick render and triggering React's nested update depth overflow (`> 50` nested updates).
- **Status:** **Implemented · Tested · Verified live (Browser CDP)**

### 2. Groww Intraday Positions Missing (`0` Shown) & Cross-Exchange Netting / Double-Counted P&L
- **Root Cause:**
  1. `actual_groww_positions` in PostgreSQL was last synced on **`2026-12-18 15:18:06 IST`** (3 days stale) because ArthaDesk had **no automatic periodic broker position sync** during market hours.
  2. Real Groww `/v1/positions/user` on `2026-12-21` returned **6 raw legs** for 4 MIS trades because **DRREDDY** and **HAL** were bought on **BSE** (`quantity=+1`) and sold on **NSE** (`quantity=-1`) under the same ISIN (`INE089A01031`, `INE066F01020`), with Groww repeating the identical `realised_pnl` (`-3.2` and `-59.5`) on both legs!
  3. The old `portfolio_service.py` did not net cross-exchange legs by `(ISIN, segment, product)` (so it would have misclassified closed cross-exchange trades as 2 open positions and double-counted realised P&L as `-₹141.90` instead of `-₹79.20`), deleted existing DB rows prior to validating parsed rows, and never queried Groww's verified `GET /v1/margins/detail/user` endpoint.
- **Status:** **Implemented · Tested · Verified live (Groww Read-Only API)**

### 3. Misleading `BUY_OPEN_LONG` / `buy_candidates` Promotion on Unapproved Models & Strategies (`DRREDDY` Incident)
- **Root Cause:**
  1. `backend/app/quant/ranking_engine.py` labelled `order_action = "BUY_OPEN_LONG"` and inserted stocks into `best_buy_candidates` even when `ml_approval_status == "MODEL NOT VALIDATED"` and `0/20` strategies were economically approved.
  2. `backend/app/services/candidate_service.py` had two bugs: line 201 read `ranking.get("buckets")` instead of `ranking.get("rankings")`, and line 217 explicitly admitted `"MODEL NOT VALIDATED"` into `buy_candidates` and `short_candidates`.
  3. Additionally, at `09:58:30 IST` on `2026-12-21`, PostgreSQL held **0** same-day candles for `DRREDDY` (latest stored 5m bar was Friday `2026-12-18 15:25 IST`).
- **Status:** **Implemented · Tested (Real-Data Regression Test Passing)**

### 4. `BELRISE` Missed Opportunity (`2026-12-21`)
- **Root Cause:** `BELRISE` (`NSE-BELRISE`, `INE894V01022`) was eligible (`4,165` NSE EQ universe) and received `10` LTP ticks (`groww_rest_ltp`), **but Stage C/D ingestion only fetched deep quotes for 30 symbols and 5m candles for 12 symbols** (`last_candle_expand_at_ist: 2026-12-18 17:46 IST`). With **0** 1m/5m candles and **0** volume in PostgreSQL on `2026-12-21`, `BELRISE` was dropped at the data-sufficiency gate as `INSUFFICIENT DATA` before ORB/VWAP/ranking ever ran.
- **Status:** **Investigated · Replayed on Genuine Groww Candles · Regression Tested**
