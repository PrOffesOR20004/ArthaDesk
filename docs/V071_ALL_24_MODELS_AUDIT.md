# ArthaDesk v0.7.1 — Complete Forensic Audit of ALL 24 Saved ML Model Artifacts

- **Timestamp (IST):** `2026-12-18 19:10 IST`
- **Software Version:** `ArthaDesk v0.7.1`
- **Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent, Architectural & CI Enforced — Read-Only Groww Integration)
- **Instrument Snapshot Hash:** `b63975053b588953`
- **Verification Command:** `.\backend\.venv\Scripts\python.exe scratch/v071_phase_de_quant_forensic_audit.py + pytest test_all_saved_ml_artifacts_individual_inference_and_strict_rejection`
- **Approval / Evidence Status:** `ARTIFACT VERIFIED` (`24/24`) · `INFERENCE VERIFIED` (`24/24`) · `STATISTICALLY VALIDATED` (`18/24`) · `REJECTED` (`6/24`) · `ECONOMICALLY VALIDATED` (`0/24`)

---

## 1. Aggregate Forensic Verification Results

- **Artifacts Audited Individually:** **`24 / 24`** (`12` Preserved Yahoo Research + `12` Pure-Groww)
- **All Load Successfully (`joblib.load`):** **`True`** (`24/24`)
- **All Infer Cleanly (`[0, 1]`, finite, bit-reproducible):** **`True`** (`24/24`)
- **All Exact Feature Manifest Parity (`33` ENTRY / `42` EXIT):** **`True`** (`24/24`)
- **All Strictly Reject Missing Features & NaN/Inf Inputs:** **`True`** (`24/24`)
- **Bit-for-Bit Future-Mutation Zero-Leakage Proof:** ENTRY = **`True`** · EXIT_REVERSAL = **`True`**
- **Economically Approved for Live Automation (`Central Model Approval Registry`):** **`0 / 24`**

## 2. Complete 24-Artifact Individual Validation Inventory

