# Model Failure Root Causes & Feature-Level PSI Drift Diagnosis

**Generated:** 2026-12-22 11:03:15 IST  
**Code Commit:** `5514822` (Branch: `research/v0.7.6-quant-validation`, Baseline Tag: `v0.7.5.2-pre-v076-quant`)  
**Broker Safety:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent Read-Only; Zero Order Writes)  
**Trade Ledger CSV:** `docs/v076_quant_research/ledgers/v076_new_strategies_trades.csv` (`3,378` simulated trades)


## Primary Failure Modes
1. **Severe Feature Distribution Shift (PSI `0.3696–0.3776` on 12/12 Groww Models):** The Groww training snapshot spans a narrow intraday regime (`~15` sessions, limited symbol set) compared to live December 2026 market volatility, opening gaps, and volume distributions.
2. **Threshold / Base-Rate Mismatch:** Multiple models achieve `ROC-AUC 0.60–0.65` with **zero recall / zero qualifying trades** at high precision thresholds (`precision=0.0, recall=0.0`), proving statistical discrimination does NOT automatically yield executable positive-expectancy signals.
3. **Transaction-Cost Floor:** Retail Groww intraday round-trip costs (`₹12–₹50` depending on size + `5–10 bps` slippage/side) require large directional ATR moves to break even.

## Top Drifted Features (`phase_d_all_24_models.per_feature_psi_top15`)

| Feature | PSI | Severity |
|---|---:|---|
| `gap_pct` | 0.8855 | `SEVERE` |
| `dist_pdl_pct` | 0.4032 | `SEVERE` |
| `dist_pdh_pct` | 0.2836 | `SEVERE` |
| `ema21_vs_50_pct` | 0.2723 | `SEVERE` |
| `atr_pct` | 0.2365 | `SEVERE` |
| `intraday_range_pct` | 0.1643 | `SEVERE` |
| `ema9_vs_21_pct` | 0.1212 | `SEVERE` |
| `dist_orh_pct` | 0.1014 | `SEVERE` |
| `bb_width_pct` | 0.1011 | `SEVERE` |
| `dist_orl_pct` | 0.0981 | `SEVERE` |
| `ema21_slope_pct` | 0.0942 | `SEVERE` |
| `rsi_14` | 0.0792 | `SEVERE` |
| `dist_vwap_pct` | 0.0747 | `SEVERE` |
| `ema9_slope_pct` | 0.0544 | `SEVERE` |
| `macd_hist_pct` | 0.0484 | `SEVERE` |

**Governance Decision:** PSI gate (`>= 0.25`) is **NOT** relaxed or removed. Models must be retrained on multi-month, multi-regime NSE datasets before re-evaluation.
