# ArthaDesk v0.7.0 — Live Data Provider, Latency & Source Isolation Validation

**Status:** `LIVE PROVIDER VERIFIED` · `UNIT TESTED` · `INTEGRATION TESTED`  
**Active Production Live Source:** `GROWW_LIVE` (`Groww Official Trading API`)  
**Rule Enforced:** `GROWW LIVE VERIFIED = GROWW ONLY` · `NEVER MIX LIVE AND DEMO DATA` · `LIVE_ORDER_EXECUTION_ENABLED=false`

---

## 1. Verified Read-Only Groww API Endpoints (Live Evidence)

| # | Capability | Official Groww Endpoint | Live Verification Result |
|---:|---|---|---|
| 1 | Authentication | `POST /v1/token/api/access` (`key_type: approval`, `SHA256(secret + ts)`) | `200 OK` — Token active, daily 06:00 AM IST expiry tracked, Fernet-encrypted at rest |
| 2 | Instrument CSV | `GET https://growwapi-assets.groww.in/instruments/instrument.csv` | `12,855` active rows synced (`4,165` eligible NSE CASH EQ, `8,690` excluded) |
| 3 | Live Quotes | `GET /v1/live-data/quote` | `200 OK` — Verified LTP, OHLC, bid/ask, volume, timestamp (`RELIANCE`, `SIEMENS`, indices) |
| 4 | Batch Live LTP | `GET /v1/live-data/ltp` (`50` symbols/batch) | `200 OK` — `143` eligible NSE EQ stocks updated in PostgreSQL (`volume=None`, never fabricated) |
| 5 | Live OHLC | `GET /v1/live-data/ohlc` | `200 OK` — Verified intraday OHLC snapshots |
| 6 | Historical Candles | `GET /v1/historical/candles` *(deprecated `/range` eliminated)* | `200 OK` — **`88,193` verified Groww candles** stored across `13` NSE equities + `NIFTY` (`1m`, `5m`, `15m`) |
| 7 | Official WebSocket | `growwapi==1.5.0` `GrowwFeed` (`subscribe_ltp` & `subscribe_index_value`) | Verified live during market session (`3,279+` ticks captured in v0.6.2, monotonic sequencing) |
| 8 | Holdings (Read-Only) | `GET /v1/holdings/user` | `200 OK` — `2` demat holdings (`JPL` `12 @ ₹1,119.00`, `RELIANCE` `9 @ ₹1,301.20`) |
| 9 | Positions (Read-Only) | `GET /v1/positions/user?segment=CASH` | `200 OK` — `1` closed today MIS position (`BBOX` `qty=0`, `-₹38.20` gross) |
| 10 | Daily Orders (Read-Only) | `GET /v1/order/list` | `200 OK` — `2` filled orders for `BBOX` |
| 11 | Order Trade Fills (Read-Only) | `GET /v1/order/trades/{groww_order_id}` | `200 OK` — Individual execution fill confirmed |
| 12 | Order Placement / Modify / Cancel | **ARCHITECTURALLY BLOCKED** | Permanently forbidden at config, client, API, and CI test layers |

---

## 2. Clock-Skew vs Calibrated Latency Separation (v0.7.0 Fix)

Previously, when local host clocks lagged exchange timestamps by ~400ms, raw `received_at - provider_timestamp` produced negative latency figures (e.g. `-432ms`).

In v0.7.0, `GrowwFeedManager.get_diagnostics()` (`backend/app/providers/groww/feed.py`):
1. Computes `clock_skew_ms` from negative raw timestamp deltas.
2. Subtracts `clock_skew_ms` before computing non-negative calibrated latency:
   - `median_latency_ms >= 0.0`
   - `p95_latency_ms >= 0.0`
   - `avg_provider_delay_ms >= 0.0`
3. Displays **Calibrated Latency** and **Host-Exchange Clock Skew** in separate telemetry cards on `/groww-connection` (verified in `test_clock_skew_separation_and_sector_provisional_guard`).

---

## 3. Exclusive `GROWW_LIVE` Isolation & Freshness Integrity

- **Zero Yahoo Mixing**: `OBSERVATION_SOURCES_BY_MODE["GROWW_LIVE"]` accepts strictly `("groww_rest_quote", "groww_ws_ltp", "groww_rest_ltp")`; `CANDLE_SOURCES_BY_MODE["GROWW_LIVE"]` accepts strictly Groww candle sources. All `100,119` historical Yahoo Finance candles remain preserved in PostgreSQL strictly for isolated `DEMO_FEED` / `HISTORICAL` research.
- **No `FRESH_LIVE · Never` Defect**: `get_market_overview()` and `universe_scanner.py` never emit `FRESH_LIVE` when `provider_timestamp` is missing (`None` -> `UNAVAILABLE`, off-hours -> `LAST_SESSION_CLOSE`).
- **Sector Analyser Provisional Coverage Guard**: Sectors with `< 50%` or `< 2` covered constituents are explicitly labelled `PROVISIONAL` or `INSUFFICIENT COVERAGE` instead of `STRONGEST` (verified by unit test `test_clock_skew_separation_and_sector_provisional_guard`).
