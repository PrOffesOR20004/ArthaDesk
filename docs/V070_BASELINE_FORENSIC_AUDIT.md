# ArthaDesk v0.7.0 — Phase A Baseline Forensic Audit

**Audit Date:** 2026-12-18 15:42 IST (Post-Close)  
**Scope:** Independent reproduction of all v0.6.2 claims directly from PostgreSQL 17, disk `.joblib` artifacts, live read-only Groww API responses, backend code, and frontend routes prior to v0.7.0 modifications.  
**Execution Safety:** `LIVE_ORDER_EXECUTION_ENABLED=false` (strictly read-only; zero order-writing calls). Zero credentials, API keys, secrets, checksums, or tokens included.

---

## 1. Reproduction of v0.6.2 Baseline Claims

| Claimed Baseline Item | Independently Reproduced Value | Verdict |
|---|---|---|
| Backend automated tests (`65 / 65`) | Confirmed `65 / 65` passing across 8 test modules | **REPRODUCED** |
| Groww historical candles (`80,113`) | `80,113` rows in PostgreSQL (`5m=42,902`, `15m=19,956`, `1m=16,886`, `1d=369`) | **REPRODUCED** |
| Yahoo historical candles preserved (`100,119`) | `100,119` rows in PostgreSQL (`5m=56,610`, `1m=20,460`, `15m=19,900`, `1d=3,149`) | **REPRODUCED** |
| 12 Yahoo-trained ML artifacts preserved | `12 / 12` files exist on disk, load cleanly, exact feature parity (`33` entry / `42` exit), valid calibrators, finite `[0,1]` probabilities | **REPRODUCED** *(Note: 2 `RandomForest(n_jobs=-1)` models show `~1e-16` multithreaded float summation delta on repeated calls — deterministic within `1e-12`)* |
| 20 Intraday strategies registered | `20` strategies in `INTRADAY_STRATEGY_REGISTRY` (`10` long + `10` short) | **REPRODUCED** |
| Eligible NSE Cash-Equity Universe | **`4,363`** active NSE `CASH` `EQ` rows in `instrument_master` (vs Stage-1 default `55`) | **DEFECT CONFIRMED** (scanner defaulted to Stage-1 `55`) |
| Live Read-Only Groww APIs | Holdings (`2`), Positions (`1` closed intraday `BBOX`), Daily Orders (`2`), Individual Order Trades (`GET /v1/order/trades/{id}` -> `1` fill) ALL verified `200 OK` | **LIVE PROVIDER VERIFIED** |

---

## 2. Confirmed Defects & Gaps Requiring v0.7.0 Remediation

### A. Portfolio & Accounting Defects
1. **`JPL` Display Name & Sector:** Groww holdings & `instrument_master` confirm `JPL` (`ISIN: INE0BJO01010`, `exchange_token: 766830`) is **`Jio Platforms`** (strictly distinct from `JIOFIN` / `INE758E01017`). Currently displayed as `"JPL"` with `sector = null` (`Unclassified`). Must display **`Jio Platforms Limited (JPL)`** with verified sector **`Telecom & Digital Services`**.
2. **Closed Intraday Position (`BBOX`) Counted as Open Position:** Groww returned `BBOX` (`MIS`, `credit_qty=2 @ ₹1,130.00`, `debit_qty=2 @ ₹1,110.90`, `quantity=0`, `realised_pnl=-₹38.20`). Current portfolio summary counts `len(positions) = 1` as an open position instead of separating **`0` open positions** from **`1` closed today's intraday trade (`-₹38.20` gross realised P&L)** and reconciling its `2` Groww fills (`GET /v1/order/list` + `/v1/order/trades/{id}`).
3. **Dual Concentration Breaches:** Invested cost is `₹25,138.80`: `JPL = ₹13,428.00 (53.42%)` and `RELIANCE = ₹11,710.80 (46.58%)`. Against the `25%` limit, **BOTH** holdings breach concentration and both invested-cost weight AND current-market-value weight must be reported explicitly.
4. **Five-Ledger Accounting Separation:** Must explicitly separate (1) Actual Groww Demat Holdings, (2) Actual Open Groww Intraday Positions, (3) Closed Groww Fills/Trades, (4) User/CSV Manual Actual Trades, and (5) Paper Positions & Paper Trades.

### B. Whole-Market Scanner & Coverage Defects
5. **55-Stock Stage-1 Cap:** Default Market Overview and Scanner scanned only Stage-1 (`55` stocks, `10/55` Groww live coverage). Must dynamically discover and schedule rolling scans across all **`4,363` eligible NSE `CASH` `EQ`** instruments (excluding ETFs, bonds, derivatives, suspended, non-EQ series) with transparent coverage metrics.

### C. Freshness, Latency, Sector & Most-Active Defects
6. **Negative Latency Display (`-734.3 ms`):** Raw `(received_at - provider_timestamp)` reflected local host clock skew (~0.73s) directly as a negative WS delay. Must separate `clock_skew_ms` from non-negative calibrated latency (`p50` / `p95`).
7. **`FRESH_LIVE · Never` & Timestamp Guards:** Must never emit `FRESH_LIVE` when observation timestamp is missing/null; require valid timestamp and consistent freshness labels (`FRESH LIVE`, `STALE`, `DELAYED`, `DISCONNECTED`, `UNAVAILABLE`).
8. **Sector Coverage Honesty:** Sector Analyser must never label a sector `STRONGEST` when fewer than 50% of its constituents have live data — must tag `PROVISIONAL` / `INSUFFICIENT COVERAGE`.

### D. Candidate Consistency & Sell/Exit Separation
9. **Fragmented Candidate Services:** Dashboard, Screener, Desk, Buy, Sell/Short, Decisions, and Stock Analysis previously called different endpoints/calculators. Must route through **one authoritative Central Candidate & Risk Decision Service** (`/api/v1/candidates`) using consistent 12-state statuses and always showing actual-holding exit monitoring on Sell/Exit even when `0` new short candidates qualify.

### E. Model & Strategy Governance Gaps
10. **Groww-Specific Model Artifacts Missing:** All 12 existing artifacts are Yahoo-trained (`yahoo_finance_demo_candle`) and remain `MODEL NOT VALIDATED` on `GROWW_LIVE`. Must train & evaluate separate versioned Groww models on our `42,902` verified `groww_historical_candles` (`5m`) and honestly gate economic approval.
11. **All 20 Strategies Individual Validation Report Missing:** All 20 strategies in `INTRADAY_STRATEGY_REGISTRY` need individual tests and Groww historical backtests compared against no-trade baseline with full NSE statutory charges + IPFT + one-way slippage (zero double-counting).

### F. UI/UX & Product Finish Defects
12. **No Default Personal Trading Dashboard (`/dashboard`):** Default route `/` opened raw Market Overview instead of a unified personal trading dashboard with My Portfolio, Market Overview, Today's Opportunities, My Investments & Positions, **Large Live Interactive Chart**, Positions & Risk, and Notifications.
13. **Cluttered Developer Navigation & Obsolete Banners:** Sidebar had 28 technical developer links across 4 bloated groups; `/groww-connection` mixed Yahoo Demo Monitor visually with Groww Live status and still contained Free Plan text. Must reorganize into clean 5-group terminal navigation (`HOME`, `MARKETS`, `TRADING`, `RESEARCH`, `SYSTEM`) and verify interactive candlestick chart rendering visually across `JPL`, `RELIANCE`, `SIEMENS`, `SBIN`, and `TCS` at `1440px`, `820px`, and `390px`.
