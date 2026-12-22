# Micro-Scalping Economic Viability Verdict (1m / 2m / 5m Horizons)

**Generated:** 2026-12-22 11:03:15 IST  
**Code Commit:** `5514822` (Branch: `research/v0.7.6-quant-validation`, Baseline Tag: `v0.7.5.2-pre-v076-quant`)  
**Broker Safety:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent Read-Only; Zero Order Writes)  
**Trade Ledger CSV:** `docs/v076_quant_research/ledgers/v076_new_strategies_trades.csv` (`3,378` simulated trades)


**Tested:** `20` chronological walk-forward runs (`5` liquid NSE equities × `2` strategies × `2` horizons: `2m` & `5m`).  
**Approved:** **`0 / 20` (`REJECTED`)**

| Symbol | Strategy | Max Hold | Trades | Net Win Rate | Gross PnL | Statutory Charges | Spread+Slip | Net PnL | Status |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| `AFFORDABLE` | `micro_vwap_momentum_1m` | `2m` | 2 | 50.00% | ₹112.54 | ₹129.78 | ₹139.60 | **₹-156.84** | `INSUFFICIENT EVIDENCE` |
| `AFFORDABLE` | `micro_vwap_momentum_1m` | `5m` | 1 | 100.00% | ₹247.00 | ₹64.88 | ₹69.68 | **₹112.44** | `INSUFFICIENT EVIDENCE` |
| `AFFORDABLE` | `micro_liquidity_sweep_1m` | `2m` | 0 | 0.00% | ₹0.00 | ₹0.00 | ₹0.00 | **₹0.00** | `INSUFFICIENT EVIDENCE` |
| `AFFORDABLE` | `micro_liquidity_sweep_1m` | `5m` | 0 | 0.00% | ₹0.00 | ₹0.00 | ₹0.00 | **₹0.00** | `INSUFFICIENT EVIDENCE` |
| `APOLLOHOSP` | `micro_vwap_momentum_1m` | `2m` | 42 | 2.38% | ₹-351.67 | ₹2,699.16 | ₹2,828.22 | **₹-5,879.07** | `INSUFFICIENT EVIDENCE` |
| `APOLLOHOSP` | `micro_vwap_momentum_1m` | `5m` | 39 | 2.56% | ₹-223.73 | ₹2,506.35 | ₹2,626.10 | **₹-5,356.23** | `INSUFFICIENT EVIDENCE` |
| `APOLLOHOSP` | `micro_liquidity_sweep_1m` | `2m` | 17 | 0.00% | ₹3.57 | ₹1,093.05 | ₹1,146.73 | **₹-2,236.21** | `INSUFFICIENT EVIDENCE` |
| `APOLLOHOSP` | `micro_liquidity_sweep_1m` | `5m` | 17 | 5.88% | ₹170.74 | ₹1,093.05 | ₹1,146.70 | **₹-2,069.01** | `INSUFFICIENT EVIDENCE` |
| `AXISBANK` | `micro_vwap_momentum_1m` | `2m` | 28 | 3.57% | ₹205.87 | ₹1,810.19 | ₹1,927.84 | **₹-3,532.16** | `INSUFFICIENT EVIDENCE` |
| `AXISBANK` | `micro_vwap_momentum_1m` | `5m` | 28 | 7.14% | ₹-68.41 | ₹1,810.18 | ₹1,927.94 | **₹-3,806.52** | `INSUFFICIENT EVIDENCE` |
| `AXISBANK` | `micro_liquidity_sweep_1m` | `2m` | 16 | 12.50% | ₹395.24 | ₹1,034.71 | ₹1,102.81 | **₹-1,742.29** | `INSUFFICIENT EVIDENCE` |
| `AXISBANK` | `micro_liquidity_sweep_1m` | `5m` | 15 | 13.33% | ₹422.56 | ₹969.84 | ₹1,033.12 | **₹-1,580.40** | `INSUFFICIENT EVIDENCE` |
| `BANKNIFTY` | `micro_vwap_momentum_1m` | `2m` | 0 | 0.00% | ₹0.00 | ₹0.00 | ₹0.00 | **₹0.00** | `INSUFFICIENT EVIDENCE` |
| `BANKNIFTY` | `micro_vwap_momentum_1m` | `5m` | 0 | 0.00% | ₹0.00 | ₹0.00 | ₹0.00 | **₹0.00** | `INSUFFICIENT EVIDENCE` |
| `BANKNIFTY` | `micro_liquidity_sweep_1m` | `2m` | 0 | 0.00% | ₹0.00 | ₹0.00 | ₹0.00 | **₹0.00** | `INSUFFICIENT EVIDENCE` |
| `BANKNIFTY` | `micro_liquidity_sweep_1m` | `5m` | 0 | 0.00% | ₹0.00 | ₹0.00 | ₹0.00 | **₹0.00** | `INSUFFICIENT EVIDENCE` |
| `BBOX` | `micro_vwap_momentum_1m` | `2m` | 52 | 7.69% | ₹378.70 | ₹3,365.29 | ₹3,595.07 | **₹-6,581.65** | `INSUFFICIENT EVIDENCE` |
| `BBOX` | `micro_vwap_momentum_1m` | `5m` | 51 | 13.73% | ₹-26.46 | ₹3,300.35 | ₹3,525.02 | **₹-6,851.85** | `INSUFFICIENT EVIDENCE` |
| `BBOX` | `micro_liquidity_sweep_1m` | `2m` | 33 | 6.06% | ₹-249.75 | ₹2,136.67 | ₹2,285.59 | **₹-4,672.01** | `INSUFFICIENT EVIDENCE` |
| `BBOX` | `micro_liquidity_sweep_1m` | `5m` | 33 | 9.09% | ₹-317.01 | ₹2,136.56 | ₹2,285.41 | **₹-4,739.01** | `INSUFFICIENT EVIDENCE` |

**Economic Conclusion:** Retail Groww equity intraday micro-scalping on `₹50,000` notional is **economically non-viable** under realistic spread (`4 bps/side`), slippage (`3 bps/side`), and Indian statutory + brokerage fees. Recommended action: **REJECT micro-scalping** for retail execution.
