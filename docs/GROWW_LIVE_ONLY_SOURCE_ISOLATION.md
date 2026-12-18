# ArthaDesk v0.6.2 — Exclusive `GROWW_LIVE` Source Isolation Specification & Verification

**Policy Date:** 2026-12-18  
**Mandatory Rule:**
> **`GROWW LIVE VERIFIED = GROWW ONLY`**  
> **`GROWW UNAVAILABLE = NO LIVE RECOMMENDATION`**  
> **`NEVER MIX LIVE AND DEMO DATA`**

---

## 1. Strict Source Allowlists (`backend/app/services/data_mode.py`)

| Active Mode | Permitted Observation Sources | Permitted Candle Sources | Permitted Index Sources | Yahoo Permitted? |
|---|---|---|---|---|
| **`GROWW_LIVE`** | `groww_rest_quote`, `groww_ws_ltp` | `groww_historical_candles`, `groww_historical_range`, `groww_rest_quote`, `groww_live_canonical` | `groww_rest_quote`, `groww_ws_ltp` | **NO (0% Yahoo)** |
| `DEMO_FEED` | `yahoo_finance_demo_quote` | `yahoo_finance_demo_candle` | `yahoo_finance_demo_quote` | Yes (Research/Demo only; live recommendations blocked) |
| `HISTORICAL` | `yahoo_finance_demo_quote`, `groww_rest_quote` | `groww_historical_candles`, `groww_historical_range`, `yahoo_finance_demo_candle` | `yahoo_finance_demo_quote`, `groww_rest_quote` | Archived research only |
| `SIMULATION` | `simulation_fixture` | `simulation_fixture` | `simulation_fixture` | No (Deterministic fixtures only) |

---

## 2. Enforcement Points Verified Across Stack

1. **Automatic Mode Promotion on Live Verification:** `POST /api/v1/groww/test-connection` and live verification automatically activate `GROWW_LIVE` once Groww authentication, live quotes, and historical candles succeed.
2. **Background Poller Separation:**
   - `DemoFeedPoller` (`backend/app/providers/demo/poller.py`) skips all Yahoo requests whenever `active_data_mode != "DEMO_FEED"`.
   - `GrowwLiveFeedService` (`backend/app/providers/groww/live_service.py`) runs exclusively when `active_data_mode == "GROWW_LIVE"` and stops cleanly if switched to another mode.
3. **Actual Groww Portfolio Isolation (`backend/app/services/portfolio_service.py`):**
   - When `GROWW_LIVE` is active and live Groww entitlement is verified (`groww_live_exclusive = True`), `get_portfolio_dashboard()` and `evaluate_holding_review()` **strictly suppress all Yahoo observations and Yahoo candles** (`demo_obs_by_sym = {}`), using official Groww quotes exclusively.
4. **ML Model Provenance Guard (`backend/app/quant/ml/inference.py`, `backend/app/api/ml_lab.py`, `backend/app/quant/ranking_engine.py`):**
   - Existing 12 Yahoo-trained `.joblib` artifacts are preserved untouched for historical reproducibility.
   - Whenever `data_mode == "GROWW_LIVE"` and `model_dataset_source` does not start with `"groww_"`, `predict_calibrated()` forces `approval_status = "MODEL NOT VALIDATED"`, `provenance_mismatch = True`, `live_trade_blocked = True`, and blocks `log_live_forward_prediction()` to `proposed_action = "WAIT / NO TRADE"`.
5. **Disconnect & Stale-Data Guard:**
   - On Groww disconnect, token expiry, or `401/403`, `GrowwLiveFeedService` transitions to `GROWW_DISCONNECTED`, never falls back to Yahoo, never substitutes stale prices as live, and surfaces explicit warnings on `/` and `/groww-connection`.

---

## 3. Verification Proof

- **Unit Tested:** `test_exclusive_groww_live_source_isolation` and `test_model_provenance_guard_blocks_yahoo_model_on_groww_live` in `backend/tests/test_v062_groww_live_readiness.py` (**PASSED**).
- **Live Verified:** `/api/v1/groww/live-dashboard-status`, `/api/v1/market/overview?mode=GROWW_LIVE`, `/api/v1/portfolio`, and `/api/v1/ml/predict/RELIANCE?mode=GROWW_LIVE` all consume Groww sources exclusively with zero Yahoo mixing (`any_yahoo_indicative_used: false`).
- **Preservation Verified:** All `100,119` Yahoo historical rows (`yahoo_finance_demo_candle`) and all `12` Yahoo-trained `.joblib` model files remain 100% intact in PostgreSQL and `backend/model_artifacts/`.
