# PART 23 — Iterative Model Training & Selection Report (All 8 Models)

- **Total Models Evaluated:** `8`
- **Total Configurations Evaluated (Train/Val ONLY):** `93`
- **Governance Summary:** `{"PAPER_APPROVED": 0, "VALIDATED_PASS": 2, "VALIDATED_FAIL": 1, "REJECTED": 4, "BLOCKED_BY_DATA_ACCESS": 1}`

| Model ID | Selected Family | Val Threshold | Train / Val / Test Samples | Governance Status |
|---|---|---:|---|---|
| `market_regime_model` | `lgbm_reg` | N/A | 180,505 / 39,935 / 40,399 | **VALIDATED_FAIL** |
| `breakout_prediction_model` | `logreg_l2_c05` | 0.55 | 77,792 / 22,672 / 20,066 | **REJECTED** |
| `momentum_continuation_model` | `logreg_l2_c05` | 0.6 | 80,176 / 20,031 / 15,157 | **REJECTED** |
| `volume_anomaly_model` | `logreg_l2_c05` | 0.55 | 24,453 / 5,264 / 5,186 | **REJECTED** |
| `volatility_expansion_model` | `logreg_l2_c05` | 0.5 | 180,505 / 39,935 / 40,399 | **VALIDATED_PASS** |
| `reversal_prediction_model` | `logreg_l2_c05` | 0.6 | 35,386 / 5,929 / 9,582 | **REJECTED** |
| `liquidity_risk_model` | `lgbm_reg_d4` | 0.5 | 180,505 / 39,935 / 40,399 | **VALIDATED_PASS** |
| `market_depth_model` | `N/A` | N/A | 5,132 rows (2 session) | **BLOCKED_BY_DATA_ACCESS** |

## Validation Iteration Comparison (Selected Strictly on Validation)

### `market_regime_model` (VALIDATED_FAIL)
- 3-class forward 5-day NIFTY/NSE market regime classifier (TRENDING_DOWN / RANGE / TRENDING_UP)
  - `logreg_l2_c05`: `{"val_macro_f1": 0.3384, "val_balanced_accuracy": 0.3743}`
  - `lgbm_reg`: `{"val_macro_f1": 0.3388, "val_balanced_accuracy": 0.378}`
  - `xgb_reg`: `{"val_macro_f1": 0.2703, "val_balanced_accuracy": 0.3499}`

### `breakout_prediction_model` (REJECTED)
- Predicts genuine 5-day breakout follow-through (>+2.5% execution return) near 20-day highs
  - `logreg_l2_c05`: `{"selected_val_threshold": 0.55, "val_roc_auc": 0.57, "val_balanced_accuracy": 0.5155, "val_brier_score": 0.2175, "val_objective": 0.4511}`
  - `lgbm_reg_d4`: `{"selected_val_threshold": 0.6, "val_roc_auc": 0.5538, "val_balanced_accuracy": 0.5015, "val_brier_score": 0.2166, "val_objective": 0.4503}`
  - `xgb_reg_d4`: `{"selected_val_threshold": 0.5, "val_roc_auc": 0.5607, "val_balanced_accuracy": 0.5, "val_brier_score": 0.175, "val_objective": -5.0}`

### `momentum_continuation_model` (REJECTED)
- Predicts 5-day continuation after upward trend impulse + pullback/consolidation (BOSCHLTD-style generalisation)
  - `logreg_l2_c05`: `{"selected_val_threshold": 0.6, "val_roc_auc": 0.5618, "val_balanced_accuracy": 0.5048, "val_brier_score": 0.2288, "val_objective": 1.0713}`
  - `lgbm_reg_d4`: `{"selected_val_threshold": 0.5, "val_roc_auc": 0.5543, "val_balanced_accuracy": 0.5237, "val_brier_score": 0.2266, "val_objective": 0.2991}`
  - `xgb_reg_d4`: `{"selected_val_threshold": 0.5, "val_roc_auc": 0.5527, "val_balanced_accuracy": 0.5, "val_brier_score": 0.2116, "val_objective": -5.0}`

