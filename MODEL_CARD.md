# ArthaDesk v0.7.1 — Machine Learning Model Card

**Updated:** 2026-12-18 (IST — ArthaDesk v0.7.1: Complete 24/24 Forensic Model Audit, Central ML Approval Registry & Per-Feature PSI Drift Diagnosis)  
**Platform:** ArthaDesk — Personal Indian Equity Intraday Research & Paper-Trading Terminal  
**Execution Safety:** `LIVE_ORDER_EXECUTION_ENABLED=false` (permanently disabled; strictly read-only Groww integration)  
**Regulatory Disclosure:** Personal research & decision-support software only. Not SEBI-registered investment advice. No profit or accuracy guarantee.

> **v0.7.1 Complete 24-Artifact Forensic Audit & Governance Update (2026-12-18 IST — see `docs/V071_ALL_24_MODELS_AUDIT.md`, `docs/V071_MODEL_CALIBRATION_AND_DRIFT.md`, `docs/V071_MODEL_ECONOMIC_VALIDATION.md`):**
> - **All `24 / 24` Active Model Artifacts Individually Audited:** `all_load=True`, `all_infer=True`, `all_parity=True` (`ENTRY_LONG`/`ENTRY_SHORT`: `33` features `d2e8c31c60fe5045`; `EXIT_REVERSAL`: `42` features `43308924fac7a6db`), `all_missing_and_nan_rejected=True`, and bit-for-bit Future-Mutation Zero-Leakage Proof `ENTRY=True` & `EXIT_REVERSAL=True`.
> - **Per-Feature Groww 5m PSI Drift Root Cause:** Top drifting features across the Groww 5m training/OOS boundary are `gap_pct` (**`0.8855`**), `dist_pdl_pct` (**`0.4032`**), `dist_pdh_pct` (**`0.2836`**), `ema21_vs_50_pct` (**`0.2723`**), and `atr_pct` (**`0.2365`**), confirming overnight/multi-day regime shifts dominate drift.
> - **Central Model Approval Registry (`GET /api/v1/ml/registry`, wired into `candidate_service.py` & AI Companion):**
>   - `18 / 24` **`STATISTICALLY VALIDATED`** (`8` Yahoo `ENTRY_*`, `2` Yahoo `EXIT_REVERSAL` [`xgboost`, `random_forest`], `8` Pure-Groww `ENTRY_*` — exact table in `docs/V071_ALL_24_MODELS_AUDIT.md`).
>   - `6 / 24` **`REJECTED`** (`2` Yahoo `EXIT_REVERSAL` [`logistic_regression`, `lightgbm`] + all `4` Pure-Groww `EXIT_REVERSAL` models failing AUC/Brier governance gates).
>   - **`0 / 24` `ECONOMICALLY VALIDATED` / Approved for Live Automation** — all 24 remain blocked from live trade approval pending `>= 30` live NSE sessions & `>= 100` completed paper forward trades with positive net expectancy after charges/slippage.

> **v0.7.0 Provider-Isolated Dual-Suite Baseline (2026-12-18 IST):**
> - **Total Active Model Artifacts:** **`24 / 24`** (`12` Preserved Yahoo Research models on `yahoo_finance_demo_candle` + **`12` New Pure-Groww models** trained strictly on `groww_historical_candles`, `0%` cross-source mixing enforced in `load_verified_symbol_bars()`).
> - **Exact Ordered Feature Manifests (`24 / 24` Verified Parity):** `ENTRY_LONG` & `ENTRY_SHORT` = **`33` features** (`ENTRY_FEATURE_NAMES`, hash `d2e8c31c60fe5045`); `EXIT_REVERSAL` = **`42` features** (`EXIT_FEATURE_NAMES`, hash `43308924fac7a6db`). Missing, NaN, or reordered features are rejected at inference.
> - **Pure-Groww Validation Verdict (`docs/V070_MODEL_VALIDATION.md`):**
>   - `ENTRY_LONG` (`4` families): `OOS STATISTICALLY VALIDATED` (`AUC 0.6451–0.6707`, best RF `0.6707`, Brier `0.1006` vs Naive `0.1048`) · Economic Status: **`INSUFFICIENT EVIDENCE`**.
>   - `ENTRY_SHORT` (`4` families): `OOS STATISTICALLY VALIDATED` (`AUC 0.6183–0.6562`, best XGB `0.6562`, Brier `0.0924` vs Naive `0.0956`) · Economic Status: **`INSUFFICIENT EVIDENCE`**.
>   - `EXIT_REVERSAL` (`4` families): **`REJECTED` / `MODEL NOT VALIDATED`** (`AUC 0.5138–0.5436`, failed naive Brier `0.2494` gate) — strictly advisory; deterministic monotonic trailing stops remain primary.
>   - **Economically Approved for Live Automation:** **`0 / 24`** (All blocked pending `>= 30` live NSE sessions & `>= 100` forward paper trades).

