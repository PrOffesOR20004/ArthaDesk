# Feature Engineering & Target Label Audit

**Generated:** 2026-12-22 11:03:15 IST  
**Code Commit:** `5514822` (Branch: `research/v0.7.6-quant-validation`, Baseline Tag: `v0.7.5.2-pre-v076-quant`)  
**Broker Safety:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent Read-Only; Zero Order Writes)  
**Trade Ledger CSV:** `docs/v076_quant_research/ledgers/v076_new_strategies_trades.csv` (`3,378` simulated trades)


- **Feature Parity:** All `24/24` existing artifacts match their exact inference feature schema (`33` features, verified zero lookahead future-mutation on both entry and exit in `v071_phase_de_quant_audit.json`).
- **Target Audit Findings:**
  - Binary directional labels (`ENTRY_LONG` / `ENTRY_SHORT`) measure raw barrier hits without deducting exact **per-trade Groww brokerage floor (`₹5–₹20/leg`) + STT + NSE/SEBI/GST/Stamp + 5–10 bps slippage**.
  - On small notional trades (`< ₹20,000`), brokerage + taxes alone require `0.15%–0.45%` favourable price movement just to break even — causing high gross-accuracy setups to lose money net!
  - Recommended v0.7.7 rebuild: 3-class net-of-cost triple-barrier labels (`PROFITABLE_AFTER_COSTS`, `LOSING_AFTER_COSTS`, `NO_TRADE_INSUFFICIENT_EDGE`) with explicit dynamic spread & brokerage floor.
