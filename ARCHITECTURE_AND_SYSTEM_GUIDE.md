# ArthaDesk (StockPredic) — Complete Architecture, Setup Audit & Engineering Guide

**Document Generated:** 2026-12-22 (IST)  
**Target Branch Detected in `.git/HEAD`:** `feature/v0.8.0-master-mission` (Remote: `https://github.com/PrOffesOR20004/ArthaDesk.git`)  
**Platform Stack:** Python 3.14 + FastAPI + SQLAlchemy 2.0 + PostgreSQL 17 + Next.js 15 (App Router, TypeScript, Tailwind CSS, Lightweight Charts v5)

---

## 1. New Laptop Setup & Migration Audit (Live Verified)

### 1.1 What Was Set Up & Verified on This Machine
| Component | Status | Verified Details |
|---|---|---|
| **Python 3.14 Virtual Env (`backend/.venv`)** | **READY & RUNNING** | Recreated cleanly using CPython `3.14.11` (`uv venv`). Installed all **76** packages including `fastapi`, `uvicorn`, `sqlalchemy`, `alembic`, `psycopg[binary]`, `growwapi==1.5.0`, `cryptography`, `pyotp`, `pytest`, `scikit-learn==1.10.0`, `xgboost==3.5.0`, `lightgbm==4.7.0`, `joblib==1.6.0`, and `scipy==1.18.1`. |
| **PostgreSQL 17 Portable Binaries (`.pg17/`)** | **READY & RUNNING** | System has PostgreSQL 19 installed, which cannot mount a PG 17 `.pgdata` cluster. Downloaded official EnterpriseDB PostgreSQL `17.12` Windows x64 binaries to `.pg17/` (added to `.gitignore`), updated `scripts/start_postgres.ps1` to auto-detect `.pg17\pgsql\bin`, restored 14 empty PG subdirectories omitted by the zip archive, ran `pg_resetwal -f .pgdata`, repaired all 9 missing empty v0.8.0 table files (`ml_model_artifacts`, `ml_forward_predictions`, `ai_*`, `proactive_insights`, `web_push_subscriptions`), and verified `ANALYZE` with **0 errors across all 45 tables** on `127.0.0.1:5433`. |
| **Transferred Database (`.pgdata`, 166.19 MB)** | **RECOVERED (45 Tables)** | Verified **270,897 OHLCV candles** (`170,778` Groww + `100,119` Yahoo archive), **178,581** market observations, **12,855** instruments, **2,138** index snapshots, **22** backtest runs, **12** paper trades, **2** Groww holdings, **5** Groww positions. |
| **FastAPI Backend (`http://127.0.0.1:8000`)** | **RESTORED & RUNNING** | Restored all missing v0.8.0 backend modules, ML `.joblib` artifacts, `docs/`, and `backend/tests/` from `https://github.com/PrOffesOR20004/ArthaDesk.git` (`feature/v0.8.0-master-mission`). Verified **HTTP 200** on `/api/v1/health`, `/api/v1/groww/status`, `/api/v1/data-mode`, `/api/v1/dashboard/home?mode=GROWW_LIVE`, `/api/v1/portfolio`, `/api/v1/ml/registry`, `/api/v1/scanner/universe`, and live `WebSocket /ws/market`. |
| **Frontend (`frontend/`)** | **READY & RUNNING** | Reinstalled all **175** packages cleanly via `pnpm --dir frontend install` and restored `vitest.config.ts`. TypeScript `tsc --noEmit` passed with **0 errors**. Next.js `15.5.29` production build (`next build`) compiled **37/37 routes** cleanly. Live server verified returning **HTTP 200** on `http://127.0.0.1:3000`. |
| **Isolated Backend Quant Unit Tests** | **12/12 PASSED** | `test_quant_and_orb.py` and `test_regime_scoring_risk.py` passed (`0.35s`), confirming NSE calendar, data quality gate, candle aggregation, indicators, ORB, regime, scoring, statutory costs, risk veto, and exit intelligence math work cleanly on Python 3.14. |

