# DATA SOURCE REGISTER

**Last Verified:** 2026-12-18 (IST — ArthaDesk v0.7.1)  
**Primary Policy:** Authentic, authorized data only. Never fabricate prices, volume, signals, predictions, or portfolio data. Never purchase paid subscriptions without user verification and approval. `GROWW LIVE VERIFIED = GROWW ONLY` (zero Yahoo fallback).

---

## 1. Primary Provider — Official Groww Trading API

| Attribute | Verified Detail | Verification Status |
|---|---|---|
| **Provider** | Groww (Official Trading API & `growwapi` Python SDK) | Verified via official docs (`groww.in/trade-api/docs`) |
| **Base URL** | `https://api.groww.in` | Verified |
| **Required Headers** | `Accept: application/json`, `Authorization: Bearer {ACCESS_TOKEN}`, `X-API-VERSION: 1.0` | Verified |
| **Subscription Plan (Lowest Suitable)** | Groww Trading API Monthly Plan | Verified via official Groww portal |
| **Verified Price & Taxes** | **₹499 / month + 18% GST** (approx. ₹588.82/month total); annual option ~₹4,999–₹6,000 + GST depending on current Groww portal offer | Verified (requires user re-check at checkout before approval) |
| **Billing / Renewal** | Auto-deducted from Groww account balance if auto-renew is enabled; cancellable from Groww API settings | Verified |
| **What It Includes** | Live Data APIs (LTP, OHLC, Quote), WebSocket `GrowwFeed`, Historical Candles, Portfolio (Holdings & Positions), Margin APIs, Orders API (Order endpoints **strictly disabled** in this application) | Verified |
| **What It Does NOT Provide** | Commercial redistribution rights; tick-by-tick full exchange trade tape via LTP stream; operator/retailer participant identity tags; guaranteed multi-year 1-minute history (intraday candles capped around 3 months) | Verified |
| **Authentication & Token Expiry** | Bearer Access Token (`POST /v1/token/api/access` via API Key + TOTP/approval, or manual Access Token from Groww Profile → Settings → Trading APIs). **Expires daily at 6:00 AM IST.** | Verified |
| **Auth Rate Limit** | 150 requests / 24h on `/v1/token/api/access`; 5 req/s, 30 req/min | Verified |
| **Live Data Rate Limit** | ~10 requests/sec, 300 requests/min (subject to current Groww account bucket) | Verified |
| **Subscription URL** | `https://groww.in/trade-api` and `https://groww.in/trade-api/api-keys` | Verified |

---

## 2. Official Groww Endpoints Used (Read-Only Scope)

