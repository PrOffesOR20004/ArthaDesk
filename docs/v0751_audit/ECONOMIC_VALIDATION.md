# Economic & Transaction-Cost Validation Report

**Verified:** 2026-12-22 10:18:21 IST  
**Indian Equity Cost Schedule (`groww_nse_cash_2026_v1`):**
- Groww Brokerage (`₹20` or `0.05%` per order, min `₹5`), STT (`0.025%` intraday sell / `0.1%` delivery), NSE Transaction Charge, SEBI Turnover Fee, `18%` GST, Stamp Duty.
- Verified live check (`10 × ₹1,000` MIS round-trip): **`₹27.14`** total statutory charges (`GET /api/v1/strategies/costs/estimate` returns HTTP 200).
- **Overall Economic Approval Verdict:** **`NOT APPROVED` (`0/24` ML models, `0/20` intraday strategies, `0/2` micro-scalping strategies approved for live automated or actionable trade calls).**

---

## Complete Persisted PostgreSQL `backtest_results` Ledger (22 Runs)

Net-positive backtest runs before walk-forward / OOS / drift gates: `0/22`. Even where single-period gross/net PnL is positive on isolated symbols, **no strategy passes the combined OOS walk-forward + multi-regime + slippage stress + paper-forward approval criteria**.

| ID | Strategy / Config | Provider | Trades | Win Rate | Gross PnL | Statutory Charges | Net PnL | Profit Factor | Expectancy | Max DD |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `1` | `Demo Historical 5m ORB Verification` | `yahoo_finance_demo_candle` | 40 | 45.00% | ₹-207.93 | ₹3,197.11 | **₹-3,405.04** | 0.75 | ₹-85.13 | ₹5,726.93 |
| `2` | `ORB 15m Fixed SL/Target (Genuine 5m)` | `yahoo_finance_demo_candle` | 30 | 26.67% | ₹-6,244.16 | ₹2,371.70 | **₹-8,615.86** | 0.34 | ₹-287.20 | ₹8,899.20 |
| `3` | `ORB 15m Monotonic Trailing Exit (Genuine 5m)` | `yahoo_finance_demo_candle` | 30 | 16.67% | ₹-3,519.32 | ₹2,381.90 | **₹-5,901.22** | 0.19 | ₹-196.71 | ₹5,901.22 |
| `4` | `VWAP Pullback Trailing Exit (Genuine 5m)` | `yahoo_finance_demo_candle` | 9 | 22.22% | ₹-1,608.55 | ₹735.89 | **₹-2,344.44** | 0.24 | ₹-260.49 | ₹2,465.06 |
| `5` | `EMA 9/21 Trend Trailing Exit (Genuine 5m)` | `yahoo_finance_demo_candle` | 56 | 33.93% | ₹-197.70 | ₹4,426.24 | **₹-4,623.94** | 0.60 | ₹-82.57 | ₹5,423.94 |
| `6` | `ORB 15m Breakdown Short Trailing (Genuine 5m)` | `yahoo_finance_demo_candle` | 23 | 21.74% | ₹-1,392.59 | ₹1,843.66 | **₹-3,236.25** | 0.30 | ₹-140.71 | ₹3,236.25 |
| `7` | `EMA Bearish Trend Short Trailing (Genuine 5m)` | `yahoo_finance_demo_candle` | 46 | 28.26% | ₹-3,190.46 | ₹3,581.94 | **₹-6,772.40** | 0.35 | ₹-147.23 | ₹6,835.60 |
| `8` | `VWAP Rejection Short Trailing (Genuine 5m)` | `yahoo_finance_demo_candle` | 8 | 25.00% | ₹-77.98 | ₹655.84 | **₹-733.82** | 0.58 | ₹-91.73 | ₹1,387.35 |
| `9` | `ORB 15m Fixed SL/Target (Genuine 5m)` | `yahoo_finance_demo_candle` | 30 | 26.67% | ₹-6,334.49 | ₹2,371.67 | **₹-8,706.16** | 0.34 | ₹-290.21 | ₹8,989.50 |
| `10` | `ORB 15m Monotonic Trailing Exit (Genuine 5m)` | `yahoo_finance_demo_candle` | 30 | 16.67% | ₹-3,519.32 | ₹2,381.90 | **₹-5,901.22** | 0.19 | ₹-196.71 | ₹5,901.22 |
| `11` | `VWAP Pullback Trailing Exit (Genuine 5m)` | `yahoo_finance_demo_candle` | 9 | 22.22% | ₹-1,608.55 | ₹735.89 | **₹-2,344.44** | 0.24 | ₹-260.49 | ₹2,465.06 |
| `12` | `EMA 9/21 Trend Trailing Exit (Genuine 5m)` | `yahoo_finance_demo_candle` | 56 | 33.93% | ₹-197.70 | ₹4,426.24 | **₹-4,623.94** | 0.60 | ₹-82.57 | ₹5,423.94 |
| `13` | `ORB 15m Breakdown Short Trailing (Genuine 5m)` | `yahoo_finance_demo_candle` | 23 | 21.74% | ₹-1,392.59 | ₹1,843.66 | **₹-3,236.25** | 0.30 | ₹-140.71 | ₹3,236.25 |
| `14` | `EMA Bearish Trend Short Trailing (Genuine 5m)` | `yahoo_finance_demo_candle` | 46 | 28.26% | ₹-3,190.46 | ₹3,581.94 | **₹-6,772.40** | 0.35 | ₹-147.23 | ₹6,835.60 |
| `15` | `VWAP Rejection Short Trailing (Genuine 5m)` | `yahoo_finance_demo_candle` | 8 | 25.00% | ₹-77.98 | ₹655.84 | **₹-733.82** | 0.58 | ₹-91.73 | ₹1,387.35 |
| `16` | `v072_live_qa_portfolio_sim::orb_breakout_v1` | `groww_historical_candles` | 62 | 25.81% | ₹-10,822.71 | ₹4,754.57 | **₹-15,577.28** | 0.35 | ₹-251.25 | ₹15,720.28 |
| `17` | `v072_live_qa_portfolio_sim::vwap_pullback_v1` | `groww_historical_candles` | 68 | 23.53% | ₹-17,466.01 | ₹5,220.72 | **₹-22,686.73** | 0.31 | ₹-333.63 | ₹23,640.47 |
| `18` | `v072_core11_constrained_audit::orb_breakout_v1` | `groww_historical_candles` | 132 | 30.30% | ₹-15,212.16 | ₹10,033.85 | **₹-25,246.01** | 0.43 | ₹-191.26 | ₹25,389.01 |
| `19` | `v072_core11_constrained_audit::orb_retest_v1` | `groww_historical_candles` | 33 | 24.24% | ₹-9,273.27 | ₹2,630.63 | **₹-11,903.90** | 0.20 | ₹-360.72 | ₹12,046.90 |
| `20` | `v072_core11_constrained_audit::vwap_pullback_v1` | `groww_historical_candles` | 151 | 27.81% | ₹-27,252.67 | ₹11,112.79 | **₹-38,365.46** | 0.34 | ₹-254.08 | ₹39,197.95 |
| `21` | `v072_core11_constrained_audit::ema_trend_v1` | `groww_historical_candles` | 154 | 30.52% | ₹-22,663.16 | ₹11,645.81 | **₹-34,308.97** | 0.40 | ₹-222.79 | ₹35,935.79 |
| `22` | `v072_core11_constrained_audit::volume_breakout_v1` | `groww_historical_candles` | 153 | 24.84% | ₹-30,435.05 | ₹11,046.72 | **₹-41,481.77** | 0.26 | ₹-271.12 | ₹42,295.96 |
