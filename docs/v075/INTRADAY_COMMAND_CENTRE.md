# ArthaDesk v0.7.5 — Intraday Command Centre (`/intraday`)

- **Status:** **Implemented · Tested · Verified live (Browser CDP + HTTP 200)**
- **Backend API:** `GET /api/v1/intraday/command-centre` (`backend/app/api/intraday_v075.py`)
- **Frontend Route:** `frontend/src/app/intraday/page.tsx`

## Five Implemented Sections
- **Section D (Top Priority) — `MY ACTUAL OPEN GROWW INTRADAY TRADES`:** Displays live reconciliation status (`SYNCED | SYNCING | STALE | ERROR | RECONCILIATION REQUIRED`), last broker sync timestamp, verified Groww MIS/clear cash margins, one-click read-only sync, and per-position surveillance cards (`HOLD | EXIT REVIEW | REDUCE EXPOSURE REVIEW | STOP-LOSS AT RISK | TARGET REACHED | DATA STALE | BROKER RECONCILIATION REQUIRED`) strictly separate from Demat holdings and Paper positions.
- **Section A — Live Market Overview:** NIFTY 50, BANK NIFTY, sector indices, breadth, market regime, NSE session status, and honest freshness badge (never shows `LIVE` when market is closed or delayed).
- **Section B — Opening Range & Morning Analysis (09:15–09:30 IST):** Interactive 1m/5m candlestick chart with ORH, ORL, midpoint, VWAP, RelVol, retest status, confirmation status (`CONFIRMED` on completed candles vs `PROVISIONAL` on forming candles), and an integrated 1–2m Micro-Scalping walk-forward research trigger.
- **Section C — Live Intraday Stock Scanner:** Transparent coverage disclosure (`analysed / 4,165 eligible NSE EQ`) and 8 explicit buckets (`BUY WATCHLIST`, `SHORT WATCHLIST`, `BREAKOUT DEVELOPING`, `BREAKDOWN DEVELOPING`, `MOMENTUM`, `REVERSAL WATCH`, `AVOID`, `INSUFFICIENT DATA`), clearly stating watchlists are NOT approved trade calls.
- **Section E — Today's Intraday Performance Review:** Actual Groww closed trades (`4` today, `-₹79.20` gross before charges) strictly isolated from Paper Simulator trades.