| Logical Function | Endpoint / Method | Key Fields | Limits & Semantics | Usage Status |
|---|---|---|---|---|
| **Instrument Master** | `GET https://growwapi-assets.groww.in/instruments/instrument.csv` | `exchange`, `segment`, `trading_symbol`, `groww_symbol`, `exchange_token`, `name`, `isin`, `tick_size`, `lot_size` | Public static CSV updated daily by Groww; `12,855` active rows partitioned into **`4,165` eligible active NSE `CASH` `EQ`** (`8,690` excluded transparently) + ISIN-verified `JPL`/`JIOFIN`/`BBOX` | **Live Verified (`4,165` NSE EQ, 2026-12-18)** |
| **Live Full Quote** | `GET /v1/live-data/quote` (`exchange`, `segment`, `trading_symbol`) | `last_price`, `ohlc`, `volume`, `average_price`, `day_change`, `day_change_perc`, `depth` (bid/ask), `upper_circuit_limit`, `lower_circuit_limit`, `last_trade_time` | Single-instrument rich snapshot; timestamp & exchange volume verified on ingest (indices return `volume=None`, `has_bid_ask=False`) | **Live Verified (`56 / 56` Tier 1+2 equities, 2026-12-18)** |
| **Live LTP Batch** | `GET /v1/live-data/ltp` (`segment`, `exchange_symbols`) | Last Traded Price map keyed by `EXCHANGE_SYMBOL` | Up to **50 instruments** per batch request; automated 84-batch rolling pass covered **`3,988 / 4,165` (`95.75%`)** in `98.43s`; strictly keeps `volume=None` | **Live Verified (`3,988 / 4,165` NSE EQ, 2026-12-18)** |
| **Live OHLC Batch** | `GET /v1/live-data/ohlc` (`segment`, `exchange_symbols`) | Day Open, High, Low, Close | Does **not** supply volume | **Live Verified (`4/4`, 2026-12-18)** |
| **Order Trade Fills (Read-Only)** | `GET /v1/order/trades/{groww_order_id}` | Execution price, traded quantity, exchange timestamp | Read-only individual order trade fills (`BBOX` `BUY 2 @ ₹1,130.00`, `SELL 2 @ ₹1,110.90`) | **Live Verified (`200 OK`, 2026-12-18)** |
| **Historical Candles** | `GET /v1/historical/candles` | `timestamp`, `open`, `high`, `low`, `close`, `volume` | Official current endpoint (`30d`/`90d`/`180d` chunked); **`106,130` verified Groww candles** persisted across **`25`** NSE equities + indices | **Live Verified (`106,130` bars, 2026-12-18)** |
| **Live WebSocket Feed** | `growwapi==1.5.0` `GrowwFeed` (`subscribe_ltp`, `subscribe_index_value`) | Real-time LTP (`ltp`, `tsInMillis`) & Index (`value`, `tsInMillis`) keyed by `exchange_token` | Up to **1,000 instruments** simultaneously. **Critical (Live Verified):** `subscribe_ltp` emits `volume=0.0` placeholder; volume is strictly kept `volume_available=False` and sourced only from REST quote / historical candles. | **Live Verified (`3,542+` live ticks, 2026-12-18)** |
| **Historical Candles** | `GET /v1/historical/candles` (`exchange`, `segment`, `groww_symbol`, `start_time`, `end_time`, `candle_interval`) | Timestamp, Open, High, Low, Close, Volume, optional OI | Supported intervals: `1minute`..`5minute` (`30d`/req); `10minute`..`30minute` (`90d`/req); `1hour`..`1month` (`180d`/req). Filters `<09:15 IST` pre-open rows, flags forming bars `is_complete=False`, rejects null-open historical daily equity rows without fabrication. | **Live Verified (`80,113` bars persisted, 2026-12-18)** |
| **User Holdings (Read-Only)** | `GET /v1/holdings/user` | `trading_symbol`, `isin`, `quantity`, `average_price`, `t1_quantity`, `pledge_quantity` | Demat delivery holdings only; read-only | **Live Verified (`2` holdings synced, 2026-12-18)** |
| **User Positions (Read-Only)** | `GET /v1/positions/user?segment=CASH` | `trading_symbol`, `quantity`, `net_price`, `credit_quantity`, `debit_quantity`, `realised_pnl` | Intraday / net day positions; read-only | **Live Verified (`1` position synced, 2026-12-18)** |
| **Daily Order & Trade Lists (Read-Only)** | `GET /v1/order/list`, `GET /v1/order/trades/{order_id}` | Order status, fills, quantities, prices | Read-only audit of manually executed Groww orders (`20 req/s`, `500 req/min` non-trading category) | **Live Verified (`2` daily orders read-only, 2026-12-18)** |
| **Order Placement / Modify / Cancel** | **EXPLICITLY PROHIBITED** | None | Hard-blocked architecturally in `_assert_read_only_http_request()` + `LIVE_ORDER_EXECUTION_ENABLED=false` + CI guardrail test | Permanently prohibited |

---

## 3. Verified Indian Equity Statutory & Brokerage Cost Model (Groww — NSE Cash)

Used transparently in Trade Plans, Paper Trading Simulator, and Backtesting Lab (all configurable in Settings with effective-date stamping):

