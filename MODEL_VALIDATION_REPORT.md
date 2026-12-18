# ArthaDesk v0.7.1 — Quantitative Model & Strategy Validation Report

**Updated:** 2026-12-18 (IST — Includes v0.7.1 Forensic 24-Model Audit, Per-Feature PSI Drift Diagnosis & Strict Direction-Matched 20-Strategy Economic Proof)  
**Data Sources (Strictly Isolated):** Genuine Groww Historical Candles (`groww_historical_candles`, `106,130` rows across `25` NSE equities) & Preserved Yahoo Finance Historical Candles (`yahoo_finance_demo_candle`, `100,119` rows)  
**Full v0.7.1 Forensic Breakdown:** See `docs/V071_ALL_24_MODELS_AUDIT.md`, `docs/V071_MODEL_CALIBRATION_AND_DRIFT.md`, `docs/V071_MODEL_ECONOMIC_VALIDATION.md`, `docs/V071_ALL_20_STRATEGIES.md`, and `docs/V071_STRATEGY_ECONOMIC_VALIDATION.md`.

## 0A. v0.7.1 Forensic Audit & Economic Validation Summary (2026-12-18 IST)

### All 24 ML Artifacts — Individual Forensic Audit & Central Registry (`GET /api/v1/ml/registry`)
- **Artifact & Inference Integrity:** `24 / 24` artifacts individually loaded, inferred, verified for exact `33` (`ENTRY`) / `42` (`EXIT_REVERSAL`) feature manifest parity, verified to reject missing/NaN/Inf vectors, and proved bit-for-bit causal under future-bar mutation (`ENTRY=True`, `EXIT_REVERSAL=True`).
- **Groww 5m Per-Feature PSI Drift Diagnosis:** Top drifting features are `gap_pct` (**`0.8855`**), `dist_pdl_pct` (**`0.4032`**), `dist_pdh_pct` (**`0.2836`**), `ema21_vs_50_pct` (**`0.2723`**), and `atr_pct` (**`0.2365`**).
- **Central Approval Registry Verdict:** `18 / 24` `STATISTICALLY VALIDATED`, `6 / 24` `REJECTED`, **`0 / 24` `ECONOMICALLY VALIDATED`**.

### Critical Quantitative Correction — Debunked v0.7.0 `orb_breakout_v1` False Positive (`0 / 20` Strategies Validated)
- Re-auditing all `20` standalone intraday rule strategies across `25` NSE equities × `15` Groww sessions (`₹25,000` ticket, `5/10/15/20 bps` one-way slippage + full NSE/Groww statutory charges + IPFT) discovered that v0.7.0's apparent `orb_breakout_v1` profit (`+₹1,763.84`, PF `1.43`) was a **backtest-harness direction-mismatch artifact** (bearish `SELL` breakdowns with `target_1 < entry` were simulated as `side="LONG"`, causing instant fake target fills).
- Under strict direction-matched execution (`BUY->LONG`, `SELL->SHORT`) + stop/target geometry validation + max 1 ORB/day:
  - **`orb_breakout_v1`:** `n=306`, `WR=13.7%`, Gross `-₹6,693.92`, Net@5bps **`-₹23,469.72`**, Net@10bps `-₹30,670.71`, PF `0.14`, 95% day-block bootstrap CI **`[-₹87.28, -₹65.29]`** -> **`REJECTED`**.
  - **`orb_retest_v1`:** `n=74`, `WR=20.3%`, Net@5bps **`-₹6,112.60`**, PF `0.11`, 95% CI **`[-₹101.52, -₹66.57]`** -> **`REJECTED`**.
  - **Overall 20-Strategy Verdict:** **ALL `20 / 20` standalone intraday strategies are net-negative** across `5/10/15/20 bps` slippage (`0 / 20` `ECONOMICALLY VALIDATED`; `20 / 20` `REJECTED` in the live Economic Validation Lab).

---

## 0. v0.7.0 Pure-Groww 12-Model Validation Baseline (2026-12-18 IST)

