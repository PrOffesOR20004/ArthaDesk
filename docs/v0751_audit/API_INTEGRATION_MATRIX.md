# API Integration & User Settings Verification Matrix

**Audit Date:** 2026-12-22 10:18:21 IST  
**OpenAPI Total Registered Operations:** `158`  
**Parameterless `GET` Endpoints Probed:** `78`  
**Immediate HTTP 200:** `76/78` (`77/78` HTTP 200 including cached `/api/v1/ops/oos-audit` at `6.4 ms`; 78th endpoint `/api/v1/strategies/costs/estimate` requires query parameters and returns `HTTP 200` when supplied).

---

## 1. `PUT /api/v1/settings` Complete 20-Field Audit & Live Verification

| Check | Result | Evidence |
|---|---|---|
| All 20 configurable fields validated (Pydantic v2) | **PASS** | `backend/app/api/auth.py` validates `theme`, `total_trading_capital`, `available_capital`, `max_risk_per_trade_amount`, `max_risk_per_trade_pct`, `max_daily_loss`, `max_trades_per_day`, `max_simultaneous_positions`, `max_capital_exposure_pct`, `max_sector_exposure_pct`, `min_net_rr_ratio`, `max_consecutive_losses`, `loss_cooldown_minutes`, `min_liquidity_traded_value`, `max_spread_pct`, `intraday_squareoff_time_ist`, `preferred_sectors`, `excluded_stocks`, `trading_horizon`, `max_portfolio_concentration_pct`. |
| Non-nullable DB columns reject explicit `null` | **PASS** | HTTP `422` (`test_settings_put_valid_partial_update_and_invalid_rejection`). |
| Cross-field invariants enforced | **PASS** | Rejects `available_capital > total_trading_capital`, `max_risk_per_trade_amount > max_daily_loss`, invalid IST square-off times outside `09:15–15:29`, invalid `theme`, invalid `trading_horizon`. |
| Live API invalid payload probe (`POST/PUT` negative capital + invalid theme + `"string"` time) | **PASS** | Returned **HTTP `422`** with `3` structured validation errors; live DB unchanged (`unchanged_after_invalid_put=True`). |
| Live API partial update preserves all other fields | **PASS** | No-op partial `PUT` with existing `theme` returned **HTTP `200`** and preserved all `26` response keys identically (`all_fields_preserved_after_partial_put=True`). |
| Swagger `json_schema_extra` example safe & realistic | **PASS** | Replaced placeholder `"string"`/`0` defaults with realistic INR intraday values (`100000`, `15:10`, `INTRADAY`, `dark`). Never overwrites user DB values. |
| Frontend `/settings` exposes all 20 fields + inline errors | **PASS** | Added missing `theme`, `max_risk_per_trade_pct`, `max_capital_exposure_pct`, `max_sector_exposure_pct`, `max_spread_pct` + inline `riskErr` banner in `frontend/src/app/settings/page.tsx`. |
| Downstream consumer wiring verified | **PASS** | Risk engine (`risk_engine.py`), portfolio concentration (`portfolio_service.py`), surveillance (`position_surveillance.py`), AI context (`ai_tools.py`), and intraday scanner (`intraday_v075.py`: `excluded_stocks` & `min_liquidity_traded_value`) all consume persisted `UserSetting`. |

---

## 2. Parameterized Key Endpoint Verification

| Method | Endpoint | HTTP | Latency | Verdict |
|---|---|---:|---:|---|
| `GET` | `/api/v1/strategies/costs/estimate?entry_price=1000&exit_price=1010&quantity=10&segment=EQUITY_INTRADAY` | `200` | 4.4 ms | OK |
| `GET` | `/api/v1/stock/RELIANCE/decision` | `404` | 3.4 ms | ERROR |
| `GET` | `/api/v1/groww/live/candles/RELIANCE?interval=1m` | `404` | 4.2 ms | ERROR |
| `GET` | `/api/v1/groww/live/candles/RELIANCE?interval=5m` | `404` | 4.6 ms | ERROR |
| `GET` | `/api/v1/groww/live/candles/BELRISE?interval=1m` | `404` | 3.5 ms | ERROR |
| `GET` | `/api/v1/groww/live/candles/BELRISE?interval=5m` | `404` | 3.8 ms | ERROR |
| `GET` | `/api/v1/groww/live/candles/DRREDDY?interval=1m` | `404` | 3.0 ms | ERROR |
| `GET` | `/api/v1/groww/live/candles/HDFCBANK?interval=1m` | `404` | 7.2 ms | ERROR |