| Fee Component | Equity Intraday (NSE) | Equity Delivery (NSE) | Applicability |
|---|---|---|---|
| **Groww Brokerage** | `min(₹20, max(₹5, 0.1% of order value))` per executed order | `min(₹20, max(₹5, 0.1% of order value))` per executed order | Buy & Sell legs |
| **STT (Securities Transaction Tax)** | `0.025%` | `0.1%` | Intraday: Sell only; Delivery: Buy & Sell |
| **NSE Exchange Transaction Charge** | `0.00297%` | `0.00297%` | Buy & Sell legs |
| **SEBI Turnover Fee** | `0.0001%` (₹10 / Cr) | `0.0001%` (₹10 / Cr) | Buy & Sell legs |
| **Stamp Duty** | `0.003%` | `0.015%` | Buy leg only |
| **GST** | `18%` | `18%` | Applied on (Brokerage + NSE Txn + SEBI Fee) |
| **DP Charges (Groww + CDSL)** | `₹0` | `₹20 + 18% GST` (+ ~₹3.50 depository) per scrip/day on sell (waived if debit < ₹100) | Delivery Sell only |

*Effective Date Reference:* Verified against Groww brokerage & charges schedule (2025/2026). Rates are configurable in `UserSettings` so future regulatory updates do not require code edits.

---

## 4. External Demo Market Data Provider Evaluation & Selection (Free-Plan Evaluation)

Evaluated legitimate free/free-tier Indian market-data candidates for private development/demo use while on the Groww Free API plan:

| Candidate | NSE & BSE Support | Timeliness | Intervals Supported | Volume | Free Quota / Auth | Commercial / ToS Notes | Selection Outcome |
|---|---|---|---|---|---|---|---|
| **Yahoo Finance Chart API v8 (`query1.finance.yahoo.com/v8/finance/chart`)** | Yes: NSE (`.NS`), BSE (`.BO`), and all 5 Indian indices (`^NSEI`, `^NSEBANK`, `^BSESN`, `^CNXFIN`, `^NSEMDCP50`) | **Delayed ~15 minutes** during NSE/BSE market hours | `1m` (~5–7d), `5m` (60d), `15m` (60d), `1d` (multi-year) | Supplied per bar (note: `09:15 IST` NSE opening 5m bar occasionally reports `0` volume; `15:30 IST` emits synthetic zero-vol close bar, filtered on ingest) | No API key required; undocumented IP-based rate limits (polite 0.12–0.15s pacing + PostgreSQL caching + HTTP 429 handling) | Personal research, prototyping & non-commercial evaluation only; not for live trading or redistribution | **SELECTED as `DemoMarketDataProvider` (`DEMO_FEED`, strictly labelled `DEMO` + `DELAYED`, live actionable signals blocked)** |
| **Twelve Data (Free Basic)** | NSE supported structurally, but real-time/intraday NSE feeds often restricted on Basic tier | Delayed / EOD on free tier | `1min`–`1day` (subject to exchange tier) | Partial | 800 req/day, 8 credits/min; API key required | Commercial upgrade needed for live NSE | Not selected (requires API key & free NSE intraday restrictions) |
| **Alpha Vantage (Free)** | Global including `.NS` | Delayed / EOD | `1min`–`1day` | Supplied | **25 req/day**, 5 req/min; API key required | Free tier too restrictive for 10+ stock multi-interval watchlists | Not selected (25 req/day ceiling too low) |
| **Finnhub (Free)** | Primarily US markets; NSE intraday candles restricted on free tier | US real-time; NSE restricted | Limited for India | Limited for India | 60 req/min; API key required | Free tier lacks reliable NSE intraday candles | Not selected (insufficient NSE intraday coverage) |

