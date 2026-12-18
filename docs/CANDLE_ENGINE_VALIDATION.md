# Multi-Timeframe Candle Engine Validation (`docs/CANDLE_ENGINE_VALIDATION.md`)

**Module:** `backend/app/quant/candle_engine.py`  
**Endpoint:** `GET /api/v1/market/canonical-candles/{symbol}?timeframe=...&mode=...`

## 1. Canonical Timeframes & NSE Session Anchoring
Supported timeframes: **`1m`, `3m`, `5m`, `10m`, `15m`, `30m`, `60m` (`1h`), `1d`**.
- All intraday buckets are strictly anchored to **`09:15:00 IST`** via `align_nse_bucket_bounds()` using the authoritative NSE holiday & special-session calendar (`get_nse_session_window()`).
- Examples verified in unit tests:
  - `09:17:12 IST` in `3m` → bucket `09:15–09:18 IST`
  - `10:20:00 IST` in `60m` → bucket `10:15–11:15 IST` (NOT `10:00–11:00`!)
  - Pre-open (`09:10 IST`), post-close (`15:30+ IST`), weekends, and NSE holidays return `None` (no cross-session or holiday candles ever generated).
- All timestamps are stored internally in UTC with explicit IST fields (`interval_start_ist`, `interval_end_ist`).

## 2. Strict Volume & Reconciliation Invariants
1. **No Tick-Count Fabrication:** `build_provisional_candles_from_ticks()` never converts LTP event counts into volume (`volume=None`, `volume_quality="UNAVAILABLE"` unless verified volume delta is supplied).
2. **Cumulative Quote Volume Delta Validation (`derive_volume_deltas_from_cumulative_quotes`):**
   - Resets cleanly on IST date change.
   - Rejects negative deltas (`volume_delta=None`, `volume_quality="UNAVAILABLE"`).
   - Flags snapshot gaps `> 1.5×` expected interval (`INCOMPLETE_SNAPSHOTS`).
   - Preserves `NULL` (`None`) instead of coercing missing volume to `0`.
3. **Provisional Live vs Official Historical Reconciliation (`reconcile_live_vs_historical_candles`):**
   - Compares OHLC within `10 bps` tolerance and volume within `5%`.
   - Material discrepancies (`10–50 bps`) mark the bar `CORRECTED`, increment `correction_version`, and preserve the original live bar inside `previous_version_snapshot` (never silently overwrites audit history).
   - Severe discrepancies (`>= 50 bps`) mark the bar `UNRELIABLE`, which causes `compute_candle_quality_score()` to set `ml_prediction_allowed=False`.

## 3. Automated & Live Verification Summary
- Unit-tested in `test_canonical_candle_engine_nse_anchoring_volume_deltas_and_reconciliation` (`backend/tests/test_v061_readiness_and_ci_guards.py`): **PASSED**.
- Live multi-timeframe resampling verified against stored genuine `SIEMENS.NS` candles (`3m`, `10m`, `30m`, `60m`) via `GET /api/v1/market/canonical-candles/SIEMENS`.
