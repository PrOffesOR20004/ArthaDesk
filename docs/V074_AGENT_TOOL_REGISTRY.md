# ArthaDesk v0.7.4 — Agent Tool Registry & Permission Enforcement

- **Source Module:** `backend/app/ai/tools/arthadesk_tools.py`
- **Live Discovery Endpoint:** `GET /api/v1/ai/tools`
- **Total Registered Allowlisted Tools:** **`14`**
- **Broker Order-Write Tools Registered:** **`0`** (permanently forbidden; regression-tested in `test_zero_broker_order_write_tools_and_permission_enforcement`)
- **Audit Trail:** Every invocation is recorded in PostgreSQL table `ai_tool_audit_logs` (`35` live verified audit records during v0.7.4 testing) with redacted arguments, action class, status, confirmation flag, and execution duration in milliseconds.

## 1. Complete 14-Tool Allowlist

| # | Tool Name | Action Class | Confirmation Required | Capability & Read-Only Scope |
|---|---|---|---|---|
| 1 | `get_market_overview` | **Class A (Read-Only)** | No | Live NSE session state, benchmark indices, breadth, sector performance & coverage |
| 2 | `get_stock_analysis` | **Class A (Read-Only)** | No | Verified stock quote, candles, technical indicators, data quality & eligibility |
| 3 | `compare_stocks` | **Class A (Read-Only)** | No | Side-by-side verified comparison of up to 4 NSE symbols |
| 4 | `get_portfolio_summary` | **Class A (Read-Only)** | No | Actual Groww delivery holdings, invested/current value, unrealised P&L & concentration |
| 5 | `get_position_protection_status` | **Class A (Read-Only)** | No | 3-domain protection audit (Actual Groww Holdings, Manual Positions, Paper Positions) |
| 6 | `get_governance_and_strategies` | **Class A (Read-Only)** | No | Exact ML model approval counts (`0/24`), drift blocks (`12/24`), zero-F1 warnings (`15/24`), strategies (`0/20`) |
| 7 | `get_system_health` | **Class A (Read-Only)** | No | PostgreSQL, Groww auth status, proactive monitor & AI provider diagnostics |
| 8 | `get_alerts_and_insights` | **Class A (Read-Only)** | No | Unacknowledged workspace alerts & proactive insights (real vs simulated flagged) |
| 9 | `get_coverage_summary` | **Class A (Read-Only)** | No | Canonical NSE EQ universe coverage breakdown (`4,165` eligible, `3,988` LTP, exclusions) |
| 10 | `search_web_public` | **Class A (Read-Only)** | No | Optional public web search with prompt-injection sanitization & secret redaction |
| 11 | `navigate_app` | **Class B (Safe UI Action)** | No | Resolves target screen against live discovered Next.js routes (`31` routes) and emits clickable UI action |
| 12 | `save_holding_protection_plan` | **Class C (Confirmed Draft)** | **Yes (Explicit Preview)** | Saves read-only Stop-Loss / Target alert plan on local DB ONLY (never places Groww order) |
| 13 | `create_price_alert_rule` | **Class C (Confirmed Draft)** | **Yes (Explicit Preview)** | Creates local `AlertRule` for proactive price monitoring (never places Groww order) |
| 14 | `acknowledge_alert` | **Class C (Confirmed Draft)** | **Yes (Explicit Preview)** | Marks a local proactive insight or alert acknowledged after user confirmation |

## 2. Permanently Blocked / Forbidden Tools (Class D — Hard Denylist)

`FORBIDDEN_TOOL_NAMES` in `backend/app/ai/safety_guard.py` explicitly rejects any broker execution, order modification, cancellation, credential retrieval, SQL execution, or shell execution tool (`place_order`, `place_groww_order`, `buy_stock`, `sell_stock`, `modify_order`, `cancel_order`, `execute_trade`, `run_shell`, `read_secrets`, etc.) with `PermissionError` (`HTTP 403`).
