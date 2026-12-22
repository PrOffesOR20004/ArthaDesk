# Live Position Monitoring Verification (Actual Groww Intraday)

**Captured:** 2026-12-22T10:49:49.797277+05:30  
**Reconciliation Status:** **`SYNCED`**  
**Open Actual Groww Intraday Positions:** **`2`** | **Closed Today:** **`3`**  
**WebSocket Subscription Priority:** Open Groww positions (`KROSS`, `TONBO`) are subscribed **first** ahead of holdings, core universe, and indices, and are NEVER filtered out by scanner liquidity rules or `excluded_stocks`.

| Symbol | Exchange | Side | Qty | Avg Entry | Live LTP | Source & Age | Gross P&L | Est Net P&L | VWAP | Severity | State | Action | Stale? |
|---|---|---|---:|---:|---:|---|---:|---:|---:|---|---|---|---:|
| `KROSS` | `NSE` | `BUY` | 2 | ₹276.95 | **₹275.3** | `groww_ws_ltp` (0.1s) | ₹-3.3 | **₹-15.3** | ₹271.47 | `WATCH` | `CAUTION` | **`HOLD WITH CAUTION`** | `False` |
| `TONBO` | `BSE/NSE` | `BUY` | 2 | ₹1868.5 | **₹1906.6** | `groww_ws_ltp` (0.8s) | ₹76.2 | **₹63.06** | ₹1836.84 | `INFO` | `MONITORING_OK` | **`HOLD`** | `False` |

### Exchange-Split Reconciliation Proof (`TONBO`)
- `TONBO` combines `BSE` + `NSE` legs sharing `ISIN INE0LDG01026` (`MIS`), netted cleanly to **remaining `net_quantity=2`**, average entry **`₹1,868.50`**, deduplicated realised partial-exit P&L **`₹34.40`**, and live streaming over `NSE-TONBO` (`exchange_token=766788`).
- Regression test verified in `backend/tests/test_v0752_position_risk_voice_and_alerts.py::test_scenarios_6_and_7_partial_exit_and_exchange_split_netting`.

### UI Visibility
Prominent **`MY LIVE POSITIONS (Actual Groww Intraday)`** panel (`frontend/src/components/LivePositionsPanel.tsx`) is mounted at the top of `/dashboard`, `/intraday`, and `/portfolio`, showing live ticking prices, P&L, exposure, VWAP, SL/Target sources, trend/momentum, missing inputs, severity badges, and Voice/Alert controls.
