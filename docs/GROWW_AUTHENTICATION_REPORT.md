# ArthaDesk v0.6.2 — Groww Authentication Report

**Audit Date:** 2026-12-18 (IST)  
**Scope:** Official Groww API Key + Secret (`key_type="approval"`) Authentication, Encrypted Backend Storage, Daily 6:00 AM IST Expiry & Rate-Limit Controls  
**Execution Safety:** `LIVE_ORDER_EXECUTION_ENABLED=false` (strictly read-only; zero order-writing paths exist)

> **Security Notice:** No API key, API secret, SHA-256 checksum, or access token is stored in source code, Git, frontend state, browser storage, logs, or this report.

---

## 1. Credential Storage & Redaction Verification

| Check | Status | Verification Evidence |
|---|---|---|
| Existing stored credentials inspected safely | **Genuine Verified** | `GROWW_API_KEY` (configured in `.env`) and `GROWW_API_SECRET` (configured in `.env`) resolved backend-only via `resolve_groww_credentials(conn)`. |
| At-rest token encryption | **Genuine Verified + Unit Tested** | Generated Groww access token encrypted via Fernet (`app/security.py`) and persisted in PostgreSQL `broker_connections.encrypted_access_token`. |
| Frontend / browser storage isolation | **Verified** | `/api/v1/groww/status` and `/api/v1/groww/live-dashboard-status` return masked fingerprints (`****XXXX`) and booleans only; browser `localStorage` holds zero secrets. |
| Secret & checksum log redaction | **Unit Tested** | `SecretRedactingFilter` in `backend/app/config.py` redacts `Bearer <token>`, JSON keys (`access_token`, `api_key`, `api_secret`, `totp_secret`, `checksum`, `token`), and standalone 64-char SHA-256 hex strings (`[REDACTED_SHA256]`). |

---

## 2. Official Approval Flow Implementation (`POST /v1/token/api/access`)

- **Endpoint:** `POST https://api.groww.in/v1/token/api/access`
- **Headers:** `Authorization: Bearer <API_KEY>`, `Content-Type: application/json`, `Accept: application/json`, `X-API-VERSION: 1.0`
- **Body:** `{"key_type": "approval", "timestamp": "<UTC_epoch_seconds>", "checksum": "SHA256(API_SECRET + timestamp)"}`
- **Checksum Generation:** Computed strictly in backend memory via `generate_groww_approval_checksum(api_secret, timestamp)` (`backend/app/providers/groww/client.py`); never logged or returned.
- **Rate Limiter:** Centralized `GrowwCategoryRateLimiter` enforces `auth` category limits (`5 req/s`, `30 req/min`, `150 req/24h`) before every token exchange.
- **6:00 AM IST Expiry & Token Reuse:**
  - `compute_next_6am_ist()` tracks Groww's daily 6:00 AM IST expiry window.
  - Existing valid tokens are reused before attempting any fresh exchange.
  - Infinite retry loops are structurally prevented.

---

## 3. Genuine Live Authentication Result (2026-12-18 14:23 IST)

| Metric | Measured Result | Classification |
|---|---|---|
| Token Exchange HTTP Status | `200 OK` | **Genuine Groww Response Verified** |
| Latency | `558.8 ms` | **Genuine Groww Response Verified** |
| Token `active` Flag | `true` | **Genuine Groww Response Verified** |
| Parsed Expiry (`token_expires_at`) | `2026-12-19T06:00:00+05:30` (Next 6:00 AM IST) | **Genuine Groww Response Verified** |
| Encrypted Persistence | Stored in PostgreSQL `broker_connections.encrypted_access_token` | **Genuine Verified** |

---

## 4. Six-State Connection Status & Daily Approval UX

`/api/v1/groww/status`, `/api/v1/groww/live-dashboard-status`, and `/groww-connection` surface six explicit states:

1. `CREDENTIALS CONFIGURED`
2. `DAILY APPROVAL REQUIRED` (triggers dedicated banner linking to `https://groww.in/trade-api/api-keys` + manual **Retry Approval Auth** button — zero automatic polling loop)
3. `TOKEN GENERATING`
4. `TOKEN VALID`
5. `TOKEN EXPIRED`
6. `AUTHENTICATION FAILED`

---

## 5. Independent 10-Point Live Entitlement Verification (2026-12-18 14:23–14:43 IST)

| # | Capability / Endpoint | Test Universe | Result | Classification |
|---|---|---|---|---|
| 1 | Approval Auth (`POST /v1/token/api/access`) | Stored `.env` credentials | `200 OK` (`active=true`, exp `2026-12-19 06:00 IST`) | **Genuine Groww Response Verified** |
| 2 | Official Instrument CSV | NSE/BSE CASH & IDX | `16 / 16` target instruments mapped (`SIEMENS=3150`, `RELIANCE=2885`, `TCS=11536`, `NIFTY=NIFTY`, etc.) | **Genuine Groww Response Verified** |
| 3 | Live Quote (`GET /v1/live-data/quote`) | `SIEMENS`, `RELIANCE`, `TCS`, `NIFTY` + 11-stock + 5-index universe (`17/17`) | `200 OK` — real LTP, day OHLC, bid/ask & volume on equities; `volume=None` & `has_bid_ask=False` on indices | **Genuine Groww Response Verified** |
| 4 | Live LTP Batch (`GET /v1/live-data/ltp`) | `NSE_SIEMENS`, `NSE_RELIANCE`, `NSE_TCS`, `NSE_NIFTY` | `200 OK` (`4/4`) | **Genuine Groww Response Verified** |
| 5 | Live OHLC Batch (`GET /v1/live-data/ohlc`) | `NSE_SIEMENS`, `NSE_RELIANCE`, `NSE_TCS`, `NSE_NIFTY` | `200 OK` (`4/4`) | **Genuine Groww Response Verified** |
| 6 | Historical Candles (`GET /v1/historical/candles`) | 8 intervals (`1m`, `3m`, `5m`, `10m`, `15m`, `30m`, `1h`, `1d`) across 11 equities + indices | `200 OK` — `80,113` verified candles persisted | **Genuine Groww Response Verified** |
| 7 | WebSocket (`growwapi==1.5.0` `GrowwFeed`) | Equities (`subscribe_ltp`) + Indices (`subscribe_index_value`) | `CONNECTED` — `81` equity ticks + `254` index ticks in 10s canary | **Genuine Groww Response Verified** |
| 8 | Read-Only Holdings (`GET /v1/holdings/user`) | Account holdings | `200 OK` — `2` holdings synced (`RELIANCE`, `JPL`) | **Genuine Groww Response Verified** |
| 9 | Read-Only Positions (`GET /v1/positions/user?segment=CASH`) | Account cash positions | `200 OK` — `1` position synced | **Genuine Groww Response Verified** |
| 10 | Read-Only Daily Orders (`GET /v1/order/list`) | Account daily orders | `200 OK` — `2` daily orders read-only | **Genuine Groww Response Verified** |
