# ArthaDesk v0.7.5 — Alert Deduplication & 6-State Delivery Validation

- **Status:** **Implemented · Tested (pytest passing)**

## Supported Position Surveillance Alert Events
`STOP_LOSS_APPROACHING`, `STOP_LOSS_CROSSED`, `TARGET_REACHED`, `VWAP_BREAKDOWN`, `FAILED_BREAKOUT`, `ABNORMAL_VOLUME`, `MOMENTUM_DETERIORATION`, `SUDDEN_ADVERSE_MOVEMENT`, `STALE_MARKET_DATA`, `BROKER_DISCONNECTED`, `POSITION_QTY_CHANGED`, `POSITION_CLOSED_AT_BROKER`, `MARKET_SQUAREOFF_APPROACHING`.

## Deduplication & Truthful Delivery States
- **Deduplication:** 5-minute `(symbol, event_type)` cache prevents duplicate alert floods (`test_duplicate_alerts_prevented_and_six_state_delivery_tracked`: PASS).
- **Truthful 6-State Tracking (never claims delivery merely because a DB row was inserted):**
  1. `event_created`: `true`
  2. `event_persisted`: `true` only when PostgreSQL `AlertHistory` insert returns a valid `id`
  3. `websocket_delivered`: `true` ONLY when `stream_hub.client_count > 0` and broadcast succeeds
  4. `browser_notification_displayed`: `false` until browser Notification API confirms display
  5. `remote_push_delivered`: `false` (`remote_push_status: "NOT_CONFIGURED"` — Web Push / Telegram outbound delivery is not configured and never falsely reported operational)
  6. `delivery_failed`: `true` on persistence failure
