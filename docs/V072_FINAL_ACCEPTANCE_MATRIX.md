# ArthaDesk v0.7.2 — Final Acceptance Matrix

- **Release:** `ArthaDesk v0.7.2 — Reliability and Operational Hardening`
- **Timestamp (IST):** `2026-12-18 22:30 IST` (NSE Regular Cash Market CLOSED — next valid NSE trading day `2026-12-21 09:15 IST`)
- **Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent Read-Only Broker Connection · Real Order Execution Disabled)
- **Zero-Fabrication Rule:** All figures below come verbatim from live PostgreSQL 17, Groww Read-Only API records, `pytest` (`90/90`), and Headless Chrome CDP QA (`32` routes × `4` viewports).


| Requirement | Status | Measured Verification Evidence |
|---|---|---|
| Daily Plan full available-data briefing | **PASS** | `/api/v1/market/daily-plan` & `/daily-plan` cover all `4,166` NSE rows (`25` Full Analysis, `31` Partial, `3,932` LTP Only, `177` Unavailable, `1` Mapping Issue) with search, category tabs, sort, pagination & session-aware dates (`2026-12-18` → `2026-12-21`). |
| Per-stock transparent research summaries | **PASS** | All `25` research-eligible stocks compute genuine structure, trend, momentum, RVOL, volatility, S/R, PDH/PDL, VWAP, bullish/bearish scenarios, invalidation & missing evidence labelled `RESEARCH ONLY` / `WATCH — CONFIRMATION REQUIRED` (never green BUY). |
| Unavailable stocks never ranked weak | **PASS** | `177` `DATA_UNAVAILABLE` (`PROVIDER_NO_LTP_RETURNED`) & `1` `MAPPING_ISSUE` (`TATAMOTORS`) explicitly isolated with exact reason. |
| `JPL` verified mapping & detail page | **PASS** | `JPL` verified in `instrument_master` (`NSE:CASH:JPL`, ISIN `INE0BJO01010`, token `766830`, `3,979` Groww candles) — opens `/stock/JPL` with chart, 7 intervals & unified Groww holding card (`12 @ ₹1,119.00`, `+₹3,200.40`). Unmapped-holding fallback unit-tested (`HOLDING FOUND — VERIFIED MARKET INSTRUMENT MAPPING UNAVAILABLE`). |
| `RELIANCE` detail page | **PASS** | Opens `/stock/RELIANCE` (`INE002A01018`, token `2885`, newest 500 bars, 8 intervals, unified Groww holding card `9 @ ₹1,301.20`, `-₹496.80`). |
| All holdings navigable everywhere | **PASS** | `/stock` directory, `/portfolio`, `/sell-opportunities`, `/daily-plan`, and `/stock/[symbol]` quick-switcher all link every holding via canonical `/stock/[symbol]`. |
| Unified portfolio calculations | **PASS** | Single authoritative `get_portfolio_dashboard` (Decimal-safe, non-clipped SQL `max(id)`) drives `/portfolio`, `/stock`, `/stock/[symbol]`, and `/sell-opportunities`. |
| Consistent universe & coverage counts | **PASS** | Single `coverage_service.py` (`/api/v1/market/coverage`) shared by Daily Plan, Stock Directory & Daily Ops (`4,165` eligible, `3,988` LTP `95.75%`, `56` quotes/vol, `25` 5m candles, `177` no-LTP, `1` mapping error). |
| Data freshness honesty | **PASS** | Closed market classifies `3,988/3,988` observations strictly as `LAST_SESSION_CLOSE` (`0` `FRESH_LIVE`). Unit-tested. |
| Market Replay date & zero look-ahead | **PASS** | `RELIANCE` `2026-12-18` starts strictly on `2026-12-18T09:15:00+05:30` (`65` single-source Groww bars, `session_date_verified=True`). Future-mutation & future-deletion unit tests pass bit-for-bit. |
| ML statistical vs economic separation | **PASS** | 10-state separated lifecycle badges, zero-F1 majority-class warnings (`15/24`), **`0 / 24` economically approved**. |
| Severe drift blocks model use | **PASS** | `12 / 24` Pure-Groww models (`PSI 0.3696–0.3776 >= 0.25`) explicitly marked **`DRIFT_BLOCKED`** & blocked from live approval. |
| Honest negative strategy results | **PASS** | All `20 / 20` strategies remain `RESEARCH ONLY` / `REJECTED` (`0 / 20` approved); no thresholds altered. |
| Capital-constrained backtesting | **PASS** | `POST /api/v1/research/backtests/portfolio` enforces cash, max open positions, concentration, no duplicate symbol, daily loss limit, full NSE/Groww charges + 5bps slippage (`-₹6,943.50` / `-6.94%` across 81 constrained trades; `508` overlapping signals rejected). |
| Separated forward-validation counters | **PASS** | `0/30` genuine sessions, `0/100` genuine outcomes, `1` pending, `12` simulator trades strictly isolated (never counted toward gate). |
| Genuine open-market live canary | **PENDING** | Market closed (`22:30 IST` Friday). Immutable `LiveSessionCanaryRecorder` deployed (`0` genuine events); scheduled for next open session (`2026-12-21 09:15 IST`). |
| Notifications 6-state delivery tracking | **PASS** | `EVENT_CREATED / QUEUED / DELIVERY_ATTEMPTED / DELIVERED / DELIVERY_FAILED / CHANNEL_NOT_CONFIGURED` + dedup/cooldown/recovery verified via `pytest` & `GET /api/v1/ops/notifications/status`. |
| Permanent read-only Groww safety | **PASS** | `LIVE_ORDER_EXECUTION_ENABLED=false` enforced in client/API/CI; UI displays `READ-ONLY BROKER CONNECTION / REAL ORDER EXECUTION DISABLED` (`0` occurrences of `§53`). |
| Responsive UI QA (all 32 routes × 4 viewports) | **PASS** | `32` user-facing routes tested across `1440px`, `1024px`, `820px`, `390px` (`128` checks, `0px` overflow) + hydrated screenshot inspection. |
| Documentation agreement | **PASS** | Superseded v0.7.1 claims corrected + all 13 `V072_*.md` reports written from verified outputs (`0` secrets). |
