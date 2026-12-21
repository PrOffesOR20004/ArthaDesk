# ArthaDesk v0.7.5.1 — Tuesday 22 December 2026 Live Session Readiness Report

- **Evaluated At:** `2026-12-21T23:14:51.918288+05:30`
- **Target NSE Session:** `2026-12-22` (`Regular NSE Cash Session, 09:15–15:30 IST`)
- **Branch:** `feature/v0.7.5-production-repair` (NOT merged into `main`)
- **Pre-v0.7.5.1 Baseline Commit:** `420dfe8e3f0297091db833077a830562c9abac94` (Tag `v0.7.4.1-pre-v0.7.5` preserved)
- **Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (permanently enforced; strictly read-only broker)
- **Overall Pre-Open Readiness Right Now:** **`RED`** (`GREEN: 9` · `AMBER: 7` · `RED: 1` · `GREY: 0`)

> **Honest Disclosure:** Two mandatory morning actions are required after 06:00 IST on Tuesday 22 December 2026 before live trading begins:
> 1. **Start FCC Server (`http://127.0.0.1:8082`)** (currently `RED` / unreachable; Ollama local fallback is active).
> 2. **Renew Groww Daily API Key Approval after 06:00 IST** on `https://groww.in/trade-api/api-keys` (current token expires at `2026-12-22T06:00:00+05:30`, before the `09:15 IST` market open) and click **Test Connection** on `/groww-connection`.

## 17-Point Pre-Open System Readiness Checklist
| # | Check | Status | Verified Evidence |
|---:|---|---|---|
| 1 | PostgreSQL Connectivity | **GREEN** | 127.0.0.1:5433/stockpredic |
| 2 | FastAPI Connectivity | **GREEN** | API server active; LIVE_ORDER_EXECUTION_ENABLED=false enforced. |
| 3 | Next.js Availability | **GREEN** | http://127.0.0.1:3000 -> HTTP 200 |
| 4 | FCC AI Gateway Connectivity | **RED** | FCC Server unreachable at http://127.0.0.1:8082 (ConnectTimeout: ). Start FCC Server before 08:45 IST. |
| 5 | Actual AI Provider & Upstream Model | **AMBER** | Active: Ollama (Local LLM) · gemma3:1b (CONNECTED) |
| 6 | Groww Token Validity | **AMBER** | State: TOKEN VALID · Current token valid until 2026-12-22T06:00:00+05:30, which expires BEFORE next NSE open (22 Dec 09:15 IST) — renew daily approval after 06:00 IST! |
| 7 | Groww Live-Data Entitlement | **GREEN** | Live: True · Historical: True · Portfolio: True |
| 8 | Groww WebSocket Connection | **AMBER** | Status: DISCONNECTED · Market: CLOSED_OVERNIGHT (CONNECTED alone without ticks is never GREEN) |
| 9 | Active WebSocket Subscriptions | **AMBER** | Active subscriptions: 0 (Equities: 0, Indices: 0) |
| 10 | Last Verified Live Tick | **AMBER** | No live WebSocket ticks received in current server process. |
| 11 | Candle Aggregator & Reconciliation | **AMBER** | Reconciliation: PENDING · Stored candles: 216,017 |
| 12 | Scanner & Dynamic Data Coverage | **GREEN** | Eligible: 4,165 · LTP: 3,989 · Full Quote: 61 · 5m Candles: 30 (never claims all 4,165 fully analysed) |
| 13 | Position Surveillance Worker | **GREEN** | Reconciliation: SYNCED · Cadence: 30s · Last sync: 2026-12-21T17:44:51.765280+00:00 |
| 14 | Alert Persistence & WebSocket Delivery | **AMBER** | DB Alerts: 0 · Active WS clients: 1 · Remote Push: NOT CONFIGURED (honestly AMBER) |
| 15 | System Clock & Asia/Kolkata Time | **GREEN** | Verified IST: 2026-12-21 23:14:51 IST (UTC+05:30) |
| 16 | Daily Market-Session Calendar | **GREEN** | Current: CLOSED / OVERNIGHT · Next Trading Session: 2026-12-22 (Regular NSE Cash Session, 09:15–15:30 IST) |
| 17 | Brokerage & Transaction-Cost Configuration | **GREEN** | Schedule: groww_nse_cash_2026_v1 · Verified sample 10x ₹1,000 MIS round-trip charges: ₹27.14 |

## Stage A → E Dynamic Market-Wide Coverage Funnel
- **Stage A — Eligible NSE Cash EQ Universe:** `4,165` eligible (`8,690` excluded with explicit breakdown)
- **Stage B — Rolling LTP Covered:** `3,989` (`groww_rest_ltp`; volume strictly `NULL` — never inferred from LTP)
- **Stage C — Full Quote Covered (Verified Volume):** `61` (now dynamically promotes top Stage B LTP movers ahead of static lists!)
- **Stage D — 5m Candle Covered:** `30` (auto-promotes open positions → watchlists → emerging LTP movers → core universe inside the live scanner loop)
- **Stage E — Fully Analysed:** `30` (never claims all `4,165` were analysed)

## Governance & Risk Invariants Preserved
- **ML Models Approved:** `0 / 24` (`NO APPROVED LIVE TRADE SIGNAL` banner displayed prominently on `/intraday`)
- **Intraday Strategies Approved:** `0 / 20` (all 11 `/intraday` opportunity sections are strictly research watchlists)
- **Micro-Scalping Strategies Approved:** `0 / 2` (break-even before/after costs and qty-1 charge drag disclosed)
- **Actual Groww Capital & Positions:** Reconciled live (`SYNCED`, `0` open / `4` closed MIS trades on 2026-12-21, `₹1,620.96` clear cash / `₹1,488.62` MIS balance on 2026-12-21 — explicitly timestamped as historical until refreshed live on 22 Dec).

## Verification Classification
- **Implemented:** 7-state Groww auth, 17-point readiness checklist, 5-tier dynamic Stage C/D promotion, 11-section `/intraday` decision centre, 10-state position intelligence + 4-part briefing + natural voice + unchanged-HOLD anti-spam, controlled 8-symbol canary engine.
- **Unit & Integration Tested:** **`122 / 122` backend pytest PASSED** (`28.78s`), **`3 / 3` frontend Vitest PASSED** (`346ms`).
- **Browser & Build Verified:** `tsc --noEmit` (`0` errors), `next build` (`37/37` routes), Headless Chrome CDP (`0` errors / `0` overflow).
- **Verified Against Groww (Read-Only):** Holdings, Positions (cross-exchange netted), Orders, Margins, and `8/8` REST Quotes + Historical Candles.
- **Verified During Genuine Live NSE Session:** **`PENDING`** — Tuesday 22 December 2026 `09:15–15:30 IST`.
