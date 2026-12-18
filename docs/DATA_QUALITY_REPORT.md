# Market Data Quality & Universe Eligibility Report (`docs/DATA_QUALITY_REPORT.md`)

**Date:** 2026-12-18 (IST)  
**Modules:** `backend/app/providers/verifier.py`, `backend/app/quant/accuracy_engine.py`, `backend/app/quant/candle_engine.py`, `backend/app/quant/universe_eligibility.py`

## 1. Verified Multi-Interval Database Inventory (Yahoo Finance Demo Research Dataset)
- **Total Stored Candles (`ohlcv_candles`):** `100,119` (`5m: 56,610`, `15m: 19,900`, `1m: 20,460`, `1d: 3,149`)
- **Audited Symbols (11 NSE Equities + NIFTY 50):** `SIEMENS`, `RELIANCE`, `TCS`, `HDFCBANK`, `INFY`, `SBIN`, `ICICIBANK`, `BHARTIARTL`, `LT`, `AXISBANK`, `ITC`, `NIFTY`.
- **OHLC Integrity:** `0` invalid OHLC bars, `0` duplicate timestamps, `0` out-of-order timestamps, `0` abnormal single-bar price jumps.
- **Disclosed Provider Imperfections (Retained Honestly Without Fabrication):**
  - Intra-session 5m gaps across 60 days: `45–52` per symbol (`WARNING` status logged in `provider_health_logs`).
  - Zero/missing volume bars (mostly Yahoo Finance `09:15 IST` opening bars): `62–71` per symbol across 60 days — retained honestly (`volume_source="unavailable"`, disabling VWAP/volume-confirmed signals on affected sessions rather than fabricating volume).

## 2. Data-Source Isolation & Single-Source Disclosure
- Strict database source separation enforced across `GROWW_LIVE`, `DEMO_FEED`, `HISTORICAL`, and `SIMULATION`.
- While Groww live quotes remain blocked on the Free Plan (`HTTP 403`), all Yahoo Finance observations are labelled `SINGLE_SOURCE` and `DEMO` — never presented as live Groww quotes or cross-source price-verified.

## 3. Daily Liquidity & Model-Scope Eligibility Governance (`GET /api/v1/ops/universe-eligibility`)
- Evaluates NSE cash equities against configurable floors (`min_price_inr >= ₹50`, `avg_daily_traded_value >= ₹1 Cr/day`, `min_completed_5m_bars >= 26`, Groww symbol mapping, non-ETF/non-suspended EQ series, candle quality score `>= 60`).
- **Model Scope Tagging:** Explicitly separates `VALIDATED_11_SYMBOL_SCOPE` from `OUT_OF_TRAINING_SCOPE` so models trained on 11 large-caps are never silently applied to unvalidated mid/small-cap stocks.
- **Missing Data Policy:** Unavailable symbols are marked `UNAVAILABLE` and excluded from denominators — never ranked as weak stocks.
