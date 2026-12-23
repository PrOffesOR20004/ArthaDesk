# PART 23 — Realistic Indian NSE / Groww Economic Validation Report

- **Capital:** `₹10,000` (`₹5,000` per trade, max 2 concurrent trades/day) + sensitivity check at `₹1,00,000` (`₹50,000` per trade).
- **Costs Included:** Groww per-order brokerage (`₹20` cap, min `₹5`), STT, NSE transaction charges, SEBI fees, IPFT, Stamp Duty, 18% GST, plus **Normal slippage (5 bps/leg)** and **Stressed slippage (15 bps/leg)**.
- **Execution Model:** Signal at close of day `t` → entry at **open of day `t+1`** → exit at close of day `t+5` (with -4% stop / +8% cap).

| Trading Model | Trades | Win Rate | Gross Exp% | Net Exp% (₹10k, 5bps) | 95% CI Lower% | PF | Max DD% | Stressed 15bps Exp% | Leave-Best-Sym-Out% | ₹1L Scale Exp% | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `breakout_prediction_model` | 475 | 51.37% | 0.9481% | 0.3896% | -0.2613% | 1.2587 | 64.1% | 0.1896% | 0.2923% | 0.5312% | **REJECTED** |
| `momentum_continuation_model` | 77 | 70.13% | 3.6618% | 3.1034% | 1.28% | 4.2448 | 11.12% | 2.9034% | 1.8892% | 3.245% | **REJECTED** |
| `volume_anomaly_model` | 138 | 42.03% | 0.5153% | -0.0432% | -0.7763% | 0.9762 | 28.72% | -0.2432% | -0.1376% | 0.0984% | **REJECTED** |
| `reversal_prediction_model` | 160 | 34.38% | -0.2157% | -0.7741% | -1.717% | 0.6273 | 67.7% | -0.9741% | -0.9093% | -0.6325% | **REJECTED** |

## Governance Decisions & Gate Failure Explanations

- **`market_regime_model` → `VALIDATED_FAIL`**: Auxiliary OOS AUC=0.5773 / BalAcc=0.3902 below threshold
- **`breakout_prediction_model` → `REJECTED`**: Clustered 95% CI lower bound -0.2613% <= 0%; Profit factor 1.2587 < 1.30; Max drawdown 64.1% > 15.0%
- **`momentum_continuation_model` → `REJECTED`**: OOS trade count 77 < 200 minimum; OOS symbols 9 < 20 minimum
- **`volume_anomaly_model` → `REJECTED`**: OOS trade count 138 < 200 minimum; Net expectancy -0.0432% <= 0%; Clustered 95% CI lower bound -0.7763% <= 0%; Profit factor 0.9762 < 1.30; Max drawdown 28.72% > 15.0%; Cost-stressed (15 bps) expectancy -0.2432% <= 0%; Leave-best-symbol-out expectancy -0.1376% <= 0%
- **`volatility_expansion_model` → `VALIDATED_PASS`**: Auxiliary model passed OOS discrimination gate (non-order-generating)
- **`reversal_prediction_model` → `REJECTED`**: OOS trade count 160 < 200 minimum; Net expectancy -0.7741% <= 0%; Clustered 95% CI lower bound -1.717% <= 0%; Profit factor 0.6273 < 1.30; Max drawdown 67.7% > 15.0%; Cost-stressed (15 bps) expectancy -0.9741% <= 0%; Leave-best-symbol-out expectancy -0.9093% <= 0%
- **`liquidity_risk_model` → `VALIDATED_PASS`**: Auxiliary model passed OOS discrimination gate (non-order-generating)
- **`market_depth_model` → `BLOCKED_BY_DATA_ACCESS`**: Only 2 trading session(s) (5132 snapshots across 180 symbols) of genuine 5-level Groww depth captured so far.; Historical 15-year or multi-month NSE L2 order-book depth is NOT available via free APIs; requires paid NSE Historical Order/Trade feed or Tick Data Inc. (PAID_REQUIRES_APPROVAL), or 30+ live sessions of ongoing Groww depth accumulation.; Per non-negotiable rule #10, historical order-book depth is NEVER reconstructed from OHLCV.
