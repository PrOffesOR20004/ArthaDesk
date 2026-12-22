# Statistical Significance, Bootstrap CIs & Multiple-Testing Report

**Generated:** 2026-12-22 11:03:15 IST  
**Code Commit:** `5514822` (Branch: `research/v0.7.6-quant-validation`, Baseline Tag: `v0.7.5.2-pre-v076-quant`)  
**Broker Safety:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent Read-Only; Zero Order Writes)  
**Trade Ledger CSV:** `docs/v076_quant_research/ledgers/v076_new_strategies_trades.csv` (`3,378` simulated trades)


- **Bootstrap Method:** `2,000` nonparametric resamples per strategy on untouched holdout net-of-cost (`5 bps/side`) per-trade returns.
- **Pre-Registered Gate:** `OOS trades >= 30`, lower bound of 95% bootstrap CI `> ₹0`, Profit Factor `>= 1.25`, and positive aggregate net P&L at `10 bps/side`.
- **Outcome:** **0 strategies** achieved a lower 95% CI above zero at `5 bps/side`. Best candidate `new_orb15_vol_retest_long` yielded `95% CI = [-₹102.88, +₹61.40]` (`PF 0.875`).