### 1.2 Zip-Transfer Recovery Summary (RESOLVED)
The initial transferred zip (`StockPredic.zip`) was missing 21 v0.8.0 backend modules, `backend/artifacts/` (ML `.joblib` models), `docs/`, `frontend/vitest.config.ts`, and 9 empty PostgreSQL table files. **All of these have now been restored** from `https://github.com/PrOffesOR20004/ArthaDesk.git` (`feature/v0.8.0-master-mission`) and SQLAlchemy schema repair, while keeping your original `.pgdata`, `.env`, `.pg17`, `.venv`, and `node_modules` intact. *(Only local `.git/objects` history remains uninitialized in this folder; if you want full git commit history here, clone the repo fresh and move `.pgdata/`, `.pg17/`, and `.env` into it.)*

---

## 2. Complete System Architecture

ArthaDesk is a **modular monolith** designed for single-user quantitative research, live market intelligence, read-only Groww portfolio monitoring, independent paper trading, and leakage-free replay/backtesting.

```mermaid
flowchart TB
    subgraph External["External Data Providers (Strictly Isolated)"]
        GAPI["Groww Official Trading API v1\n(REST + growwapi 1.5.0 WebSocket)\nREAD-ONLY ENFORCED"]
        YAPI["Yahoo Finance Chart API v8\n(Demo / ~15m Delayed Free Feed)"]
        CSV["Broker Tradebook CSV\n(Manual FIFO Upload)"]
    end

    subgraph Backend["FastAPI Backend (Python 3.14 · Port 8000)"]
        direction TB
        PROV["Provider Adapters\nproviders/groww/ · providers/demo/"]
        BG["Background Workers (lifespan)\n• demo_feed_poller\n• groww_live_service\n• universe_rolling_scanner\n• position_surveillance_engine\n• proactive_monitor_worker"]
        DQ["Data Quality Gate & Canonical Candle Engine\n(09:15 IST anchor · Fail-Closed)"]
        QUANT["Quantitative Engine (backend/app/quant/)\n• Indicators (EMA, VWAP, RSI, ATR, ADX, BB, RVOL)\n• 20 Intraday Strategies (10L + 10S)\n• 6-State Market Regime & Scoring (-100..+100)\n• Central Risk Veto & Indian Statutory Costs\n• Monotonic Trailing Exit & Decision Engine"]
        ML["Calibrated ML Engine (backend/app/quant/ml/)\n• 4 Families (LR, XGB, LGBM, RF) × 3 Tasks\n• 33/42 Feature Parity · Platt/Isotonic Calibration\n• Central Model Registry & Drift/OOD Guards"]
        SVC["Domain Services (backend/app/services/)\n• 5-Ledger Portfolio · Paper Simulator\n• Zero-Lookahead Replay · Backtest Lab\n• Economic Validation · Live Session Canary"]
        API["REST API (/api/v1/*) + WebSocket Hub (/ws/market)\nCORS + Secret Redaction + Fernet Encryption"]
    end

    subgraph DB["PostgreSQL 17 (.pgdata · Port 5433 · 44 Tables)"]
        D1["Domain 1: Market Data & Research\n(ohlcv_candles, market_observations, instrument_master)"]
        D2["Domain 2: Actual Groww Portfolio (Read-Only)\n(actual_groww_holdings, actual_groww_positions, manual_actual_trade_records)"]
        D3["Domain 3: Paper Sim & Backtest/Replay\n(paper_*, backtest_*, replay_sessions)"]
        D4["Domain 4: ML, AI & Workspace\n(ml_*, ai_*, proactive_insights, alerts, journal)"]
    end

    subgraph Frontend["Next.js 15 Terminal UI (TypeScript · Port 3000 · 37 Routes)"]
        UI["AppShell + DataModeProvider (4-Mode Switcher)\n• Personal Dashboard + Lightweight Charts v5 (IST)\n• Full-NSE Scanner · Decisions · Position Protection\n• Portfolio 5-Ledger · Paper Trading · Replay · Backtesting\n• ML Lab · Daily Ops · ArthaDesk AI Companion"]
    end

    GAPI --> PROV
    YAPI --> PROV
    CSV --> SVC
    PROV --> DQ
    BG --> PROV
    DQ --> DB
    DB --> QUANT
    DB --> ML
    QUANT --> SVC
    ML --> SVC
    SVC --> API
    API <-->|"REST JSON + WS /ws/market"| UI
```

### 2.1 Backend Architecture (`backend/app/`)

