# ArthaDesk v0.7.5.1 — Controlled Read-Only Canary Results

- **Executed At:** `2026-12-21T23:14:56.638443+05:30`
- **Canary Mode:** **`PRE_SESSION_DRY_RUN_MARKET_CLOSED`**
- **Genuine Open-Market Canary Status:** **`PENDING`** *(NEVER marked passed while NSE is closed!)*
- **Market Phase at Execution:** `CLOSED / OVERNIGHT` (`is_open=False`)
- **Groww Connection State:** `TOKEN VALID`
- **WebSocket Connected / Subscriptions / Live Ticks:** `False` / `0` / `0`
- **Verdict:** Pre-session dry-run completed while NSE is closed (CLOSED / OVERNIGHT). REST quotes: 8/8, Verified volume: 8/8, 5m candles: 8/8, 1m candles: 8/8. Genuine Open-Market Live Canary remains PENDING until Tuesday 22 Dec 2026 09:15 IST.

## 8-Instrument Read-Only Probe Results (`POST /api/v1/readiness/canary`)
| Symbol | Groww Symbol | Exchange Token | Last Verified LTP (₹) | Verified Volume | 1m / 5m Bars | VWAP (₹) | State Flags |
|---|---|---|---:|---:|---:|---:|---|
| `RELIANCE` | `NSE-RELIANCE` | `2885` | 1235.5 | 11,049,162 | 375 / 150 | 1234.8 | `REST_QUOTE_OK · STALE_OBSERVATION · HISTORICAL_CANDLE_OK · LIVE_CANDLE_FORMING · LIVE_CANDLE_COMPLETED` |
| `HDFCBANK` | `NSE-HDFCBANK` | `1333` | 868.45 | 17,151,605 | 375 / 150 | 876.67 | `REST_QUOTE_OK · STALE_OBSERVATION · HISTORICAL_CANDLE_OK · LIVE_CANDLE_FORMING · LIVE_CANDLE_COMPLETED` |
| `ICICIBANK` | `NSE-ICICIBANK` | `4963` | 1624.4 | 9,153,831 | 375 / 150 | 1650.07 | `REST_QUOTE_OK · STALE_OBSERVATION · HISTORICAL_CANDLE_OK · LIVE_CANDLE_FORMING · LIVE_CANDLE_COMPLETED` |
| `SBIN` | `NSE-SBIN` | `3045` | 1083.0 | 9,548,100 | 375 / 150 | 1092.99 | `REST_QUOTE_OK · STALE_OBSERVATION · HISTORICAL_CANDLE_OK · LIVE_CANDLE_FORMING · LIVE_CANDLE_COMPLETED` |
| `INFY` | `NSE-INFY` | `1594` | 1115.0 | 4,807,164 | 375 / 150 | 1114.18 | `REST_QUOTE_OK · STALE_OBSERVATION · HISTORICAL_CANDLE_OK · LIVE_CANDLE_FORMING · LIVE_CANDLE_COMPLETED` |
| `TCS` | `NSE-TCS` | `11536` | 2513.7 | 3,171,974 | 375 / 150 | 2502.79 | `REST_QUOTE_OK · STALE_OBSERVATION · HISTORICAL_CANDLE_OK · LIVE_CANDLE_FORMING · LIVE_CANDLE_COMPLETED` |
| `BELRISE` | `NSE-BELRISE` | `757102` | 279.67 | 159,433,591 | 375 / 150 | 271.14 | `REST_QUOTE_OK · STALE_OBSERVATION · HISTORICAL_CANDLE_OK · LIVE_CANDLE_COMPLETED` |
| `DRREDDY` | `NSE-DRREDDY` | `881` | 1327.0 | 7,212,540 | 375 / 150 | 1332.32 | `REST_QUOTE_OK · STALE_OBSERVATION · HISTORICAL_CANDLE_OK · LIVE_CANDLE_COMPLETED` |

## Isolated Position Surveillance Test Fixture (Zero Fake Groww Trades)
- **Domain:** `SEPARATE_TEST_FIXTURE_ONLY (NOT AN ACTUAL GROWW POSITION)`
- **Real Open Groww Positions:** `0`
- **HOLD Scenario:** `HOLD` (`passed=True`)
- **STOP-LOSS CROSSED Scenario:** `STOP-LOSS CROSSED` (`passed=True`)

