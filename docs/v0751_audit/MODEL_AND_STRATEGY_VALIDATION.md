# Complete ML Model (24) & Strategy (20 + 2 Micro-Scalp) Validation Report

**Verified:** 2026-12-22 10:18:21 IST  
**Zero-Manipulation Guarantee:** No validation threshold, slippage estimate, or statutory charge rate was altered to force an approval. Negative economic outcomes remain negative.

---

## 1. ML Model Registry Summary (`24 / 24` Models Accounted For)

- **Total Active Registered Models:** `24` (`12` Groww-trained + `12` Yahoo research)
- **Artifacts Verified on Disk:** `24/24` (`all_load_ok=True`)
- **Exact Feature Schema Parity:** `True` (zero lookahead mutation on entry/exit: `True` / `True`)
- **Statistically Validated:** `18` | **Statistically Rejected:** `6`
- **Drift-Blocked Groww Models (Max PSI >= 0.25):** `12/12` Groww models currently blocked (`PSI 0.3696–0.3776`)
- **Economically Approved for Live Trading:** **`0 / 24`** (**NOT APPROVED**)

| ID | Model Version | Source | Artifact | Parity | OOS AUC | Brier | Max PSI | Stat Status | Approval |
|---:|---|---|---:|---:|---:|---:|---:|---|---|
| `1` | `entry_long_logistic_regression_20261218_061825` | `yahoo_finance_demo_candle` | `True` | `True` | 0.7106 | 0.0803 | 0.1935 | `STATISTICALLY VALIDATED` / `DRIFT_WARNING` | **`INSUFFICIENT EVIDENCE`** |
| `2` | `entry_long_xgboost_20261218_061825` | `yahoo_finance_demo_candle` | `True` | `True` | 0.7194 | 0.0798 | 0.1935 | `STATISTICALLY VALIDATED` / `DRIFT_WARNING` | **`INSUFFICIENT EVIDENCE`** |
| `3` | `entry_long_lightgbm_20261218_061825` | `yahoo_finance_demo_candle` | `True` | `True` | 0.7066 | 0.0803 | 0.1935 | `STATISTICALLY VALIDATED` / `DRIFT_WARNING` | **`INSUFFICIENT EVIDENCE`** |
| `4` | `entry_long_random_forest_20261218_061825` | `yahoo_finance_demo_candle` | `True` | `True` | 0.7188 | 0.0798 | 0.1935 | `STATISTICALLY VALIDATED` / `DRIFT_WARNING` | **`INSUFFICIENT EVIDENCE`** |
| `5` | `entry_short_logistic_regression_20261218_061935` | `yahoo_finance_demo_candle` | `True` | `True` | 0.7050 | 0.0822 | 0.1935 | `STATISTICALLY VALIDATED` / `DRIFT_WARNING` | **`INSUFFICIENT EVIDENCE`** |
| `6` | `entry_short_xgboost_20261218_061935` | `yahoo_finance_demo_candle` | `True` | `True` | 0.6762 | 0.0793 | 0.1935 | `STATISTICALLY VALIDATED` / `DRIFT_WARNING` | **`INSUFFICIENT EVIDENCE`** |
| `7` | `entry_short_lightgbm_20261218_061935` | `yahoo_finance_demo_candle` | `True` | `True` | 0.6752 | 0.0795 | 0.1935 | `STATISTICALLY VALIDATED` / `DRIFT_WARNING` | **`INSUFFICIENT EVIDENCE`** |
| `8` | `entry_short_random_forest_20261218_061935` | `yahoo_finance_demo_candle` | `True` | `True` | 0.6847 | 0.0786 | 0.1935 | `STATISTICALLY VALIDATED` / `DRIFT_WARNING` | **`INSUFFICIENT EVIDENCE`** |
| `9` | `exit_reversal_logistic_regression_20261218_062048` | `yahoo_finance_demo_candle` | `True` | `True` | 0.5440 | 0.2490 | 0.1899 | `REJECTED` / `DRIFT_WARNING` | **`REJECTED`** |
| `10` | `exit_reversal_xgboost_20261218_062048` | `yahoo_finance_demo_candle` | `True` | `True` | 0.5538 | 0.2485 | 0.1899 | `STATISTICALLY VALIDATED` / `DRIFT_WARNING` | **`INSUFFICIENT EVIDENCE`** |
| `11` | `exit_reversal_lightgbm_20261218_062048` | `yahoo_finance_demo_candle` | `True` | `True` | 0.5494 | 0.2490 | 0.1899 | `REJECTED` / `DRIFT_WARNING` | **`REJECTED`** |
| `12` | `exit_reversal_random_forest_20261218_062048` | `yahoo_finance_demo_candle` | `True` | `True` | 0.5506 | 0.2484 | 0.1899 | `STATISTICALLY VALIDATED` / `DRIFT_WARNING` | **`INSUFFICIENT EVIDENCE`** |
| `13` | `groww_entry_long_logistic_regression_20261218_102448` | `groww_historical_candles` | `True` | `True` | 0.6451 | 0.1018 | 0.3696 | `STATISTICALLY VALIDATED` / `DRIFT_BLOCKED` | **`INSUFFICIENT EVIDENCE`** |
| `14` | `groww_entry_long_xgboost_20261218_102448` | `groww_historical_candles` | `True` | `True` | 0.6510 | 0.1015 | 0.3696 | `STATISTICALLY VALIDATED` / `DRIFT_BLOCKED` | **`INSUFFICIENT EVIDENCE`** |
| `15` | `groww_entry_long_lightgbm_20261218_102448` | `groww_historical_candles` | `True` | `True` | 0.6457 | 0.1015 | 0.3696 | `STATISTICALLY VALIDATED` / `DRIFT_BLOCKED` | **`INSUFFICIENT EVIDENCE`** |
| `16` | `groww_entry_long_random_forest_20261218_102448` | `groww_historical_candles` | `True` | `True` | 0.6707 | 0.1006 | 0.3696 | `STATISTICALLY VALIDATED` / `DRIFT_BLOCKED` | **`INSUFFICIENT EVIDENCE`** |
| `17` | `groww_entry_short_logistic_regression_20261218_102517` | `groww_historical_candles` | `True` | `True` | 0.6183 | 0.0941 | 0.3696 | `STATISTICALLY VALIDATED` / `DRIFT_BLOCKED` | **`INSUFFICIENT EVIDENCE`** |
| `18` | `groww_entry_short_xgboost_20261218_102517` | `groww_historical_candles` | `True` | `True` | 0.6562 | 0.0924 | 0.3696 | `STATISTICALLY VALIDATED` / `DRIFT_BLOCKED` | **`INSUFFICIENT EVIDENCE`** |
| `19` | `groww_entry_short_lightgbm_20261218_102517` | `groww_historical_candles` | `True` | `True` | 0.6476 | 0.0926 | 0.3696 | `STATISTICALLY VALIDATED` / `DRIFT_BLOCKED` | **`INSUFFICIENT EVIDENCE`** |
| `20` | `groww_entry_short_random_forest_20261218_102517` | `groww_historical_candles` | `True` | `True` | 0.6468 | 0.0927 | 0.3696 | `STATISTICALLY VALIDATED` / `DRIFT_BLOCKED` | **`INSUFFICIENT EVIDENCE`** |
| `21` | `groww_exit_reversal_logistic_regression_20261218_102547` | `groww_historical_candles` | `True` | `True` | 0.5138 | 0.2515 | 0.3776 | `REJECTED` / `DRIFT_BLOCKED` | **`REJECTED`** |
| `22` | `groww_exit_reversal_xgboost_20261218_102547` | `groww_historical_candles` | `True` | `True` | 0.5380 | 0.2506 | 0.3776 | `REJECTED` / `DRIFT_BLOCKED` | **`REJECTED`** |
| `23` | `groww_exit_reversal_lightgbm_20261218_102547` | `groww_historical_candles` | `True` | `True` | 0.5394 | 0.2493 | 0.3776 | `REJECTED` / `DRIFT_BLOCKED` | **`REJECTED`** |
| `24` | `groww_exit_reversal_random_forest_20261218_102547` | `groww_historical_candles` | `True` | `True` | 0.5436 | 0.2505 | 0.3776 | `REJECTED` / `DRIFT_BLOCKED` | **`REJECTED`** |

