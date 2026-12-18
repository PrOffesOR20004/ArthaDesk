# ArthaDesk v0.6.1 — Phase Zero Baseline Audit & Mandatory Reconciliation (`docs/V061_BASELINE_AUDIT.md`)

**Audit Date:** 2026-12-18 (IST)  
**Baseline Release Audited:** ArthaDesk v0.6.0 (`c:\Users\Hp\Desktop\StockPredic`)  
**Audit Execution Script:** `phase0_baseline_audit.py` (strictly read-only; zero DB writes, zero artifact overwrites)  
**Execution Safety Verified:** `LIVE_ORDER_EXECUTION_ENABLED=false` (hard-enforced in config and client)

---

## 1. Repository Architecture & Actual Implemented Functionality

- **Backend (`backend/app/`):** FastAPI modular monolith (Python 3.14, SQLAlchemy 2.0, Alembic, Pydantic v2, httpx, scikit-learn, xgboost, lightgbm, joblib).
  - Providers: `backend/app/providers/groww/` (REST v1 + WebSocket `GrowwFeedManager` + official CSV sync), `backend/app/providers/demo/` (`YahooFinanceDemoClient`, `DemoFeedPoller`, `lab_ingest.py`), `backend/app/providers/historical/`, `backend/app/providers/simulation/`, `backend/app/providers/verifier.py`.
  - Quant & ML: `backend/app/quant/` (`data_quality.py`, `indicators.py`, `costs.py`, `market_regime.py`, `scoring.py`, `risk_engine.py`, `exit_intelligence.py`, `accuracy_engine.py`, `decision_engine.py`, `premarket.py`, `ranking_engine.py`, `trailing_exit.py`, `position_intel.py`, `siemens_case_study.py`, `strategies/` with 20 intraday + 1 short-term strategy, `ml/` with `features.py`, `labels.py`, `trainer.py`, `inference.py`).
  - API Routers: `auth.py`, `groww.py`, `market_data.py`, `strategies.py`, `portfolio.py`, `paper.py`, `replay_backtest.py`, `journal_alerts.py`, `ml_lab.py`, `ws.py`.
- **Database (`PostgreSQL 17.10` on `127.0.0.1:5433`):** `38` public tables (Alembic head `ffc49c1f5b8e` + runtime `create_all` for v0.6.0 ML tables `ml_model_artifacts` and `ml_forward_predictions`).
- **Frontend (`frontend/src/`):** Next.js 15 App Router + TypeScript + Tailwind CSS + TradingView Lightweight Charts v5 (`27` UI pages; `29` compiled Next.js routes).

---

## 2. Database & Model Artifact Inventory (Baseline Snapshot)

### PostgreSQL Table Inventory (Key Non-Zero Tables out of 38 Total)
| Table | Rows | Provenance / Notes |
| :--- | :---: | :--- |
| `ohlcv_candles` | `100,119` | `5m=56,610`, `15m=19,900`, `1m=20,460`, `1d=3,149` (Yahoo Finance `yahoo_finance_demo_candle`) |
| `instrument_master` | `12,855` | Official Groww `instrument.csv` NSE/BSE `CASH` sync + 2 startup seed rows |
| `market_observations` | `2,310` | `yahoo_finance_demo_quote` & live poll snapshots |
| `market_index_snapshots` | `769` | NIFTY, BANKNIFTY, FINNIFTY, MIDCPNIFTY, SENSEX demo snapshots |
| `provider_health_logs` | `265` | Groww & Yahoo health/verification logs |
| `data_quality_logs` | `94` | Historical/demo validation logs |
| `backtest_configurations` / `backtest_results` | `15` / `15` | Immutable backtest runs |
| `ml_model_artifacts` | `12` | Active v0.6.0 models (4 families × 3 tasks) |
| `ml_forward_predictions` | `3` | Initial `PENDING` live `DEMO_FEED` predictions (`SIEMENS`, `RELIANCE`, `TCS`) |
| `actual_groww_holdings` / `actual_groww_positions` | `2` / `0` | Read-only Groww holdings (`JPL`, `RELIANCE`; `₹25,138.80` invested) |
| `paper_accounts` / `paper_orders` / `paper_positions` / `paper_trades` | `1` / `14` / `6` / `12` | Independent simulated paper account |
| `watchlists` / `watchlist_stocks` | `8` / `24` | User & preset watchlists |