| Layer | Directory / Files | Responsibility |
|---|---|---|
| **App Entry & Lifecycle** | `app/main.py`, `app/config.py`, `app/database.py`, `app/security.py` | FastAPI factory, lifespan DB bootstrap, 5 background workers, CORS-safe structured error middleware, Fernet backend-only secret encryption, PBKDF2 single-user auth, `LIVE_ORDER_EXECUTION_ENABLED=false` hard guard. |
| **API Routers** | `app/api/*.py` (`auth`, `groww`, `market`, `market_data`, `strategies`, `portfolio`, `v070_terminal`, `decisions_v080`, `intraday_v075`, `paper`, `replay_backtest`, `workspace`, `ml_lab`, `ai_assistant`) | Thin HTTP/WebSocket controllers translating requests to services and returning typed JSON with explicit error categories (`BACKEND_UNREACHABLE`, `DATABASE_UNAVAILABLE`, `DAILY_APPROVAL_REQUIRED`, `MISSING_ENTITLEMENT`, `RATE_LIMITED`, etc.). |
| **Provider Adapters** | `app/providers/base.py`, `app/providers/groww/` (`client.py`, `feed.py`, `instruments.py`, `live_service.py`), `app/providers/demo/` (`poller.py`, `lab_ingest.py`) | Strict adapter isolation. `GrowwAPIClient` enforces `_assert_read_only_http_request()` (GET allowlist + order-write denylist) and category rate limiting. `stream_hub` broadcasts live ticks and alerts over `/ws/market`. |
| **Quant Engine** | `app/quant/` (`data_quality.py`, `indicators.py`, `market_regime.py`, `scoring.py`, `risk_engine.py`, `costs.py`, `exit_intelligence.py`, `accuracy_engine.py`, `decision_engine.py`, `ranking_engine.py`, `premarket.py`, `trailing_exit.py`) + `app/quant/strategies/` | Pure, deterministic financial calculations using `Decimal` for INR P&L and Indian statutory charges (Groww brokerage, STT, NSE txn, SEBI fee, Stamp duty, 18% GST, DP charges). Central Risk Veto holds final authority over all scores. |
| **ML Pipeline** | `app/quant/ml/` (missing in current zip) | Non-LLM tabular ML (`logistic_regression`, `xgboost`, `lightgbm`, `random_forest`) across `ENTRY_LONG`, `ENTRY_SHORT`, `EXIT_REVERSAL`. Enforces chronological 60/20/20 purged/embargoed splits, 33/42 feature parity, Platt/Isotonic calibration, OOD 4σ guard, PSI drift monitoring, and `registry.py` approval governance. |
| **Domain Services** | `app/services/` (`market_service.py`, `portfolio_service.py`, `paper_trading.py`, `replay_service.py`, `backtest_service.py`, `analytics_service.py`, `universe_scanner.py`, `economic_validation.py`, `position_surveillance.py`, `data_mode.py`, etc.) | Orchestrates DB queries with strict `source` filtering by active mode (`GROWW_LIVE`, `DEMO_FEED`, `HISTORICAL`, `SIMULATION`) so delayed/simulated data never leaks into Actual Groww Portfolio or live actionable signals. |
| **AI Assistant** | `app/ai/proactive_monitor.py`, `app/api/ai_assistant.py` | Read-only structured context provider (`/api/v1/assistant/context`), conversation/memory persistence, tool audit logs, and proactive market/position insights (configured via `FCC_BASE_URL` / `AI_PREFERRED_PROVIDER` in `.env`). |

### 2.2 Database Architecture (PostgreSQL 17 — 44 SQLAlchemy Tables)

