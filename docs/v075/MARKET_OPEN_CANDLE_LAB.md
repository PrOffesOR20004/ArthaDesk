# ArthaDesk v0.7.5 — Market Open & Candle Lab (`/market-open`)

- **Status:** **Implemented · Tested · Verified live (Browser CDP + HTTP 200 on real `2026-12-21` BELRISE/DRREDDY/RELIANCE replay)**
- **Backend API:** `GET /api/v1/intraday/market-open`
- **Frontend Route:** `frontend/src/app/market-open/page.tsx`

## Implemented Capabilities
- Full 6-stage NSE IST opening timeline (`09:00–09:08` Pre-open order entry, `09:08–09:12` Price discovery, `09:12–09:15` Buffer transition, `09:15–09:30` Opening Range construction, `09:30–15:15` Continuous execution, `15:15–15:30` MIS square-off).
- Genuine 1-minute and 5-minute verified Groww candles with explicit state differentiation: `COMPLETED`, `FORMING` (provisional), `MISSING` (minute-gap detection, never synthesized), `RECONSTRUCTED`, and `DELAYED`.
- Indicators computed causally: ORH, ORL, Midpoint, VWAP, EMA 9/21/50, RSI(14), ATR(14), Relative Volume, and Liquidity status.
- Confirmed post-09:30 structural markers: `ORH_BREAKOUT`, `ORH_RETEST`, `FAILED_BREAKOUT`, `ORL_BREAKDOWN`, `ORL_RETEST`, `FAILED_BREAKDOWN`.
- Historical session replay selector (`available_replay_dates`) verified on `2026-12-21` candles for `BELRISE`, `DRREDDY`, `RELIANCE`, `HAL`, and `INFY`.