| Pure-Groww Task (`groww_historical_candles`) | Best Family | OOS ROC-AUC | Calibrated Brier | Naive Brier | Brier Skill | Max PSI | Statistical Status | Economic Status |
|---|---|---:|---:|---:|---:|---:|---|---|
| **`ENTRY_LONG`** (`id 13–16`) | Random Forest (`XGB 0.6510`) | **`0.6707`** | `0.1006` | `0.1048` | `+4.01%` | `0.3696` | `OOS STATISTICALLY VALIDATED` | `INSUFFICIENT EVIDENCE` |
| **`ENTRY_SHORT`** (`id 17–20`) | XGBoost (`LGBM 0.6476`) | **`0.6562`** | `0.0924` | `0.0956` | `+3.35%` | `0.3696` | `OOS STATISTICALLY VALIDATED` | `INSUFFICIENT EVIDENCE` |
| **`EXIT_REVERSAL`** (`id 21–24`) | Random Forest (`LGBM 0.5394`) | `0.5436` | `0.2505` | `0.2494` | `-0.44%` | `0.3776` | **`REJECTED` (`MODEL NOT VALIDATED`)** | `INSUFFICIENT EVIDENCE` |

- **Feature Parity & Inference Health:** `24 / 24` active artifacts (`12` Yahoo + `12` Pure-Groww) verified for exact `33`/`42` feature parity and zero-exception inference (`test_saved_ml_artifacts_exact_feature_parity_and_safety`).
- **Economic Governance Verdict:** **`0 / 24` models are economically approved for live trading.** High feature drift (`PSI 0.3696–0.3776`) on the current 15-session Groww window and `0` live forward sessions keep all automated live trade approvals strictly blocked (`WAIT / NO TRADE`).

---

## 1. Prior Preserved Yahoo Research Baseline (v0.6.0 — 12 Untouched Artifacts)

| Evaluation Dimension | Status | Measured Result |
| :--- | :---: | :--- |
| **Provider Verification & Dataset Integrity** | **TESTED** | `93,032` raw candles fetched (`100,119` total in DB) across 11 NSE equities + `^NSEI`; `0` invalid OHLC bars; `0` duplicates; gaps & zero-vol bars retained honestly without fabrication. |
| **Model 1A (`ENTRY_LONG`) OOS Statistical Skill** | **OUT-OF-SAMPLE VALIDATED** | Best family `xgboost`: OOS `ROC-AUC = 0.7194`, `PR-AUC = 0.1746`, Calibrated Brier `0.0798` vs Naive `0.0847` (`BSS = +5.79%`), Walk-Forward Mean AUC `0.6380`. |
| **Model 1B (`ENTRY_SHORT`) OOS Statistical Skill** | **OUT-OF-SAMPLE VALIDATED** | Best AUC `logistic_regression` (`0.7050`, `9` OOS trades, `+1.35%` net return, PF `1.85`); best Brier `random_forest` (`0.0786` vs Naive `0.0823`, `BSS = +4.50%`). |
| **Model 2 (`EXIT_REVERSAL`) OOS Statistical Skill** | **OUT-OF-SAMPLE VALIDATED** | Best family `xgboost`: OOS `ROC-AUC = 0.5538`, `PR-AUC = 0.5371`, Calibrated Brier `0.2485` vs Naive `0.2502` (`BSS = +0.68%`), Walk-Forward Mean AUC `0.5547`. Modest standalone edge — must be paired with monotonic trailing stops. |
| **OOS Economic Profitability Gate (`>= 30` trades)** | **INSUFFICIENT EVIDENCE** | On `ENTRY_LONG` / `ENTRY_SHORT` at `p >= 0.52`, calibrated ML avoids the `-75%` to `-78%` over-trading loss of naive rule-based entries by staying mostly in cash (`0–9` trades). Positive long-term net expectancy at statistically large OOS trade counts (`n >= 30`) is **not yet proven**. |
| **SIEMENS.NS Point-in-Time Reversal Case Study** | **TESTED** | On genuine `2026-12-17` 5m session (73 bars, 5 qty LONG @ `₹3,917.60`): `MFE = +₹728.00`, `MAE = -₹645.00`; first exit warning (`BOOK 50%`, breakeven stop `₹3,917.60`) at `09:30 IST` (`+₹59.19` net) & target hit at `09:35 IST` (`+₹281.38` net) vs original hold `-₹565.39` (**`+₹624.58` net protection benefit**). |
| **Live Paper-Trading Forward Validation** | **FORWARD-TESTED (INITIAL)** | `3` immutable live `DEMO_FEED` predictions logged on `2026-12-18 12:12 IST` (`SIEMENS`, `RELIANCE`, `TCS` — all `PENDING` 30m horizon evaluation). Multi-week live statistical significance remains pending. |