### `volume_anomaly_model` (REJECTED)
- Separates genuine high-RVOL (>1.5x) volume breakouts from false volume spikes
  - `logreg_l2_c05`: `{"selected_val_threshold": 0.55, "val_roc_auc": 0.5493, "val_balanced_accuracy": 0.5192, "val_brier_score": 0.2369, "val_objective": 1.9124}`
  - `lgbm_reg_d4`: `{"selected_val_threshold": 0.5, "val_roc_auc": 0.5563, "val_balanced_accuracy": 0.5275, "val_brier_score": 0.231, "val_objective": 0.4581}`
  - `xgb_reg_d4`: `{"selected_val_threshold": 0.5, "val_roc_auc": 0.5671, "val_balanced_accuracy": 0.5019, "val_brier_score": 0.22, "val_objective": -5.0}`

### `volatility_expansion_model` (VALIDATED_PASS)
- Predicts >20% ATR volatility expansion over next 5 trading sessions (for stop/target sizing)
  - `logreg_l2_c05`: `{"selected_val_threshold": 0.5, "val_roc_auc": 0.5769, "val_balanced_accuracy": 0.5495, "val_brier_score": 0.2478, "val_objective": 0.8517}`
  - `lgbm_reg_d4`: `{"selected_val_threshold": 0.5, "val_roc_auc": 0.5604, "val_balanced_accuracy": 0.5359, "val_brier_score": 0.2185, "val_objective": 0.8284}`
  - `xgb_reg_d4`: `{"selected_val_threshold": 0.5, "val_roc_auc": 0.566, "val_balanced_accuracy": 0.5, "val_brier_score": 0.0487, "val_objective": 0.816}`

### `reversal_prediction_model` (REJECTED)
- Predicts 5-day mean-reversion bounce after oversold extension (RSI<40 or lower Bollinger band)
  - `logreg_l2_c05`: `{"selected_val_threshold": 0.6, "val_roc_auc": 0.6153, "val_balanced_accuracy": 0.5072, "val_brier_score": 0.2265, "val_objective": 2.5457}`
  - `lgbm_reg_d4`: `{"selected_val_threshold": 0.55, "val_roc_auc": 0.5987, "val_balanced_accuracy": 0.5318, "val_brier_score": 0.214, "val_objective": 1.5555}`
  - `xgb_reg_d4`: `{"selected_val_threshold": 0.5, "val_roc_auc": 0.5956, "val_balanced_accuracy": 0.5008, "val_brier_score": 0.2014, "val_objective": -5.0}`

### `liquidity_risk_model` (VALIDATED_PASS)
- Predicts liquidity dry-up (>35% turnover drop over next 5 sessions) to block illiquid entries
  - `logreg_l2_c05`: `{"selected_val_threshold": 0.5, "val_roc_auc": 0.7439, "val_balanced_accuracy": 0.6768, "val_brier_score": 0.1913, "val_objective": 1.0823}`
  - `lgbm_reg_d4`: `{"selected_val_threshold": 0.5, "val_roc_auc": 0.7725, "val_balanced_accuracy": 0.699, "val_brier_score": 0.1796, "val_objective": 1.122}`
  - `xgb_reg_d4`: `{"selected_val_threshold": 0.5, "val_roc_auc": 0.7734, "val_balanced_accuracy": 0.584, "val_brier_score": 0.1173, "val_objective": 1.0654}`

### `market_depth_model` (BLOCKED_BY_DATA_ACCESS)
- 5-level NSE order-book imbalance & absorption classifier (requires multi-session genuine historical L2 depth)
  - Only 2 trading session(s) (5132 snapshots across 180 symbols) of genuine 5-level Groww depth captured so far.
  - Historical 15-year or multi-month NSE L2 order-book depth is NOT available via free APIs; requires paid NSE Historical Order/Trade feed or Tick Data Inc. (PAID_REQUIRES_APPROVAL), or 30+ live sessions of ongoing Groww depth accumulation.
  - Per non-negotiable rule #10, historical order-book depth is NEVER reconstructed from OHLCV.

