# ArthaDesk v0.7.2 — Portfolio, Holdings & Concentration Reconciliation

- **Release:** `ArthaDesk v0.7.2 — Reliability and Operational Hardening`
- **Timestamp (IST):** `2026-12-18 22:30 IST` (NSE Regular Cash Market CLOSED — next valid NSE trading day `2026-12-21 09:15 IST`)
- **Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent Read-Only Broker Connection · Real Order Execution Disabled)
- **Zero-Fabrication Rule:** All figures below come verbatim from live PostgreSQL 17, Groww Read-Only API records, `pytest` (`90/90`), and Headless Chrome CDP QA (`32` routes × `4` viewports).


## 1. Root Cause Fixed
- `_latest_obs_by_sources` in `backend/app/services/portfolio_service.py` had `.limit(600)`, which could clip holding quotes after a `3,988`-symbol LTP scan. Replaced with exact SQL `func.max(MarketObservation.id)` grouped by `instrument_id`.
- Unified `GET /api/v1/market/stock/{symbol}` to pull its `portfolio_connection` block directly from `get_portfolio_dashboard(db)` so `/portfolio`, `/sell-opportunities`, `/stock`, and `/stock/{symbol}` report bit-for-bit identical Decimal P&L and concentration weights.

## 2. Reconciled Actual Groww Holdings (`ACTUAL_GROWW_DELIVERY`, Read-Only)

| Symbol | Company | ISIN | Qty | Avg Buy | LTP | Invested | Current Value | Unrealised P&L | Concentration (Limit `25%`) |
|---|---|---|---:|---:|---:|---:|---:|---|---|
| `JPL` | `Jio Platforms Limited` | `INE0BJO01010` | `12` | `₹1,119.00` | `₹1,385.70` | `₹13,428.00` | `₹16,628.40` | `₹+3,200.40` (`+23.83%`) | Cost `53.42%` / MV `59.72%` (`BREACHED`) |
| `RELIANCE` | `Reliance Industries Limited` | `INE002A01018` | `9` | `₹1,301.20` | `₹1,246.00` | `₹11,710.80` | `₹11,214.00` | `₹-496.80` (`-4.24%`) | Cost `46.58%` / MV `40.28%` (`BREACHED`) |

- **Total Invested:** `₹25,138.80` · **Total Current Value:** `₹27,842.40` · **Total Unrealised P&L:** `₹+2,703.60` (`+10.75%`)
- **Open Intraday Positions (`quantity != 0`):** `0` · **Closed Today Positions (`quantity == 0`):** `1` (strictly separated from delivery holdings and paper trading).
- **Concentration Warnings Preserved:** Both `JPL` (`53.42%` cost / `59.72%` MV) and `RELIANCE` (`46.58%` cost / `40.28%` MV) continue flagging breaches above `25%` even though total portfolio is net-positive.
- **Readiness:** `PRODUCTION-READY` (read-only broker reconciliation).
