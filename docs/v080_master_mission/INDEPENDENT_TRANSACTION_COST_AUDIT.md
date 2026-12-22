# Independent Transaction Cost & Slippage Sensitivity Audit

**Generated:** 2026-12-22 11:03:15 IST  
**Code Commit:** `5514822` (Branch: `research/v0.7.6-quant-validation`, Baseline Tag: `v0.7.5.2-pre-v076-quant`)  
**Broker Safety:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent Read-Only; Zero Order Writes)  
**Trade Ledger CSV:** `docs/v076_quant_research/ledgers/v076_new_strategies_trades.csv` (`3,378` simulated trades)


- **Schedule Version:** `groww_nse_cash_2026_v1` (effective `2026-01-01`)
- **Independent Cross-Check Reconciles Exact:** **`True`** (max diff `₹0.00`)
- **Resolution of `5 bps == 10 bps` Report Issue:** In v0.7.5.1, MODEL_AND_STRATEGY_VALIDATION.md fell back to sinfo.get('net_pnl') for BOTH net_pnl_5bps and net_pnl_10bps because the source JSON nested slippage results under sinfo['slippage_stress']['5bps']['net_pnl'] and sinfo['slippage_stress']['10bps']['net_pnl']. The underlying cost engine properly differentiates 0/5/10/15/20 bps slippage on every fill.

| Trade Case | Side | App Engine Total | Independent Total | Diff | Breakeven Move % | Net (0 bps) | Net (5 bps) | Net (10 bps) | Net (20 bps) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Small ₹1,000 × 2 | `BUY` | ₹12.15 | ₹12.15 | ₹0.0 | 1.215% | ₹-2.15 | ₹-3.15 | ₹-4.16 | ₹-6.17 |
| Retail ₹10,000 (10 × ₹1,000) | `BUY` | ₹27.30 | ₹27.30 | ₹0.0 | 0.273% | ₹72.70 | ₹62.66 | ₹52.61 | ₹32.51 |
| Mid ₹50,000 (40 × ₹1,250) | `BUY` | ₹65.08 | ₹65.08 | ₹0.0 | 0.13% | ₹434.92 | ₹384.68 | ₹334.44 | ₹233.95 |
| Short ₹50,000 (20 × ₹2,500) | `SELL` | ₹64.92 | ₹64.92 | ₹0.0 | 0.13% | ₹435.08 | ₹385.34 | ₹335.59 | ₹236.10 |
| Large ₹2,00,000 (100 × ₹2,000) | `BUY` | ₹118.59 | ₹118.59 | ₹0.0 | 0.059% | ₹1,381.41 | ₹1,180.69 | ₹979.96 | ₹578.51 |
