# Model Retraining & Baseline Comparison Experiments

**Generated:** 2026-12-22 11:03:15 IST  
**Code Commit:** `5514822` (Branch: `research/v0.7.6-quant-validation`, Baseline Tag: `v0.7.5.2-pre-v076-quant`)  
**Broker Safety:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent Read-Only; Zero Order Writes)  
**Trade Ledger CSV:** `docs/v076_quant_research/ledgers/v076_new_strategies_trades.csv` (`3,378` simulated trades)


- **Decision:** Preserved all `24` existing artifacts untouched (`never overwritten`).
- **Why No Retrained Model Was Promoted in This Pass:** Even the strongest deterministic causal setups (`new_orb15_vol_retest_long`) produced a 95% holdout bootstrap CI spanning zero (`[-₹102.88, +₹61.40]` at `5 bps` slippage across `53` equities). Training a deeper ML classifier on the same narrow 1–2 month intraday window would risk severe overfitting and false-positive approvals.
- **Next Prerequisite:** Backfill multi-quarter verified Groww `5m`/`15m` history across diverse bull/bear/sideways/high-VIX regimes before promoting any retrained `XGBoost` / `LightGBM` / `CatBoost` / calibrated ensemble candidate.
