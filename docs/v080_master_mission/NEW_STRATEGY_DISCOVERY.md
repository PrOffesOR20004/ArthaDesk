# New Intraday Strategy Discovery — Chronological Holdout OOS (`53` Groww NSE Equities)

**Generated:** 2026-12-22 11:03:15 IST  
**Code Commit:** `5514822` (Branch: `research/v0.7.6-quant-validation`, Baseline Tag: `v0.7.5.2-pre-v076-quant`)  
**Broker Safety:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent Read-Only; Zero Order Writes)  
**Trade Ledger CSV:** `docs/v076_quant_research/ledgers/v076_new_strategies_trades.csv` (`3,378` simulated trades)


**Execution Rules:** Signal evaluated strictly at bar `t` close → entry at bar `t+1` open + slippage (`0 / 5 / 10 / 15 bps` per side) + full Indian NSE intraday statutory charges (`groww_nse_cash_2026_v1`). Global chronological 60/40 split (`split_date=2026-11-27`), **`3,378` total trades** exported to CSV.

| Code | Strategy Hypothesis | Side | OOS Trades | Gross WR | Net WR | OOS Gross | Net (0 bps) | Net (5 bps) | Net (10 bps) | 95% Bootstrap CI (5 bps) | PF (5 bps) | Verdict |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---|
| `baseline_vwap_trend_long` | Baseline: Simple Close > VWAP Long | `LONG` | 814 | 42.4% | 21.5% | ₹-16,300.34 | ₹-68,811.03 | **₹-108,519.75** | ₹-148,228.65 | `[₹-162.86, ₹-100.79]` | 0.325 | **`REJECTED`** |
| `baseline_ema9_21_long` | Baseline: Simple EMA9 > EMA21 Cross Long | `LONG` | 507 | 46.4% | 26.4% | ₹9,625.30 | ₹-23,092.04 | **₹-47,849.10** | ₹-72,606.23 | `[₹-147.17, ₹-45.39]` | 0.451 | **`REJECTED`** |
| `new_orb15_vol_retest_long` | New: 15m ORB + RVOL >= 1.8x + VWAP Long | `LONG` | 121 | 52.9% | 42.1% | ₹11,171.33 | ₹3,352.89 | **₹-2,581.67** | ₹-8,516.14 | `[₹-102.88, ₹61.4]` | 0.875 | **`REJECTED`** |
| `new_vwap_reclaim_confirm_long` | New: VWAP Reclaim + EMA9>21 + RSI 50-70 Long | `LONG` | 130 | 45.4% | 17.7% | ₹1,103.19 | ₹-7,273.04 | **₹-13,585.80** | ₹-19,898.51 | `[₹-159.06, ₹-45.82]` | 0.364 | **`REJECTED`** |
| `new_orb15_breakdown_vol_short` | New: 15m ORB Breakdown + RVOL >= 1.8x Short | `SHORT` | 100 | 47.0% | 28.0% | ₹-2,379.41 | ₹-8,844.41 | **₹-13,762.50** | ₹-18,680.75 | `[₹-212.92, ₹-67.62]` | 0.322 | **`REJECTED`** |
| `new_vol_contraction_breakout_long` | New: Volatility Contraction Expansion Long | `LONG` | 318 | 42.5% | 26.4% | ₹3,133.89 | ₹-17,393.22 | **₹-32,939.86** | ₹-48,486.35 | `[₹-132.58, ₹-72.63]` | 0.360 | **`REJECTED`** |
| `new_time_window_momentum_1000_1330` | New: Mid-Session RS Momentum (10:00-13:30 IST) Long | `LONG` | 196 | 43.9% | 26.5% | ₹1,334.72 | ₹-11,310.99 | **₹-20,876.03** | ₹-30,440.96 | `[₹-139.65, ₹-72.85]` | 0.313 | **`REJECTED`** |

### Key Discovery
**`new_orb15_vol_retest_long` (15m Opening Range Breakout + RVOL ≥ 1.8x + Above VWAP)** clearly outperformed **both** baselines (`+₹3,352.89` net of all statutory charges at `0 bps` slippage, `52.9%` gross win rate vs `42.4%` VWAP baseline and `46.4%` EMA baseline). However, under realistic `5 bps/side` slippage, net PnL turns negative (`-₹2,581.67`, `PF 0.875`, 95% CI spans zero). Therefore it is **honestly `REJECTED`** for live approval and flagged as the top candidate for tighter execution-limit-order testing and multi-month data validation.
