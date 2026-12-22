# ArthaDesk v0.7.5.1 — Tuesday 22 December 2026 Live Session Readiness Report

- **Evaluated At:** `2026-12-22T09:27:46.125758+05:30` *(Genuine Live NSE Market Open — Opening Range Session)*
- **Active NSE Session:** `2026-12-22` (`LIVE · ORB WINDOW`, `09:15–15:30 IST`)
- **Branch:** `feature/v0.7.5-production-repair` (NOT merged into `main`)
- **Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (permanently enforced; strictly read-only broker)
- **Overall Live Session Readiness:** **`AMBER`** (`GREEN: 15` · `AMBER: 2` · `RED: 0` · `GREY: 0`) — **ZERO RED BLOCKERS!**

## 17-Point Live Session Readiness Checklist (Verified Live 22 Dec 2026 09:27 IST)
| # | Check | Status | Verified Evidence |
|---:|---|---|---|
| 1 | PostgreSQL Connectivity | **GREEN** | 127.0.0.1:5433/stockpredic |
| 2 | FastAPI Connectivity | **GREEN** | API server active; LIVE_ORDER_EXECUTION_ENABLED=false enforced. |
| 3 | Next.js Availability | **GREEN** | http://127.0.0.1:3000 -> HTTP 200 |
| 4 | FCC AI Gateway Connectivity | **GREEN** | http://127.0.0.1:8082/health -> HTTP 200 |
| 5 | Actual AI Provider & Upstream Model | **GREEN** | Active: FCC Server (NVIDIA NIM) · nvidia/nemotron-3.5-lightning-30b-a3b (CONNECTED) |
| 6 | Groww Token Validity | **GREEN** | State: TOKEN VALID · Token valid until 23 Dec 06:00 IST. |
| 7 | Groww Live-Data Entitlement | **GREEN** | Live: True · Historical: True · Portfolio: True |
| 8 | Groww WebSocket Connection | **GREEN** | Status: CONNECTED · Market: OPENING_RANGE_OBSERVATION (CONNECTED alone without ticks is never GREEN) |
| 9 | Active WebSocket Subscriptions | **GREEN** | Active subscriptions: 18 (Equities: 14, Indices: 4) |
| 10 | Last Verified Live Tick | **GREEN** | Last tick: 2026-12-22T03:57:46.084411+00:00 (age: 0.0s · total ticks: 634) |
| 11 | Candle Aggregator & Reconciliation | **AMBER** | Reconciliation: PENDING · Stored candles: 216,017 |
| 12 | Scanner & Dynamic Data Coverage | **GREEN** | Eligible: 4,165 · LTP: 3,989 · Full Quote: 62 · 5m Candles: 30 (never claims all 4,165 fully analysed) |
| 13 | Position Surveillance Worker | **GREEN** | Reconciliation: SYNCED · Cadence: 30s · Last sync: 2026-12-22T03:57:45.973828+00:00 |
| 14 | Alert Persistence & WebSocket Delivery | **AMBER** | DB Alerts: 0 · Active WS clients: 1 · Remote Push: NOT CONFIGURED (honestly AMBER) |
| 15 | System Clock & Asia/Kolkata Time | **GREEN** | Verified IST: 2026-12-22 09:27:46 IST (UTC+05:30) |
| 16 | Daily Market-Session Calendar | **GREEN** | Current: LIVE · ORB WINDOW · Next Trading Session: 2026-12-22 (Regular NSE Cash Session, 09:15–15:30 IST) |
| 17 | Brokerage & Transaction-Cost Configuration | **GREEN** | Schedule: groww_nse_cash_2026_v1 · Verified sample 10x ₹1,000 MIS round-trip charges: ₹27.14 |

## Stage A → E Dynamic Market-Wide Coverage Funnel
- **Stage A — Eligible NSE Cash EQ Universe:** `4,165` eligible (`8,690` excluded with explicit breakdown)
- **Stage B — Rolling LTP Covered:** `3,989` (`groww_rest_ltp`; volume strictly `NULL` — never inferred from LTP)
- **Stage C — Full Quote Covered (Verified Volume):** `62` (dynamically promotes top Stage B LTP movers ahead of static lists)
- **Stage D — 5m Candle Covered:** `30` (auto-promotes open positions → watchlists → emerging LTP movers → core universe)
- **Stage E — Fully Analysed:** `30` (never claims all `4,165` were analysed)

## Real Live-Market Bug Discovered & Fixed During Live Canary (`09:24 → 09:27 IST`)
- During the initial live canary run at `09:24:25 IST`, GrowwFeed had received `444` real WebSocket ticks, yet `preopen_readiness.py` and `position_surveillance.py` reported `WS_CONNECTED_ZERO_TICKS` because `GrowwFeedManager.latest_ticks` is keyed by **`exchange_token`** (values are `TickEvent` dataclasses) rather than `trading_symbol` dicts.
- Fixed in `backend/app/providers/groww/feed.py` (`get_latest_tick_by_symbol(symbol)` + `symbol_tick_counts`), `position_surveillance.py`, `preopen_readiness.py`, and `live_service.py` (added `BELRISE` & `DRREDDY` to core WS subscriptions).
- Immediately re-verified live at `09:27:46 IST`: **`8 / 8` canary symbols streaming `WS_CONNECTED_TICKS_FLOWING`** (`634` live ticks, `0.0s` age).

## Governance & Risk Invariants Preserved
- **ML Models Approved:** `0 / 24` (`NO APPROVED LIVE TRADE SIGNAL` banner enforced)
- **Intraday Strategies Approved:** `0 / 20` (all 11 `/intraday` sections remain strictly research watchlists)
- **Micro-Scalping Strategies Approved:** `0 / 2`
- **Actual Groww Positions:** Reconciled live at `09:27:45 IST` (`SYNCED`, `0` open intraday positions).
