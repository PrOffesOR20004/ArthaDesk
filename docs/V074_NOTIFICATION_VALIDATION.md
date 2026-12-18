# ArthaDesk v0.7.4 — Notification Validation

## 1. Implemented Channels & Delivery Architecture

| Channel | Implementation | Verification Status | Honest Limitations |
|---|---|---|---|
| **In-App Proactive Insights Feed + Floating Badge** | `ProactiveMonitorWorker` -> PostgreSQL `proactive_insights` -> Shared WebSocket `/ws/market` (`PROACTIVE_INSIGHT`) -> `ArthaDeskAI.tsx` pulsing badge & Dashboard Attention Strip | **PASS** | Verified live (`7` insights persisted & rendered with real `[Open Route]`, `[Explain Alert]`, `[Acknowledge]` buttons) |
| **Browser Desktop Notifications & Service Worker** | `frontend/public/sw.js` (`install`, `activate`, `push`, `notificationclick` -> `ARTHADESK_NAVIGATE`) + `Notification` API in `ArthaDeskAI.tsx` & `/settings` | **PASS (Implemented & Registered)** | Verified Service Worker & Notification API available in Chromium CDP; interactive user permission grant required per browser profile |
| **Web Push Subscription API** | `POST /api/v1/ai/push/subscribe`, `GET /api/v1/ai/push/status`, PostgreSQL `web_push_subscriptions` | **PARTIAL** | Storage & subscription API verified; remote closed-browser Web Push requires user-supplied VAPID keys (`remote_vapid_configured=false`) & always-on server |
| **Telegram / Email Outbound Dispatch** | Existing channel stubs & configuration checks | **NOT CONFIGURED** | `TELEGRAM_BOT_TOKEN` and SMTP credentials are unset in `.env`; honestly reported as unconfigured |

## 2. Zero-Order-Execution Guarantee on Alerts

Every `CRITICAL` stop-crossed and `HIGH` target-reached notification instructs the user to review and execute manually in Groww. No alert rule or proactive insight can trigger broker execution (`broker_order_sent=false` verified across Scenarios F & I).
