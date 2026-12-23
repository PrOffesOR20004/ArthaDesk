# PART 23 — Locked 15% Final Test Report (Evaluated ONCE)

- **Locked Final Test Window:** `2024-11-11 -> 2026-12-16`
- Hyperparameters, model families, and thresholds were frozen prior to touching this holdout set.

| Model ID | Test Samples | ROC-AUC | Balanced Acc | Precision | Recall | F1 / Macro-F1 | Brier | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `market_regime_model` | 40,399 | 0.5773 | 0.3902 | N/A | N/A | 0.3817 | N/A | **VALIDATED_FAIL** |
| `breakout_prediction_model` | 20,066 | 0.6049 | 0.526 | 0.324 | 0.1009 | 0.1539 | 0.2192 | **REJECTED** |
| `momentum_continuation_model` | 15,157 | 0.5892 | 0.5087 | 0.6944 | 0.0203 | 0.0394 | 0.2284 | **REJECTED** |
| `volume_anomaly_model` | 5,186 | 0.5667 | 0.5085 | 0.3706 | 0.0452 | 0.0806 | 0.2354 | **REJECTED** |
| `volatility_expansion_model` | 40,399 | 0.6147 | 0.5842 | 0.0591 | 0.4788 | 0.1051 | 0.2197 | **VALIDATED_PASS** |
| `reversal_prediction_model` | 9,582 | 0.5544 | 0.505 | 0.3343 | 0.0422 | 0.075 | 0.2327 | **REJECTED** |
| `liquidity_risk_model` | 40,399 | 0.7573 | 0.6864 | 0.3201 | 0.6149 | 0.421 | 0.1813 | **VALIDATED_PASS** |
| `market_depth_model` | 0 | N/A | N/A | N/A | N/A | N/A | N/A | **BLOCKED_BY_DATA_ACCESS** |
