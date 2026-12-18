# ArthaDesk v0.7.2 — Notification Lifecycle Validation

- **Release:** `ArthaDesk v0.7.2 — Reliability and Operational Hardening`
- **Timestamp (IST):** `2026-12-18 22:30 IST` (NSE Regular Cash Market CLOSED — next valid NSE trading day `2026-12-21 09:15 IST`)
- **Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent Read-Only Broker Connection · Real Order Execution Disabled)
- **Zero-Fabrication Rule:** All figures below come verbatim from live PostgreSQL 17, Groww Read-Only API records, `pytest` (`90/90`), and Headless Chrome CDP QA (`32` routes × `4` viewports).


## 1. Implemented 6-State Delivery Lifecycle (`backend/app/services/daily_ops.py`)
- Supported alert categories (`10`): `STOP_LOSS_PROXIMITY, PRICE_LEVEL, STALE_DATA, GROWW_DISCONNECTED, WEBSOCKET_DISCONNECTED, PORTFOLIO_RECONCILIATION_FAILED, CONCENTRATION_BREACH, RISK_LIMIT_WARNING, INVALID_INSTRUMENT_MAPPING, MARKET_SESSION_CHANGE`.
- Explicit lifecycle states distinguished in every dispatch response & persisted `AlertHistory` audit trail:
  `EVENT_CREATED` · `QUEUED` · `DELIVERY_ATTEMPTED` · `DELIVERED` · `DELIVERY_FAILED` · `CHANNEL_NOT_CONFIGURED`.
- Never claims external delivery merely because an in-app PostgreSQL row was created.

## 2. Channel Configuration & Audit (`GET /api/v1/ops/notifications/status`)
- **In-App PostgreSQL Store:** `ACTIVE`
- **Browser Desktop Notifications:** `USER_PERMISSION_DEPENDENT`
- **Telegram Webhook:** `CHANNEL_NOT_CONFIGURED` (zero secrets logged or exposed)
- **Automated Tests (`pytest`):** `test_notifications_6_state_lifecycle_dedup_and_recovery` verified `EVENT_CREATED` + `CHANNEL_NOT_CONFIGURED`, cooldown deduplication (`deduplicated=True`), recovery alert cooldown bypass (`is_recovery=True`), and `get_notification_delivery_status` counts (`PASS`).
- **Readiness:** `PRODUCTION-READY` (in-app persistence & lifecycle); external Telegram delivery remains `CHANNEL_NOT_CONFIGURED` until user supplies optional `TELEGRAM_BOT_TOKEN` & `TELEGRAM_CHAT_ID`.