## 25-Point Live Session Acceptance Matrix (Section 17)
| # | Acceptance Test | Status | Evidence |
|---:|---|---|---|
| 1 | Groww token valid after daily approval | **PENDING (22 Dec post-06:00 IST)** | Current token verified valid until 22 Dec 06:00 IST |
| 2 | Live REST quote succeeds | **VERIFIED (Pre-Session 8/8) · Live Pending** | 8/8 REST quotes returned HTTP 200 with verified LTP & volume |
| 3 | WebSocket receives genuine ticks | **PENDING (NSE Open 09:15 IST)** | Market closed overnight; 0 ticks reported honestly |
| 4 | Subscriptions are nonzero | **PENDING (NSE Open 09:15 IST)** | Active subs = 0 overnight |
| 5 | Last tick timestamp advances | **PENDING (NSE Open 09:15 IST)** | Awaiting live market open |
| 6 | No duplicate socket created | **VERIFIED (Unit/Vitest + Browser)** | `LiveTickStore` + single `activeSocketRef` verified |
| 7 | One-minute candles form correctly | **VERIFIED (Historical 8/8 · 375 bars) · Live Pending** | All 8 canary stocks have 375 verified 1m candles |
| 8 | Five-minute candles form correctly | **VERIFIED (Historical 8/8 · 150 bars) · Live Pending** | All 8 canary stocks have 150 verified 5m candles |
| 9 | Completed candles do not change retrospectively | **VERIFIED (Code + Unit Test)** | Separate `is_complete=True` vs `FORMING` state |
| 10 | Missing candles are not fabricated | **VERIFIED (Unit Test)** | Explicit `MISSING` gap detector; zero synthetic fill |
| 11 | Actual volume is verified independently | **VERIFIED (8/8 REST Quotes)** | All 8 stocks returned verified exchange volumes |
| 12 | VWAP based on valid price and volume | **VERIFIED (8/8)** | VWAP computed causally across all 8 canary stocks |
| 13 | Opening range computed correctly | **VERIFIED (Unit + Replay)** | 09:15–09:30 ORH/ORL verified; never complete pre-09:30 |
| 14 | Scanner coverage is honest | **VERIFIED** | 4,165 eligible -> 3,989 LTP -> 61 quote -> 30 5m candles |
| 15 | Dynamic candidate promotion operating | **VERIFIED (Unit Test) · Live Pending** | `test_dynamic_stage_c_d_mover_promotion_elevates_emerging_mover_like_belrise` PASS |
| 16 | Actual Groww positions sync successfully | **VERIFIED AGAINST GROWW** | Live sync `SYNCED` (6 raw legs -> 4 netted MIS trades) |
| 17 | Position quantity matches broker response | **VERIFIED AGAINST GROWW** | Cross-exchange BSE/NSE ISIN netting verified |
| 18 | Unrealised P&L matches reconciled position & price | **VERIFIED (Unit + Fixture)** | Deterministic gross + estimated net after statutory costs |
| 19 | Alerts trigger for controlled test events | **VERIFIED (Unit + Fixture)** | HOLD & STOP-LOSS CROSSED verified on isolated test fixture |
| 20 | Duplicate alerts prevented | **VERIFIED (Unit Test)** | 5m dedup cache + unchanged-HOLD anti-spam verified |
| 21 | Stale data blocks false risk alerts | **VERIFIED (Unit Test)** | `test_stale_price_prevents_false_stop_alerts...` PASS |
| 22 | AI answers from current page context | **VERIFIED (Unit Test)** | 17+ routes including `/intraday`, `/market-open`, `/system-health` |
| 23 | Notification output is concise & natural voice | **VERIFIED (Unit Test)** | `spoken_update` verified free of raw JSON/tool names |
| 24 | Dashboard remains free from React errors | **VERIFIED (Vitest + Chrome CDP)** | 0 `Maximum update depth` errors across all tested routes |
| 25 | `LIVE_ORDER_EXECUTION_ENABLED=false` enforced | **VERIFIED** | Enforced across `.env`, client allowlist, API, UI & pytest |

## How to Run the Genuine Open-Market Canary Tomorrow Morning (`22 Dec 2026, 09:16–09:35 IST`)
1. Complete Groww daily approval after `06:00 IST` and click **Test Connection** on `/groww-connection`.
2. Start FCC Server (`http://127.0.0.1:8082`).
3. Open `/system-health` and verify **0 RED** items on the 17-Point Pre-Open Readiness Checklist.
4. After `09:15 IST`, click **Run Read-Only Live Canary** (or `POST /api/v1/readiness/canary?probe_rest_live=true`) to verify `WS_CONNECTED_TICKS_FLOWING` across all 8 liquid stocks and transition `open_market_canary_status` from `PENDING` to `VERIFIED_LIVE`.
