# Forensic Incident Report — DRREDDY Losing Trade (`2026-12-21`)

- **Instrument:** `DRREDDY` (`NSE-DRREDDY` / `BSE-DRREDDY`, Dr. Reddy's Laboratories Ltd., ISIN `INE089A01031`, Sector: Pharma)
- **Status:** **Investigated on Real Groww Orders & Candles · Root Causes Fixed · Regression Test Passing**

## Verified Broker Execution Record (Official Groww `GET /v1/order/list` & `/v1/positions/user`)
| Field | Verified Value |
|---|---|
| Entry Order | `GLT2612210958301J73KAM6JE77` — **BUY 1 MIS on BSE @ ₹1,344.70** (LIMIT ₹1,346.00) at **`09:58:30 IST`** |
| Exit Order | `GMK2612211018240EK4YGZKTVVA` — **SELL 1 MIS on NSE @ ₹1,341.50** (MARKET) at **`10:18:24 IST`** |
| Holding Duration | **19 min 54 sec** (`1,194s`) |
| Gross Realised P&L | **`-₹3.20`** (cross-exchange BSE/NSE legs netted cleanly; previously double-counted as `-₹6.40`) |
| Estimated Groww + Statutory Charges | **`₹12.27`** (`₹10.00` brokerage + `₹0.34` STT + `₹0.08` exchange txn + `₹0.04` stamp + `₹1.81` GST) |
| **Estimated Net P&L** | **`-₹15.47`** (breakeven move required on qty=1 was `+₹12.27/share` = **`+0.91%`**!) |

## Exact Failure Points Reconstructed at Entry (`09:58:30 IST`)
1. **Misleading `BUY_OPEN_LONG` / `buy_candidates` Label on Unapproved Signals (PRIMARY SOFTWARE DEFECT):**
   - `ranking_engine.py` emitted `"order_action": "BUY_OPEN_LONG"` and inserted stocks into `best_buy_candidates` even with **`0/24` approved ML models** and **`0/20` approved strategies**.
   - `candidate_service.py` line 217 explicitly included `"MODEL NOT VALIDATED"` inside `buy_candidates`!
2. **Stale Intraday Candles at Entry Time:** PostgreSQL had **0** `2026-12-21` candles for `DRREDDY` at `09:58 IST` (latest stored 5m candle was Friday `2026-12-18 15:25 IST`!).
3. **No Confirmed Intraday Breakout on Real `2026-12-21` Candles:** Real Groww 15m Opening Range for `DRREDDY` was ORH **`₹1,363.90`** / ORL **`₹1,318.80`** (midpoint `₹1,341.35`). At the `09:50` completed 5m candle (`close ₹1,340.80`), `DRREDDY` was **₹23.10 below ORH** — BOTH `orb_breakout_v1` and `vwap_pullback_v1` returned **`WATCH`** (NOT confirmed!). Entry at `₹1,344.70` was mid-range chop; stock closed the session at `₹1,325.00` (low `₹1,313.50`).
4. **Negative Expectancy Cost Structure on Qty=1:** Fixed minimum brokerage + statutory taxes (`₹12.27`) meant any small scalp on 1 share started `-0.91%` underwater immediately.
5. **Absent Live Position Surveillance:** Because `actual_groww_positions` had not auto-synced since `2026-12-18`, ArthaDesk showed `0` open intraday positions and issued zero surveillance alerts.

## Fixes Implemented & Regression Tested
- Hardened `candidate_service.py` and `ranking_engine.py`: `"MODEL NOT VALIDATED"` and unapproved strategies can **NEVER** enter `buy_candidates`, `short_candidates`, or `best_buy_candidates` (strictly routed to watchlist with explicit `WATCH_LONG_UNAPPROVED` / `MODEL NOT VALIDATED` status).
- Built `position_reconciliation.py` + `position_surveillance.py` with 30s live-session auto-sync and cross-exchange BSE/NSE ISIN netting.
- Added automated regression test `test_drreddy_2026_12_21_regression_unapproved_candidate_never_approved_as_buy` (PASSING).
