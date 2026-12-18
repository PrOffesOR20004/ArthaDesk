# ML Model Leakage, Feature Manifest & Threshold Audit (`docs/MODEL_LEAKAGE_AUDIT.md`)

**Date:** 2026-12-18 (IST)  
**Modules Audited:** `backend/app/quant/ml/features.py`, `labels.py`, `trainer.py`, `inference.py`, `validation_audit.py`

## 1. Exact Ordered Feature Manifest Verification (`TRAIN == VALIDATION == INFERENCE`)
- **`ENTRY_FEATURE_NAMES` (`33` features — SHA-256 manifest hash enforced at inference):**
  - Price & Structure (13): `ret_1`, `ret_3`, `ret_6`, `ret_12`, `body_pct`, `upper_wick_ratio`, `lower_wick_ratio`, `gap_pct`, `dist_vwap_pct`, `dist_orh_pct`, `dist_orl_pct`, `dist_pdh_pct`, `dist_pdl_pct`
  - Trend (7): `ema9_vs_21_pct`, `ema21_vs_50_pct`, `ema9_slope_pct`, `ema21_slope_pct`, `macd_hist_pct`, `adx_14`, `hh_hl_score`
  - Momentum (4): `rsi_14`, `roc_5`, `mom_accel`, `consec_dir`
  - Volume (3): `rvol_20`, `vol_accel`, `price_vol_div`
  - Volatility (3): `atr_pct`, `bb_width_pct`, `intraday_range_pct`
  - Market Context (3): `nifty_ret_3`, `rel_strength_vs_nifty`, `minutes_since_open`
- **`POSITION_EXTRA_FEATURE_NAMES` (`9` features):** `pos_side_sign`, `pos_unrealised_pnl_pct`, `pos_mfe_pct`, `pos_mae_pct`, `pos_giveback_from_mfe_pct`, `pos_dist_to_stop_pct`, `pos_time_in_bars`, `pos_vwap_aligned`, `pos_ema_aligned`
- **`EXIT_FEATURE_NAMES` (`42` features):** Exact concatenation `ENTRY_FEATURE_NAMES + POSITION_EXTRA_FEATURE_NAMES`.
- **Enforcement:** `dict_to_vector_strict()` and `predict_calibrated()` now reject inference immediately (`available=False`, `approval_status="MODEL NOT VALIDATED"`) if any feature is missing, `NaN`/`Inf`, or reordered relative to the artifact manifest. Every inference returns `feature_manifest_hash` and `feature_vector_hash`.

## 2. Causality, Splitting & Purging Verification
1. **Bit-for-Bit Causality (`test_ml_features_strictly_zero_lookahead`):** Wildly mutating `bars[51:]` produces `0.0` delta on `extract_entry_features_series(bars)[50]`.
2. **Global Date-Based Chronological Splitting:** 60% Train / 20% Validation (Calibration) / 20% Untouched OOS Test grouped by `session_date` across all 11 symbols so no same-session cross-symbol leakage occurs.
3. **Purging & Embargo:** `88` samples (`8` embargo bars × `11` symbols) purged at both Train/Val and Val/OOS boundaries.
4. **Slippage Consistency:** `5.0 bps` (`0.05%`) **one-way per leg** (`10.0 bps` = `0.10%` round-trip) consistently applied across `labels.py`, `backtest_service.py`, `paper_trading.py`, and `siemens_case_study.py` — zero double-counting (unit-tested in `test_strict_feature_manifest_rejection_and_one_way_slippage_consistency`).

## 3. Reproducible OOS Reconciliation & `EXIT_REVERSAL` Threshold Economic Audit
- **`ENTRY_SHORT` 9-Trade Discrepancy Resolved:** The 9 OOS trades (`5` wins, `4` losses) belonged to `entry_short_logistic_regression` (`45` predictions `>= 0.52` → `9` non-overlapping trades, **all 9 concentrated in `SIEMENS` on `2026-12-16..17`** due to isotonic tail overconfidence), whereas `entry_short_xgboost` had `0` predictions `>= 0.52` (`8` in `40–60%`, `0` in `60–80%`).
- **`EXIT_REVERSAL` (`xgboost`) Advisory Thresholds Audit on Untouched OOS (`n = 10,218`):**
  - `62%`, `65%`, `68%`: only **`1` warning** triggered (`5,075` missed reversals) → **`INSUFFICIENT_WARNINGS`**.
  - `60%`: `56` warnings (`37` TP, `19` FP, precision `66.1%`, net effect `+0.0228%`, **95% bootstrap CI `[-0.0463%, +0.0786%]`**) → **`NOT_ECONOMICALLY_PROVEN`**.
  - `55%`: `860` warnings (`507` TP, `353` FP, precision `58.95%`, net effect `+0.0071%`, **95% bootstrap CI `[-0.0087%, +0.0228%]`**) → **`NOT_ECONOMICALLY_PROVEN`**.
- **Governance Action:** None of the `EXIT_REVERSAL` thresholds is activated as an automated exit rule; monotonic trailing stops remain primary protection.