---

## 2. Dataset Partition & Purging Summary

- **Universe (11 NSE Cash Equities + NIFTY 50 Context):** `AXISBANK`, `BHARTIARTL`, `HDFCBANK`, `ICICIBANK`, `INFY`, `ITC`, `LT`, `RELIANCE`, `SBIN`, `SIEMENS`, `TCS` (+ `NIFTY`).
- **Session Window:** `2026-09-22` to `2026-12-18` (`60` trading days, `5m` interval, `horizon = 6` bars / `30 min`).

| Task | Total Samples | Train (60%) | Purged (T/V) | Validation (20%) | Purged (V/OOS) | Untouched OOS (20%) | Train Pos Rate | OOS Pos Rate |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `ENTRY_LONG` | 44,355 | 25,740 | 88 | 8,624 | 88 | **9,815** | 12.23% | 9.23% |
| `ENTRY_SHORT` | 44,355 | 25,740 | 88 | 8,624 | 88 | **9,815** | 12.18% | 8.91% |
| `EXIT_REVERSAL` | 46,117 | 26,736 | 88 | 8,987 | 88 | **10,218** | 48.16% | 49.68% |

---

## 3. Complete 12-Model Out-of-Sample Benchmark Table

### 3.1 Model 1A — `ENTRY_LONG` (OOS `n = 9,815`, Naive Base-Rate Brier = `0.0847`)

| Model Family | Calibration | Approval Status | ROC-AUC | PR-AUC | WF Mean AUC (3-Fold) | Raw Brier | Cal Brier | Brier Skill | Accuracy | OOS Trades (`p>=0.52`) | ML Net Return | Max PSI Drift |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`xgboost`** | Isotonic | `OUT-OF-SAMPLE VALIDATED` | **0.7194** | 0.1746 | 0.6380 `[0.630, 0.645, 0.639]` | 0.0797 | **0.0798** | **+5.79%** | 90.77% | 0 | `0.00%` | `0.1935` (`MODERATE`) |
| **`random_forest`** | Isotonic | `OUT-OF-SAMPLE VALIDATED` | 0.7188 | 0.1743 | **0.6485** `[0.657, 0.644, 0.645]` | 0.1679 | **0.0798** | **+5.79%** | 90.77% | 0 | `0.00%` | `0.1935` (`MODERATE`) |
| **`logistic_regression`** | Isotonic | `OUT-OF-SAMPLE VALIDATED` | 0.7106 | 0.1678 | 0.6225 `[0.654, 0.613, 0.601]` | 0.1819 | 0.0803 | +5.19% | 90.77% | 0 | `0.00%` | `0.1935` (`MODERATE`) |
| **`lightgbm`** | Isotonic | `OUT-OF-SAMPLE VALIDATED` | 0.7066 | **0.1747** | 0.6381 `[0.632, 0.643, 0.640]` | 0.0800 | 0.0803 | +5.19% | 90.77% | 0 | `0.00%` | `0.1935` (`MODERATE`) |

**Baselines on Same OOS Period (`ENTRY_LONG`):**
- **No-Trade Baseline:** `0.00%` net return (`0` trades, `0.00%` drawdown)
- **Buy-and-Hold Equal-Weight Benchmark:** `-1.01%` OOS return
- **Rule-Based Baseline (unfiltered momentum/EMA entries):** `486` OOS trades, Win Rate `12.76%`, Profit Factor `0.07`, Net Expectancy `-0.2875%/trade`, Cumulative Net Return **`-75.35%`**, Max Drawdown `75.38%`, Avg Charges `0.1869%`, Avg MFE/MAE `0.1321% / 0.2015%`.
- **Key Insight:** Calibration drastically reduces raw Brier error on `logistic_regression` (`0.1819 -> 0.0803`) and `random_forest` (`0.1679 -> 0.0798`). Because calibrated probabilities on `ENTRY_LONG` top out in the `20–40%` reliability bucket (`pred 25.7%` vs `actual 23.8%` for `xgboost`), the `0.52` trade gate **protects capital by taking 0 trades**, outperforming both Buy & Hold (`-1.01%`) and naive Rule-Based trading (`-75.35%`).

