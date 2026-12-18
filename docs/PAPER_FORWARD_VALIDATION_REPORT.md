# Paper Forward Validation Report (`docs/PAPER_FORWARD_VALIDATION_REPORT.md`)

**Date:** 2026-12-18 (IST)  
**Table:** PostgreSQL `ml_forward_predictions` (append-only before outcome)  
**Status:** **`LIVE FORWARD TESTING (INITIAL — 1 / 30 SESSIONS, 0 / 100 COMPLETED TRADES)`**

## 1. Pre-Registered Acceptance Gates (Phase 9)
Before any model or strategy may transition from `RESEARCH` / `LIVE DATA PAPER TESTING` to `PAPER FORWARD VALIDATED` / `MANUAL DECISION SUPPORT READY`, it must satisfy **all** pre-registered gates without post-hoc threshold tuning:
1. Minimum **`30` genuine live trading sessions** (accumulated on verified live Groww data once entitled).
2. Minimum **`100` independently completed paper trades** across multiple regimes and symbols (never lowering thresholds just to manufacture trades).
3. Positive net expectancy after realistic Groww NSE statutory charges (including IPFT) + `5 bps` one-way slippage (`10 bps` round-trip).
4. Profit Factor `> 1.20`.
5. Positive **95% block-bootstrap confidence interval** lower bound (`ci_low_95 > 0`) for net expectancy.
6. Max drawdown inside user-configured risk limits and no single-symbol/single-day profit concentration.
7. Robustness under `10 bps` and `15 bps` one-way slippage stress tests and zero unresolved critical data-quality defects.

## 2. Current Immutable Forward Prediction Log (`2026-12-18 12:12:37 IST`)
| ID | Symbol | Task | Model Version | Data Mode | Cal Prob | Proposed Action | Entry / SL / Target (₹) | Outcome |
| :---: | :--- | :--- | :--- | :---: | :---: | :--- | :--- | :---: |
| `#1` | `SIEMENS` | `ENTRY_LONG` | `entry_long_xgboost_20261218_061825` | `DEMO_FEED` | `11.72%` | `WAIT / NO TRADE` | `3,813.70 / 3,802.26 / 3,830.86` | `PENDING` |
| `#2` | `RELIANCE` | `ENTRY_LONG` | `entry_long_xgboost_20261218_061825` | `DEMO_FEED` | `11.72%` | `WAIT / NO TRADE` | `1,255.70 / 1,251.93 / 1,261.35` | `PENDING` |
| `#3` | `TCS` | `ENTRY_SHORT` | `entry_short_xgboost_20261218_061935` | `DEMO_FEED` | `25.60%` | `WAIT / NO TRADE` | `2,503.80 / 2,511.31 / 2,492.53` | `PENDING` |

- **Current Verdict:** **`INSUFFICIENT EVIDENCE`** — system stays in `RESEARCH` mode until live Groww market-data entitlement is activated and the 30-session / 100-trade forward validation period completes.
