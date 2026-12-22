# Execution & Slippage Stress Test Report

**Generated:** 2026-12-22 11:03:15 IST  
**Code Commit:** `5514822` (Branch: `research/v0.7.6-quant-validation`, Baseline Tag: `v0.7.5.2-pre-v076-quant`)  
**Broker Safety:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent Read-Only; Zero Order Writes)  
**Trade Ledger CSV:** `docs/v076_quant_research/ledgers/v076_new_strategies_trades.csv` (`3,378` simulated trades)


Three realistic scenarios tested across all new research strategies (`53` Groww 5m NSE equities):
- **Optimistic (`0 bps` slippage, statutory charges only):** Only **`new_orb15_vol_retest_long`** was net positive (`+₹3,352.89`).
- **Base Case (`5 bps/side` slippage + statutory charges):** **`0 / 7`** strategies net positive (`new_orb15_vol_retest_long`: `-₹2,581.67`).
- **Stressed (`10–15 bps/side` slippage + statutory charges):** **`0 / 7`** strategies net positive (`new_orb15_vol_retest_long`: `-₹8,516.14` at `10 bps`).

Conservative same-candle stop-first ordering and next-bar-open execution enforced across every simulated fill.