### 3.2 Model 1B — `ENTRY_SHORT` (OOS `n = 9,815`, Naive Base-Rate Brier = `0.0823`)

| Model Family | Calibration | Approval Status | ROC-AUC | PR-AUC | WF Mean AUC (3-Fold) | Raw Brier | Cal Brier | Brier Skill | OOS Trades (`p>=0.52`) | Win Rate | Profit Factor | ML Net Return | Max DD |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`logistic_regression`** | Isotonic | `OUT-OF-SAMPLE VALIDATED` | **0.7050** | 0.1509 | 0.5974 `[0.603, 0.599, 0.591]` | 0.1969 | 0.0822 | +0.12% | **9** | **55.56%** | **1.85** | **+1.35%** | 0.90% |
| **`random_forest`** | Isotonic | `OUT-OF-SAMPLE VALIDATED` | 0.6847 | **0.1543** | **0.6258** `[0.603, 0.641, 0.634]` | 0.1805 | **0.0786** | **+4.50%** | 0 | N/A | N/A | `0.00%` | 0.00% |
| **`xgboost`** | Isotonic | `OUT-OF-SAMPLE VALIDATED` | 0.6762 | 0.1539 | 0.6146 `[0.596, 0.620, 0.628]` | 0.0786 | 0.0793 | +3.65% | 0 | N/A | N/A | `0.00%` | 0.00% |
| **`lightgbm`** | Isotonic | `OUT-OF-SAMPLE VALIDATED` | 0.6752 | 0.1477 | 0.6137 `[0.599, 0.618, 0.623]` | 0.0791 | 0.0795 | +3.40% | 2 | 0.00% | 0.00 | `-0.74%` | 0.74% |

**Baselines on Same OOS Period (`ENTRY_SHORT`):**
- **No-Trade Baseline:** `0.00%` | **Buy & Hold:** `-1.01%` | **Rule-Based Short Baseline:** `517` trades, Win Rate `10.25%`, PF `0.03`, Cumulative Net Return `-77.94%`.
- **Sample-Size Caution:** While `logistic_regression` achieved `+1.35%` net return (`PF 1.85`, avg charges `0.0969%`, avg MFE/MAE `0.643% / 0.355%`), **`n = 9` trades is below the `n >= 30` statistical significance gate** — reported honestly as promising but **NOT YET STATISTICALLY CONCLUSIVE**.

### 3.3 Model 2 — `EXIT_REVERSAL` (OOS `n = 10,218`, Naive Base-Rate Brier = `0.2502`)

| Model Family | Calibration | Approval Status | ROC-AUC | PR-AUC | WF Mean AUC (3-Fold) | Raw Brier | Cal Brier | Brier Skill | Precision / Recall / F1 | ML Signal Trades (`p>=0.52`) | Standalone Net Return |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`xgboost`** | Isotonic | `OUT-OF-SAMPLE VALIDATED` | **0.5538** | **0.5371** | **0.5547** `[0.556, 0.549, 0.559]` | 0.2483 | 0.2485 | +0.68% | 57.6% / 19.8% / 0.294 | 785 | `-5.61%` (PF `0.89`) |
| **`random_forest`** | Isotonic | `OUT-OF-SAMPLE VALIDATED` | 0.5506 | 0.5354 | 0.5517 `[0.554, 0.543, 0.557]` | 0.2482 | **0.2484** | **+0.72%** | 55.1% / 27.6% / 0.368 | 519 | `-2.43%` (PF `0.93`) |
| **`lightgbm`** | Isotonic | `OUT-OF-SAMPLE VALIDATED` | 0.5494 | 0.5327 | 0.5520 `[0.555, 0.546, 0.556]` | 0.2489 | 0.2490 | +0.48% | 54.5% / 29.8% / 0.385 | 619 | `-3.46%` (PF `0.92`) |
| **`logistic_regression`** | Isotonic | `OUT-OF-SAMPLE VALIDATED` | 0.5440 | 0.5268 | 0.5413 `[0.545, 0.534, 0.545]` | 0.2485 | 0.2490 | +0.48% | 54.0% / 35.7% / 0.430 | 456 | `-1.55%` (PF `0.95`) |

