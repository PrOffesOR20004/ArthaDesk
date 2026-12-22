# Groww Official API & Genuine Live Market Data Verification

**Verified:** 2026-12-22 10:18:21 IST (Live NSE Cash Session — `09:15–15:30 IST`)  
**Safety Barrier:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Strictly Read-Only Broker Integration; zero order-write endpoints exposed or callable)

---

## 1. Authentication, Token & Entitlement Verification

| Capability | Verified Status | Evidence |
|---|---|---|
| Credential Storage | **GREEN** | Backend-only Fernet-encrypted store; zero secrets returned to frontend or logged |
| Auth Mode | **GREEN** | Official Groww API Key + Daily Approval (`POST https://api.groww.in/v1/token/api/access`) |
| Token State | **GREEN** | `TOKEN VALID` (active; expires `2026-12-23 06:00 IST`) |
| Live Quote / LTP Entitlement | **GREEN** | `live_data_entitled=True`; HTTP 200 live quotes & indices (`groww_rest_quote`) |
| Historical Candle Entitlement | **GREEN** | `historical_entitled=True`; `1m` & `5m` candles retrieved for 49+ symbols today |
| Portfolio / Holdings / Positions / Orders | **GREEN** | HTTP 200 on `/v1/holdings/user`, `/v1/positions/user?segment=CASH`, `/v1/order/list?segment=CASH` |
| Margins API (Read-Only) | **GREEN** | HTTP 200 `/v1/margins/detail/user`: Clear Cash `₹1488.8`, Net Margin Used `₹920.78`, Free MIS Cash `₹568.02`, Free CNC Cash `₹568.02` |
| WebSocket Feed (`GrowwFeed`) | **GREEN** | `CONNECTED`, `18` active subscriptions (`14` Equities + `4` Indices), `13,895+` cumulative live ticks, `age < 1s` |
| Live Order Placement / Modify / Cancel | **BLOCKED (PERMANENT)** | Permanently blocked at config, client, API, AI tool, and CI test layers |

---

## 2. Genuine 2-Cycle Live NSE Session Canary (10-Second Advancing Window)

**Verdict:** `Genuine live NSE session canary PASSED: 8/8 symbols streaming WS ticks + 8/8 REST quotes verified.`  
**Summary:** `{"symbols_tested": 8, "rest_quotes_ok": 8, "verified_volume_ok": 8, "candles_5m_ok": 8, "candles_1m_ok": 8, "ws_ticks_flowing": 8}`

| Symbol | WS Ticks (t1 → t2, Δ) | Live LTP (t1 → t2) | Verified Exchange Volume (t1 → t2, Δ) | 1m Bars | 5m Bars | Session VWAP |
|---|---:|---:|---:|---:|---:|---:|
| `RELIANCE` | 467 → 473 (**+6**) | ₹1,227.50 → ₹1,227.00 | 2,270,472 → 2,270,993 (**+521**) | 375 | 150 | ₹UNAVAILABLE |
| `HDFCBANK` | 398 → 403 (**+5**) | ₹864.85 → ₹864.85 | 4,636,778 → 4,640,630 (**+3,852**) | 375 | 150 | ₹UNAVAILABLE |
| `ICICIBANK` | 264 → 272 (**+8**) | ₹1,621.70 → ₹1,621.90 | 1,597,683 → 1,602,581 (**+4,898**) | 375 | 150 | ₹UNAVAILABLE |
| `SBIN` | 410 → 417 (**+7**) | ₹1,073.80 → ₹1,073.80 | 2,362,197 → 2,365,702 (**+3,505**) | 375 | 150 | ₹UNAVAILABLE |
| `INFY` | 269 → 273 (**+4**) | ₹1,111.30 → ₹1,111.30 | 1,671,309 → 1,672,459 (**+1,150**) | 375 | 150 | ₹UNAVAILABLE |
| `TCS` | 302 → 305 (**+3**) | ₹2,505.80 → ₹2,506.30 | 461,472 → 461,561 (**+89**) | 375 | 150 | ₹UNAVAILABLE |
| `BELRISE` | 571 → 577 (**+6**) | ₹274.68 → ₹274.86 | 31,384,166 → 31,392,692 (**+8,526**) | 375 | 150 | ₹UNAVAILABLE |
| `DRREDDY` | 187 → 190 (**+3**) | ₹1,329.50 → ₹1,329.00 | 288,485 → 289,776 (**+1,291**) | 375 | 150 | ₹UNAVAILABLE |

> **Zero Volume Fabrication Rule Verified:** Every volume figure above is sourced exclusively from Groww REST quote / historical OHLCV exchange volume — never inferred from WebSocket LTP tick counts.

---

## 3. Data Provenance & Domain Isolation

- **Live Groww vs Historical vs Demo vs Paper:** Strict source separation verified (`exclusive_groww_live=true`, zero silent Yahoo Finance fallback).
- **Brokerage & Statutory Charges:** Verified schedule `groww_nse_cash_2026_v1` — sample `10 × ₹1,000` MIS round-trip charges = **`₹27.14`** (brokerage + STT + NSE txn + SEBI + GST + stamp duty).
