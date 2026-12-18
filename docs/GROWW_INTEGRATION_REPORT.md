# Groww Read-Only Integration Report (`docs/GROWW_INTEGRATION_REPORT.md`)

**Updated:** 2026-12-18 (IST)  
**Broker Execution Policy:** `LIVE_ORDER_EXECUTION_ENABLED=false` (strictly read-only; architectural HTTP barrier + CI test enforced)

## 1. Current Verified Official Groww API Endpoints Integrated

| Logical Operation | Official Method & Path | Category Rate Limit | Implementation | Live Account Status (Free Plan) |
| :--- | :--- | :---: | :--- | :---: |
| Daily Access Token Exchange | `POST /v1/token/api/access` (`approval`, `totp`, `access_token`) | `5/s`, `30/m`, `150/24h` | `GrowwAPIClient.exchange_for_access_token()` | **LIVE VERIFIED** (expires `06:00 AM IST`) |
| Instrument Master CSV | `GET https://growwapi-assets.groww.in/instruments/instrument.csv` | Static CDN | `parse_and_sync_groww_instruments_csv()` (version date + SHA-256 + NSE EQ cash filter) | **LIVE VERIFIED** (`155,715` scanned -> `12,853` NSE/BSE CASH) |
| Read-Only Holdings | `GET /v1/holdings/user` | `20/s`, `500/m` | `GrowwAPIClient.get_holdings()` | **LIVE VERIFIED** (`2` holdings: `JPL`, `RELIANCE`) |
| Read-Only Positions | `GET /v1/positions/user?segment=CASH` | `20/s`, `500/m` | `GrowwAPIClient.get_positions()` | **LIVE VERIFIED** (`0` positions) |
| Read-Only Order & Trade Lists | `GET /v1/order/list`, `GET /v1/order/trades/{order_id}` | `20/s`, `500/m` | `get_order_list()`, `get_order_trades()`, `GET /api/v1/groww/orders-readonly` | **IMPLEMENTED / AWAITING PAID OR LIVE DAY ORDERS** |
| Live Quote / LTP / OHLC | `GET /v1/live-data/quote`, `/ltp`, `/ohlc` | `10/s`, `300/m` | `get_quote()`, `get_ltp_batch()` (50/call), `get_ohlc_batch()` | **BLOCKED BY GROWW FREE PLAN (`HTTP 403`)** |
| **Current Historical Candles** | **`GET /v1/historical/candles`** (`exchange`, `segment`, `groww_symbol`, `start_time`, `end_time`, `candle_interval`) | `10/s`, `300/m` | `get_historical_candles()` with exact `30d` (`1m-5m`), `90d` (`10m-30m`), `180d` (`1h-1mo`) chunking & dedup | **UNIT TESTED / BLOCKED BY FREE PLAN (`HTTP 403`)** |
| Live WebSocket LTP Feed | `growwapi.GrowwFeed` (max `1,000` subs) | `1,000` concurrent | `GrowwFeedManager` (heartbeat, dedup, out-of-order, `IDLE_NO_TRADE` vs `DISCONNECTED`) | **UNIT TESTED / BLOCKED BY FREE PLAN** |
| Order Placement / Modify / Cancel | **HARD-BLOCKED ARCHITECTURALLY** | Prohibited | `_assert_read_only_http_request()` + `LiveExecutionProhibitedError` + CI test | **PERMANENTLY DISABLED** |

## 2. Architectural Read-Only Enforcement
- `GrowwAPIClient._assert_read_only_http_request()` validates EVERY request against `PERMITTED_READ_ONLY_GET_PREFIXES` and `FORBIDDEN_ORDER_WRITE_PATTERNS` BEFORE any `httpx` client call is created.
- `Settings(live_order_execution_enabled=True)` raises `ValueError`.
- CI test `test_ci_read_only_broker_enforcement_and_no_order_write_paths` fails if any order-writing route or method is introduced.
- Credentials remain strictly backend-only (Fernet-encrypted in PostgreSQL or `.env`), never stored in `localStorage`, never printed in logs or API responses (`SecretRedactingFilter`), and status banners explicitly show `TOKEN VALID` vs `TOKEN EXPIRED / INVALID`.

## 3. Centralized Category Rate Limiter
`GrowwCategoryRateLimiter` (`backend/app/providers/groww/client.py`) enforces Groww's category-level limits across all modules (`auth: 5/s, 30/m, 150/24h`, `live_data: 10/s, 300/m`, `non_trading: 20/s, 500/m`), tracks `throttled_waits`, respects `Retry-After` on HTTP `429`, and never retries `401`/`403` authentication failures indefinitely.

## 4. Tests Requiring Paid Entitlement / Fresh User Token (Explicitly Documented as Blocked)
- Live `GET /v1/historical/candles` response payload verification against Groww production (`HTTP 403` on current Free Plan; verified via unit tests against documented schema).
- Live `GET /v1/live-data/quote`, `/ltp`, `/ohlc` and `GrowwFeed` WebSocket tick continuity (`HTTP 403` on Free Plan).
- Live `GET /v1/order/list` & `GET /v1/order/trades/{id}` verification on a session with manually executed Groww orders.
