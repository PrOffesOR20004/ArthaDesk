# ArthaDesk v0.6.2 — Groww Candle Reconciliation Report

**Verification Date:** 2026-12-18 (IST, during NSE Regular Market Session)  
**Canonical Engine:** Single authoritative `backend/app/quant/candle_engine.py` (no duplicate candle engine created)

---

## 1. Canonical Candle & Volume Invariants Verified

| Invariant | Implementation & Verification | Status |
|---|---|---|
| NSE 09:15 IST session anchoring | `align_nse_bucket_bounds()` anchors all intraday intervals (`1m`, `3m`, `5m`, `10m`, `15m`, `30m`, `60m`) strictly to `09:15:00 IST` | **Unit Tested + Live Verified** |
| Pre-open (`09:00–09:14 IST`) exclusion | `GrowwAPIClient.get_historical_candles()` drops `< 09:15 IST` and `>= 15:30 IST` intraday bars before storage | **Unit Tested + Live Verified** |
| Forming vs completed bar separation | `is_complete = (bar_end_utc <= now_utc)`; ML inference (`predict_symbol_ml`) filters `OHLCVCandle.is_complete.is_(True)` strictly | **Unit Tested + Live Verified** |
| WebSocket LTP volume semantics | Official `growwapi` `subscribe_ltp` emits `volume: 0.0` placeholder; `GrowwFeedManager` strictly sets `volume_available=False` and never infers traded volume from tick counts | **Unit Tested + Live Verified** |
| Cumulative REST volume deltas | `compute_cumulative_volume_delta()` preserves `NULL` separate from genuine `0`, and flags negative resets as `RESET_OR_NEGATIVE_DELTA` | **Unit Tested + Live Verified** |
| Audit trail on reconciliation discrepancy | `reconcile_live_vs_historical_candles()` preserves original live candle in `previous_version_snapshot`, increments `correction_version`, and flags `UNRELIABLE` (`>= 50 bps`) to block dependent ML predictions | **Unit Tested** |

---

## 2. Genuine Groww 1m → 5m Canonical Reconciliation Results (Live Market Hours)

Using `resample_canonical_candles()` (aggregating verified Groww `1m` historical bars into NSE 09:15-anchored `5m` bars) reconciled via `reconcile_live_vs_historical_candles()` against official Groww `5m` historical candles (`GET /v1/historical/candles`):

| Symbol | Source `1m` Bars | Reconstructed `5m` Bars | Official `5m` Bars | Matched | Corrected | Unreliable | Candle Quality Grade |
|---|---:|---:|---:|---:|---:|---:|---|
| `SIEMENS` | 1,500+ | 296 | 3,043 | **296 (100.0%)** | **0** | **0** | **`HIGH`** |
| `RELIANCE` | 1,500+ | 299 | 3,043 | **299 (100.0%)** | **0** | **0** | **`HIGH`** |
| `TCS` | 1,500+ | 299 | 3,043 | **299 (100.0%)** | **0** | **0** | **`HIGH`** |
| **Total** | — | **894** | — | **894 / 894 (100.0%)** | **0** | **0** | **`HIGH`** |

---

## 3. Live Quote Buffer Reconciliation Endpoint

- `POST /api/v1/groww/live/reconcile` runs `groww_live_service.reconcile_live_candles_with_historical()` on demand, persisting `DataQualityLog` (`issue_type="GROWW_LIVE_VS_HISTORICAL_RECONCILIATION"`) and updating the Live Dashboard's `RECONCILIATION` badge (`VERIFIED` | `DIVERGENT` | `PENDING`).
- **Honest Limitation Note:** Because REST quote snapshots run on a 60-second cadence while WebSocket `subscribe_ltp` provides sub-second price ticks without trade volume, provisional intra-bar volume from 60s REST snapshots can miss intra-minute ticks until the official completed 5m candle closes on Groww's historical endpoint; hence completed candles are always reconciled against `GET /v1/historical/candles`.
