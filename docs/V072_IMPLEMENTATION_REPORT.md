# ArthaDesk v0.7.2 — Implementation Report

- **Release:** `ArthaDesk v0.7.2 — Reliability and Operational Hardening`
- **Timestamp (IST):** `2026-12-18 22:30 IST` (NSE Regular Cash Market CLOSED — next valid NSE trading day `2026-12-21 09:15 IST`)
- **Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent Read-Only Broker Connection · Real Order Execution Disabled)
- **Zero-Fabrication Rule:** All figures below come verbatim from live PostgreSQL 17, Groww Read-Only API records, `pytest` (`90/90`), and Headless Chrome CDP QA (`32` routes × `4` viewports).


## 1. Inspected Subsystems & Root Causes Fixed
1. **Daily Plan watchlist-only behaviour (`backend/app/services/market_service.py`, `frontend/src/app/daily-plan/page.tsx`):** Replaced the 5-stock gainers/losers view with `backend/app/services/daily_plan_service.py` exposing a full-universe searchable/sortable/paginated NSE briefing (`4,166` rows = `4,165` eligible + `1` mapping issue), 8 explicit availability categories, 12 structured market overview cards (`NOT AVAILABLE — VERIFIED DATA SOURCE NOT CONFIGURED` for unconfigured macro feeds), expandable per-stock research summaries, preserved curated watchlists with rationale/invalidation, and NSE holiday/weekend-aware session dates (`2026-12-18` completed → `2026-12-21` next valid trading session).
2. **Individual Stock Analysis & Holdings Navigation (`AppShell.tsx`, `frontend/src/app/stock/page.tsx`, `frontend/src/app/stock/[symbol]/page.tsx`, `backend/app/api/market.py`):**
   - Removed sidebar hardcoding to `/stock/RELIANCE`; added searchable `/stock` directory listing all actual Groww holdings (`JPL`, `RELIANCE`), open positions, and all NSE universe instruments.
   - Fixed `api/market.py` stale-candle bug (was `.order_by(timestamp.asc()).limit(500)` returning the oldest 500 bars instead of the newest 500!).
   - Added canonical instrument mapping (`resolve_canonical_instrument`) preserving distinct ISINs (`JPL` `INE0BJO01010` vs `JIOFIN` `INE758E01017` vs `RELIANCE` `INE002A01018`) and honest `HOLDING FOUND — VERIFIED MARKET INSTRUMENT MAPPING UNAVAILABLE` fallback for unmapped holdings.
   - Embedded unified Actual Groww Portfolio Connection panel on `/stock/[symbol]` using the exact `get_portfolio_dashboard` Decimal calculations.
3. **Observation Clipping Bugs (`market_service.py`, `portfolio_service.py`):** Replaced `.limit(1000)` and `.limit(600)` on `MarketObservation` with exact SQL `func.max(id)` grouping so full-universe `3,988`-symbol LTP passes never clip holding/leader quotes.
4. **Market Replay Date Mismatch (`backend/app/services/replay_service.py`, `frontend/src/app/replay/page.tsx`):** Fixed cross-session `session_date <= target` query and `or len(bars) > 0` bug that caused `2026-12-18` sessions to start on `30 November`. Enforced single-source isolation, strict `session_date == target` cursor alignment (`session_date_verified=True`), and bit-for-bit zero-lookahead future mutation/deletion tests.
5. **Confusing Safety Label (`AppShell.tsx`, `groww-connection/page.tsx`):** Replaced `Live orders disabled (§53)` with explicit `READ-ONLY BROKER CONNECTION / REAL ORDER EXECUTION DISABLED`.
6. **ML Status Ambiguity & Severe Drift (`registry.py`, `ml_lab.py`, `ml-lab/page.tsx`):** Separated 10 independent lifecycle states, enforced `DRIFT_BLOCKED` for severe PSI `>= 0.25` (`12/24` Pure-Groww models blocked), and surfaced explicit zero-F1 majority-class warnings (`15/24` models).
7. **Capital-Constrained Portfolio Backtesting & Loss Diagnosis (`backtest_service.py`, `replay_backtest.py`):** Added single-source candle isolation, strict target geometry validation, `POST /api/v1/research/backtests/portfolio`, and automated loss diagnosis (`NEGATIVE_GROSS_EDGE`, `SIDEWAYS_REGIME_CHURN`, `HIGH_STOP_OUT_RATE`, `COST_AND_SLIPPAGE_DRAG`).
8. **Paper Forward Separated Counters (`economic_validation.py`):** Explicitly isolated `12` closed simulator trades from `0` genuine Groww forward outcomes.
9. **6-State Notification Lifecycle (`daily_ops.py`, `ml_lab.py`):** Distinguished `EVENT_CREATED`, `QUEUED`, `DELIVERY_ATTEMPTED`, `DELIVERED`, `DELIVERY_FAILED`, `CHANNEL_NOT_CONFIGURED` + cooldown/recovery + `GET /api/v1/ops/notifications/status`.

## 2. Files Added & Modified
- **Added:** `backend/app/services/coverage_service.py`, `backend/app/services/daily_plan_service.py`, `backend/tests/test_v072_reliability_and_integrity.py`, `frontend/src/app/stock/page.tsx`, `frontend/src/app/icon.svg`, and 13 `docs/V072_*.md` reports.
- **Modified:** `backend/app/api/market.py`, `backend/app/api/ml_lab.py`, `backend/app/api/replay_backtest.py`, `backend/app/quant/ml/registry.py`, `backend/app/services/backtest_service.py`, `backend/app/services/daily_ops.py`, `backend/app/services/economic_validation.py`, `backend/app/services/market_service.py`, `backend/app/services/portfolio_service.py`, `backend/app/services/replay_service.py`, `backend/tests/test_groww_paper_replay_backtest_api.py`, `frontend/src/components/AppShell.tsx`, `frontend/src/app/daily-plan/page.tsx`, `frontend/src/app/daily-ops/page.tsx`, `frontend/src/app/stock/[symbol]/page.tsx`, `frontend/src/app/replay/page.tsx`, `frontend/src/app/ml-lab/page.tsx`, `frontend/src/app/groww-connection/page.tsx`.
- **Database Migrations:** `0` destructive or new migrations required (all canonical services operate directly on existing PostgreSQL 17 tables preserving all `106,130` Groww candles and `100,119` Yahoo research candles).

## 3. Verification Status
- Backend `pytest`: **`90 / 90 PASSED`** (`15.14s`)
- Frontend lint/typecheck/build: **`0` errors**, **`34 / 34`** Next.js routes compiled
- Live FastAPI endpoints: **`24 / 24` HTTP `200 OK`**
- Headless Chrome CDP Responsive QA (`32` routes × `4` viewports = `128` checks): **`128 / 128` verified `0px` overflow** (initial run flagged 1 remaining `§53` in `/groww-connection` + `/favicon.ico` 404 on `/` — both fixed, rebuilt, and re-verified)
- Genuine Open-Market Live Canary: **`PENDING`** (NSE closed at `22:30 IST`; next regular session `2026-12-21 09:15 IST`).
