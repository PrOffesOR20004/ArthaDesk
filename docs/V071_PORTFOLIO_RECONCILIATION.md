# ArthaDesk v0.7.1 — 5-Ledger Portfolio Reconciliation & Actual Groww Accounting Audit

- **Timestamp (IST):** `2026-12-18 19:10 IST`
- **Software Version:** `ArthaDesk v0.7.1`
- **Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent, Architectural & CI Enforced — Read-Only Groww Integration)
- **Instrument Snapshot Hash:** `b63975053b588953`
- **Verification Command:** `GET /api/v1/portfolio + pytest test_portfolio_five_ledgers_open_vs_closed_and_dual_concentration`
- **Approval / Evidence Status:** `LIVE PROVIDER VERIFIED` · `END-TO-END TESTED` · `BROWSER VERIFIED`

---

## 1. Verified 5-Ledger State (`2026-12-18 IST`, Read-Only Groww API)

| Ledger | Verified Records | Accounting Basis |
|---|---|---|
| **1. Actual Demat Holdings** | `2` — **Jio Platforms Limited (`JPL`, `INE0BJO01010`)** `12 @ ₹1,119.00 -> ₹1,385.70` (`+23.83%`); **Reliance Industries Limited (`RELIANCE`, `INE002A01018`)** `9 @ ₹1,301.20 -> ₹1,246.00` (`-4.24%`). Invested `₹25,138.80` · Current `₹27,842.40` · Unrealised **`+₹2,703.60 (+10.75%)`** | Official Groww Live Quote (`groww_rest_quote`, verified volume) — zero Yahoo overwrite |
| **2. Open Intraday Positions** | `0` open positions (`quantity != 0`) · Open P&L `₹0.00` | Strictly non-zero net quantity |
| **3. Closed Groww Today Positions** | `1` — **Black Box Limited (`BBOX`, `INE676A01027`)** `MIS`, `BUY 2 @ ₹1,130.00` + `SELL 2 @ ₹1,110.90`, `qty=0`, **`-₹38.20` GROSS** | Explicitly tagged `GROSS_BROKER_POSITION_PNL_BEFORE_CHARGES`; individual trade fills verified via `GET /v1/order/trades/{id}` (`200 OK`) |
| **4. Manual & CSV Tradebook FIFO** | `0` manual · `0` CSV FIFO | Supports `BUY`, `SELL`, `BONUS`, `SPLIT` with duplicate detection & Groww quantity reconciliation |
| **5. Paper Trading Simulator** | `0` open · `12` closed · Virtual Cash `₹99,771.83` · Net `-₹228.17` | `strictly_separate_from_actual: true` |

## 2. Dual Concentration Risk Verification

- Both holdings exceed the configured `25.0%` limit across **both** cost and market weights and BOTH are explicitly flagged:
  - `Jio Platforms Limited (JPL)`: Invested `53.42%` / Market `59.72%` (`+28.42%` over limit) — **BREACHED**
  - `Reliance Industries Limited (RELIANCE)`: Invested `46.58%` / Market `40.28%` (`+21.58%` over limit) — **BREACHED**
- `JPL` (`INE0BJO01010`) remains strictly distinct from `JIOFIN` (`Jio Financial Services Limited`, `INE758E01017`).
