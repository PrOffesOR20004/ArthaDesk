# ArthaDesk — Master System Integration & Production Readiness Audit

**Audit Release:** `v0.7.5.1` Full System Audit  
**Executed:** 2026-12-22 10:18:21 IST (Genuine Live NSE Regular Session — Tuesday, 22 December 2026)  
**Git Branch:** `feature/v0.7.5-production-repair` (`main` untouched; pre-audit tag `v0.7.5.1-pre-audit` pushed to `arthadesk-backup`)  
**PostgreSQL Pre-Audit Backup:** `C:\Users\Hp\ArthaDesk_Backups\v0751_audit\stockpredic_pre_audit.dump` (`6,939,903` bytes)  
**Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (permanently enforced across config, Groww client, API layer, AI tool registry, UI, and regression tests — **0 broker order-write paths**)

---

## Executive Verdict

| Domain | Status | Evidence Summary |
|---|---|---|
| **Software Platform & Live Market Operations** | **GREEN** | `124/124` backend pytest, `3/3` Vitest, `0` TS errors, `37/37` Next.js production build routes, `18/18` desktop+mobile Chrome CDP pages with `0` console/page/HTTP errors, `77/78` parameterless GET routes HTTP 200 (78th requires query params and returns HTTP 200 when passed). |
| **Groww Read-Only Live Market & Broker Data** | **GREEN** | Token valid until `23 Dec 06:00 IST`; Live/Historical/Portfolio entitlements verified; 2-cycle 10s live NSE canary passed (`8/8` symbols advancing WS ticks, LTP & verified volume); `5m` live-vs-historical candle reconciliation `VERIFIED` (`9/9` bars matched, `0` divergent); actual Groww holdings (`2`), open intraday positions (`2`), closed today (`3`), and verified margins (`₹1,488.80` clear cash / `₹568.02` free MIS) reconciled. |
| **User Settings API & Integration** | **GREEN** | `PUT /api/v1/settings` hardened with strict Pydantic v2 validation across all 20 configurable fields; invalid payloads rejected with HTTP `422` without mutating DB; partial updates preserve untouched fields; frontend `/settings` exposes all 20 fields with inline error display; `/intraday` enforces persisted `excluded_stocks` and `min_liquidity_traded_value`. |
| **FCC Server + NVIDIA NIM AI Assistant** | **GREEN** | Local FCC Server (`127.0.0.1:8082`) `HTTP 200 healthy`; `819` models discovered (`66` NVIDIA NIM, `746` OpenRouter); active primary `nvidia/nemotron-3.5-lightning-30b-a3b` executed live tool calls (`get_portfolio_summary`, `navigate_app`, `get_system_diagnostics`) over `/api/v1/ai/chat` and `/api/v1/ai/chat/stream` (`20+` SSE events). Local Ollama `gemma3:1b` fallback connected. |
| **NSE Market Coverage & Candle Formation** | **AMBER** | Full Stage A→B breadth verified: `4,165` eligible NSE EQ → `3,989` LTP (`95.77%`). Stage C dynamic deep-quote promotion succeeded `55/55` (`0` failed) expanding to `104` full quotes & `63` 5m candle symbols (`54` strategy-evaluated). `4,108–4,111` remaining symbols are honestly labelled `INSUFFICIENT DATA` (never ranked as weak). Live `5m` reconciliation `VERIFIED` (`9/9`); `1m` historical reconciliation lags (`PENDING`). |
| **Notifications & Remote Push** | **AMBER** | In-app DB alert persistence (`18` rows) and WebSocket broadcast (`5` live clients) verified; remote browser/Telegram/WebPush delivery is `NOT CONFIGURED` (honestly shown `AMBER`, never falsely `GREEN`). |
| **ML Models (24) & Trading Strategies (20 + 2 Micro-Scalp)** | **NOT APPROVED** | All `24/24` ML artifacts load cleanly with exact feature parity (`18` statistically validated, `6` rejected; `12` Groww-trained models show severe PSI drift `>= 0.25` and are blocked). **0/24 ML models, 0/20 intraday strategies, and 0/2 micro-scalping strategies pass economic net-expectancy approval after Indian statutory charges + spread + slippage.** All signals remain strictly `WATCHLIST / RESEARCH ONLY`. |

---

## 15-Component System Integration Inventory

