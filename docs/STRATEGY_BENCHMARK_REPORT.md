# Strategy Registry & Benchmark Report (`docs/STRATEGY_BENCHMARK_REPORT.md`)

**Date:** 2026-12-18 (IST)  
**Registry Endpoint:** `GET /api/v1/ops/strategy-registry`

## 1. Complete 20-Strategy Intraday Registry
ArthaDesk implements **20 independently testable intraday strategies** (`10` Long + `10` Dedicated Independent Short) in `backend/app/quant/strategies/intraday_suite.py`:
- **10 Long Strategies:** `orb_breakout_v1`, `orb_retest_v1`, `vwap_pullback_v1`, `ema_trend_v1`, `volume_breakout_v1`, `pdh_breakout_long_v1`, `gap_and_go_long_v1`, `support_bounce_long_v1`, `momentum_continuation_long_v1`, `opening_gap_reversal_long_v1`.
- **10 Independent Short Strategies:** `orb_breakdown_short_v1`, `bearish_orb_retest_short_v1`, `vwap_rejection_short_v1`, `ema_bearish_trend_short_v1`, `pdl_breakdown_short_v1`, `support_breakdown_short_v1`, `lh_ll_continuation_short_v1`, `momentum_breakdown_short_v1`, `gap_down_continuation_short_v1`, `failed_bullish_breakout_short_v1`.
- **Current Approval Status:** **`RESEARCH_NOT_ECONOMICALLY_APPROVED`** across all 20 strategies until passing 30-session / 100-trade live paper forward validation.

## 2. Realistic Execution, Cost Schedule & Risk Veto Controls
- **Versioned Groww NSE Fee Schedule (`groww_nse_cash_2026_v1`):** Includes brokerage (`min(₹20, max(₹5, 0.1%))`), STT (`0.025%` intraday sell / `0.1%` delivery both), NSE exchange txn (`0.00297%`), **NSE IPFT (`0.0001%`)**, SEBI turnover (`0.0001%`), Stamp Duty (`0.003%` intraday buy / `0.015%` delivery buy), DP charges (delivery sell), and 18% GST.
- **Consistent Slippage:** `5 bps` (`0.05%`) one-way per executed leg (`10 bps` round-trip).
- **Risk-Based Sizing & Veto (`backend/app/quant/risk_engine.py`):**
  - Returns **`QUANTITY NOT AVAILABLE`** whenever user capital or risk per trade is unconfigured in `/settings`.
  - Enforces non-overridable veto gates for stale data, unapproved models, missing features, OOD observations, conflicting positions, daily loss limit, exposure/concentration caps, and minimum net R:R.
  - Final decision strictly one of: `BUY CANDIDATE` | `SHORT CANDIDATE` | `WAIT` | `NO TRADE` | `REJECTED BY RISK`.

## 3. Historical Benchmark Comparison (Untouched OOS Window `2026-12-03..2026-12-18`)
- **No-Trade Baseline:** `0.00%` (`0` trades, `0.00%` max DD)
- **Equal-Weight Buy & Hold (11 NSE equities):** `-1.01%`
- **Unfiltered Rule-Based Baseline (EMA9/21 + RVOL >= 1.2):** `486` Long trades (`-75.35%` net, win rate `12.76%`, PF `0.07`), `517` Short trades (`-77.94%` net, win rate `10.25%`, PF `0.03`) — proving that naive high-turnover intraday entries are destroyed by Indian statutory charges + slippage!
- **Calibrated ML Gate (`p >= 0.52`):** `ENTRY_LONG` (`0` trades, `0.00%` — protects capital by staying flat), `ENTRY_SHORT` LR (`9` trades all on `SIEMENS`, `+1.35%`, PF `1.85` — `INSUFFICIENT EVIDENCE` due to `n < 30` and single-symbol concentration).