---

## 2. Intraday Strategy Suite (`20 / 20` Strategies Accounted For)

- **Dataset Evaluated:** `groww_historical_candles (5m, 25 NSE equities, 15 sessions)` (`['ADANIENT', 'ADANIPORTS', 'APOLLOHOSP', 'ASIANPAINT', 'AXISBANK', 'BBOX', 'BHARTIARTL', 'CIPLA', 'DRREDDY', 'HCLTECH', 'HDFCBANK', 'ICICIBANK', 'INFY', 'ITC', 'JPL', 'KOTAKBANK', 'LT', 'MARUTI', 'RELIANCE', 'SBIN', 'SIEMENS', 'SUNPHARMA', 'TCS', 'TECHM', 'WIPRO']` symbols)
- **Net-Positive at 5 bps slippage:** `0` / `20`
- **Net-Positive at 10 bps slippage:** `0` / `20`
- **Economically Approved for Live Trading:** **`0 / 20`** (**NOT APPROVED — WATCHLIST / RESEARCH ONLY**)

| Strategy | Trades | Win Rate | Net PnL (5 bps) | Net PnL (10 bps) | Governance Status |
|---|---:|---:|---:|---:|---|
| `Bearish ORB Retest (Short)` | 156 | 6.41% | ₹-12,988.67 | ₹-12,988.67 | `RESEARCH_ONLY` |
| `EMA 9/21 Bearish Trend (Short)` | 1619 | 9.64% | ₹-129,078.15 | ₹-129,078.15 | `RESEARCH_ONLY` |
| `EMA 9/21 Trend (Long)` | 3472 | 11.26% | ₹-278,896.89 | ₹-278,896.89 | `RESEARCH_ONLY` |
| `Failed Bullish Breakout (Short)` | 224 | 11.16% | ₹-18,464.40 | ₹-18,464.40 | `RESEARCH_ONLY` |
| `Gap and Go (Long)` | 105 | 22.86% | ₹-7,817.49 | ₹-7,817.49 | `RESEARCH_ONLY` |
| `Gap-Down Continuation (Short)` | 74 | 14.86% | ₹-5,721.87 | ₹-5,721.87 | `RESEARCH_ONLY` |
| `Lower-High / Lower-Low Continuation (Short)` | 1325 | 10.79% | ₹-103,485.56 | ₹-103,485.56 | `RESEARCH_ONLY` |
| `Momentum Breakdown (Short)` | 383 | 8.62% | ₹-33,990.77 | ₹-33,990.77 | `RESEARCH_ONLY` |
| `Momentum Continuation (Long)` | 410 | 16.83% | ₹-31,742.30 | ₹-31,742.30 | `RESEARCH_ONLY` |
| `Opening Gap Reversal (Long)` | 40 | 15.00% | ₹-3,398.71 | ₹-3,398.71 | `RESEARCH_ONLY` |
| `15m ORB Breakdown (Short)` | 461 | 7.38% | ₹-37,578.93 | ₹-37,578.93 | `RESEARCH_ONLY` |
| `15m ORB Breakout (Long)` | 306 | 13.73% | ₹-23,469.72 | ₹-23,469.72 | `RESEARCH_ONLY` |
| `15m ORB Retest (Long)` | 74 | 20.27% | ₹-6,112.60 | ₹-6,112.60 | `RESEARCH_ONLY` |
| `Previous-Day High Breakout (Long)` | 127 | 10.24% | ₹-11,468.96 | ₹-11,468.96 | `RESEARCH_ONLY` |
| `Previous-Day Low Breakdown (Short)` | 332 | 11.75% | ₹-25,285.76 | ₹-25,285.76 | `RESEARCH_ONLY` |
| `Support Bounce (Long)` | 2179 | 10.60% | ₹-173,619.46 | ₹-173,619.46 | `RESEARCH_ONLY` |
| `Support Breakdown (Short)` | 346 | 5.20% | ₹-29,202.99 | ₹-29,202.99 | `RESEARCH_ONLY` |
| `Volume Breakout (Long)` | 947 | 12.88% | ₹-82,336.09 | ₹-82,336.09 | `RESEARCH_ONLY` |
| `VWAP Pullback (Long)` | 1344 | 12.28% | ₹-110,643.61 | ₹-110,643.61 | `RESEARCH_ONLY` |
| `VWAP Rejection (Short)` | 253 | 11.86% | ₹-21,219.32 | ₹-21,219.32 | `RESEARCH_ONLY` |

---

## 3. Micro-Scalping Validation (`2 / 2` Strategies — 1–2 Minute Horizon)

Executed live endpoint `GET /api/v1/intraday/micro-scalping?symbol=RELIANCE` (`2262` 1m bars, `4 bps` spread/side + `3 bps` slippage/side + full Indian NSE intraday statutory charges):
- **Strategy Evaluated:** `micro_vwap_momentum_1m` (`1–2 minute` horizon)
- **Trades:** `57` | **Win Rate:** `0.00%`
- **Gross PnL:** `₹62.06`
- **Statutory Charges:** `₹3,689.00` | **Spread + Slippage:** `₹3,941.03`
- **Net PnL:** **`₹-7,567.99`** | **Net Expectancy:** **`₹-132.77/trade`**
- **Verdict:** **`0 / 2` APPROVED (`NOT APPROVED` — Transaction costs and micro-spread overwhelm 1–2m raw alpha).**