---

## 1. Model Overview & Intended Use

ArthaDesk trains and deploys **three separate, independently calibrated binary probability models** across **four supervised tabular ML families** (`logistic_regression`, `xgboost`, `lightgbm`, `random_forest` — 12 Yahoo research artifacts + 12 Pure-Groww artifacts = **24 active model artifacts** stored in `backend/artifacts/models/` and indexed in PostgreSQL table `ml_model_artifacts`):

| Task Identifier | Model Role | Label Definition (Strict Net-of-Charges Triple-Barrier) | Feature Count | Horizon |
| :--- | :--- | :--- | :---: | :---: |
| **`ENTRY_LONG`** (Model 1A) | Long Entry Probability | `1` if future high reaches `+1.5 × ATR(14)` **before** future low hits `-1.0 × ATR(14)` within `6` five-minute bars (`30 min`) **and** net P&L after Groww/NSE intraday statutory charges + `0.05%` slippage > `0`. Conservative same-bar rule: if both stop and target occur inside the same bar, stop is assumed hit first (`0`). | 33 | 30 min (6 × 5m) |
| **`ENTRY_SHORT`** (Model 1B) | Short Entry Probability | `1` if future low reaches `-1.5 × ATR(14)` **before** future high hits `+1.0 × ATR(14)` within `6` five-minute bars (`30 min`) **and** net P&L after intraday charges + slippage > `0`. Same-bar conservative stop-first rule applies. Intraday cash-market short only (SEBI no naked overnight short rule). | 33 | 30 min (6 × 5m) |
| **`EXIT_REVERSAL`** (Model 2) | Position-Aware Adverse Reversal Probability | `1` if an open intraday position experiences a `>= 0.75 × ATR(14)` adverse move within the next `6` five-minute bars (`30 min`). Evaluates market state **plus** live position context (unrealised P&L %, MFE, MAE, giveback from peak, distance to stop, bars held). | 42 (33 market + 9 position) | 30 min (6 × 5m) |

### Intended Use
- Quantitative decision support and paper-trading research on Indian NSE cash equities.
- Filtering low-probability intraday setups and surfacing elevated reversal risk on open paper positions alongside monotonic trailing stops and completed-bar rules.

### Explicitly Prohibited Uses
- **Never** used to place live Groww orders (`LIVE_ORDER_EXECUTION_ENABLED=false`).
- **Never** treats raw uncalibrated classifier scores as trading probabilities.
- **Never** treats `DEMO_FEED` (Yahoo Finance) predictions as live actionable broker trade recommendations.
- **Never** uses an LLM as a numerical stock-price forecaster.

---

## 2. Training Data Provenance & Coverage

- **Source:** Genuine Yahoo Finance Chart API v8 candles verified via `backend/app/providers/verifier.py` (`yahoo_finance_demo_candle`) and persisted into PostgreSQL 17 (`ohlcv_candles`).
- **Training Universe (11 Liquid NSE Equities + NIFTY 50 Context):**  
  `SIEMENS`, `RELIANCE`, `TCS`, `HDFCBANK`, `INFY`, `SBIN`, `ICICIBANK`, `BHARTIARTL`, `LT`, `AXISBANK`, `ITC` + `^NSEI` (`NIFTY`).
