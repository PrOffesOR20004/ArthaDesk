# ARCHITECTURE & STRATEGY DECISIONS (`DECISIONS.md`)

## ADR-001: Modular Monolith Stack (FastAPI + Next.js + PostgreSQL 17)
- **Decision:** Build a clean modular monolith consisting of:
  - **Backend (`backend/`):** Python 3.14, FastAPI, SQLAlchemy 2.0, Alembic, Pydantic v2, httpx, websockets, numpy/pandas-free pure-Python/NumPy deterministic quant math (fast, auditable, zero hidden library surprises), `growwapi` optional SDK integration + direct official REST v1 adapter.
  - **Database:** PostgreSQL 17 (natively installed on host at `C:\Program Files\PostgreSQL\17\bin\`) with full Alembic migrations, strict foreign keys, composite indexes, IST-aware `TIMESTAMPTZ`, and strict separation across 3 domains (`actual_groww`, `paper_sim`, `backtest_hist`).
  - **Frontend (`frontend/`):** Next.js (App Router, TypeScript), Tailwind CSS, Lucide icons, TradingView Lightweight Charts v5 (Apache-2.0 with attribution), dark-mode-first institutional trading cockpit + light-mode toggle.
- **Rationale:** Matches Section 49 of `PROJECT_MASTER_SPEC.md`, maximizes auditability of financial calculations, avoids microservices overhead for a single-user personal platform, while keeping clean module boundaries for potential future multi-user extension (architecture-only).

## ADR-002: Strict Provider Adapter Isolation & Zero Live Order Execution
- **Decision:** All Groww communication lives strictly inside `backend/app/providers/groww/`. No order placement, modification, or cancellation endpoint is implemented or callable. A hard runtime guard (`LIVE_ORDER_EXECUTION_ENABLED=false`) enforces read-only broker operation.
- **Rationale:** Enforces Spec §53 and ensures paper trading can never accidentally route to live Groww endpoints.

## ADR-003: No Data, No Signal — Mandatory Data Quality Gate
- **Decision:** Every quote, tick, and OHLCV candle carries `source`, `provider_timestamp`, `received_at`, `data_classification` (`LIVE`, `DELAYED`, `HISTORICAL`, `SIMULATED`), and `quality_status` (`VALID`, `INCOMPLETE`, `STALE`, `INVALID`). Any signal request lacking valid completed candles or verified volume fails closed with `NO TRADE` / `DATA UNAVAILABLE`.
- **Rationale:** Enforces Spec §2 & §16. Never infers volume from LTP tick counts and never uses incomplete opening-range or 5-minute candles.

## ADR-004: Deterministic Multi-Strategy Engine (Initial 5 Strategies)
- **Decision:** Implement the exact 5 initial strategies as independent, versioned, pure-function modules:
  1. `orb_breakout_v1` — 15-min Opening Range Breakout / Breakdown with completed 5-min candle close confirmation + time-of-day relative volume validation.
  2. `orb_retest_v1` — Breakout + revisit of ORH/ORL tolerance zone + rejection/confirmation completed 5-min candle.
  3. `vwap_pullback_v1` — Trend alignment + pullback to session VWAP + bullish/bearish confirmation bar.
  4. `ema_trend_v1` — EMA 9 / EMA 21 alignment & confirmed crossover with slope and distance checks.
  5. `volume_breakout_v1` — Range breakout backed by verified relative-volume expansion (`RVOL >= threshold`).
- **Rationale:** Spec §24 mandates starting with these 5 deterministic, unit-tested strategies before adding second-stage research strategies.

## ADR-005: Market Regime Engine, Experimental Scoring (-100 to +100), and Central Risk Veto
- **Decision:**
  - Deterministic 5-state Market Regime Engine (`TRENDING_BULLISH`, `TRENDING_BEARISH`, `SIDEWAYS`, `HIGH_VOLATILITY`, `UNCERTAIN`) using ADX(14), EMA 9/21/50 alignment, VWAP position, ATR%, Bollinger Band Width, RSI(14), and universe breadth.
  - Transparent directional score from `-100` to `+100` using Spec §27 initial weights (15/25/20/15/10/10/5), explicitly labelled `EXPERIMENTAL — UNCALIBRATED`. If any required input is missing, marks score `INCOMPLETE` rather than silently redistributing weights.
  - Central Risk Management Veto Engine runs *after* scoring and holds absolute authority to reject any setup failing data freshness, volume availability, liquidity/spread, extension from trigger, minimum net R:R after realistic Groww + statutory costs, daily loss limit, max trades/day, max simultaneous positions, sector exposure, or loss cooldown.
- **Rationale:** Enforces Spec §§25–31. Risk limits are never overridden by a high directional score.

## ADR-006: Conservative Paper Trading Simulator & Leakage-Free Replay/Backtesting
- **Decision:**
  - Paper simulator enforces conservative fills: limit orders require price strictly crossing or explicit liquidity check (not mere touch); when same-candle stop and target are both touched, the conservative assumption assumes stop-loss hit first unless finer 1-minute data disambiguates the sequence.
  - Market Replay Lab feeds only candles with `timestamp <= replay_cursor` into indicators, regime, and strategy evaluators — guaranteeing zero look-ahead bias.
  - Backtesting Lab records immutable configuration & result snapshots with full cost breakdown (gross vs net), drawdown, expectancy, profit factor, regime breakdown, and chronological train/validation/out-of-sample split reporting.

## ADR-007: Single-User Security & Local Credential Protection
- **Decision:** Single-user authentication via signed HTTP-only session cookie / JWT (`PBKDF2-HMAC-SHA256` password hashing) with local bypass toggle only for verified local development setup wizard; Groww API keys/tokens stored strictly on backend (encrypted at rest with Fernet derived from `APP_SECRET_KEY` in local DB or `.env`), redacted from all logs and never returned in plaintext to frontend.

## ADR-008: Four-Mode Isolated Market Data Architecture & Demo Provider Selection
- **Decision:** Separate market data into four strictly isolated logical providers/modes (`GROWW_LIVE`, `DEMO_FEED`, `HISTORICAL`, `SIMULATION`) backed by source-filtered PostgreSQL queries (`OBSERVATION_SOURCES_BY_MODE`, `CANDLE_SOURCES_BY_MODE`, `INDEX_SOURCES_BY_MODE`). Select Yahoo Finance Chart API v8 (`DemoMarketDataProvider`) as the free delayed demo provider (~15m delay during NSE/BSE market hours) for evaluation while on Groww's free API plan.
- **Rationale:** Enables realistic evaluation of charts, indicators, breadth, sector rotation, regime detection, replay, backtesting, and independent paper trading without purchasing a Groww paid market-data subscription, while guaranteeing zero contamination of Actual Groww Portfolio records and strictly blocking live actionable trading recommendations (`WAIT / NO TRADE`) on delayed, historical, or simulated observations.

## ADR-009: Single-Loop Continuous Demo Poller, 6-Tier Data Accuracy Gate & Transparent 7-Factor Stock Decision Engine
- **Decision:**
  - Run exactly one backend `DemoFeedPoller` `asyncio.Task` (`active_loop_count <= 1`) protected by a non-overlapping `asyncio.Lock`, `Asia/Kolkata` NSE/BSE calendar checks (`MARKET_CLOSED` pause), exponential backoff + `Retry-After`, and strict `(provider_timestamp, ltp, volume)` diffing so unchanged responses are never duplicated or falsely marked fresh.
  - Validate every instrument through one central Data Accuracy Engine (`backend/app/quant/accuracy_engine.py`) assigning `VERIFIED`, `PARTIALLY_VERIFIED`, `WARNING`, `STALE`, `INVALID`, or `UNAVAILABLE`, with explicit `SINGLE_SOURCE` vs `MULTI_SOURCE_MATCHED` / `MULTI_SOURCE_DISCREPANCY` comparison (never silently averaging conflicting provider prices).
  - Evaluate stocks through one central Stock Decision Intelligence Engine (`backend/app/quant/decision_engine.py`) outputting 6 explicit classifications (`CONSIDER`, `WATCH`, `AVOID`, `HOLD / REVIEW`, `INSUFFICIENT DATA`, `NO TRADE`) across 7 transparent factors (`trend`, `momentum`, `volume`, `market_regime`, `relative_strength`, `liquidity`, `risk`) with Central Risk Veto final authority and honest `UNAVAILABLE` fundamentals.
- **Rationale:** Guarantees consistent, auditable, non-fabricated intelligence across all 23 views with explicit non-SEBI / non-probability disclosures.

## ADR-010: Actual vs Optional Indicative Portfolio P&L Isolation, Delayed-Exit Safeguard & FIFO CSV Tradebook Accounting
- **Decision:**
  - Keep Actual Groww Portfolio valuation strictly Groww-only (`N/A` when live Groww quotes return 403) and render optional Yahoo Finance delayed valuation in a clearly separated `DELAYED / INDICATIVE` panel that never overwrites Groww records.
  - Enforce a hard safety rule in the 5-tier Holding Review Dashboard (`evaluate_holding_review`): delayed or stale prices can **never** emit `EXIT REVIEW — THESIS INVALIDATED` (capped at `REVIEW — WEAKENING` / `REDUCE RISK` with `delayed_exit_blocked=True`).
  - Implement verified broker CSV tradebook import (`BUY`, `SELL`, `BONUS`, `SPLIT`) using FIFO lot accounting stored strictly under `provenance="IMPORTED_TRADEBOOK_CSV"` with duplicate detection, incomplete-history flags, and Groww holding reconciliation.
- **Rationale:** Prevents misleading P&L, premature delayed-data exit alerts, or fabricated realised P&L while providing practical portfolio analytics on Groww's free plan.

## ADR-011: Multi-Family Calibrated ML Prediction Engine & Strict Out-of-Sample Governance (v0.6.0)
- **Decision:**
  - Build a dedicated, non-LLM tabular ML prediction module (`backend/app/quant/ml/`) training 4 standard supervised model families (`logistic_regression`, `xgboost`, `lightgbm`, `random_forest`) across 3 distinct tasks: `ENTRY_LONG`, `ENTRY_SHORT`, and position-aware `EXIT_REVERSAL`.
  - Enforce strict chronological 60/20/20 splitting with purging (`88` rows/boundary) and embargo (`8` bars), bit-for-bit causal feature extraction (`33` market + `9` position features), net-of-charges triple-barrier labels (conservative same-bar stop-first), Validation-only Platt/Isotonic calibration, 3-fold expanding walk-forward validation, OOD `4σ` degradation to `MODEL NOT VALIDATED`, PSI drift monitoring, and immutable forward-prediction logging (`ml_forward_predictions`).
  - Keep deterministic monotonic trailing stops and completed-bar rules as the primary position-protection authority, treating `EXIT_REVERSAL` ML probabilities (measured OOS `AUC ~0.554`) strictly as a high-threshold risk-advisory signal rather than an autonomous liquidation trigger.
- **Rationale:** Ensures every displayed probability is genuinely calibrated, auditable, leak-free, and honest about statistical sample-size limits rather than over-claiming accuracy on noisy intraday equity data.

## ADR-012: 20-Strategy Intraday Suite, Monotonic Position Protection & Point-in-Time Case Study Replay (v0.6.0)
- **Decision:**
  - Expand the strategy suite to 20 independently testable intraday strategies (10 Long + 10 Dedicated Independent Short) with explicit SEBI cash-market intraday short eligibility (`no naked overnight shorts`, 15:10 IST square-off buffer ahead of Groww's 15:20 IST cutoff) and 4 distinct order action semantics (`BUY_OPEN_LONG`, `SELL_EXISTING_HOLDING`, `OPEN_SHORT`, `BUY_TO_COVER`).
  - Enforce a strict mathematical monotonicity invariant in `trailing_exit.py` and `position_intel.py` (protective stops never widen — LONG stops only move UP, SHORT stops only move DOWN) using `Decimal` arithmetic for all INR P&L and Indian statutory charge calculations.
  - Implement the dedicated `SIEMENS.NS` case study & multi-symbol Strategy Workbench (`/strategy-lab`) as a strictly point-in-time historical replay (`bars[:t+1]` only) that explicitly distinguishes genuine stored provider candles from user-reported trade references.
## ADR-013: Architectural Read-Only Broker Barrier, Current Groww `/v1/historical/candles`, Canonical NSE Candle Engine & 3-Tier Governance (v0.6.1)
- **Decision:**
  - Enforce read-only broker operation at the HTTP client layer (`GrowwAPIClient._assert_read_only_http_request()`) with an explicit GET allowlist, order-write path denylist, centralized `GrowwCategoryRateLimiter`, and a failing CI test (`test_ci_read_only_broker_enforcement_and_no_order_write_paths`).
  - Migrate historical candle calls to Groww's current documented `GET /v1/historical/candles` (`groww_symbol`, `candle_interval`, automatic `30d`/`90d`/`180d` chunking).
  - Build one canonical NSE `09:15 IST`-anchored multi-timeframe candle engine (`candle_engine.py`, `1m..1d`) with cumulative quote volume delta validation, live-vs-historical reconciliation preserving `previous_version_snapshot`, and quality-score gating of ML inference.
  - Enforce exact `33`/`42` ordered feature manifest parity (`dict_to_vector_strict()`), explicit `5 bps` one-way (`10 bps` round-trip) slippage consistency, 4 independent closed-state scenarios in `siemens_case_study.py`, and 3 separate readiness statuses (`Data Status`, `Model Status`, `Trading-System Status`) requiring `>= 30` live sessions and `>= 100` completed paper forward trades before economic approval.
- **Rationale:** Guarantees truthful separation between statistical validation, economic validation, and live Groww readiness while preserving `LIVE_ORDER_EXECUTION_ENABLED=false` permanently.

## ADR-014: Unified Personal Trading Terminal, Full NSE Cash-Equity Scanner, 5-Ledger Portfolio Accounting & Authoritative Central Candidate Engine (v0.7.0)
- **Decision:**
  - Unify the landing screen (`/`, `/dashboard`) into an institutional 7-section Personal Trading Dashboard featuring a Large Interactive Live Groww Candlestick Chart (defaulting contextually to the user's actual Groww holding, IST time axis, EMA 9/21/50 + VWAP + ORH/ORL overlays, and live WebSocket forming-bar updates) while preserving `/market-overview` and all 32 routes.
  - Replace hardcoded 55-stock scanner caps with `universe_scanner.py` dynamically classifying all `12,855` official Groww CSV rows into `4,165` eligible active NSE `CASH` `EQ` equities (`8,690` excluded transparently) with ISIN-verified metadata (`JPL` `INE0BJO01010` vs `JIOFIN` `INE758E01017`) and rate-limited rolling 50-symbol Groww `/v1/live-data/ltp` discovery (`volume=None`, never fabricated).
  - Enforce 5-ledger accounting in `portfolio_service.py` strictly separating (1) Actual Demat Holdings, (2) Open Intraday Positions (`quantity != 0`), (3) Closed Today Positions (`quantity == 0`, explicitly gross before charges), (4) Manual & CSV FIFO Tradebook, and (5) Isolated Paper Simulator, while flagging every holding breaching concentration limits across both cost and market value weights.
  - Consolidate candidate generation, risk veto, and Actual Holding Exit Monitoring into one authoritative service (`candidate_service.py` -> `/api/v1/candidates`) and expose a strictly read-only structured AI Companion context (`GET /api/v1/assistant/context`).
  - Isolate ML candle loading strictly by `candle_source` (`groww_historical_candles` vs `yahoo_finance_demo_candle`) so Pure-Groww (`12`) and Yahoo Research (`12`) artifacts remain active side-by-side without source contamination, while keeping statistical vs economic validation strictly separated.
- **Rationale:** Eliminates cross-page contradictions, blank-chart timestamp bugs, negative clock-skew latency readouts, and partial-coverage sector over-ranking while maintaining strict read-only broker safety (`LIVE_ORDER_EXECUTION_ENABLED=false`).

## ADR-015: Automated Full-NSE Rolling Scanner, Central ML Approval Registry, Strict Direction-Matched Economic Proof & Immutable Live-Session Canary (v0.7.1)
- **Decision:**
  - Upgrade `universe_scanner.py` with a persistent, non-overlapping (`asyncio.Lock`) **`UniverseRollingScanner`** (`artifacts/universe_scanner_state.json`) implementing 3-tier rolling coverage across all `4,165` eligible active NSE `CASH` `EQ` equities (exact `198`-row reconciliation from `4,363` raw rows: `197` ETFs/funds + `1` incomplete post-demerger `TATAMOTORS` `exchange_token=null`), bounded retry & batch bisection, exact latest-observation `func.max(id)` subquery (eliminating `5,000`-row clipping), and 14-metric transparent coverage (`FULL_LTP_PARTIAL_DEEP`).
  - Introduce a **Central Model Approval Registry** (`backend/app/quant/ml/registry.py` -> `GET /api/v1/ml/registry`) wired into `candidate_service.py` and `/api/v1/assistant/context` enforcing 14 independent governance fields per model (`18` `STATISTICALLY VALIDATED`, `6` `REJECTED`, **`0 / 24` economically approved**).
  - Fix the v0.7.0 backtest-harness direction-mismatch bug (which had simulated bidirectional `SELL` breakdowns on `side="LONG"`, producing a spurious `+₹1,763.84` `orb_breakout_v1` profit) by enforcing strict direction matching (`BUY->LONG`, `SELL->SHORT`), stop/target geometry validation, max 1 ORB/day, and multi-slippage stress testing (`5/10/15/20 bps` one-way + full NSE/Groww charges + IPFT) with day-block bootstrap 95% CIs and leave-best-day/symbol-out diagnostics in `backend/app/services/economic_validation.py` (`GET /api/v1/economic-validation/dashboard`).
  - Deploy an immutable **`LiveSessionCanaryRecorder`** (`artifacts/live_session_canary.jsonl` -> `GET /api/v1/canary/status`) that strictly rejects off-hours and synthetic/mock ticks so live NSE market-hours verification remains honestly **`PENDING LIVE SESSION`** until recorded during an actual open `09:15–15:30 IST` NSE session.
- **Rationale:** Replaces partial manual scanning (`143 -> 3,988/4,165` = `95.75%` live LTP; `1 -> 56` deep quotes/verified volume; `13 -> 25` equities with `106,130` Groww candles), eliminates a critical false-positive profitability artifact (`0/20` standalone rule strategies validated), and enforces strict scientific honesty across software, data, model, and strategy statuses (`LIVE_ORDER_EXECUTION_ENABLED=false` permanently).
