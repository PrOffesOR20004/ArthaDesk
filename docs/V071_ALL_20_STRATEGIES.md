# ArthaDesk v0.7.1 — Complete 20-Strategy Independent Verification & Backtest Table

- **Timestamp (IST):** `2026-12-18 19:10 IST`
- **Software Version:** `ArthaDesk v0.7.1`
- **Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent, Architectural & CI Enforced — Read-Only Groww Integration)
- **Instrument Snapshot Hash:** `b63975053b588953`
- **Verification Command:** `.\backend\.venv\Scripts\python.exe scratch/v071_phase_de_quant_forensic_audit.py + scratch/v071_phase_e_core5_strict.py`
- **Approval / Evidence Status:** `CODE VERIFIED` (`20/20`) · `BACKTESTED` (`20/20`) · `ECONOMICALLY VALIDATED` (`0/20`) · `REJECTED` (`20/20`)

---

## 1. Critical Forensic Finding — Debunking v0.7.0 `orb_breakout_v1` False Positive

During v0.7.1 forensic review, auditing the 5 bidirectional core strategies (`orb_breakout_v1`, `orb_retest_v1`, `ema_trend_v1`, `vwap_pullback_v1`, `volume_breakout_v1`) revealed a critical backtest-harness artifact in v0.7.0:
- `evaluate_orb_breakout()` emits both `BUY` (bullish breakout) and `SELL` (bearish breakdown) signals, whereas the v0.7.0 quick backtest harness forced `side="LONG"` for `orb_breakout_v1` — causing `SELL` breakdowns (`target_1 < entry`) to trigger false instant `TARGET_1` hits (`high >= target_1`) and creating an artificial `+₹1,763.84` / `PF 1.43` result.
- **v0.7.1 Strict Fix:** Enforced exact `res.direction` matching (`BUY -> LONG`, `SELL -> SHORT`), strict stop/target geometry validation (`SL < entry < T1` for LONG, `T1 < entry < SL` for SHORT), next-bar open execution, conservative stop-first same-bar ordering, `5 bps` one-way slippage per leg (zero double-counting), full Groww/NSE statutory costs + IPFT, and max 1 ORB entry per symbol per session across **`25` NSE equities × `15` sessions**.

## 2. Complete Unedited 20-Strategy Backtest Table (`groww_historical_candles`, 5m, ₹25,000 Ticket, 5 bps/leg)