### Disk Artifact Inventory (`backend/artifacts/models/`)
- **12 active production v0.6.0 artifacts** (`_20261218_061825`, `_061935`, `_062048`) matching PostgreSQL `ml_model_artifacts`.
- **Confirmed Defect (Artifact Pollution):** `12` extra `INSUFFICIENT EVIDENCE` `.joblib` files (`_062507`, `_062514`, `_064232`, `_064233`) were written into `backend/artifacts/models/` by `test_ml_training_calibration_walkforward_and_inference` during `pytest` runs because `trainer.py` wrote directly to `ARTIFACTS_DIR` instead of accepting a test `tmp_path` directory. (Preserved untouched in Phase 0; fixed in Phase 4 so tests write to `tmp_path`.)

---

## 3. Baseline Verification Results (Before Any Phase 1+ Changes)

- **Backend `pytest` (`backend\.venv\Scripts\pytest.exe backend/tests -v`):** **`43 / 43 PASSED`** (`17.18s`).
- **Frontend TypeScript (`pnpm --dir frontend run typecheck`):** **`PASSED` (`0` errors)**.
- **Frontend Lint (`pnpm --dir frontend run lint`):** **`FAILED` (`Missing script: lint` in `frontend/package.json`)** — confirmed missing capability to add in Phase 7/9.
- **Frontend Build (`next build`):** `29 / 29` routes built.

---

## 4. Mandatory Existing-Report Reconciliations (A–E)

### A. Feature Count Mismatch — RECONCILED
Inspection of `backend/app/quant/ml/features.py`, all `.joblib` bundles, and PostgreSQL `ml_model_artifacts` proves:
- **`ENTRY_FEATURE_NAMES` = EXACTLY `33` features** (`13` Price & Structure + `7` Trend + `4` Momentum + `3` Volume + `3` Volatility + `3` Market Context):
  1–13 (Price & Structure): `ret_1`, `ret_3`, `ret_6`, `ret_12`, `body_pct`, `upper_wick_ratio`, `lower_wick_ratio`, `gap_pct`, `dist_vwap_pct`, `dist_orh_pct`, `dist_orl_pct`, `dist_pdh_pct`, `dist_pdl_pct`  
  14–20 (Trend): `ema9_vs_21_pct`, `ema21_vs_50_pct`, `ema9_slope_pct`, `ema21_slope_pct`, `macd_hist_pct`, `adx_14`, `hh_hl_score`  
  21–24 (Momentum): `rsi_14`, `roc_5`, `mom_accel`, `consec_dir`  
  25–27 (Volume): `rvol_20`, `vol_accel`, `price_vol_div`  
  28–30 (Volatility): `atr_pct`, `bb_width_pct`, `intraday_range_pct`  
  31–33 (Market Context): `nifty_ret_3`, `rel_strength_vs_nifty`, `minutes_since_open`
- **`POSITION_EXTRA_FEATURE_NAMES` = EXACTLY `9` features:**
  34–42: `pos_side_sign`, `pos_unrealised_pnl_pct`, `pos_mfe_pct`, `pos_mae_pct`, `pos_giveback_from_mfe_pct`, `pos_dist_to_stop_pct`, `pos_time_in_bars`, `pos_vwap_aligned`, `pos_ema_aligned`
