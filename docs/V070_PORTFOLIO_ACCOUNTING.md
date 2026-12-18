# ArthaDesk v0.7.0 — Portfolio Accounting & 5-Ledger Reconciliation Specification

**Status:** `END-TO-END TESTED` · `BROWSER VERIFIED` · `LIVE PROVIDER VERIFIED`  
**Broker Integration:** Read-Only Groww API (`LIVE_ORDER_EXECUTION_ENABLED=false`)

---

## 1. Strict 5-Ledger Isolation Model

ArthaDesk v0.7.0 maintains five strictly isolated ledgers inside `get_portfolio_dashboard()` (`backend/app/services/portfolio_service.py`) so actual broker records, intraday closed trades, CSV FIFO history, and paper simulations are never conflated:

| Ledger | Source Table / Domain | Verified Live Snapshot (2026-12-18 IST) | Accounting Rules |
|---|---|---|---|
| **1. Actual Demat Holdings** | `actual_groww_holdings` (`GET /v1/holdings/user`) | `2` holdings · Invested `₹25,138.80` · Current `₹27,842.40` · Unrealised `+₹2,703.60 (+10.75%)` | Valued strictly using Groww live prices (`groww_rest_quote`, `groww_ws_ltp`, `groww_rest_ltp`); zero Yahoo overwrite. |
| **2. Actual Open Intraday Positions** | `actual_groww_positions` where `quantity != 0` | `0` open positions · Open P&L `₹0.00` | Strictly non-zero net quantity only. |
| **3. Closed Groww Today Positions** | `actual_groww_positions` where `quantity == 0` | `1` closed position (`Black Box Limited (BBOX)`, `MIS`, `qty=0`, **`-₹38.20` GROSS**) | Explicitly tagged `GROSS_BROKER_POSITION_PNL_BEFORE_CHARGES` — never mixed with net after-tax P&L or open exposure. |
| **4. Manual & CSV Tradebook FIFO** | `manual_actual_trade_records` (`IMPORTED_TRADEBOOK_CSV` / manual) | `0` manual · `0` CSV FIFO | Exact FIFO lot matching supporting `BUY`, `SELL`, `BONUS`, `SPLIT` with duplicate detection and reconciliation against Groww quantities. |
| **5. Paper Trading Simulator** | `paper_accounts`, `paper_positions`, `paper_trades` | `0` open · `12` closed · Virtual Cash `₹99,771.83` | `strictly_separate_from_actual: true` — completely isolated from real capital and Groww records. |

---

## 2. Verified Security Identity Resolution (ISIN-Checked)

Every holding and intraday position is verified by official Groww CSV ISIN before displaying company names (`ensure_verified_instrument_metadata()` in `backend/app/services/universe_scanner.py`):

| Trading Symbol | Verified Company Name | Verified ISIN | NSE Exchange Token | Actual Broker Record |
|---|---|---|---|---|
| **`JPL`** | **Jio Platforms Limited** | `INE0BJO01010` | `766830` | Demat Holding: `12` shares @ `₹1,119.00` (`₹13,428.00` cost) · Groww LTP `₹1,385.70` (`+23.83%`) |
| **`RELIANCE`** | **Reliance Industries Limited** | `INE002A01018` | `2885` | Demat Holding: `9` shares @ `₹1,301.20` (`₹11,710.80` cost) · Groww LTP `₹1,246.00` (`-4.24%`) |
| **`BBOX`** | **Black Box Limited** | `INE676A01027` | `341` | Closed Today MIS Position: `BUY 2 @ ₹1,130.00` (`10:44:54 IST`) + `SELL 2 @ ₹1,110.90` (`11:40:43 IST`), `qty=0`, Gross Realised `-₹38.20` |
| **`JIOFIN`** *(Distinct)* | **Jio Financial Services Limited** | `INE758E01017` | `18143` | Strictly distinct ISIN from `JPL` (`INE0BJO01010`); never conflated. |

---

## 3. Dual Weighting & Multi-Breach Concentration Risk

Previously, concentration alerts highlighted only the single largest holding. In v0.7.0, ArthaDesk calculates **both** `invested_weight_pct` and `market_value_weight_pct` and reports **every** holding breaching the configured single-stock threshold (`25.0%` default):

| Holding | Invested Cost Weight | Market Value Weight | Threshold | Excess Over Limit | Status |
|---|---|---|---|---|---|
| `Jio Platforms Limited (JPL)` | `53.42%` | `59.72%` | `25.00%` | `+28.42%` | **BREACHED** |
| `Reliance Industries Limited (RELIANCE)` | `46.58%` | `40.28%` | `25.00%` | `+21.58%` | **BREACHED** |

Verified live on `/api/v1/portfolio`, `/dashboard`, `/portfolio`, and `/sell-opportunities` (Unit tested in `test_portfolio_five_ledgers_open_vs_closed_and_dual_concentration` and visually verified in `portfolio_1440.png` and `dashboard_1440.png`).

---

## 4. Broker Trade-Fill Verification (`GET /v1/order/trades/{id}`)

Live read-only verification during Phase A confirmed Groww's trade-fill endpoint returns HTTP `200 OK` for individual executed orders (`BBOX` `BUY 2 @ ₹1,130.00` and `SELL 2 @ ₹1,110.90`), enabling accurate gross fill verification without storing or exposing broker credentials.
