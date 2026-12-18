# ArthaDesk v0.7.1 — Persistent Paper Forward Validation Programme Report

- **Timestamp (IST):** `2026-12-18 19:10 IST`
- **Software Version:** `ArthaDesk v0.7.1`
- **Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent, Architectural & CI Enforced — Read-Only Groww Integration)
- **Instrument Snapshot Hash:** `b63975053b588953`
- **Verification Command:** `GET /api/v1/economic-validation/dashboard + pytest test_economic_validation_bootstrap_ci_and_single_day_luck_rejection`
- **Approval / Evidence Status:** `IMPLEMENTED` · `INTEGRATION TESTED` · Programme Verdict: `INSUFFICIENT EVIDENCE` (`1/30` Live Sessions, `0/100` Completed Groww Outcomes)

---

## 1. Persistent Forward Programme State (Live PostgreSQL)

- **Endpoint:** `GET /api/v1/economic-validation/dashboard` (`200 OK`, `33.5ms`) + UI panel on `/daily-ops`.
- **Completed Genuine Groww Live Sessions:** `1 / 30` (`29` pending genuine NSE trading sessions).
- **Immutable Groww Forward Predictions Logged:** `1` (`0` completed, `1` pending; `100` required).
- **Isolated Paper Simulator Trades:** `12` closed paper trades (`Net P&L: -₹228.17`), strictly separated from Actual Groww ledgers.
- **Pre-Registered Acceptance Gates (Unchanged — Never Lowered):**
  - Positive net expectancy after all Groww/NSE statutory fees + IPFT + realistic slippage.
  - Profit Factor `>= 1.20`.
  - Day-block bootstrap 95% CI lower bound `> ₹0.00`.
  - Positive leave-best-day-out AND leave-best-symbol-out net P&L.
  - `>= 30` genuine live NSE sessions AND `>= 100` independent completed forward paper trades.