### Verified `DemoMarketDataProvider` (`Yahoo Finance`) Live Integration Results (2026-12-16 IST)
- **Representative 10-Stock NSE Watchlist Tested:** `RELIANCE`, `TCS`, `HDFCBANK`, `INFY`, `ICICIBANK`, `SBIN`, `ITC`, `BHARTIARTL`, `LT`, `AXISBANK` (`10/10` HTTP `200`, `375` valid `5m` bars each, `0` invalid OHLC bars, `0` gaps, exact `Asia/Kolkata` timezone).
- **BSE Equity Verified:** `RELIANCE.BO` (`HTTP 200`, `376` raw `5m` bars).
- **All 5 Benchmark Indices Verified:** `NIFTY` (`^NSEI`), `BANKNIFTY` (`^NSEBANK`), `FINNIFTY` (`^CNXFIN`), `MIDCPNIFTY` (`^NSEMDCP50`), `SENSEX` (`^BSESN`).
- **Intervals Verified:** `1m` (`RELIANCE`: `1,875` valid bars), `5m` (`375` valid bars × 15 symbols), `15m` (`525` bars × 15 symbols), `1d` (`62` bars × 15 symbols) — `16,242` total demo candles stored in PostgreSQL under `source="yahoo_finance_demo_candle"`, `data_classification="DELAYED"`, strictly isolated from Groww records.
- **Continuous Polling Architecture (`DemoFeedPoller`):** Single-loop market-session-aware background scheduler (`30s` / `60s` default / `120s`, ON/OFF toggle) with non-overlapping lock, `Asia/Kolkata` NSE/BSE holiday/session calendar (`MARKET_CLOSED` pause outside hours), exponential backoff + `Retry-After` on HTTP `429`, strict NEW vs UNCHANGED comparison on `(provider_timestamp, ltp, volume)`, and internal WebSocket `DEMO_FEED_UPDATE` broadcasts. No legitimate free zero-key NSE WebSocket tick feed exists; architecture remains cleanly extensible to any future licensed NSE/Groww WebSocket feed.
- **Independent Tradebook CSV Provenance (`IMPORTED_TRADEBOOK_CSV`):** Because Groww read-only API exposes Holdings & Positions only (not historical tradebook executions), optional user-uploaded broker tradebook CSVs (`BUY`, `SELL`, `BONUS`, `SPLIT`) are validated, deduplicated, accounted using FIFO, reconciled against Groww holdings, and stored strictly separate from Groww API records.
- **v0.6.0 Verified 60-Day Quantitative Lab & ML Training Dataset (`2026-12-18 IST`):** Audited via `backend/app/providers/verifier.py` (`ProviderVerifier`) and ingested via `backend/app/providers/demo/lab_ingest.py` across 11 NSE equities (`SIEMENS`, `RELIANCE`, `TCS`, `HDFCBANK`, `INFY`, `SBIN`, `ICICIBANK`, `BHARTIARTL`, `LT`, `AXISBANK`, `ITC`) + `^NSEI` (`NIFTY`): **`93,032` raw genuine candles verified (`100,119` total rows in PostgreSQL `ohlcv_candles`: `5m=56,610`, `15m=19,900`, `1m=20,460`, `1d=3,149`; `0` invalid OHLC bars, `0` duplicate bars)**. Intra-session missing intervals (`45–52` 5m gaps/60d) and occasional zero-volume bars (`~62–71`/60d) are explicitly logged and retained without fabrication.
- **Explicitly Unavailable External Pre-Market Sources (Honesty Policy):** NSE `09:00–09:15` call-auction IEP/IEQ order book, India VIX, GIFT NIFTY, overnight global market feeds, and exchange corporate announcement feeds are **not** sourced from unofficial scrapers and are explicitly flagged `UNAVAILABLE` across `/pre-market` until an authorised data provider is connected.

---

## 5. Secondary / Research Data Sources & Unverified Proxies

| Source | Purpose | Licensing / Policy | Status |
|---|---|---|---|
| **NSE Official Index Constituents (Curated Mapping)** | NIFTY 50 / Sector constituent mapping (Banking, IT, Auto, Pharma, FMCG, Metals, Energy, Realty, Financial Services, Infra) | Static documented constituent list with explicit `source_date` metadata; marked clearly when partial | Documented & versioned |
| **StockMojo Intraday Booster** | UX & workflow inspiration only (sector rotation bar cards, drill-down, sentiment gauge) | **No scraping, no unofficial API access.** Reimplemented purely from authorized Groww data | Design inspiration only |
| **Operators vs Retailers Indicator** | User-referenced concept | **METHODOLOGY UNVERIFIED.** Ordinary OHLCV cannot identify actual exchange participants (operators/FIIs/retailers). Implemented strictly as an isolated research proxy labelled `CUSTOM MARKET-PARTICIPATION PROXY — METHODOLOGY UNVERIFIED`, excluded from live scoring & signals | Isolated experimental placeholder |
| **TradingView Lightweight Charts v5** | Interactive financial candlestick + volume charting | **Apache License 2.0** (requires TradingView attribution notice) | Approved & installed |
