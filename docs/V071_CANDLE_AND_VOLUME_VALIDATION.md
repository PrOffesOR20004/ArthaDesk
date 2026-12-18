# ArthaDesk v0.7.1 — Canonical Candle & Volume Integrity Validation

- **Timestamp (IST):** `2026-12-18 19:10 IST`
- **Software Version:** `ArthaDesk v0.7.1`
- **Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent, Architectural & CI Enforced — Read-Only Groww Integration)
- **Instrument Snapshot Hash:** `b63975053b588953`
- **Verification Command:** `expand_groww_candle_coverage + GET /api/v1/market/canonical-candles/{JPL,RELIANCE,SIEMENS,TCS}`
- **Approval / Evidence Status:** `LIVE PROVIDER VERIFIED` · `UNIT TESTED` · `INTEGRATION TESTED` · `BROWSER VERIFIED`

---

## 1. Expanded PostgreSQL Verified Candle Store

- **Groww Official Historical (`groww_historical_candles`):** **`106,130`** verified candles across **`25` NSE equities + indices** (`+17,937` new candles ingested cleanly in Phase C with `0` errors).
- **Yahoo Finance Research Archive (`yahoo_finance_demo_candle`):** **`100,119`** candles preserved strictly untouched & isolated.

## 2. Phase C Incremental Groww Candle Expansion Log (`+12` NIFTY 50 Leaders)

| Symbol | New Candles Inserted | Intervals | Source | Error |
|---|---:|---|---|---|
| `APOLLOHOSP` | `1,495` | `5m, 15m` | `groww_historical_candles` | `NONE` |
| `CIPLA` | `1,495` | `5m, 15m` | `groww_historical_candles` | `NONE` |
| `DRREDDY` | `1,495` | `5m, 15m` | `groww_historical_candles` | `NONE` |
| `HCLTECH` | `1,495` | `5m, 15m` | `groww_historical_candles` | `NONE` |
| `KOTAKBANK` | `1,495` | `5m, 15m` | `groww_historical_candles` | `NONE` |
| `MARUTI` | `1,495` | `5m, 15m` | `groww_historical_candles` | `NONE` |
| `SUNPHARMA` | `1,495` | `5m, 15m` | `groww_historical_candles` | `NONE` |
| `TECHM` | `1,494` | `5m, 15m` | `groww_historical_candles` | `NONE` |
| `WIPRO` | `1,495` | `5m, 15m` | `groww_historical_candles` | `NONE` |
| `ADANIENT` | `1,494` | `5m, 15m` | `groww_historical_candles` | `NONE` |
| `ADANIPORTS` | `1,495` | `5m, 15m` | `groww_historical_candles` | `NONE` |
| `ASIANPAINT` | `1,494` | `5m, 15m` | `groww_historical_candles` | `NONE` |

## 3. Enforced Candle & Volume Invariants

1. **NSE `09:15:00 IST` Anchoring:** All intraday timeframes (`1m`, `3m`, `5m`, `10m`, `15m`, `30m`, `60m`) anchor strictly to `09:15 IST`; pre-open (`<09:15`) and post-close (`>=15:30`) ticks are excluded from continuous candles.
2. **Volume Semantics:** LTP-only batch scans (`3,988` symbols) strictly store `volume=None` (`quality_status="PARTIAL_LTP_ONLY"`); verified volume comes exclusively from Groww REST `/v1/live-data/quote` (`56` symbols) and `/v1/historical/candles` (`25` symbols). Tick counts are never converted into volume.
3. **Forming vs Completed Separation:** Incomplete bars (`is_complete=False`) are excluded from ML feature generation (`load_verified_symbol_bars`) and all 20 strategy confirmations.