- **`EXIT_FEATURE_NAMES` = `ENTRY_FEATURE_NAMES + POSITION_EXTRA_FEATURE_NAMES` = EXACTLY `42` features.**
- **Verification across all `.joblib` artifacts & DB rows:** `100%` exact ordered match (`TRAIN_FEATURE_NAMES == VALIDATION_FEATURE_NAMES == INFERENCE_FEATURE_NAMES`).
- **Root Cause of Discrepancy:** `MODEL_CARD.md` Section 3 had hand-typed miscounts (`10/6/5` instead of `13/7/4`) and 5 stale feature names. Furthermore, `dict_to_vector()` in `features.py` currently uses `feat.get(k, 0.0)` instead of strictly rejecting missing or mismatched feature manifests — this will be hardened in Phase 4.

### B. `ENTRY_SHORT` 9 OOS Trades vs 8-Count Calibration Bin — RECONCILED
Reconstructed directly from saved `.joblib` artifacts against the untouched OOS split (`2026-12-03..2026-12-18`, `n = 9,815`):
- **Root Cause:** `MODEL_VALIDATION_REPORT.md` Section 4 displayed **`entry_short_xgboost`**'s calibration bins (`0-20%: 9,350`, `20-40%: 457`, `40-60%: 8`, `60-80%: 0`, `80-100%: 0` → `0` predictions `>= 0.52`, `0` trades), whereas Section 3.2's **`9` OOS trades** came from **`entry_short_logistic_regression`**.
- **Exact Reproducible Breakdown for `entry_short_logistic_regression_20261218_061935`:**
  - Calibration bins: `0-20%: 9,714` | `20-40%: 47` | `40-60%: 9` | `60-80%: 1` | `80-100%: 44`
  - Predictions `>= 0.52`: **`45`** (`1` in `60-80%` + `44` in `80-100%`)
  - Eligible non-overlapping trades after per-symbol position lock (`s.bar_index <= last_end[s.symbol]`): **`9` unique trades (`5` profitable, `4` losing)** — exact OOS indices `[6565, 7401, 7445, 7522, 7673, 7878, 8252, 8639, 8863]`.
  - **Critical Quant Finding Revealed by Reconstruction:** All `9` trades occurred on **one single symbol (`SIEMENS`)** on just **two days (`2026-12-16` & `2026-12-17`)**, and `IsotonicRegression` produced severe tail overconfidence (`44` predictions at `98.7%` vs `13.64%` actual positive rate). This confirms `ENTRY_SHORT` is **`INSUFFICIENT EVIDENCE` / NOT ECONOMICALLY VALIDATED**.

### C. `SIEMENS.NS` 2026-12-17 Replay — CONFIRMED DEFECT
- In `backend/app/quant/siemens_case_study.py`, the timeline loop continues evaluating and emitting `EXIT FULL POSITION` rows for all 71 subsequent bars **after** the simulated position would have already exited on `09:30` / `09:35`.
- Phase 6 will rebuild this into **4 independent, cleanly separated scenarios** (1. Original unmanaged hold, 2. 50% partial booking + protective trailing stop, 3. Target exit, 4. Alternative reversal/stop exit) where closed positions permanently transition to `CLOSED` with zero post-close exit alerts, full per-fill accounting (charges + slippage), and strict separation of user-reported reference amounts vs provider historical OHLCV.

### D. Backend Test Inventory — RECONCILED
Exact progression across releases (verified directly in `backend/tests/test_*.py`):
- `v0.2.0`: `18` tests (`test_quant_and_orb.py` [7], `test_regime_scoring_risk.py` [5], `test_groww_paper_replay_backtest_api.py` [6 — note `test_db` is a pytest fixture, not a test])
- `v0.2.1`: `+6` = `24` tests (`test_groww_connection_audit.py` [6])
- `v0.3.0`: `+6` = `30` tests (`test_demo_provider_and_modes.py` [6])
- `v0.4.0`: `+5` = `35` tests (`test_master_enhancements.py` [5])
- `v0.4.1`: `+3` = `38` tests (`test_master_enhancements.py` expanded from 5 -> 8)
- `v0.6.0`: `+5` = **`43` tests** (`test_ml_and_v060.py` [5]) — `0` removed, `0` skipped, `0` failed (`43 / 43 PASSED`).

