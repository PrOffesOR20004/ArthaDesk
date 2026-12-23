# PART 23 — Training Dataset & Chronological Split Report

- **Dataset Provider:** `yahoo_finance_15yr_daily` (`1d`)
- **Total Feature-Engineered Samples:** `262,399` across `78` NSE symbols and `3,481` trading dates
- **Causal Feature Count:** `32` strictly causal features (200-bar warm-up dropped)
- **Automated Future-Mutation Causality Test:** **PASSED (0.0 leakage)** (`max_abs_diff=0.0` across `27` columns)

## Strictly Chronological 70% / 15% / 15% Date-Aligned Split (with Purge & Embargo)

| Split | Date Range | Rows | Purge / Embargo |
|---|---|---:|---|
| **Train (70%)** | `2012-10-12 -> 2022-09-13` | 180,505 | 5d purge before Val |
| **Validation (15%)** | `2022-09-28 -> 2024-10-25` | 39,935 | 5d embargo / 5d purge |
| **Locked Final Test (15%)** | `2024-11-11 -> 2026-12-16` | 40,399 | Evaluated **ONCE** after model freeze |

## Feature List (Strictly Causal at t <= bar_close)

`ret_1d`, `ret_3d`, `ret_5d`, `ret_10d`, `ret_20d`, `ema9_dist`, `ema21_dist`, `ema50_dist`, `ema200_dist`, `ema9_21_spread`, `ema21_50_spread`, `higher_high_5d`, `higher_low_5d`, `atr14_pct`, `bb_width_20`, `bb_pos_20`, `range_expansion_5d`, `gap_pct`, `rsi14`, `macd_hist_pct`, `adx14`, `rvol_20`, `vol_accel_5_20`, `log_turnover_20d`, `dist_from_20d_high`, `dist_from_20d_low`, `pullback_from_5d_high`, `nifty_ret_5d`, `nifty_ema20_dist`, `vix_level`, `vix_change_5d`, `rel_strength_vs_nifty_20d`
