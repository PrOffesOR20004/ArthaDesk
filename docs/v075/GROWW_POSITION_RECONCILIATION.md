# ArthaDesk v0.7.5 — Groww Live Data & Authoritative Position Reconciliation

- **Status:** **Implemented · Tested (4/4 pytest) · Verified live (Groww Official Read-Only API on `2026-12-21`)**
- **Safety:** Permanently read-only (`LIVE_ORDER_EXECUTION_ENABLED=false`). Zero order-write endpoints exist.

## Verified Official Groww Read-Only Endpoints (`2026-12-21 22:07 IST`)
| Endpoint | HTTP Status | Result |
|---|---|---|
| `GET /v1/holdings/user` | 200 OK | 2 Demat holdings (`RELIANCE` qty 9 @ ₹1,301.20, `JPL` qty 12 @ ₹1,119.00; Invested ₹25,138.80) |
| `GET /v1/positions/user?segment=CASH` | 200 OK | 6 raw position legs -> reconciled cleanly into 4 MIS closed positions (`0` open) |
| `GET /v1/order/list?segment=CASH` | 200 OK | 8 executed MIS orders on `2026-12-21` (`09:46:09` – `13:47:27 IST`) |
| `GET /v1/margins/detail/user` | 200 OK | Verified `clear_cash = ₹1,620.96`, `net_margin_used = ₹132.34`, `cnc_balance_available = ₹1,488.62`, `mis_balance_available = ₹1,488.62` |

## Reconciled Actual Groww Intraday Positions (`2026-12-21`)
| Symbol | Exchanges | Product | Net Qty | Buy Avg | Sell Avg | Gross Realised P&L | Cross-Exchange Netted |
|---|---|---|---:|---:|---:|---:|---|
| `DRREDDY` | `BSE/NSE` | MIS | 0 (CLOSED) | ₹1,344.70 | ₹1,341.50 | **-₹3.20** (deduplicated; raw legs repeated -3.2 twice) | Yes (`INE089A01031`) |
| `HAL` | `BSE/NSE` | MIS | 0 (CLOSED) | ₹5,857.00 | ₹5,797.50 | **-₹59.50** (deduplicated; raw legs repeated -59.5 twice) | Yes (`INE066F01020`) |
| `INFY` | `NSE` | MIS | 0 (CLOSED) | ₹1,119.70 | ₹1,117.20 | **-₹5.00** | No |
| `IVALUE` | `NSE` | MIS | 0 (CLOSED) | ₹325.89 | ₹320.14 | **-₹11.50** | No |
| **Total** | | | **0 Open / 4 Closed** | | | **-₹79.20 Gross** (before charges) | |

## Key Safety & Integrity Guarantees Implemented (`backend/app/services/position_reconciliation.py`)
1. **Non-destructive error handling:** API 401/403/500, timeout, or malformed non-list payloads NEVER delete or overwrite verified DB holdings/positions; status moves to `ERROR` or `RECONCILIATION REQUIRED`.
2. **Valid empty response distinction:** HTTP 200 `[]` cleanly clears closed positions and emits `POSITION_CLOSED_AT_BROKER` diff events.
3. **Unfilled orders excluded:** Pending/Open/Cancelled orders (`filled_quantity == 0`) NEVER create or modify positions.
4. **Automatic periodic sync:** `PositionSurveillanceEngine` runs read-only broker reconciliation every 30s during open NSE sessions so trades opened directly in Groww appear automatically in `MY ACTUAL OPEN GROWW INTRADAY TRADES`.