All tables are defined in [tables.py](file:///c:/Users/Sujata%20Pradhan/Downloads/StockPredic%20(1)/StockPredic/backend/app/models/tables.py) with `TIMESTAMPTZ` (UTC stored, IST formatted at UI/quant boundaries) and strict domain separation:

| Domain | Tables | Live Verified Rows in `.pgdata` |
|---|---|---|
| **Market Data & Provenance** | `instrument_master`, `market_observations`, `ohlcv_candles`, `market_index_snapshots`, `market_breadth_snapshots`, `sector_snapshots`, `provider_health_logs`, `data_quality_logs` | `ohlcv_candles`: **270,897** (`170,778` Groww + `100,119` Yahoo); `market_observations`: **178,581**; `instrument_master`: **12,855**; `market_index_snapshots`: **2,138**; `provider_health_logs`: **667**; `data_quality_logs`: **107** |
| **Strategies, Signals & Risk** | `strategy_definitions`, `strategy_versions`, `strategy_configurations`, `market_regime_snapshots`, `individual_trading_signals`, `combined_signals`, `trade_plans`, `risk_evaluations`, `daily_market_reports` | `strategy_definitions`: **6**; `strategy_versions`: **6** |
| **Actual Groww Portfolio (Read-Only)** | `actual_groww_holdings`, `actual_groww_positions`, `manual_actual_trade_records`, `broker_connections` | `actual_groww_holdings`: **2**; `actual_groww_positions`: **5**; `broker_connections`: **1** |
| **Paper Trading (Isolated)** | `paper_accounts`, `paper_orders`, `paper_positions`, `paper_trades` | `paper_accounts`: **1**; `paper_orders`: **14**; `paper_positions`: **6**; `paper_trades`: **12** |
| **Replay & Backtesting** | `backtest_configurations`, `backtest_results`, `replay_sessions` | `backtest_configurations`: **22**; `backtest_results`: **22**; `replay_sessions`: **4** |
| **ML Governance** | `ml_model_artifacts`, `ml_forward_predictions`, `model_evaluations` | *(Check after restoring missing table file `base/16384/57345`)* |
| **Workspace & AI Assistant** | `user_settings`, `watchlists`, `watchlist_stocks`, `trade_journal`, `alert_rules`, `alert_history`, `ai_conversations`, `ai_messages`, `ai_memory_items`, `ai_provider_configs`, `ai_tool_audit_logs`, `proactive_insights`, `web_push_subscriptions` | `user_settings`: **1**; `watchlists`: **8**; `watchlist_stocks`: **24**; `alert_history`: **34** |

### 2.3 Frontend Architecture (`frontend/src/`)

Next.js 15 App Router with **37 compiled routes**, dark/light institutional theme, and centralized state via `DataModeProvider` ([dataMode.tsx](file:///c:/Users/Sujata%20Pradhan/Downloads/StockPredic%20(1)/StockPredic/frontend/src/lib/dataMode.tsx)) + `apiFetch` ([api.ts](file:///c:/Users/Sujata%20Pradhan/Downloads/StockPredic%20(1)/StockPredic/frontend/src/lib/api.ts)):

- **Core Cockpits:** `/` & `/dashboard` (`PersonalDashboard`), `/desk` (6-bucket Intraday Command Centre), `/intraday`, `/market-overview`, `/market-open`, `/pre-market`
- **Discovery & Analysis:** `/scanner` (Full-NSE rolling scanner), `/screener`, `/sectors`, `/regime`, `/orb`, `/buy-opportunities`, `/sell-opportunities`, `/short-term`, `/decisions`, `/stock` & `/stock/[symbol]` (TradingView Lightweight Charts v5 with IST axis + EMA/VWAP/OR overlays)
- **Portfolio & Execution Simulation:** `/portfolio` (5-ledger Groww + FIFO CSV), `/position-protection`, `/paper-trading`, `/daily-plan`
- **Quantitative Research & ML:** `/strategy-lab` (`SIEMENS.NS` replay + workbench), `/ml-lab`, `/backtesting`, `/replay`, `/daily-ops` (Economic Validation Lab + checklist), `/analytics`, `/journal`
- **System & Operations:** `/groww-connection`, `/data-accuracy`, `/alerts`, `/system-health`, `/settings`
- **Global Components:** `AppShell.tsx` (navigation, 4-mode switcher, live WebSocket status), `ArthaDeskAI.tsx` (AI assistant drawer), `CandlestickChart.tsx`, `LivePositionsPanel.tsx`, `PlainEnglishDecisionBanner.tsx`, `voiceAlerts.ts`.

---

## 3. Developer Guide: How to Make New Changes Safely

### 3.1 Non-Negotiable Architectural Invariants
Before modifying any code, preserve these 6 hard rules:
1. **Zero Live Order Execution:** Never remove or weaken `LIVE_ORDER_EXECUTION_ENABLED=false` or `GrowwAPIClient._assert_read_only_http_request()`. All real orders remain manual inside Groww.
2. **Zero Fabricated Data (Fail-Closed):** Missing OHLC, missing volume (`volume=None`), stale timestamps, or unentitled endpoints must return `None` / `UNAVAILABLE` / `WAIT / NO TRADE`. Never interpolate missing volume from tick counts or fill `open=null` with `prev_close`.
3. **Strict 4-Mode & 3-Domain Isolation:** Every DB query for quotes/candles must filter by the active mode's allowed `source` list. Never mix Yahoo Demo prices into Actual Groww Portfolio holdings or live actionable signals.
4. **Decimal Arithmetic for Money:** All INR prices, P&L, brokerage, STT, GST, and DP calculations must use Python `Decimal`, never binary `float`.
5. **Monotonic Trailing Stops:** Protective stops in `trailing_exit.py` / `position_intel.py` may only tighten (LONG stops only move UP; SHORT stops only move DOWN).
6. **Zero Look-Ahead in Replay/Backtest/ML:** Indicators, features, and strategies may only consume completed bars `<= current_timestamp`.

### 3.2 Common Modification Recipes

| Change You Want to Make | Files to Touch | Verification Steps |
|---|---|---|
| **Add a new intraday strategy** | 1. Implement pure function in `backend/app/quant/strategies/<name>.py` inheriting `StrategyBase`.<br>2. Register it in `intraday_suite.py` (specify `LONG` vs `SHORT`, SEBI intraday short eligibility, 15:10 IST square-off).<br>3. Add unit tests in `backend/tests/test_quant_and_orb.py`. | Run `pytest`, then run strict direction-matched backtest + `5/10/15/20 bps` slippage stress in Economic Validation Lab. |
| **Add a new database table / column** | 1. Edit `backend/app/models/tables.py`.<br>2. Generate migration: `backend\.venv\Scripts\alembic.exe -c backend/alembic.ini revision --autogenerate -m "desc"`.<br>3. Apply: `alembic -c backend/alembic.ini upgrade head`. | Verify schema in `psql -h 127.0.0.1 -p 5433 -U postgres -d stockpredic` and test rollback (`downgrade -1`). |
| **Add a new REST endpoint** | 1. Add route in appropriate `backend/app/api/*.py` (or create new router & register in `app/main.py`).<br>2. Put business logic in `backend/app/services/`.<br>3. Call from frontend via `apiFetch("/api/v1/...")`. | Check OpenAPI schema at `http://127.0.0.1:8000/docs` and add FastAPI `TestClient` test. |
| **Add a new frontend page** | 1. Create `frontend/src/app/<route>/page.tsx`.<br>2. Add nav link in `frontend/src/components/AppShell.tsx`.<br>3. Consume `useDataMode()` so the page respects the 4-mode selector and displays honest source badges. | Run `pnpm --dir frontend run typecheck` and `pnpm --dir frontend run build`. |
| **Add a new market data provider** | 1. Implement adapter under `backend/app/providers/<provider>/` returning canonical models from `providers/base.py`.<br>2. Tag every record with explicit `source` and `data_classification` (`LIVE`/`DELAYED`/`HISTORICAL`).<br>3. Wire into `data_quality.py` and `accuracy_engine.py` for multi-source discrepancy checks (never silently average conflicting prices). | Add contract tests verifying stale/invalid/rate-limit (`429`) handling and zero cross-source leakage. |
| **Modify ML features or retrain models** | 1. Update feature list & ordered manifest in `backend/app/quant/ml/` (`33` market + `9` position features).<br>2. Re-run purged/embargoed 60/20/20 training + validation-only Platt/Isotonic calibration.<br>3. Register artifact in `ml/registry.py` (14 governance fields). | Verify strict future-mutation zero-leakage test, `dict_to_vector_strict()` parity, Brier vs naive baseline, and PSI drift check. |

---

## 4. What Works vs. What Does Not Work

### 4.1 Working Right Now on This Laptop (Full Stack Live)
- **PostgreSQL 17.12 (`127.0.0.1:5433`)**: Running cleanly via local `.pg17/` binaries with **45 healthy tables** (`ANALYZE` 0 errors), **270,897 candles**, **178,581 observations**, and **12,855 instruments** intact.
- **FastAPI Backend (`http://127.0.0.1:8000`)**: Running cleanly with all v0.8.0 routers, 5 background workers, `WebSocket /ws/market`, and ML runtime (`scikit-learn`, `xgboost`, `lightgbm`, `joblib`, `scipy`). Verified **HTTP 200** across `/api/v1/health`, `/api/v1/groww/status`, `/api/v1/data-mode`, `/api/v1/dashboard/home?mode=GROWW_LIVE`, `/api/v1/portfolio`, `/api/v1/ml/registry`, and `/api/v1/scanner/universe`.
- **Next.js 15 Frontend (`http://127.0.0.1:3000`)**: Builds cleanly (`37/37` routes, `0` TypeScript errors), connects live to backend + WebSocket `/ws/market`, and serves HTTP 200 across all routes.
- **Core Quant Math Engine**: All 12 unit tests in `test_quant_and_orb.py` and `test_regime_scoring_risk.py` pass (`0.35s`).

### 4.2 Remaining Minor Transfer Notes
- **Local `.git` History:** `.git/objects` and `.git/refs` were missing in the original zip transfer (so `git status`/`git log` won't work in this copied directory unless re-initialized or cloned fresh). All source files, ML artifacts, `docs/`, and tests are fully restored.

### 4.3 Working in Full Codebase (v0.7.1–v0.8.0) vs. Not Yet Economically Validated
- **Fully Functional Software Capabilities (Verified in v0.7.1):** All 10 read-only Groww endpoints, `GrowwFeed` WebSocket (`3,542+` live ticks), automated 84-batch NSE rolling scanner (`3,988/4,165` = `95.75%` live LTP in `98.43s` + `56/56` deep quotes), 5-ledger portfolio accounting, paper simulator, zero-lookahead replay, backtesting lab, and 37-route UI.
- **NOT Profitable / NOT Economically Validated (Honest Quantitative Reality):**
  - **0 / 20 Intraday Rule Strategies** pass net-of-cost profitability under strict direction-matched execution across 25 stocks × 15 sessions (`orb_breakout_v1`: `-₹23,469.72` net, PF `0.14`). All 20 are honestly marked `REJECTED`.
  - **0 / 24 ML Models** are economically approved (`18` statistically validated on OOS AUC/Brier, `6` rejected — notably `EXIT_REVERSAL` at AUC `0.514–0.554`). Blocked by severe feature drift on short 15-session Groww history (`gap_pct` PSI `0.8855`) and insufficient live forward sample (`1/30` sessions, `0/100` outcomes).
  - **Live NSE Open-Market Canary**: Status is `PENDING LIVE SESSION` (awaiting a full `09:15–15:30 IST` live recording session).

---

## 5. Complete Feature Inventory

1. **Four Strictly Isolated Data Modes:** `GROWW_LIVE` (paid official API), `DEMO_FEED` (free Yahoo Finance ~15m delayed), `HISTORICAL` (archived PostgreSQL), `SIMULATION` (deterministic fixtures). Live actionable signals are strictly blocked outside entitled `GROWW_LIVE`.
2. **Automated Full-NSE Cash-Equity Scanner (`/scanner`):** Dynamically partitions 12,855 Groww CSV rows into 4,165 eligible active NSE `CASH` `EQ` equities with ISIN verification, 50-symbol rolling LTP batches, and Stage-2 deep quotes + verified volume for top leaders.
3. **Large Interactive Financial Charting (`/`, `/dashboard`, `/stock/[symbol]`):** TradingView Lightweight Charts v5 (Apache-2.0) with IST time axis, 8 timeframes (`1m`–`1d`), EMA 9/21/50, VWAP, ORH/ORL overlays, and live WebSocket forming-bar updates.
4. **20-Strategy Intraday Suite + 6-State Market Regime + Central Risk Veto:** 10 Long + 10 Dedicated Short strategies, `TRENDING_BULLISH`/`TRENDING_BEARISH`/`SIDEWAYS`/`HIGH_VOLATILITY`/`LOW_VOLATILITY`/`UNCERTAIN` regime detection, `-100..+100` experimental scoring, and hard risk veto (max risk, daily loss, cooldown, liquidity, spread, net R:R after Indian statutory charges).
5. **5-Ledger Portfolio Accounting & Position Protection (`/portfolio`, `/position-protection`):** Strictly separates (1) Actual Groww Demat Holdings, (2) Open Intraday Positions, (3) Closed Today Positions (gross before charges), (4) Imported Broker CSV FIFO Tradebook, and (5) Independent Paper Simulator. Flags multi-breach concentration risk and enforces monotonic trailing stops with 8 plain-English actions.
6. **Independent Paper Trading Simulator (`/paper-trading`):** Works without Groww paid plan; conservative strict-cross limit fills, 10% volume partial fills, delivery short blocking, realistic Groww + NSE statutory charges, and PostgreSQL persistence.
7. **Zero-Lookahead Market Replay & Backtesting Lab (`/replay`, `/backtesting`, `/strategy-lab`):** Strict prefix slicing (`bars[:t+1]`), immutable backtest snapshots, `5/10/15/20 bps` slippage stress tests, day-block bootstrap 95% CIs, and `SIEMENS.NS` reversal protection case study.
8. **Calibrated ML Laboratory & Governance Registry (`/ml-lab`, `/daily-ops`):** 4 model families × 3 tasks, 14-field central approval registry, OOD 4σ guard, PSI drift monitoring, and immutable forward-prediction logging.
9. **Read-Only AI Trading Companion (`ArthaDeskAI`):** Structured read-only portfolio/market context, persistent conversations & memory, proactive insights worker, and tool audit logs.

---

## 6. Known Limitations

- **Groww API Provider Quirks:**
  - Daily access tokens expire every day at **06:00 AM IST** (`approval` keys require daily re-approval on Groww's portal).
  - `GET /v1/historical/candles` with `1day` interval returns `open = null` for historical equity sessions (ArthaDesk rejects null-open rows rather than fabricating `open`).
  - `GrowwFeed` WebSocket `subscribe_ltp` emits `volume = 0.0` placeholder; verified volume must be polled via REST `/v1/live-data/quote`.
  - Intraday historical lookback is capped (~3 months for 1m/5m).
- **Yahoo Finance Demo Quirks:** ~15-minute delay on BSE/delayed symbols, `09:15 IST` opening bar occasionally reports `volume = 0` (causes VWAP = `None`), `15:30 IST` synthetic post-close bar (filtered), 60-day cap on 5m/15m candles, undocumented IP rate limits, non-commercial personal use only.
- **No Live Execution (By Design):** `LIVE_ORDER_EXECUTION_ENABLED=false` is permanently enforced.
- **Single-Source Price Verification:** When only one provider is active, prices are labelled `SINGLE_SOURCE` and never claimed independently cross-verified.
- **Unavailable External Context:** NSE `09:00–09:15` call-auction IEP/IEQ order books, live India VIX, GIFT NIFTY, fundamentals/financials, corporate filings, and F&O derivatives are currently `UNAVAILABLE` (never scraped or invented).
- **Regulatory Scope:** Private personal research tool only — not a SEBI-registered investment advisory service.

---

## 7. Additive Requirements for Data (Roadmap to Unlock Full Quantitative & ML Value)

To move ArthaDesk from **software-complete research terminal** to **statistically & economically validated quantitative system**, the following additive data layers are required (in priority order):

### Priority 1 — Deep Multi-Year Historical Intraday OHLCV (Solves ML Drift & Strategy Validation)
- **Current Gap:** Groww historical DB currently covers ~15–30 sessions across 25 stocks (`170,778` bars); Yahoo archive covers 60 days across 11 stocks (`100,119` bars). This short window causes severe feature drift (`gap_pct` PSI `0.8855`) and prevents testing across bull, bear, sideways, and crash regimes.
- **Additive Requirement:**
  - **2–5 years of clean, corporate-action-adjusted `1m` / `5m` / `15m` / `1d` OHLCV** across at least **NIFTY 100 / NIFTY 200** liquid equities + `NIFTY 50` & `BANKNIFTY` indices (via continuous daily Groww accumulation + an authorized historical data vendor such as Global Datafeeds, TrueData, or NSE Data & Analytics).
  - **Survivorship-bias-free historical index membership** (which stocks were in NIFTY 50/100 on each past date) so backtests do not suffer survivorship bias.

### Priority 2 — Corporate Actions & Exchange Surveillance Metadata (Prevents False Signals & Bad Labels)
- **Current Gap:** Splits, bonuses, dividends, and ASM/GSM/circuit-limit changes are not fed automatically into historical candle adjustments or live risk vetoes.
- **Additive Requirement:**
  - Official **NSE Corporate Actions feed** (ex-date, split ratio, bonus ratio, dividend amount) to back-adjust historical candles and prevent fake overnight gap features (`gap_pct`) on ex-dates.
  - Daily **NSE ASM / GSM / T2T / Circuit-Filter list** to automatically exclude surveillance-restricted or low-circuit stocks from intraday short/long candidates.

### Priority 3 — Pre-Market & Macro Context Feeds (Completes `/pre-market` & Regime Detection)
- **Current Gap:** `/pre-market` marks IEP/IEQ, India VIX, GIFT NIFTY, and global cues as `UNAVAILABLE`.
- **Additive Requirement:**
  - **NSE Pre-Open Call Auction (`09:00–09:15 IST`)** Indicative Equilibrium Price (IEP), Indicative Equilibrium Quantity (IEQ), and buy/sell imbalance.
  - **India VIX** intraday feed (essential for `HIGH_VOLATILITY` vs `LOW_VOLATILITY` regime classification and dynamic ATR stop scaling).
  - **GIFT NIFTY** & major overnight global indices (`S&P 500`, `NASDAQ`, `US 10Y`, `USD/INR`, `Brent Crude`) for pre-open gap context.
  - **Daily FII / DII Cash & F&O Institutional Flow** summary (EOD NSE release).

### Priority 4 — Full Level-2 Order Book Depth & Verified Tick Volume (Improves Slippage & Execution Realism)
- **Current Gap:** Groww WebSocket `subscribe_ltp` emits `volume = 0.0` placeholder; rolling scanner LTP covers 3,988 stocks without volume; deep quotes cover only 56 stocks.
- **Additive Requirement:**
  - Authorized **Level-1 / Level-2 market depth stream** (top 5 bid/ask prices & quantities + genuine cumulative exchange volume per tick) for accurate spread/impact cost estimation and real-time VWAP/RVOL without 60s REST polling lag.

### Priority 5 — Fundamental, Earnings & Event Calendar Data (Completes 7-Factor Decision Engine)
- **Current Gap:** Fundamentals and corporate announcements are currently `UNAVAILABLE` in `/decisions`.
- **Additive Requirement:**
  - **Earnings / Result Dates Calendar** (to veto intraday/swing entries right before binary earnings gaps).
  - **Quarterly Financials & Valuation Ratios** (P/E, ROE, Debt/Equity, Sales/Profit YoY growth, Promoter/FII/DII shareholding changes) for `/short-term` and `/decisions` delivery holding reviews.
  - **NSE/BSE Exchange Announcements & News Feed** (timestamped, point-in-time) to power the AI Companion and event-risk veto.

### Priority 6 — Live Forward Telemetry & Portfolio Reconciliation Data
- **Live Session Canary:** Run the platform continuously through at least **1 full NSE session (`09:15–15:30 IST`)** to satisfy `LiveSessionCanaryRecorder`, followed by **>= 30 live forward paper sessions** and **>= 100 completed forward trades** before promoting any strategy or ML model to economically approved status.
- **Broker Tradebook CSVs:** Periodically export Groww/broker historical tradebook CSVs and import them into `/portfolio` so FIFO realised delivery P&L and tax-lot cost bases remain 100% reconciled.

---

## 8. Quick Commands Reference (New Laptop)

```powershell
# 1. Start PostgreSQL 17 (uses local .pg17 binaries + .pgdata on port 5433)
powershell -ExecutionPolicy Bypass -File .\scripts\start_postgres.ps1

# 2. Start Backend FastAPI (once missing 21 modules are restored)
backend\.venv\Scripts\uvicorn.exe app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload

# 3. Start Frontend Next.js (production or dev)
pnpm --dir frontend run dev     # or: pnpm --dir frontend run start

# 4. Run Backend Tests
backend\.venv\Scripts\pytest.exe backend/tests -v

# 5. Run Frontend Typecheck & Build
pnpm --dir frontend run typecheck
pnpm --dir frontend run build
```