- **Date Range:** `2026-09-22` to `2026-12-18` (**60 NSE trading sessions** of 5-minute continuous-session bars; `09:15–15:25 IST` strictly filtered by `filter_continuous_session_bars()` — pre-open and post-close bars excluded).
- **Verified Multi-Interval Database Inventory:** `100,119` total candles (`5m: 56,610`, `15m: 19,900`, `1m: 20,460`, `1d: 3,149`), `0` invalid OHLC bars, `0` duplicate bars.
- **Sample Counts (5m Horizon = 6 bars):**
  - `ENTRY_LONG` / `ENTRY_SHORT`: `44,355` samples (`Train=25,740`, `Val=8,624`, `OOS=9,815`, `88` purged at Train/Val boundary, `88` purged at Val/OOS boundary, `embargo=8` bars).
  - `EXIT_REVERSAL`: `46,117` samples (`Train=26,736`, `Val=8,987`, `OOS=10,218`, `88` purged at each boundary).

---

## 3. Exact Ordered Feature Manifest & Leakage Controls (Reconciled v0.6.1)

**Strict Enforcement (`TRAIN == VALIDATION == INFERENCE`):** `dict_to_vector_strict()` and `predict_calibrated()` enforce exact manifest parity and reject inference if any required feature is missing, `NaN`/`Inf`, or reordered.

### `ENTRY_FEATURE_NAMES` — Exactly `33` Strictly Causal Features (`SHA-256 hash: d2e8c31c60fe5045`)
- **Price & Structure (13):** `ret_1`, `ret_3`, `ret_6`, `ret_12`, `body_pct`, `upper_wick_ratio`, `lower_wick_ratio`, `gap_pct`, `dist_vwap_pct`, `dist_orh_pct`, `dist_orl_pct`, `dist_pdh_pct`, `dist_pdl_pct`
- **Trend (7):** `ema9_vs_21_pct`, `ema21_vs_50_pct`, `ema9_slope_pct`, `ema21_slope_pct`, `macd_hist_pct`, `adx_14`, `hh_hl_score`
- **Momentum (4):** `rsi_14`, `roc_5`, `mom_accel`, `consec_dir`
- **Volume (3):** `rvol_20`, `vol_accel`, `price_vol_div` (zero/missing volume explicitly retained — never fabricated from tick counts)
- **Volatility (3):** `atr_pct`, `bb_width_pct`, `intraday_range_pct`
- **Market Context (3):** `nifty_ret_3`, `rel_strength_vs_nifty`, `minutes_since_open`

### `POSITION_EXTRA_FEATURE_NAMES` — Exactly `9` Position-Aware Features
- `pos_side_sign`, `pos_unrealised_pnl_pct`, `pos_mfe_pct`, `pos_mae_pct`, `pos_giveback_from_mfe_pct`, `pos_dist_to_stop_pct`, `pos_time_in_bars`, `pos_vwap_aligned`, `pos_ema_aligned`

### `EXIT_FEATURE_NAMES` — Exactly `42` Features (`33 + 9`, `SHA-256 hash: 43308924fac7a6db`)
- Exact ordered concatenation `ENTRY_FEATURE_NAMES + POSITION_EXTRA_FEATURE_NAMES`.

### Slippage Definition (Reconciled Consistently Across Labels, Backtesting, Paper Trading & Case Study)
- **`5.0 bps` (`0.05%`) ONE-WAY slippage per executed leg** (`10.0 bps` = **`0.10%` round-trip slippage** on Market/Stop entry + exit; `0%` on passive Limit fills) — verified zero double-counting by unit test `test_strict_feature_manifest_rejection_and_one_way_slippage_consistency`.