| Component | Expected | Actual (Verified 22 Dec 2026 Live Session) | Status | Problem Identified | Fix Applied / Remaining Action |
|---|---|---|---|---|---|
| **Frontend (Next.js 15)** | Connected, zero runtime errors | `127.0.0.1:3000` prod build (`37/37` routes), `18/18` CDP desktop+mobile passes, `0` React/console/HTTP errors | **GREEN** | `/settings` lacked 5 of 20 fields & inline error display; `/dashboard` progressive paint briefly shows `0` coverage until `/dashboard/home` resolves | Added all 5 missing fields + inline error banner to `frontend/src/app/settings/page.tsx` and rebuilt production bundle |
| **FastAPI Backend** | Operational, all routes healthy | `127.0.0.1:8000` active, `124/124` pytest pass, `77/78` parameterless GET HTTP 200 (+ 78th passes with query params) | **GREEN** | P1 `HTTP 500` on `GET /api/v1/dashboard/home` (`AlertHistory.is_read` AttributeError); P2 >25s timeout on `GET /api/v1/ops/oos-audit` | Fixed `a.acknowledged` in `backend/app/api/v070_terminal.py:146`; added 300s TTL cache in `backend/app/api/ml_lab.py` (`6.4ms` cached) |
| **PostgreSQL 17** | Connected, intact records | `127.0.0.1:5433/stockpredic` connected; `12,855` instruments, `250,395` OHLCV candles, `65,061` observations, `22` backtests | **GREEN** | None (backup verified: `6,939,903` bytes) | Preserved 100% of existing data; zero destructive migrations |
| **Groww REST API** | Authenticated, read-only | `TOKEN VALID` (expires `2026-12-23 06:00 IST`); Live/Historical/Portfolio/Margins HTTP 200; `8/8` canary REST quotes & volumes verified | **GREEN** | None | Read-only barrier verified across client, routes, AI tools, and tests |
| **Groww WebSocket** | Live ticks advancing | `CONNECTED`, `18` active subs (`14` EQ + `4` Indices), `13,895+` cumulative ticks, `8/8` canary symbols advancing ticks/LTP/vol over 10s window | **GREEN** | None | Verified `LIVE_SESSION` tick freshness (`age < 1s`) |
| **FCC Server (:8082)** | Connected gateway | `http://127.0.0.1:8082/health` → `HTTP 200 healthy`, `819` models discovered via `/v1/models` | **GREEN** | None | Verified live end-to-end chat & SSE streaming |
| **NVIDIA NIM (via FCC)** | Actual upstream model | `nvidia/nemotron-3.5-lightning-30b-a3b` active (`66` NIM models discovered); native tool calls + live SSE verified | **GREEN** | None | Verified real portfolio & diagnostics tool execution |
| **Ollama Fallback** | Operational if enabled | `http://127.0.0.1:11434` `CONNECTED`, `gemma3:1b` (`4` local models installed) | **GREEN** | None | Confirmed available as local fallback without touching primary FCC routing |
| **Market Scanner** | Dynamic NSE EQ coverage | `4,165` eligible → `3,989` LTP (`95.77%`) → `104` full quotes (`55/55` dynamic Stage C run ok) → `63` 5m candles → `54` analysed | **AMBER** | `/intraday` scanner did not enforce `UserSetting.excluded_stocks` or `min_liquidity_traded_value`; deep candle coverage is `63/4,165` | Wired `UserSetting` into `backend/app/api/intraday_v075.py`; remaining `4,108` honestly disclosed as `INSUFFICIENT DATA` |
| **Candle Aggregator** | Live 1m/5m formation & reconciliation | `923` 1m + `242` 5m Groww candles today across `49` symbols; `5m` reconcile `VERIFIED` (`9/9` matched, `0` divergent) | **AMBER** | `1m` historical reconciliation returns `PENDING` (`0` overlap due to broker 1m history lag) | Documented transparently; never fabricates or mutates completed candles |
| **ML Models (24)** | Validated & governance-gated | `24/24` artifacts exist & exact feature parity; `18` stat validated, `6` rejected; `12` Groww models blocked by PSI drift (`>= 0.25`) | **NOT APPROVED** | `0/24` economically validated; live drift active | Governance lock preserved (`0` live approvals; thresholds NOT weakened) |
| **Strategy Engine (20 + 2)** | Independently evaluated | `20` intraday + `2` micro-scalping strategies backtested after full Indian costs | **NOT APPROVED** | `0/20` intraday & `0/2` micro-scalp economically approved (micro-scalp net `-₹7,567.99` on `RELIANCE`) | All strategy outputs strictly gated to `WATCHLIST / RESEARCH ONLY` |
| **Position Surveillance** | Actual broker positions monitored | `RECONCILIATION: SYNCED` (30s cadence); `2` open actual MIS positions + `3` closed today + `2` demat holdings + verified margins (`₹568.02` free MIS) | **GREEN** | None | Strict separation from paper simulator (`6` paper positions / `12` paper trades) |
| **Notifications** | Working alert delivery | `18` persisted alerts in `alert_history`; `5` live WebSocket alert clients active | **AMBER** | External WebPush / Telegram remote channels `NOT CONFIGURED` | Honestly marked `AMBER` on `/system-health` |
| **User Settings** | Persisted, validated, applied | `20` configurable fields validated via Pydantic v2; live `422` rejection + partial-update preservation verified | **GREEN** | Previously lacked validation, rejected nothing, allowed `null` on non-nullable columns, missed 5 UI fields | Fixed backend schema/handler (`auth.py`), frontend UI (`settings/page.tsx`), scanner consumer (`intraday_v075.py`), and added pytest coverage |

---

## PostgreSQL Database Inventory (Verified 22 Dec 2026)

| Table | Verified Row Count | Notes |
|---|---|---|
| `instrument_master` | **12,855** (`4,388` NSE CASH) | Synced from official Groww instrument CSV (`4,165` eligible NSE EQ after ETF/Index/incomplete exclusion) |
| `ohlcv_candles` | **250,395** | Includes `1,165` Groww candles formed/ingested today (`2026-12-22 09:15+ IST`) across `49` symbols |
| `market_observations` | **65,061** | Provenance-tagged quote/LTP observations |
| `ml_model_artifacts` | **24** | `12` Groww-trained + `12` Yahoo research |
| `ml_forward_predictions` | **4** | Immutable forward prediction logs |
| `backtest_results` | **22** | Persisted cost-adjusted backtest runs |
| `strategy_definitions` | **6** | Registered core DB strategy definitions (`20` full intraday suite + `2` micro-scalp in code catalog) |
| `actual_groww_holdings` | **2** | Actual demat holdings (`JPL`, `RELIANCE`) — never mixed with paper |
| `actual_groww_positions` | **5** | `2` open + `3` closed today (reconciled from Groww) |
| `alert_history` | **18** | Persisted deduplicated surveillance alerts |
| `data_quality_logs` | **103** | Provider & candle anomaly audit trail |
| `paper_orders` / `paper_positions` / `paper_trades` | **14 / 6 / 12** | Strictly isolated paper-trading simulator |
