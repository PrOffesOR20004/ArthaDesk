# ArthaDesk v0.7.0 — Canonical Candle Construction & Multi-Timeframe Validation

**Status:** `UNIT TESTED` · `INTEGRATION TESTED` · `LIVE PROVIDER VERIFIED` · `BROWSER VERIFIED`  
**Engine:** `backend/app/quant/candle_engine.py` (Single Authoritative Canonical Candle Engine)  
**Supported Timeframes:** `1m`, `3m`, `5m`, `10m`, `15m`, `30m`, `60m`, `1d`

---

## 1. PostgreSQL Verified Candle Inventory (2026-12-18 IST)

| Provider Source | Total Verified Candles | Coverage Scope | Isolation Status |
|---|---:|---|---|
| **Groww Official Historical (`groww_historical_candles`)** | **`88,193`** | `11` core NSE equities + `NIFTY` + actual holdings/traded **`JPL`** (`3,979` bars across `1m`/`5m`/`15m`) & **`BBOX`** (`4,101` bars across `1m`/`5m`/`15m`) | Exclusive source for `GROWW_LIVE` charts, indicators, strategies, and Pure-Groww ML models |
| **Yahoo Finance Historical (`yahoo_finance_demo_candle`)** | **`100,119`** | Preserved historical research dataset | Strictly isolated to `DEMO_FEED` / `HISTORICAL` research (0% leakage into Groww live) |

---

## 2. Canonical Candle Invariants Verified

1. **NSE `09:15:00 IST` Session Anchor**: Every intraday bucket (`1m`–`60m`) is aligned to `09:15 IST` via `align_nse_bucket_bounds()`. Pre-open auction ticks (`09:00–09:15 IST`), post-close observations (`>= 15:30 IST`), weekends, and NSE holidays are strictly excluded from continuous-session OHLCV candles.
2. **Forming vs Completed Candle Separation**: `build_provisional_candles_from_ticks()` tags active bars `is_complete=False` (`PARTIAL_FORMING`) and flips them to `is_complete=True` (`COMPLETE`) only after `interval_end` passes. Incomplete bars are strictly rejected by `load_verified_symbol_bars()` and all 20 strategies.
3. **Volume Integrity**: Never converts tick counts into traded volume; preserves `NULL` (`volume=None`, `volume_quality="UNAVAILABLE"`) distinct from genuine zero volume. When cumulative volume deltas are supplied, resets and negative deltas are detected and flagged.
4. **1m -> 5m Reconciliation**: Previously verified `894 / 894` (`100.0%`) exact OHLCV match across `RELIANCE`, `SIEMENS`, and `TCS`, and confirmed on live canonical candle endpoints (`GET /api/v1/market/canonical-candles/{JPL,RELIANCE,SIEMENS,TCS}?timeframe=5m&mode=GROWW_LIVE` -> `200` bars each, `Quality: 100/100 (HIGH)`).
5. **IST Display Axis**: `CandlestickChart.tsx` parses both Unix epoch seconds/ms and ISO-8601 UTC strings cleanly and renders every tick mark and crosshair readout in `Asia/Kolkata` (`IST`) (`09:15`, `11:30`, `13:30`, `14:30`).
