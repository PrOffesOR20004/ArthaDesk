# ArthaDesk v0.7.5 — Live Market Data Health & Service Diagnostics

- **Status:** **Implemented · Tested · Verified live (Closed-Session Truthful Reporting); Open-Market Canary Pending**
- **Endpoint:** `GET /api/v1/system-health` · **UI Route:** `/system-health`

## Truthful Freshness Enforcement
- The system health dashboard monitors 15 core services (`FastAPI Backend`, `PostgreSQL Database`, `Groww Authentication`, `Groww REST & Portfolio Reconciliation`, `Groww WebSocket Feed`, `Market-Data Feed`, `Candle Aggregator & Reconciliation`, `Universe Scanner`, `Strategy Engine`, `ML Model Inference & Governance`, `AI Assistant Provider`, `Position Surveillance Engine`, `Proactive Monitor`, `Notification Service`, `Background Workers`).
- Uses strict 5-state vocabulary: `HEALTHY | DEGRADED | DOWN | NOT CONFIGURED | STALE` with unique `trace_id` values (`hlth-*`, `phl-*`).
- **Anti-greenwashing rule:** Market-Data Feed is explicitly flagged `STALE` when the latest observation age exceeds threshold (or market is closed), and `overall_status` is NEVER reported `HEALTHY` when data is stale or models/strategies/push notifications are degraded.
- **Data Coverage Honesty:** Last rolling LTP scan covered `3,989 / 4,165` eligible NSE EQ stocks (`176` missing from provider), `30` deep quotes (`groww_rest_quote`), and `5m` candles across ingested core/incident symbols (never falsely claiming full 4,165-stock analytical coverage).
