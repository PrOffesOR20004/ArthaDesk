# Evaluation of All 20 Existing Intraday Strategies (True 5 / 10 / 15 / 20 bps Slippage)

**Generated:** 2026-12-22 11:03:15 IST  
**Code Commit:** `5514822` (Branch: `research/v0.7.6-quant-validation`, Baseline Tag: `v0.7.5.2-pre-v076-quant`)  
**Broker Safety:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent Read-Only; Zero Order Writes)  
**Trade Ledger CSV:** `docs/v076_quant_research/ledgers/v076_new_strategies_trades.csv` (`3,378` simulated trades)


**Correction Notice:** In v0.7.5.1, a markdown key-lookup bug printed identical `5 bps` and `10 bps` values. Below are the **genuine** per-level slippage stress results from `v071_phase_de_quant_audit.json` proving net P&L degrades monotonically as slippage rises (`5 → 10 → 15 → 20 bps`).

| Strategy | Trades | Net Win Rate | Gross PnL | Net (5 bps) | Net (10 bps) | Net (15 bps) | Net (20 bps) | Verdict |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `bearish_orb_retest_short_v1` | None | 6.41% | ₹-4,456.76 | ₹-12,988.67 | ₹-16,668.76 | ₹-20,349.01 | ₹-24,029.22 | **`RESEARCH_ONLY`** |
| `ema_bearish_trend_short_v1` | None | 9.64% | ₹-40,070.26 | ₹-129,078.15 | ₹-167,414.02 | ₹-205,749.79 | ₹-244,086.22 | **`RESEARCH_ONLY`** |
| `ema_trend_v1` | None | 11.26% | ₹-88,583.91 | ₹-278,896.89 | ₹-360,585.85 | ₹-442,273.63 | ₹-523,962.59 | **`RESEARCH_ONLY`** |
| `failed_bullish_breakout_short_v1` | None | 11.16% | ₹-6,213.29 | ₹-18,464.40 | ₹-23,704.18 | ₹-28,944.10 | ₹-34,184.12 | **`RESEARCH_ONLY`** |
| `gap_and_go_long_v1` | None | 22.86% | ₹-1,975.89 | ₹-7,817.49 | ₹-10,330.40 | ₹-12,843.47 | ₹-15,356.54 | **`RESEARCH_ONLY`** |
| `gap_down_continuation_short_v1` | None | 14.86% | ₹-1,594.65 | ₹-5,721.87 | ₹-7,510.17 | ₹-9,298.50 | ₹-11,086.88 | **`RESEARCH_ONLY`** |
| `lh_ll_continuation_short_v1` | None | 10.79% | ₹-30,826.74 | ₹-103,485.56 | ₹-134,694.82 | ₹-165,903.69 | ₹-197,112.63 | **`RESEARCH_ONLY`** |
| `momentum_breakdown_short_v1` | None | 8.62% | ₹-13,042.52 | ₹-33,990.77 | ₹-43,002.08 | ₹-52,013.18 | ₹-61,024.77 | **`RESEARCH_ONLY`** |
| `momentum_continuation_long_v1` | None | 16.83% | ₹-9,282.12 | ₹-31,742.30 | ₹-41,330.41 | ₹-50,918.65 | ₹-60,507.07 | **`RESEARCH_ONLY`** |
| `opening_gap_reversal_long_v1` | None | 15.00% | ₹-1,182.62 | ₹-3,398.71 | ₹-4,365.97 | ₹-5,333.18 | ₹-6,300.48 | **`RESEARCH_ONLY`** |
| `orb_breakdown_short_v1` | None | 7.38% | ₹-12,154.85 | ₹-37,578.93 | ₹-48,566.59 | ₹-59,554.05 | ₹-70,541.86 | **`RESEARCH_ONLY`** |
| `orb_breakout_v1` | None | 13.73% | ₹-6,693.92 | ₹-23,469.72 | ₹-30,670.71 | ₹-37,871.78 | ₹-45,072.94 | **`RESEARCH_ONLY`** |
| `orb_retest_v1` | None | 20.27% | ₹-2,061.81 | ₹-6,112.60 | ₹-7,859.35 | ₹-9,606.20 | ₹-11,353.02 | **`RESEARCH_ONLY`** |
| `pdh_breakout_long_v1` | None | 10.24% | ₹-4,522.12 | ₹-11,468.96 | ₹-14,407.44 | ₹-17,345.94 | ₹-20,284.44 | **`RESEARCH_ONLY`** |
| `pdl_breakdown_short_v1` | None | 11.75% | ₹-6,922.99 | ₹-25,285.76 | ₹-33,227.18 | ₹-41,168.53 | ₹-49,109.96 | **`RESEARCH_ONLY`** |
| `support_bounce_long_v1` | None | 10.60% | ₹-54,394.49 | ₹-173,619.46 | ₹-224,716.32 | ₹-275,812.85 | ₹-326,909.66 | **`RESEARCH_ONLY`** |
| `support_breakdown_short_v1` | None | 5.20% | ₹-10,337.62 | ₹-29,202.99 | ₹-37,301.80 | ₹-45,400.28 | ₹-53,498.87 | **`RESEARCH_ONLY`** |
| `volume_breakout_v1` | None | 12.88% | ₹-30,602.96 | ₹-82,336.09 | ₹-104,492.85 | ₹-126,649.43 | ₹-148,806.30 | **`RESEARCH_ONLY`** |
| `vwap_pullback_v1` | None | 12.28% | ₹-37,316.49 | ₹-110,643.61 | ₹-142,059.56 | ₹-173,475.91 | ₹-204,892.52 | **`RESEARCH_ONLY`** |
| `vwap_rejection_short_v1` | None | 11.86% | ₹-7,417.83 | ₹-21,219.32 | ₹-27,159.12 | ₹-33,099.15 | ₹-39,039.19 | **`RESEARCH_ONLY`** |
