# ArthaDesk v0.7.4.1 — Intraday Intelligence Audit

- **Verification Level:** `IMPLEMENTED · UNIT TESTED · INTEGRATION TESTED`
- **Module:** `backend/app/ai/quant_intelligence.py::analyze_intraday_symbol`
- **Endpoint Verified (`HTTP 200`):** `GET /api/v1/ai/intraday/JPL`

## 1. Strict Intraday Integrity Rules Enforced
1. **Completed-Candle Confirmation Guard:** During open NSE sessions (`phase.is_open == True`), the trailing forming bar is automatically excluded (`forming_bar_excluded=True`) so strategies and candlestick analysis never use incomplete candles.
2. **Opening Range (09:15–09:30 IST):** ORH and ORL are computed strictly from completed regular-session bars (`09:15`, `09:20`, `09:25`) — NEVER from 09:00–09:15 pre-open IEP prices. On `/stock/JPL`, verified `15M ORH ₹1,369.90`, `15M ORL ₹1,356.30`, `SESSION VWAP ₹1,377.54`.
3. **Volume & Data Eligibility Separation:** Verifies `volume_verified` before reporting relative volume or volume confirmation.
4. **Authoritative Backend Classification:** Assigns `NO_TRADE` (when market is closed), `DATA_BLOCKED` (missing quote/candles/volume), or `MODEL_BLOCKED` (`0/24` models & `0/20` strategies approved). The LLM cannot promote any candidate to `ECONOMICALLY_APPROVED_SETUP`.