| # | Strategy Code | Dir | Trades | Win Rate | Gross P&L | Statutory Charges | Net P&L (5 bps) | PF | 95% Block-Bootstrap CI (₹/trade) | Governance Status |
|---:|---|---|---:|---:|---:|---:|---:|---:|---|---|
| 1 | `bearish_orb_retest_short_v1` | `SHORT` | `156` | `6.41%` | `₹-4,456.76` | `₹8,531.91` | **`₹-12,988.67`** | `0.04` | `[-91.79, -71.27]` | `REJECTED` |
| 2 | `ema_bearish_trend_short_v1` | `SHORT` | `1619` | `9.64%` | `₹-40,070.26` | `₹89,007.89` | **`₹-129,078.15`** | `0.04` | `[-85.23, -75.78]` | `REJECTED` |
| 3 | `ema_trend_v1` | `LONG` | `3472` | `11.26%` | `₹-88,583.91` | `₹190,312.98` | **`₹-278,896.89`** | `0.07` | `[-83.1, -77.7]` | `REJECTED` |
| 4 | `failed_bullish_breakout_short_v1` | `SHORT` | `224` | `11.16%` | `₹-6,213.29` | `₹12,251.11` | **`₹-18,464.40`** | `0.08` | `[-97.02, -67.82]` | `REJECTED` |
| 5 | `gap_and_go_long_v1` | `LONG` | `105` | `22.86%` | `₹-1,975.89` | `₹5,841.60` | **`₹-7,817.49`** | `0.24` | `[-90.46, -56.0]` | `REJECTED` |
| 6 | `gap_down_continuation_short_v1` | `SHORT` | `74` | `14.86%` | `₹-1,594.65` | `₹4,127.22` | **`₹-5,721.87`** | `0.09` | `[-98.28, -62.52]` | `REJECTED` |
| 7 | `lh_ll_continuation_short_v1` | `SHORT` | `1325` | `10.79%` | `₹-30,826.74` | `₹72,658.82` | **`₹-103,485.56`** | `0.05` | `[-83.38, -73.86]` | `REJECTED` |
| 8 | `momentum_breakdown_short_v1` | `SHORT` | `383` | `8.62%` | `₹-13,042.52` | `₹20,948.25` | **`₹-33,990.77`** | `0.03` | `[-97.2, -81.94]` | `REJECTED` |
| 9 | `momentum_continuation_long_v1` | `LONG` | `410` | `16.83%` | `₹-9,282.12` | `₹22,460.18` | **`₹-31,742.30`** | `0.17` | `[-89.47, -65.29]` | `REJECTED` |
| 10 | `opening_gap_reversal_long_v1` | `LONG` | `40` | `15.0%` | `₹-1,182.62` | `₹2,216.09` | **`₹-3,398.71`** | `0.08` | `[-114.22, -51.93]` | `REJECTED` |
| 11 | `orb_breakdown_short_v1` | `SHORT` | `461` | `7.38%` | `₹-12,154.85` | `₹25,424.08` | **`₹-37,578.93`** | `0.04` | `[-88.3, -74.55]` | `REJECTED` |
| 12 | `orb_breakout_v1` | `LONG` | `306` | `13.73%` | `₹-6,693.92` | `₹16,775.80` | **`₹-23,469.72`** | `0.14` | `[-87.28, -65.29]` | `REJECTED` |
| 13 | `orb_retest_v1` | `LONG` | `74` | `20.27%` | `₹-2,061.81` | `₹4,050.79` | **`₹-6,112.60`** | `0.11` | `[-101.52, -66.57]` | `REJECTED` |
| 14 | `pdh_breakout_long_v1` | `LONG` | `127` | `10.24%` | `₹-4,522.12` | `₹6,946.84` | **`₹-11,468.96`** | `0.09` | `[-105.57, -74.56]` | `REJECTED` |
| 15 | `pdl_breakdown_short_v1` | `SHORT` | `332` | `11.75%` | `₹-6,922.99` | `₹18,362.77` | **`₹-25,285.76`** | `0.08` | `[-83.03, -69.22]` | `REJECTED` |
| 16 | `support_bounce_long_v1` | `LONG` | `2179` | `10.6%` | `₹-54,394.49` | `₹119,224.97` | **`₹-173,619.46`** | `0.06` | `[-83.77, -74.74]` | `REJECTED` |
| 17 | `support_breakdown_short_v1` | `SHORT` | `346` | `5.2%` | `₹-10,337.62` | `₹18,865.37` | **`₹-29,202.99`** | `0.02` | `[-94.41, -75.56]` | `REJECTED` |
| 18 | `volume_breakout_v1` | `LONG` | `947` | `12.88%` | `₹-30,602.96` | `₹51,733.14` | **`₹-82,336.09`** | `0.10` | `[-92.84, -81.23]` | `REJECTED` |
| 19 | `vwap_pullback_v1` | `LONG` | `1344` | `12.28%` | `₹-37,316.49` | `₹73,327.12` | **`₹-110,643.61`** | `0.08` | `[-87.03, -77.23]` | `REJECTED` |
| 20 | `vwap_rejection_short_v1` | `SHORT` | `253` | `11.86%` | `₹-7,417.83` | `₹13,801.49` | **`₹-21,219.32`** | `0.07` | `[-98.13, -69.74]` | `REJECTED` |

**Summary:** **`20 / 20`** strategies execute cleanly with zero runtime exceptions (`CODE VERIFIED`, `BACKTESTED`), and **`0 / 20`** strategies pass net-of-cost economic profitability (`20 / 20` net-negative, `REJECTED`).