| ID | Model Version | Task | Family | Provider | SHA-256 | Features | Sample P(REL) | OOS AUC | Cal vs Naive Brier | Max PSI | Statistical Status | Economic Status | Live Allowed |
|---:|---|---|---|---|---|---|---:|---:|---|---:|---|---|---|
| 1 | `entry_long_logistic_regression_20261218_061825` | `ENTRY_LONG` | `logistic_regression` | `Yahoo` | `612eb1d50151be1d` | `33` (`OK`) | `0.599836` | `0.7106` | `0.0803` vs `0.0847` | `0.1935` | `STATISTICALLY VALIDATED` | `INSUFFICIENT EVIDENCE` | `NO` |
| 2 | `entry_long_xgboost_20261218_061825` | `ENTRY_LONG` | `xgboost` | `Yahoo` | `d444d4e7bd4419f8` | `33` (`OK`) | `0.116641` | `0.7194` | `0.0798` vs `0.0847` | `0.1935` | `STATISTICALLY VALIDATED` | `INSUFFICIENT EVIDENCE` | `NO` |
| 3 | `entry_long_lightgbm_20261218_061825` | `ENTRY_LONG` | `lightgbm` | `Yahoo` | `238987ab81d9bc7a` | `33` (`OK`) | `0.116468` | `0.7066` | `0.0803` vs `0.0847` | `0.1935` | `STATISTICALLY VALIDATED` | `INSUFFICIENT EVIDENCE` | `NO` |
| 4 | `entry_long_random_forest_20261218_061825` | `ENTRY_LONG` | `random_forest` | `Yahoo` | `5003eeb1210eb9f3` | `33` (`OK`) | `0.529826` | `0.7188` | `0.0798` vs `0.0847` | `0.1935` | `STATISTICALLY VALIDATED` | `INSUFFICIENT EVIDENCE` | `NO` |
| 5 | `entry_short_logistic_regression_20261218_061935` | `ENTRY_SHORT` | `logistic_regression` | `Yahoo` | `efb3a61502613c89` | `33` (`OK`) | `0.635011` | `0.705` | `0.0822` vs `0.0823` | `0.1935` | `STATISTICALLY VALIDATED` | `INSUFFICIENT EVIDENCE` | `NO` |
| 6 | `entry_short_xgboost_20261218_061935` | `ENTRY_SHORT` | `xgboost` | `Yahoo` | `f1fae33b8ea972a3` | `33` (`OK`) | `0.168467` | `0.6762` | `0.0793` vs `0.0823` | `0.1935` | `STATISTICALLY VALIDATED` | `INSUFFICIENT EVIDENCE` | `NO` |
| 7 | `entry_short_lightgbm_20261218_061935` | `ENTRY_SHORT` | `lightgbm` | `Yahoo` | `e4fd0aec5a822a0f` | `33` (`OK`) | `0.162384` | `0.6752` | `0.0795` vs `0.0823` | `0.1935` | `STATISTICALLY VALIDATED` | `INSUFFICIENT EVIDENCE` | `NO` |
| 8 | `entry_short_random_forest_20261218_061935` | `ENTRY_SHORT` | `random_forest` | `Yahoo` | `a40525137572dc79` | `33` (`OK`) | `0.541703` | `0.6847` | `0.0786` vs `0.0823` | `0.1935` | `STATISTICALLY VALIDATED` | `INSUFFICIENT EVIDENCE` | `NO` |
| 9 | `exit_reversal_logistic_regression_20261218_062048` | `EXIT_REVERSAL` | `logistic_regression` | `Yahoo` | `b146c58ca461b8b5` | `42` (`OK`) | `0.456414` | `0.544` | `0.249` vs `0.2502` | `0.1899` | `REJECTED` | `REJECTED` | `NO` |
| 10 | `exit_reversal_xgboost_20261218_062048` | `EXIT_REVERSAL` | `xgboost` | `Yahoo` | `1633121643cc21c2` | `42` (`OK`) | `0.356835` | `0.5538` | `0.2485` vs `0.2502` | `0.1899` | `STATISTICALLY VALIDATED` | `INSUFFICIENT EVIDENCE` | `NO` |
| 11 | `exit_reversal_lightgbm_20261218_062048` | `EXIT_REVERSAL` | `lightgbm` | `Yahoo` | `bb2c1eec51c0f22b` | `42` (`OK`) | `0.382081` | `0.5494` | `0.249` vs `0.2502` | `0.1899` | `REJECTED` | `REJECTED` | `NO` |
| 12 | `exit_reversal_random_forest_20261218_062048` | `EXIT_REVERSAL` | `random_forest` | `Yahoo` | `fa83cc2b531c681c` | `42` (`OK`) | `0.427992` | `0.5506` | `0.2484` vs `0.2502` | `0.1899` | `STATISTICALLY VALIDATED` | `INSUFFICIENT EVIDENCE` | `NO` |
| 13 | `groww_entry_long_logistic_regression_20261218_102448` | `ENTRY_LONG` | `logistic_regression` | `Groww` | `63d0db7bd24e3185` | `33` (`OK`) | `0.533557` | `0.6451` | `0.1018` vs `0.1048` | `0.3696` | `STATISTICALLY VALIDATED` | `INSUFFICIENT EVIDENCE` | `NO` |
| 14 | `groww_entry_long_xgboost_20261218_102448` | `ENTRY_LONG` | `xgboost` | `Groww` | `12e6b07f75f1a74a` | `33` (`OK`) | `0.14717` | `0.651` | `0.1015` vs `0.1048` | `0.3696` | `STATISTICALLY VALIDATED` | `INSUFFICIENT EVIDENCE` | `NO` |
| 15 | `groww_entry_long_lightgbm_20261218_102448` | `ENTRY_LONG` | `lightgbm` | `Groww` | `d338cdb9e7dd484c` | `33` (`OK`) | `0.158621` | `0.6457` | `0.1015` vs `0.1048` | `0.3696` | `STATISTICALLY VALIDATED` | `INSUFFICIENT EVIDENCE` | `NO` |
| 16 | `groww_entry_long_random_forest_20261218_102448` | `ENTRY_LONG` | `random_forest` | `Groww` | `7ae7db4f7e379477` | `33` (`OK`) | `0.51378` | `0.6707` | `0.1006` vs `0.1048` | `0.3696` | `STATISTICALLY VALIDATED` | `INSUFFICIENT EVIDENCE` | `NO` |
| 17 | `groww_entry_short_logistic_regression_20261218_102517` | `ENTRY_SHORT` | `logistic_regression` | `Groww` | `831bd42a220a8356` | `33` (`OK`) | `0.601284` | `0.6183` | `0.0941` vs `0.0956` | `0.3696` | `STATISTICALLY VALIDATED` | `INSUFFICIENT EVIDENCE` | `NO` |
| 18 | `groww_entry_short_xgboost_20261218_102517` | `ENTRY_SHORT` | `xgboost` | `Groww` | `f7cf6cd710722f32` | `33` (`OK`) | `0.194078` | `0.6562` | `0.0924` vs `0.0956` | `0.3696` | `STATISTICALLY VALIDATED` | `INSUFFICIENT EVIDENCE` | `NO` |
| 19 | `groww_entry_short_lightgbm_20261218_102517` | `ENTRY_SHORT` | `lightgbm` | `Groww` | `3149bd868c5b13cc` | `33` (`OK`) | `0.165643` | `0.6476` | `0.0926` vs `0.0956` | `0.3696` | `STATISTICALLY VALIDATED` | `INSUFFICIENT EVIDENCE` | `NO` |
| 20 | `groww_entry_short_random_forest_20261218_102517` | `ENTRY_SHORT` | `random_forest` | `Groww` | `46ee30446b8931f1` | `33` (`OK`) | `0.524074` | `0.6468` | `0.0927` vs `0.0956` | `0.3696` | `STATISTICALLY VALIDATED` | `INSUFFICIENT EVIDENCE` | `NO` |
| 21 | `groww_exit_reversal_logistic_regression_20261218_102547` | `EXIT_REVERSAL` | `logistic_regression` | `Groww` | `d5b8a3ddb3b1e353` | `42` (`OK`) | `0.422699` | `0.5138` | `0.2515` vs `0.2494` | `0.3776` | `REJECTED` | `REJECTED` | `NO` |
| 22 | `groww_exit_reversal_xgboost_20261218_102547` | `EXIT_REVERSAL` | `xgboost` | `Groww` | `5259601928be4fdb` | `42` (`OK`) | `0.379772` | `0.538` | `0.2506` vs `0.2494` | `0.3776` | `REJECTED` | `REJECTED` | `NO` |
| 23 | `groww_exit_reversal_lightgbm_20261218_102547` | `EXIT_REVERSAL` | `lightgbm` | `Groww` | `69cd0303689603c4` | `42` (`OK`) | `0.320795` | `0.5394` | `0.2493` vs `0.2494` | `0.3776` | `REJECTED` | `REJECTED` | `NO` |
| 24 | `groww_exit_reversal_random_forest_20261218_102547` | `EXIT_REVERSAL` | `random_forest` | `Groww` | `7a70c38031252795` | `42` (`OK`) | `0.416449` | `0.5436` | `0.2505` vs `0.2494` | `0.3776` | `REJECTED` | `REJECTED` | `NO` |

## 3. Central Model Approval Registry (`GET /api/v1/ml/registry`)

Every artifact is governed by 14 independent fields in `backend/app/quant/ml/registry.py`, consumed directly by `/api/v1/ml/registry`, `/api/v1/assistant/context`, `/api/v1/economic-validation/dashboard`, and `/daily-ops`. Zero unapproved models can bypass backend governance.
