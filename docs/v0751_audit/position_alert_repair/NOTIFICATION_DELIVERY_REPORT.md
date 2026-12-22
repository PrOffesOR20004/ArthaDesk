# Notification Delivery Pipeline Verification Report

**Verified:** 2026-12-22 10:51:34 IST  
**Pipeline:** `Condition detected → Alert generated → DB persisted → WebSocket delivered → Browser received → Displayed → Read/Acknowledged/Resolved`

## Live Delivery Diagnostics (`GET /api/v1/workspace/alerts/delivery-status`)
- **Raw WebSocket Sockets:** `1`
- **Unique Browser Sessions (tab `client_id`):** `1`
- **Total WS Broadcasts:** `1206`
- **DB Persisted Alerts:** `30` (`30` unacknowledged)
- **Browser Receipt Endpoint:** `POST /api/v1/workspace/alerts/{id}/delivered` (proves receipt separately from DB insert)
- **Resolve Endpoint:** `POST /api/v1/workspace/alerts/{id}/resolve`
- **External Push Channels:**
  - WebPush (VAPID): **`NOT_CONFIGURED` (AMBER)**
  - Telegram: **`NOT_CONFIGURED` (AMBER)**
  - Email: **`NOT_CONFIGURED` (AMBER)**

## Discrepancy Resolution (1 vs 5 Connected Clients)
Previously `/system-health` reported raw socket count across all open tabs/reconnects. `MarketStreamHub` now tracks both `raw_ws_sockets` and `unique_browser_sessions` via `?client_id=...` on `/ws/market`.
