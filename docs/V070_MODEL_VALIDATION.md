# ArthaDesk v0.7.0 — Quantitative ML Model Validation Report (All 24 Artifacts)

**Execution Timestamp:** `2026-12-18T16:03:09+05:30`  
**Total Active Model Artifacts:** **`24 / 24`** (`12` Preserved Yahoo Research + `12` New Pure-Groww Models)  
**Feature Manifest Parity:** **`24 / 24` EXACT** (`33` ENTRY features / `42` EXIT_REVERSAL features)  
**Inference Health:** **`24 / 24` OK**  
**Economically Approved for Automated Live Trading:** **`0 / 24`** (All strictly blocked pending `>= 30` live sessions & `>= 100` forward trades)

---

## 1. Strict Provider Isolation Fix (v0.7.0)

During Phase C auditing, `load_verified_symbol_bars()` in `backend/app/quant/ml/trainer.py` was hardened to enforce strict `candle_source`, `is_complete=True`, and `quality_status="VALID"` filtering. This guarantees:
- **Pure-Groww Models (`id 13–24`)** were trained, calibrated (isotonic regression), and evaluated strictly on `groww_historical_candles` (`88,193` rows across NSE equities), with **0% Yahoo contamination**.
- **Yahoo Research Models (`id 1–12`)** remain preserved and active strictly on `yahoo_finance_demo_candle` (`100,119` rows) for comparative research and reproducibility.
- Verified by automated unit test `test_ml_candle_loader_strict_source_isolation` and `test_saved_ml_artifacts_exact_feature_parity_and_safety`.

---

## 2. Complete Pure-Groww Model Validation Table (`12` New Artifacts)

| ID | Task | Family | OOS ROC-AUC | Calibrated Brier | Naive Brier | Brier Skill | Walk-Forward Mean AUC | Max PSI Drift | Statistical Status | Economic Status |
|---:|---|---|---:|---:|---:|---:|---:|---:|---|---|
| 13 | `ENTRY_LONG` | Logistic Regression | `0.6451` | `0.1018` | `0.1048` | `+0.0286` | `0.5464` | `0.3696` | `OOS STATISTICALLY VALIDATED` | `INSUFFICIENT EVIDENCE` |
| 14 | `ENTRY_LONG` | XGBoost | `0.6510` | `0.1015` | `0.1048` | `+0.0315` | `0.6071` | `0.3696` | `OOS STATISTICALLY VALIDATED` | `INSUFFICIENT EVIDENCE` |
| 15 | `ENTRY_LONG` | LightGBM | `0.6457` | `0.1015` | `0.1048` | `+0.0315` | `0.6026` | `0.3696` | `OOS STATISTICALLY VALIDATED` | `INSUFFICIENT EVIDENCE` |
| 16 | `ENTRY_LONG` | Random Forest | **`0.6707`** | **`0.1006`** | `0.1048` | **`+0.0401`** | **`0.6192`** | `0.3696` | `OOS STATISTICALLY VALIDATED` | `INSUFFICIENT EVIDENCE` |
| 17 | `ENTRY_SHORT` | Logistic Regression | `0.6183` | `0.0941` | `0.0956` | `+0.0157` | `0.5777` | `0.3696` | `OOS STATISTICALLY VALIDATED` | `INSUFFICIENT EVIDENCE` |
| 18 | `ENTRY_SHORT` | XGBoost | **`0.6562`** | **`0.0924`** | `0.0956` | **`+0.0335`** | `0.5977` | `0.3696` | `OOS STATISTICALLY VALIDATED` | `INSUFFICIENT EVIDENCE` |
| 19 | `ENTRY_SHORT` | LightGBM | `0.6476` | `0.0926` | `0.0956` | `+0.0314` | `0.6075` | `0.3696` | `OOS STATISTICALLY VALIDATED` | `INSUFFICIENT EVIDENCE` |
| 20 | `ENTRY_SHORT` | Random Forest | `0.6468` | `0.0927` | `0.0956` | `+0.0303` | **`0.6159`** | `0.3696` | `OOS STATISTICALLY VALIDATED` | `INSUFFICIENT EVIDENCE` |
| 21 | `EXIT_REVERSAL` | Logistic Regression | `0.5138` | `0.2515` | `0.2494` | `-0.0084` | `0.5438` | `0.3776` | `REJECTED` (`MODEL NOT VALIDATED`) | `INSUFFICIENT EVIDENCE` |
| 22 | `EXIT_REVERSAL` | XGBoost | `0.5380` | `0.2506` | `0.2494` | `-0.0048` | `0.5520` | `0.3776` | `REJECTED` (`MODEL NOT VALIDATED`) | `INSUFFICIENT EVIDENCE` |
| 23 | `EXIT_REVERSAL` | LightGBM | `0.5394` | `0.2493` | `0.2494` | `+0.0004` | `0.5508` | `0.3776` | `REJECTED` (`MODEL NOT VALIDATED`) | `INSUFFICIENT EVIDENCE` |
| 24 | `EXIT_REVERSAL` | Random Forest | `0.5436` | `0.2505` | `0.2494` | `-0.0044` | `0.5513` | `0.3776` | `REJECTED` (`MODEL NOT VALIDATED`) | `INSUFFICIENT EVIDENCE` |

---

## 3. Preserved Yahoo Research Baseline (`12` Artifacts — Untouched)

| Task | Best Family | OOS ROC-AUC | Calibrated Brier | Naive Brier | Walk-Forward Mean AUC | Economic Status |
|---|---|---:|---:|---:|---:|---|
| `ENTRY_LONG` (`id 1–4`) | XGBoost / RF | `0.7194` / `0.7188` | `0.0798` | `0.0847` | `0.6380` / `0.6485` | `INSUFFICIENT EVIDENCE` |
| `ENTRY_SHORT` (`id 5–8`) | Logistic / RF | `0.7050` / `0.6847` | `0.0786` (RF) | `0.0823` | `0.6258` (RF) | `INSUFFICIENT EVIDENCE` |
| `EXIT_REVERSAL` (`id 9–12`) | XGBoost | `0.5538` | `0.2485` | `0.2502` | `0.5547` | `INSUFFICIENT EVIDENCE` |

---

## 4. Honest Scientific Conclusions & Risk Governance

1. **Statistical vs Economic Separation**: All 8 Pure-Groww `ENTRY_LONG` and `ENTRY_SHORT` models demonstrate statistically significant discrimination on untouched OOS Groww data (`AUC 0.618–0.671`, positive Brier Skill Score `+1.57%` to `+4.01%`). However, **statistical significance does NOT equal net profitability after NSE charges + slippage**.
2. **High Feature Drift Warning (`PSI = 0.3696–0.3776`)**: Because the current Groww historical sample spans ~15–20 trading sessions across regime transitions, PSI exceeds `0.25` (`DRIFT DETECTED` governance guard active). Collecting 60–90 trading days of Groww history is required before economic re-evaluation.
3. **`EXIT_REVERSAL` Failed Validation**: All 4 Pure-Groww `EXIT_REVERSAL` models achieved `AUC 0.514–0.544` (essentially random coin-flipping) and failed Brier skill gates. They are explicitly marked **`REJECTED` / `MODEL NOT VALIDATED`** and strictly excluded from live exit automation — deterministic monotonic trailing stops (Chandelier ATR + Breakeven@1R + completed-bar VWAP/EMA rules) remain the sole authoritative exit framework.