- **Rule-Based Reversal Baseline (`EXIT_REVERSAL`):** `556` signals, Win Rate `42.45%`, PF `1.10`, Cumulative Return `+4.21%` (Max DD `6.93%`).
- **Key Operational Decision:** Because standalone ML exit thresholds (`p >= 0.52`) underperform the deterministic rule-based exit baseline (`-1.55%` to `-5.61%` vs `+4.21%`), ArthaDesk's Position Protection Centre uses **deterministic monotonic trailing stops + breakeven@1R + completed-bar VWAP/EMA rules as primary protection**, and surfaces Model 2 (`EXIT_REVERSAL`) strictly as a **high-threshold (`>= 62%–68%`) risk-tightening/partial-booking advisory signal**.

---

## 4. Calibration Reliability, Reconciled `ENTRY_SHORT` Audit & `EXIT_REVERSAL` Threshold Audit (v0.6.1)

### Calibration Reliability (OOS Splits — `xgboost` AND `entry_short_logistic_regression` Shown Explicitly)
| Task & Model Family | 0–20% (n / Pred / Actual) | 20–40% (n / Pred / Actual) | 40–60% (n / Pred / Actual) | 60–80% (n / Pred / Actual) | 80–100% (n / Pred / Actual) | Preds `>=0.52` → Non-Overlap Trades |
| :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `ENTRY_LONG` (`xgboost`) | `9,171` / `9.19%` / `8.21%` | `644` / `25.71%` / `23.76%` | `0` / — / — | `0` / — / — | `0` / — / — | `0 → 0` |
| `ENTRY_SHORT` (`xgboost`) | `9,350` / `10.36%` / `8.27%` | `457` / `26.65%` / `21.88%` | `8` / `48.99%` / `25.00%` | `0` / — / — | `0` / — / — | `0 → 0` |
| **`ENTRY_SHORT` (`logistic_regression`)** | `9,714` / `10.58%` / `8.84%` | `47` / `23.12%` / `19.15%` | `9` / `43.75%` / `11.11%` | `1` / `68.15%` / `0.00%` | `44` / `98.71%` / `13.64%` | **`45 → 9` (`5W/4L`, 100% `SIEMENS`)** |
| `EXIT_REVERSAL` (`xgboost`) | `5` / `1.14%` / `80.0%` | `1,654` / `38.44%` / `41.66%` | `8,503` / `49.06%` / `51.11%` | `55` / `60.42%` / `65.45%` | `1` / `99.0%` / `100.0%` | — |

- **Reconciliation Note (B):** The 9 `ENTRY_SHORT` OOS trades came from `logistic_regression` (`45` predictions `>= 0.52` collapsing to `9` non-overlapping trades — **all 9 concentrated on `SIEMENS` across `2026-12-16..17`** due to isotonic tail overconfidence in the `80–100%` bin), NOT `xgboost` (`0` trades).

### `EXIT_REVERSAL` (`xgboost`) Advisory Threshold Economic Audit on Untouched OOS (`n = 10,218`)
| Threshold | Warnings | True Reversals | False Warnings | Missed Reversals | Precision / FPR | Net P&L Effect / Warning | 95% Block-Bootstrap CI | Economic Verdict |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `55%` | `860` | `507` | `353` | `4,569` | `58.95%` / `6.87%` | `+0.0071%` | `[-0.0087%, +0.0228%]` | `NOT_ECONOMICALLY_PROVEN` |
| `60%` | `56` | `37` | `19` | `5,039` | `66.07%` / `0.37%` | `+0.0228%` | `[-0.0463%, +0.0786%]` | `NOT_ECONOMICALLY_PROVEN` |
| **`62%`** | **`1`** | `1` | `0` | `5,075` | `100.0%` / `0.00%` | `+0.3600%` | N/A (`n=1`) | **`INSUFFICIENT_WARNINGS`** |
| **`65%`** | **`1`** | `1` | `0` | `5,075` | `100.0%` / `0.00%` | `+0.3600%` | N/A (`n=1`) | **`INSUFFICIENT_WARNINGS`** |
| **`68%`** | **`1`** | `1` | `0` | `5,075` | `100.0%` / `0.00%` | `+0.3600%` | N/A (`n=1`) | **`INSUFFICIENT_WARNINGS`** |

