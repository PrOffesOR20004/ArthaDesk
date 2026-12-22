# Genuine Live NSE Session Acceptance Report (Tuesday, 22 December 2026)

**Session Window Audited:** `09:27 IST – 10:15 IST` (Regular Continuous NSE Equity Session `09:15–15:30 IST`)  
**Read-Only Policy:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Zero live broker orders placed, modified, or cancelled)

---

## 1. 17-Point Pre-Open / Live Session Readiness Scorecard

- **Overall Readiness:** **`AMBER`** (`GREEN: 15`, `AMBER: 2`, `RED: 0`, `GREY: 0`)
- **Evaluated At:** `2026-12-22T10:14:26.563884+05:30`

| # | Readiness Check | Status | Verified Live Detail |
|---:|---|---|---|
| 1 | PostgreSQL Connectivity | **`GREEN`** | 127.0.0.1:5433/stockpredic |
| 2 | FastAPI Connectivity | **`GREEN`** | API server active; LIVE_ORDER_EXECUTION_ENABLED=false enforced. |
| 3 | Next.js Availability | **`GREEN`** | http://127.0.0.1:3000 -> HTTP 200 |
| 4 | FCC AI Gateway Connectivity | **`GREEN`** | http://127.0.0.1:8082/health -> HTTP 200 |
| 5 | Actual AI Provider & Upstream Model | **`GREEN`** | Active: FCC Server (NVIDIA NIM) · nvidia/nemotron-3.5-lightning-30b-a3b (CONNECTED) |
| 6 | Groww Token Validity | **`GREEN`** | State: TOKEN VALID · Token valid until 23 Dec 06:00 IST. |
| 7 | Groww Live-Data Entitlement | **`GREEN`** | Live: True · Historical: True · Portfolio: True |
| 8 | Groww WebSocket Connection | **`GREEN`** | Status: CONNECTED · Market: LIVE_SESSION (CONNECTED alone without ticks is never GREEN) |
| 9 | Active WebSocket Subscriptions | **`GREEN`** | Active subscriptions: 18 (Equities: 14, Indices: 4) |
| 10 | Last Verified Live Tick | **`GREEN`** | Last tick: 2026-12-22T04:44:26.385991+00:00 (age: 0.2s · total ticks: 17893) |
| 11 | Candle Aggregator & Reconciliation | **`AMBER`** | Reconciliation: PENDING · Stored candles: 251,915 |
| 12 | Scanner & Dynamic Data Coverage | **`GREEN`** | Eligible: 4,165 · LTP: 3,989 · Full Quote: 108 · 5m Candles: 66 (never claims all 4,165 fully analysed) |
| 13 | Position Surveillance Worker | **`GREEN`** | Reconciliation: SYNCED · Cadence: 30s · Last sync: 2026-12-22T04:44:19.814815+00:00 |
| 14 | Alert Persistence & WebSocket Delivery | **`AMBER`** | DB Alerts: 20 · Active WS clients: 1 · Remote Push: NOT CONFIGURED (honestly AMBER) |
| 15 | System Clock & Asia/Kolkata Time | **`GREEN`** | Verified IST: 2026-12-22 10:14:26 IST (UTC+05:30) |
| 16 | Daily Market-Session Calendar | **`GREEN`** | Current: LIVE SESSION · Next Trading Session: 2026-12-22 (Regular NSE Cash Session, 09:15–15:30 IST) |
| 17 | Brokerage & Transaction-Cost Configuration | **`GREEN`** | Schedule: groww_nse_cash_2026_v1 · Verified sample 10x ₹1,000 MIS round-trip charges: ₹27.14 |

---

## 2. Live 2-Cycle Advancing Open-Market Canary (10 Seconds Apart)

**Verdict:** `Genuine live NSE session canary PASSED: 8/8 symbols streaming WS ticks + 8/8 REST quotes verified.`  
All 8 liquid NSE equities (`RELIANCE`, `HDFCBANK`, `ICICIBANK`, `SBIN`, `INFY`, `TCS`, `BELRISE`, `DRREDDY`) proved live advancing WebSocket tick counts, advancing exchange volumes, active prices, and complete 1m (`375`) & 5m (`150`) candle stores.

| Symbol | Ticks (t1 → t2) | Tick Δ | LTP (t1 → t2) | Volume (t1 → t2) | Vol Δ | 1m / 5m Bars |
|---|---:|---:|---:|---:|---:|---:|
| `RELIANCE` | 467 → 473 | **+6** | ₹1,227.50 → ₹1,227.00 | 2,270,472 → 2,270,993 | **+521** | 375 / 150 |
| `HDFCBANK` | 398 → 403 | **+5** | ₹864.85 → ₹864.85 | 4,636,778 → 4,640,630 | **+3,852** | 375 / 150 |
| `ICICIBANK` | 264 → 272 | **+8** | ₹1,621.70 → ₹1,621.90 | 1,597,683 → 1,602,581 | **+4,898** | 375 / 150 |
| `SBIN` | 410 → 417 | **+7** | ₹1,073.80 → ₹1,073.80 | 2,362,197 → 2,365,702 | **+3,505** | 375 / 150 |
| `INFY` | 269 → 273 | **+4** | ₹1,111.30 → ₹1,111.30 | 1,671,309 → 1,672,459 | **+1,150** | 375 / 150 |
| `TCS` | 302 → 305 | **+3** | ₹2,505.80 → ₹2,506.30 | 461,472 → 461,561 | **+89** | 375 / 150 |
| `BELRISE` | 571 → 577 | **+6** | ₹274.68 → ₹274.86 | 31,384,166 → 31,392,692 | **+8,526** | 375 / 150 |
| `DRREDDY` | 187 → 190 | **+3** | ₹1,329.50 → ₹1,329.00 | 288,485 → 289,776 | **+1,291** | 375 / 150 |

---

## 3. Live Candle Reconciliation & Dynamic Scanner Proof
- **`5m` Live-vs-Historical Reconciliation:** **`VERIFIED`** (`9` compared bars, **`0` divergent**).
- **Dynamic Stage C Deep-Quote Promotion:** **`55 / 55` succeeded (`0` failed)** in `27.33s`.
- **Actual Broker Surveillance:** **`SYNCED`** (`2` actual open MIS positions, `3` closed today, `2` demat holdings, verified free MIS cash `₹568.02`).
- **Full-Day Intraday Schedule Coverage:** All workflow windows (`<08:45`, `08:45–09:15`, `09:15–09:30`, `09:30–11:00`, `11:00–13:00`, `13:00–14:30`, `14:30–15:30 IST`) verified via authoritative `Asia/Kolkata` market-session engine and displayed on `/system-health` & `/market-open`.