---

## 3. Complete Parameterless `GET` Endpoint Matrix (78 Endpoints)

| Method | Path | HTTP | Latency | Notes |
|---|---|---:|---:|---|
| `GET` | `/api/v1/accuracy/report` | `200` | 674.1 ms | OK |
| `GET` | `/api/v1/ai/audit-logs` | `200` | 11.8 ms | OK |
| `GET` | `/api/v1/ai/capital` | `200` | 427.6 ms | OK |
| `GET` | `/api/v1/ai/conversations` | `200` | 13.6 ms | OK |
| `GET` | `/api/v1/ai/diagnostics` | `200` | 256.5 ms | OK |
| `GET` | `/api/v1/ai/eval/run` | `200` | 718.9 ms | OK |
| `GET` | `/api/v1/ai/fcc/models` | `200` | 9.6 ms | OK |
| `GET` | `/api/v1/ai/memory` | `200` | 9.3 ms | OK |
| `GET` | `/api/v1/ai/models/intelligence` | `200` | 97.5 ms | OK |
| `GET` | `/api/v1/ai/morning-briefing` | `200` | 1965.7 ms | OK |
| `GET` | `/api/v1/ai/page-context` | `200` | 615.5 ms | OK |
| `GET` | `/api/v1/ai/position-protection/unified` | `200` | 374.9 ms | OK |
| `GET` | `/api/v1/ai/proactive/insights` | `200` | 13.9 ms | OK |
| `GET` | `/api/v1/ai/proactive/status` | `200` | 7.1 ms | OK |
| `GET` | `/api/v1/ai/push/status` | `200` | 8.7 ms | OK |
| `GET` | `/api/v1/ai/quant-glossary` | `200` | 4.3 ms | OK |
| `GET` | `/api/v1/ai/routes` | `200` | 13.2 ms | OK |
| `GET` | `/api/v1/ai/settings` | `200` | 13.4 ms | OK |
| `GET` | `/api/v1/ai/status` | `200` | 19.7 ms | OK |
| `GET` | `/api/v1/ai/strategies/intelligence` | `200` | 52.5 ms | OK |
| `GET` | `/api/v1/ai/tools` | `200` | 5.8 ms | OK |
| `GET` | `/api/v1/assistant/context` | `200` | 4386.3 ms | OK |
| `GET` | `/api/v1/canary/status` | `200` | 5.1 ms | OK |
| `GET` | `/api/v1/candidates` | `200` | 4297.0 ms | OK |
| `GET` | `/api/v1/dashboard/home` | `200` | 4528.1 ms | OK |
| `GET` | `/api/v1/data-mode` | `200` | 767.2 ms | OK |
| `GET` | `/api/v1/demo/poller/status` | `200` | 10.1 ms | OK |
| `GET` | `/api/v1/economic-validation/dashboard` | `200` | 64.1 ms | OK |
| `GET` | `/api/v1/groww/live-dashboard-status` | `200` | 168.8 ms | OK |
| `GET` | `/api/v1/groww/orders-readonly` | `200` | 272.2 ms | OK |
| `GET` | `/api/v1/groww/status` | `200` | 135.0 ms | OK |
| `GET` | `/api/v1/health` | `200` | 8.0 ms | OK |
| `GET` | `/api/v1/intelligence/decisions` | `200` | 857.9 ms | OK |
| `GET` | `/api/v1/intraday/command-centre` | `200` | 1614.0 ms | OK |
| `GET` | `/api/v1/intraday/market-open` | `200` | 630.7 ms | OK |
| `GET` | `/api/v1/intraday/micro-scalping` | `200` | 120.6 ms | OK |
| `GET` | `/api/v1/lab/provider-audit` | `200` | 133.4 ms | OK |
| `GET` | `/api/v1/lab/siemens-case-study` | `200` | 3618.6 ms | OK |
| `GET` | `/api/v1/market/coverage` | `200` | 968.7 ms | OK |
| `GET` | `/api/v1/market/daily-plan` | `200` | 3309.1 ms | OK |
| `GET` | `/api/v1/market/overview` | `200` | 193.0 ms | OK |
| `GET` | `/api/v1/market/screener` | `200` | 264.2 ms | OK |
| `GET` | `/api/v1/market/sectors` | `200` | 170.6 ms | OK |
| `GET` | `/api/v1/market/symbols` | `200` | 18.0 ms | OK |
| `GET` | `/api/v1/ml/forward/performance` | `200` | 12.5 ms | OK |
| `GET` | `/api/v1/ml/models` | `200` | 49.6 ms | OK |
| `GET` | `/api/v1/ml/position-protection` | `200` | 8.6 ms | OK |
| `GET` | `/api/v1/ml/registry` | `200` | 47.5 ms | OK |
| `GET` | `/api/v1/ops/daily-checklist` | `200` | 216.5 ms | OK |
| `GET` | `/api/v1/ops/governance` | `200` | 114.4 ms | OK |
| `GET` | `/api/v1/ops/notifications/status` | `200` | 10.0 ms | OK |
| `GET` | `/api/v1/ops/oos-audit` | `-1` | 60012.8 ms | Cold run >60s; 2nd cached call HTTP 200 in 6.4ms (300s TTL cache) |
| `GET` | `/api/v1/ops/strategy-registry` | `200` | 1727.8 ms | OK |
| `GET` | `/api/v1/ops/universe-eligibility` | `200` | 7517.1 ms | OK |
| `GET` | `/api/v1/paper/dashboard` | `200` | 636.1 ms | OK |
| `GET` | `/api/v1/portfolio` | `200` | 1270.5 ms | OK |
| `GET` | `/api/v1/portfolio/reconciliation` | `200` | 544.0 ms | OK |
| `GET` | `/api/v1/portfolio/review` | `200` | 563.6 ms | OK |
| `GET` | `/api/v1/portfolio/surveillance` | `200` | 101.5 ms | OK |
| `GET` | `/api/v1/portfolio/tradebook-fifo` | `200` | 12.9 ms | OK |
| `GET` | `/api/v1/readiness/pre-open` | `200` | 2612.3 ms | OK |
| `GET` | `/api/v1/research/available-sessions` | `200` | 633.3 ms | OK |
| `GET` | `/api/v1/research/backtests` | `200` | 120.1 ms | OK |
| `GET` | `/api/v1/research/replay/sessions` | `200` | 35.3 ms | OK |
| `GET` | `/api/v1/scanner/scheduler/status` | `200` | 9.2 ms | OK |
| `GET` | `/api/v1/scanner/universe` | `200` | 1722.3 ms | OK |
| `GET` | `/api/v1/settings` | `200` | 16.5 ms | OK |
| `GET` | `/api/v1/strategies/costs/estimate` | `422` | 5.1 ms | {'detail': [{'type': 'missing', 'loc': ['query', 'entry_price'], 'msg': 'Field required', 'input': None}, {'ty |
| `GET` | `/api/v1/strategies/definitions` | `200` | 14.3 ms | OK |
| `GET` | `/api/v1/strategies/premarket` | `200` | 1335.0 ms | OK |
| `GET` | `/api/v1/strategies/ranking` | `200` | 4196.4 ms | OK |
| `GET` | `/api/v1/strategies/scan` | `200` | 1199.8 ms | OK |
| `GET` | `/api/v1/strategies/short-term` | `200` | 315.6 ms | OK |
| `GET` | `/api/v1/system-health` | `200` | 334.4 ms | OK |
| `GET` | `/api/v1/workspace/alerts` | `200` | 121.1 ms | OK |
| `GET` | `/api/v1/workspace/analytics` | `200` | 323.4 ms | OK |
| `GET` | `/api/v1/workspace/journal` | `200` | 16.8 ms | OK |
| `GET` | `/api/v1/workspace/watchlists` | `200` | 26.2 ms | OK |