### E. Slippage Definition — RECONCILED
- Verified across `labels.py` (lines 90, 116, 141–147), `backtest_service.py` (lines 66, 235–236, 303–304), and `paper_trading.py` (lines 49, 235–240, 263):
  - `slippage_bps = 5.0` = **`0.05%` ONE-WAY per executed leg** (entry AND exit), i.e. **`0.10%` (`10 bps`) round-trip slippage** on Market/Stop legs (`0%` on passive Limit fills).
  - **Zero double-counting** in code, but prior `MODEL_CARD.md` omitted the explicit "one-way per leg (`0.10%` round-trip)" phrasing. Phase 4 & 5 add explicit unit tests proving exact entry and exit slippage without double-counting.

---

## 5. Confirmed Defects, Unverified Claims & Missing Capabilities

1. **Outdated Groww Historical Endpoint (`client.py`):** Currently calls `/v1/historical/candle/range` with `trading_symbol` & `interval_in_minutes`. Official current Groww API route is **`GET /v1/historical/candles`** using `groww_symbol` and `candle_interval` (`1minute`, `3minute`, `5minute`, `10minute`, `15minute`, `30minute`, `1hour`, `1day`, etc.) with max request windows `30d` (`1m–5m`), `90d` (`10m–30m`), and `180d` (`1h–1month`).
2. **Missing Architectural Read-Only HTTP Path Guard & Centralized Rate Limiter (`client.py`):** `place_order`/`modify_order`/`cancel_order` raise `LiveExecutionProhibitedError`, but `_request()` itself does not yet explicitly reject order-writing HTTP paths (`/v1/order/create`, `/v1/order/modify`, `/v1/order/cancel`, `/v1/smart-order/*`, etc.) or enforce Groww's centralized category rate limits (`auth 5/s`, `live_data 10/s`, `non_trading 20/s`).
3. **Missing Read-Only Groww Order/Trade History Sync:** `GET /v1/order/list` (read-only) is not yet integrated into `GrowwAPIClient` / portfolio reconciliation.
4. **Candle Engine Gaps:** Needs canonical multi-timeframe (`1m, 3m, 5m, 10m, 15m, 30m, 60m, 1d`) NSE `09:15 IST`-anchored construction, cumulative quote volume delta validator (resets/negatives/missing snapshots), provisional live vs historical candle reconciliation with audit discrepancy storage, and per-instrument/interval quality score gating ML inference.
5. **Inference Feature Schema Enforcement:** `dict_to_vector()` silently defaults missing keys to `0.0` instead of rejecting missing/reordered features; needs strict manifest validation & feature hash logging.
6. **`EXIT_REVERSAL` Threshold Economic Audit Missing:** Proposed `62%` / `65%` / `68%` advisory thresholds have not yet been evaluated on untouched OOS data.
7. **SIEMENS Replay Closed-State Defect:** Emits post-close `EXIT FULL POSITION` actions instead of locking state to `CLOSED` across 4 independent scenarios.
8. **Missing Frontend `lint` Script, Multi-TF Chart Switcher (`1m, 3m, 5m, 10m, 15m, 30m, 1h, 1d`), Browser/Sound/Telegram Notifications, Daily Operations Runbook UI & 3-Tier Governance Status Bar.**
9. **External Paid-Entitlement Blockers (Unchanged & Explicitly Disclosed):** Live Groww quotes, Groww historical candles, and live `GrowwFeed` WebSocket ticks require a paid Groww Trading API subscription (`₹499/mo + 18% GST`) and a valid daily user token; NSE pre-open IEP/IEQ order books, India VIX, and GIFT NIFTY require authorised feeds not present in Groww Free or Yahoo Chart v8.
