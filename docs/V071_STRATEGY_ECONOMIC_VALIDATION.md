# ArthaDesk v0.7.1 — Strategy Economic Validation, Slippage Stress Testing (5/10/15/20 bps) & Benchmark Comparison

- **Timestamp (IST):** `2026-12-18 19:10 IST`
- **Software Version:** `ArthaDesk v0.7.1`
- **Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent, Architectural & CI Enforced — Read-Only Groww Integration)
- **Instrument Snapshot Hash:** `b63975053b588953`
- **Verification Command:** `.\backend\.venv\Scripts\python.exe scratch/v071_phase_e_core5_strict.py`
- **Approval / Evidence Status:** `REJECTED` (`20/20` Standalone Strategies Failed Net-of-Cost Profitability & Benchmark vs No-Trade)

---

## 1. Slippage & Cost Stress Matrix (`5 / 10 / 15 / 20 bps` One-Way Per Leg)

Tested across all `25` NSE equities × `15` sessions (`₹25,000` notional/trade, full Groww NSE intraday schedule: ₹20/leg brokerage + 0.025% STT sell + 0.00297% NSE txn + ₹10/Cr SEBI + ₹10/Cr NSE IPFT + 0.003% stamp buy + 18% GST = ~`₹55`/round-trip):

| Strategy Code | Net @ 5 bps | Net @ 10 bps | Net @ 15 bps | Net @ 20 bps | Max Drawdown | Leave-Best-Day-Out | Leave-Best-Symbol-Out |
|---|---:|---:|---:|---:|---:|---:|---:|
| `bearish_orb_retest_short_v1` | `₹-12,988.67` | `₹-16,668.76` | `₹-20,349.01` | `₹-24,029.22` | `₹12,988.67` | `₹-12,923.28` | `₹-13,110.26` |
| `ema_bearish_trend_short_v1` | `₹-129,078.15` | `₹-167,414.02` | `₹-205,749.79` | `₹-244,086.22` | `₹129,212.96` | `₹-127,726.58` | `₹-125,895.85` |
| `ema_trend_v1` | `₹-278,896.89` | `₹-360,585.85` | `₹-442,273.63` | `₹-523,962.59` | `₹278,896.89` | `₹-275,285.35` | `₹-271,075.42` |
| `failed_bullish_breakout_short_v1` | `₹-18,464.40` | `₹-23,704.18` | `₹-28,944.10` | `₹-34,184.12` | `₹18,464.40` | `₹-18,083.35` | `₹-18,320.03` |
| `gap_and_go_long_v1` | `₹-7,817.49` | `₹-10,330.40` | `₹-12,843.47` | `₹-15,356.54` | `₹7,817.49` | `₹-7,881.80` | `₹-7,712.93` |
| `gap_down_continuation_short_v1` | `₹-5,721.87` | `₹-7,510.17` | `₹-9,298.50` | `₹-11,086.88` | `₹5,721.87` | `₹-5,719.30` | `₹-5,719.30` |
| `lh_ll_continuation_short_v1` | `₹-103,485.56` | `₹-134,694.82` | `₹-165,903.69` | `₹-197,112.63` | `₹103,485.56` | `₹-101,901.99` | `₹-101,242.07` |
| `momentum_breakdown_short_v1` | `₹-33,990.77` | `₹-43,002.08` | `₹-52,013.18` | `₹-61,024.77` | `₹33,990.77` | `₹-32,624.29` | `₹-33,439.05` |
| `momentum_continuation_long_v1` | `₹-31,742.30` | `₹-41,330.41` | `₹-50,918.65` | `₹-60,507.07` | `₹31,742.30` | `₹-30,992.84` | `₹-32,049.35` |
| `opening_gap_reversal_long_v1` | `₹-3,398.71` | `₹-4,365.97` | `₹-5,333.18` | `₹-6,300.48` | `₹3,481.86` | `₹-3,433.01` | `₹-3,481.86` |
| `orb_breakdown_short_v1` | `₹-37,578.93` | `₹-48,566.59` | `₹-59,554.05` | `₹-70,541.86` | `₹37,603.51` | `₹-37,462.67` | `₹-37,094.73` |
| `orb_breakout_v1` | `₹-23,469.72` | `₹-30,670.71` | `₹-37,871.78` | `₹-45,072.94` | `₹23,517.51` | `₹-22,854.87` | `₹-23,394.39` |
| `orb_retest_v1` | `₹-6,112.60` | `₹-7,859.35` | `₹-9,606.20` | `₹-11,353.02` | `₹6,178.32` | `₹-5,878.74` | `₹-6,118.23` |
| `pdh_breakout_long_v1` | `₹-11,468.96` | `₹-14,407.44` | `₹-17,345.94` | `₹-20,284.44` | `₹11,468.96` | `₹-11,477.96` | `₹-11,453.90` |
| `pdl_breakdown_short_v1` | `₹-25,285.76` | `₹-33,227.18` | `₹-41,168.53` | `₹-49,109.96` | `₹25,285.76` | `₹-24,804.96` | `₹-25,836.44` |
| `support_bounce_long_v1` | `₹-173,619.46` | `₹-224,716.32` | `₹-275,812.85` | `₹-326,909.66` | `₹173,672.35` | `₹-172,207.54` | `₹-168,807.37` |
| `support_breakdown_short_v1` | `₹-29,202.99` | `₹-37,301.80` | `₹-45,400.28` | `₹-53,498.87` | `₹29,202.99` | `₹-28,733.13` | `₹-28,882.58` |
| `volume_breakout_v1` | `₹-82,336.09` | `₹-104,492.85` | `₹-126,649.43` | `₹-148,806.30` | `₹82,336.09` | `₹-80,772.43` | `₹-80,122.60` |
| `vwap_pullback_v1` | `₹-110,643.61` | `₹-142,059.56` | `₹-173,475.91` | `₹-204,892.52` | `₹110,871.23` | `₹-109,217.96` | `₹-108,354.28` |
| `vwap_rejection_short_v1` | `₹-21,219.32` | `₹-27,159.12` | `₹-33,099.15` | `₹-39,039.19` | `₹21,219.32` | `₹-20,833.52` | `₹-21,729.80` |

## 2. Benchmark Comparison (`No Trade` Baseline = `₹0.00`)

- **Benchmark 1 (`No Trade`):** `₹0.00` net P&L, `₹0.00` drawdown, `₹0.00` brokerage/tax burn.
- **All `20 / 20` Unfiltered Intraday Rule Strategies:** Underperform the `No Trade` benchmark at **every** tested slippage level (`5`, `10`, `15`, and `20 bps`) with strictly negative 95% day-block bootstrap confidence intervals (`CI_high < 0` on all 20!).
- **Core Quantitative Conclusion:** On `₹25,000` ticket sizes, ~`₹55` fixed round-trip charges (`~0.22%`) + `10 bps` round-trip slippage (`0.10%`) create a **`~0.32%` hurdle per trade** that high-frequency 5-minute intraday rules cannot overcome without substantially larger ticket sizes, stricter multi-factor selectivity, and verified multi-month out-of-sample testing. ArthaDesk honestly keeps all 20 strategies **`REJECTED`** from live approval.
