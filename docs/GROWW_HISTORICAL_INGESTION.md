# ArthaDesk v0.6.2 — Groww Historical Ingestion & Yahoo Comparison Report

**Ingestion Date:** 2026-12-18 (IST)  
**Endpoint:** Current Official `GET https://api.groww.in/v1/historical/candles` (deprecated `/v1/historical/candle/range` completely removed)  
**Database Source Key:** `source = "groww_historical_candles"` (strictly separated from `source = "yahoo_finance_demo_candle"`)  
**Dataset Provenance Hash (SHA-256 over verified Groww 5m dataset):** `cb96e7fc2e699030...`

---

## 1. Historical Request Window & Schema Audit (Live Verified)

All 8 Groww historical intervals were probed directly against `GET /v1/historical/candles` using official `groww_symbol` values from Groww's instrument CSV:

| Interval | Groww Param | Chunk Limit | Verified Sample Count (`RELIANCE`) | Schema Observations (Live Verified) |
|---|---|---|---|---|
| `1m` | `1minute` | 30 days/req | 1,180 (3d) | 7 fields `[ts, O, H, L, C, vol, oi]` on completed bars; **6 fields** (no OI) on currently forming bar |
| `3m` | `3minute` | 30 days/req | 401 (3d) | 7 fields; clean NSE session alignment |
| `5m` | `5minute` | 30 days/req | 3,043 completed (60d) | Includes `09:00:00` pre-open auction rows (`OHLC=null` for equities, populated for `NIFTY`) — **filtered out** (`< 09:15 IST`) |
| `10m` | `10minute` | 90 days/req | 328 (10d) | 7 fields |
| `15m` | `15minute` | 90 days/req | 223 (10d) | 7 fields; `NIFTY` pre-open `09:00` bar filtered cleanly |
| `30m` | `30minute` | 90 days/req | 154 (15d) | 7 fields |
| `60m` | `1hour` | 180 days/req | 839 raw (175d) | `09:00:00` morning bucket has `open=null` on equities — excluded from continuous OHLCV |
| `1d` | `1day` | 180 days/req | 121 raw (175d) | **CRITICAL PROVIDER QUIRK:** Groww historical equity `1day` candles return `open=null` for all past sessions (only today's session carries `open`); `NIFTY`/`BANKNIFTY`/`FINNIFTY` have complete `open` and `volume=null`. ArthaDesk **rejects null-open bars rather than fabricating `open`**. |

### Critical Parser Safeguards Added in `backend/app/providers/groww/client.py`
1. **Strict Pre-Open / Post-Close Exclusion:** Intraday bars outside `09:15–15:29 IST` are excluded from continuous OHLCV candles and audited in `last_historical_audit["dropped_preopen_or_postclose"]`.
2. **Truthful Bar-Completion Flag (`is_complete`):** `GET /v1/historical/candles` returns the currently forming intraday bar during live hours. ArthaDesk computes `is_complete = (bar_end_utc <= now_utc)` so forming bars are NEVER marked complete or consumed by ML inference / confirmed signals.
3. **Zero Fabrication on `open=null`:** Bars with missing OHLC fields are rejected cleanly (`dropped_missing_ohlc`) and never imputed.

---

## 2. Database Candle Inventory (Yahoo Preserved Untouched)

| Provider / Source | `1m` | `5m` | `15m` | `1d` | Total Rows |
|---|---:|---:|---:|---:|---:|
| **`groww_historical_candles`** (NEW v0.6.2) | 16,886 | 42,902 | 19,956 | 369 | **80,113** |
| **`yahoo_finance_demo_candle`** (Preserved Untouched) | 20,460 | 56,610 | 19,900 | 3,149 | **100,119** |

- **Pilot 3 Verified First:** `SIEMENS`, `RELIANCE`, `TCS` (`5m`, `15m`, `1m`, `1d`) — 0 invalid OHLC bars, 0 duplicates.
- **Extended Universe Verified:** All 11 core NSE equities (`SIEMENS`, `RELIANCE`, `TCS`, `HDFCBANK`, `INFY`, `SBIN`, `ICICIBANK`, `BHARTIARTL`, `LT`, `AXISBANK`, `ITC`) + benchmark indices (`NIFTY`, `BANKNIFTY`, `FINNIFTY`).

---

## 3. Quantitative Comparison: Groww vs Yahoo (`5m` Overlapping Bars)

Across **~3,000 overlapping 5-minute bars per symbol** (Oct–Dec 2026):

| Symbol | Groww `5m` | Yahoo `5m` | Overlapping Bars | Median Close Diff (bps) | p95 Close Diff (bps) | Max Close Diff (bps) | Median Vol Diff (%) | p95 Vol Diff (%) | Groww VWAP | Yahoo VWAP |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `SIEMENS` | 3,043 | 4,369 | 2,997 | **0.00** | 1.19 | 94.88 | 0.12% | 3.32% | 3,803.33 | `null` |
| `RELIANCE` | 3,043 | 4,535 | 3,002 | **0.00** | 2.94 | 27.54 | 0.01% | 0.40% | 1,252.48 | `null` |
| `TCS` | 3,043 | 4,528 | 2,999 | **0.00** | 2.79 | 31.09 | 0.03% | 0.63% | 2,502.78 | `null` |
| `HDFCBANK` | 3,043 | 4,532 | 3,001 | **0.00** | 2.45 | 19.48 | 0.01% | 0.36% | 876.63 | `null` |
| `INFY` | 3,043 | 4,528 | 2,999 | **0.00** | 3.39 | 29.97 | 0.02% | 0.52% | 1,102.70 | `null` |
| `SBIN` | 3,041 | 4,526 | 2,996 | **0.00** | 2.77 | 24.83 | 0.01% | 0.49% | 1,092.92 | `null` |
| `ICICIBANK` | 3,043 | 4,521 | 2,995 | **0.00** | 2.55 | 24.74 | 0.02% | 0.44% | 1,650.07 | `null` |
| `BHARTIARTL` | 3,043 | 4,527 | 2,998 | **0.00** | 2.44 | 20.64 | 0.02% | 0.47% | 2,008.67 | `null` |
| `LT` | 3,043 | 4,526 | 2,997 | **0.00** | 2.88 | 22.92 | 0.03% | 0.69% | 4,331.68 | `null` |
| `ITC` | 3,042 | 4,536 | 3,003 | **0.00** | 3.90 | 40.32 | 0.02% | 0.59% | 302.18 | `null` |
| `NIFTY` | 3,075 | 4,604 | 3,040 | **0.02** | 0.29 | 10.37 | N/A (Index) | N/A (Index) | N/A | N/A |

### Why Yahoo-Trained Models Remain `MODEL NOT VALIDATED` on `GROWW_LIVE`
1. **Yahoo Missing-Volume VWAP Failure vs Complete Groww VWAP:** Recent Yahoo 5m windows contained missing/zero-volume bars causing `yahoo_vwap = null` across equities, whereas Groww returned verified continuous volume and valid VWAP on every equity.
2. **Feature Distribution Shifts Across 660 Shared Evaluation Bars:** Largest median absolute differences between Yahoo and Groww feature vectors: `body_pct` (`6.67`, max `200.0`), `adx_14` (`5.41`), `rsi_14` (`1.87`), `dist_pdl_pct` (`0.80`), `dist_pdh_pct` (`0.45`), `vol_accel` (`0.15`, max `9.04`), `rvol_20` (`0.09`, max `9.02`).
3. **`ENTRY_SHORT` Overconfidence Root Cause Confirmed:** Existing Yahoo-trained `ENTRY_SHORT` models (`entry_short_*_20261218_061935`) trained on an **~8.9% positive base rate** (`naive_base_rate_brier = 0.0823`) with `class_weight="balanced"` (Logistic Regression `raw_brier=0.1969`, Random Forest `raw_brier=0.1805`) and sparse upper-tail isotonic steps — producing `precision=0.2857` and `recall=0.0023` for XGBoost.
4. **Governance Decision:** All 12 Yahoo-trained `.joblib` artifacts are preserved untouched; in `GROWW_LIVE`, `predict_calibrated()` forces `approval_status = "MODEL NOT VALIDATED"`, `provenance_mismatch = True`, `live_trade_blocked = True`, and `proposed_action = "WAIT / NO TRADE"` until separately trained & OOS-validated Groww models pass economic criteria.
