# v0.7.6 Baseline Freeze & Data Audit

**Generated:** 2026-12-22 11:03:15 IST  
**Code Commit:** `5514822` (Branch: `research/v0.7.6-quant-validation`, Baseline Tag: `v0.7.5.2-pre-v076-quant`)  
**Broker Safety:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent Read-Only; Zero Order Writes)  
**Trade Ledger CSV:** `docs/v076_quant_research/ledgers/v076_new_strategies_trades.csv` (`3,378` simulated trades)


## 1. Frozen Baseline
- **Pre-Research Tag:** `v0.7.5.2-pre-v076-quant` (pushed to `arthadesk-backup`)
- **Isolated Research Branch:** `research/v0.7.6-quant-validation` (`main` & `feature/v0.7.5-production-repair` untouched)
- **PostgreSQL 17 Backup:** `C:\Users\Hp\ArthaDesk_Backups\v076_quant\stockpredic_pre_v076.dump` (`7,753,150` bytes)
- **Preserved Inventory:** `24` ML model artifacts, `20` intraday strategies, `2` micro-scalping strategies, `4` immutable forward predictions.

## 2. Immediate Critical Audit Findings
- **Slippage Bug (`5 bps == 10 bps`) Resolved:** The underlying cost & execution engine always calculated slippage properly; the v0.7.5.1 markdown generator fell back to `sinfo['net_pnl']` for both columns instead of reading `sinfo['slippage_stress']['5bps']['net_pnl']` and `['10bps']['net_pnl']`.
- **Micro-Scalping `0%` Win Rate with Positive Gross PnL Explained:** `micro_scalping.py` defines win rate strictly as **net-of-charges positive trades**. On `RELIANCE` (`57` trades), gross PnL was `+₹62.06`, statutory charges `₹3,689.00`, spread+slippage `₹3,941.03` — zero trades cleared ~`₹134`/trade round-trip friction.