### Feature Drift (Population Stability Index — Train vs OOS)
- Overall Status: **`MODERATE_DRIFT`** (`Max PSI = 0.1935` on `ENTRY_*`, `0.1899` on `EXIT_REVERSAL`; threshold for `SIGNIFICANT_DRIFT` is `0.25`).
- Top PSI feature: `gap_pct` (`0.1935`), followed by `upper_wick_ratio` (`0.0857`), `lower_wick_ratio` (`0.0844`), `body_pct` (`0.0789`), `ret_12` (`0.0538`).

---

## 5. Dedicated `SIEMENS.NS` 4-Scenario Historical Point-in-Time Reversal Case Study (Rebuilt v0.6.1)

- **Classification:** `COMPARABLE_HISTORICAL_POINT_IN_TIME_REPLAY` (NOT proof of general profitability).
- **Strict Separation:** User-reported reference (`~₹120 profit @ ~09:45 → ~-₹170 loss`) is strictly isolated from genuine stored Yahoo Finance `5m` candles for `SIEMENS.NS` on `2026-12-17` (`73` bars, `5` shares LONG opened at `09:25 IST` close `₹3,917.60` + `5 bps` one-way slippage = `₹3,919.56`, Initial SL `₹3,896.91`, Target `₹3,958.98`).
- **Terminal `CLOSED` State Invariant:** Once `remaining_quantity == 0`, every subsequent bar is permanently `CLOSED` with zero further exit signals.

| Independent Scenario | Closed At (IST) | Fills | Gross P&L (₹) | Statutory Charges (₹) | One-Way Slippage Total (₹) | Realised Net P&L (₹) | MFE Retained |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1. Original Unmanaged Hold (EOD Close)** | `15:25` | `2` | `-532.35` | `52.44` | `19.35` | **`-584.79`** | `-81.4%` |
| **2. 50% Partial Booking @ 1R + Monotonic Trail** | `10:05` | `3` | `+316.02` | `53.68` | `19.77` | **`+262.34`** | `36.5%` |
| **3. Full Exit at Initial Target (`2.4×ATR`)** | `09:35` | `2` | `+187.20` | `53.50` | `19.70` | **`+133.70`** | `38.8%` |
| **4. Monotonic Chandelier/Breakeven Trail (No Cap)** | `10:05` | `2` | `+464.80` | `53.83` | `19.85` | **`+410.97`** | `57.2%` |

---

## 6. Live Paper-Trading Forward Validation Log (Immutable Before Outcome)

Logged via `POST /api/v1/ml/forward/log` on genuine live `DEMO_FEED` observations on `2026-12-18 12:12:37 IST` (PostgreSQL table `ml_forward_predictions`, zero mutation of prior records):

| ID | Symbol | Task | Model Version | Obs Time (IST) | Entry Ref (₹) | SL / Target (₹) | Cal Prob | Proposed Action | Status |
| :---: | :---: | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `#1` | `SIEMENS` | `ENTRY_LONG` | `entry_long_xgboost_20261218_061825` | `11:35:02` | `3,813.70` | `3,802.26 / 3,830.86` | `11.72%` | `WAIT / NO TRADE` | `PENDING` |
| `#2` | `RELIANCE` | `ENTRY_LONG` | `entry_long_xgboost_20261218_061825` | `11:35:11` | `1,255.70` | `1,251.93 / 1,261.35` | `11.72%` | `WAIT / NO TRADE` | `PENDING` |
| `#3` | `TCS` | `ENTRY_SHORT` | `entry_short_xgboost_20261218_061935` | `11:35:22` | `2,503.80` | `2,511.31 / 2,492.53` | `25.60%` | `WAIT / NO TRADE` | `PENDING` |

- **Honest Status:** All 3 initial live forward predictions appropriately output `WAIT / NO TRADE` (calibrated probabilities well below `52%`) and are awaiting subsequent 30-minute bar closure for automated evaluation via `GET /api/v1/ml/forward/performance`.
