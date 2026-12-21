# ArthaDesk v0.7.5 — Real-Time Position Surveillance Engine

- **Status:** **Implemented · Tested (3/3 pytest) · Live Open-Session Canary Pending**
- **Module:** `backend/app/services/position_surveillance.py` · **API:** `GET /api/v1/portfolio/surveillance`, `POST /api/v1/portfolio/surveillance/run`

## Architecture
- Runs inside FastAPI lifespan (`main.py`) with separated cadences:
  1. **Broker Reconciliation (30s during NSE open session):** Read-only sync of Groww holdings, positions, orders, and margins; detects new positions opened directly in Groww, quantity changes, reversals, and broker closures.
  2. **Price Priority Ladder:** `GrowwFeed WebSocket` -> `Groww REST Quote` -> `Delayed (non-GROWW_LIVE only)` -> `DATA STALE` / `NO_DATA`.
  3. **Candle Separation:** Live ticks update P&L and the forming candle; VWAP breakdown and structural signals evaluate strictly on **completed candles**.
  4. **Deterministic Management Actions:** `HOLD`, `EXIT REVIEW`, `REDUCE EXPOSURE REVIEW`, `STOP-LOSS AT RISK`, `TARGET REACHED`, `DATA STALE`, `BROKER RECONCILIATION REQUIRED` — every action includes explicit evidence and **never executes a broker order**.
  5. **Stale-Price Protection:** When market data is missing or exceeds staleness thresholds (`120s` WS / `300s` REST during market hours), automated stop-loss/target alerts are suppressed and action switches honestly to `DATA STALE`.