### Anti-Leakage Guarantees
1. **Bit-for-bit causality unit test (`test_ml_features_strictly_zero_lookahead`):** Verified that modifying future bars `bars[t+1:]` causes `0.0` change in `extract_entry_features_series(bars)[t]`.
2. **Chronological 60/20/20 splitting:** Never randomly shuffled across time.
3. **Purging & Embargo (`embargo_bars = 8`):** Drops overlapping label windows (`88` samples per boundary across 11 symbols) between Train/Validation and Validation/Out-of-Sample partitions.
4. **Out-of-training Calibration:** Platt scaling (`LogisticRegression`) and Isotonic Regression (`IsotonicRegression`) are fitted **strictly on the Validation split**, selecting whichever achieves lower Validation Brier score, then evaluated on the untouched Out-of-Sample split.

---

## 4. Approval Gates, Out-of-Distribution (OOD) & Drift Governance

A trained model receives `OUT-OF-SAMPLE VALIDATED` only when it satisfies all automated gates on the untouched OOS split (`backend/app/quant/ml/trainer.py`):
- OOS sample count `>= 200`
- OOS `ROC-AUC > 0.52`
- Calibrated OOS Brier score `<` Naive base-rate Brier score (`Brier Skill Score > 0`)
- Walk-forward expanding 3-fold validation completed

Otherwise the model is flagged `INSUFFICIENT EVIDENCE` or `MODEL NOT VALIDATED`.

At inference time (`backend/app/quant/ml/inference.py`):
- **OOD Guard:** Every feature vector is compared against training-set means & standard deviations. If `>= 3` features exceed `4.0σ`, `is_out_of_distribution=True` and `approval_status` is downgraded to **`MODEL NOT VALIDATED`** with an explicit warning.
- **Population Stability Index (PSI) Drift Monitoring:** Computed on every training/OOS boundary (`<0.10`: `STABLE`, `0.10–0.25`: `MODERATE_DRIFT`, `>0.25`: `SIGNIFICANT_DRIFT`). Current 60-day OOS PSI is `0.1935` (`MODERATE_DRIFT`, driven primarily by overnight `gap_pct` regime shifts).

---

## 5. Known Limitations & Honest Risk Warnings

1. **Low Intraday Base Rate for Net-of-Charges Breakouts:** Across 60 NSE trading days, only `~9.2%` (`ENTRY_LONG`) and `~8.9%` (`ENTRY_SHORT`) of arbitrary 5-minute bars hit `+1.5×ATR` before `-1.0×ATR` net of Groww/NSE statutory charges within 30 minutes. Consequently, properly calibrated probabilities rarely exceed `52%` on random bars (`XGBoost`/`RF`/`LR` on `ENTRY_LONG` take `0` OOS trades at `p >= 0.52`, honestly staying in cash rather than over-trading into negative expectancy).
2. **Short-Horizon Exit Noise (`EXIT_REVERSAL`):** Model 2 achieves modest OOS discrimination (`ROC-AUC 0.544–0.554`, Brier Skill Score `+0.0048` to `+0.0072`). It **must not** be used alone to liquidate positions; ArthaDesk pairs it with deterministic monotonic trailing stops, breakeven@1R protection, and completed-bar VWAP/EMA reversal rules.
3. **Universe & Survivorship Scope:** Trained on 11 large-cap liquid NSE stocks over 60 trading days (`2026-09-22` to `2026-12-18`). Generalisation to mid-caps, small-caps, expiry days, budget days, or multi-year macro regimes is **not yet validated**.
4. **Provider Constraints:** Yahoo Finance `5m` history is capped at `60d` and `1m` at `5–7d`, with occasional 0-volume opening bars and intraday gaps (`45–52` gaps across 60 days per symbol, flagged honestly by `ProviderVerifier`). Pre-open NSE IEP/IEQ order books, India VIX, and GIFT NIFTY are `UNAVAILABLE`.
5. **Forward Validation Still Accumulating:** 3 immutable live `DEMO_FEED` predictions (`SIEMENS`, `RELIANCE`, `TCS`) were logged on `2026-12-18 12:12 IST` and are currently `PENDING` horizon completion. Statistical significance requires multi-week live paper-trading forward accumulation.
