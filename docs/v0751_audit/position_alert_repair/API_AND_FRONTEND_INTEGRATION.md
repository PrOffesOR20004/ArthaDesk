# API & Frontend Integration Verification Report

**Verified:** 2026-12-22 10:51:34 IST

## New / Repaired Live Endpoints
- `POST /api/v1/groww/live/start` — Subscribes open positions first + holdings + core universe + indices
- `POST /api/v1/portfolio/surveillance/run?sync_broker=true` — Reconciles actual Groww positions & computes deterministic risk/voice state
- `GET /api/v1/portfolio/surveillance` — Feeds `MY LIVE POSITIONS` panel on `/dashboard`, `/intraday`, `/portfolio`
- `GET /api/v1/workspace/alerts/delivery-status` — Truthful WS socket vs unique browser session counts
- `POST /api/v1/workspace/alerts/{id}/delivered` — Explicit browser receipt confirmation
- `POST /api/v1/workspace/alerts/{id}/resolve` — Resolve & acknowledge lifecycle
- `POST /api/v1/groww/live/reconcile?interval=1m|5m` — Fixed `1m → 1minute` Groww mapping

## Headless Chrome CDP Verification (`1440×960`)
| Route | KROSS Visible | TONBO Visible | Voice Button | Chrome TTS (Voices) | Overflow-X | Page/Console/HTTP Errors |
|---|---:|---:|---:|---:|---:|---|
| `/dashboard` | `True` | `True` | `True` | `True (22)` | `False` | `0/0/0` |
| `/intraday` | `True` | `True` | `True` | `True (22)` | `False` | `0/0/0` |
| `/portfolio` | `True` | `True` | `True` | `True (22)` | `False` | `0/0/0` |
| `/alerts` | `True` | `True` | `False` | `True (0)` | `False` | `0/0/0` |
| `/system-health` | `False` | `False` | `False` | `True (0)` | `False` | `0/0/0` |