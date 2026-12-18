# ArthaDesk v0.7.1 — Final Acceptance Matrix (Strict Independent Status Vocabulary)

- **Timestamp (IST):** `2026-12-18 19:10 IST`
- **Software Version:** `ArthaDesk v0.7.1`
- **Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent, Architectural & CI Enforced — Read-Only Groww Integration)
- **Instrument Snapshot Hash:** `b63975053b588953`
- **Verification Command:** `Full Phase A-J Verification Suite`
- **Approval / Evidence Status:** Software: `COMPLETE & VERIFIED` (`80/80` pytest, `32/32` routes, `17/17` APIs, `22/22` visual QA) · Economic Proof: **`INSUFFICIENT EVIDENCE` / `REJECTED` (Honest)** · Live NSE Session Canary: **`PENDING LIVE SESSION`**

---

## Complete ArthaDesk v0.7.1 Acceptance Matrix

| # | Dimension | Software Status | Data Status | Model / Strategy Status | Exact Measured Evidence |
|---:|---|---|---|---|---|
| 1 | **Permanent Read-Only Broker Safety (`LIVE_ORDER_EXECUTION_ENABLED=false`)** | `UNIT TESTED` / `INTEGRATION TESTED` | `GROWW LIVE` (Read-Only) | — | Architecturally + CI enforced (`80/80` pytest pass); `0` order-write paths |
| 2 | **Forensic Baseline & Exact `198`-Instrument Reconciliation** | `END-TO-END TESTED` | `GROWW LIVE` | — | `4,363 - 4,165 = 198` (`197` ETF/Fund + `1` `TATAMOTORS` `exchange_token=null`), `im_hash=b63975053b588953` |
| 3 | **Automated Full NSE Rolling Scanner (`4,165` EQ)** | `LIVE PROVIDER VERIFIED` / `BROWSER VERIFIED` | `GROWW LIVE` (`PARTIAL COVERAGE`) | — | **`3,988 / 4,165` (`95.75%`) LTP** in `98.43s` (`84/84` batches, `0` failed), **`56 / 56`** deep quotes + verified volume, `volume=None` preserved on LTP |
| 4 | **Groww Historical Candle Expansion & Integrity** | `LIVE PROVIDER VERIFIED` / `UNIT TESTED` | `HISTORICAL` | — | **`106,130`** verified Groww candles (`25` NSE equities + indices); `100,119` Yahoo candles strictly isolated |
| 5 | **All 24 ML Artifacts Forensic Audit & Zero-Leakage Proof** | `UNIT TESTED` / `INTEGRATION TESTED` | `HISTORICAL` | `ARTIFACT VERIFIED` (`24/24`) · `INFERENCE VERIFIED` (`24/24`) · `STATISTICALLY VALIDATED` (`18/24`) · `REJECTED` (`6/24`) · **`ECONOMICALLY VALIDATED` (`0/24`)** | `24/24` load/infer/exact `33`/`42` parity, NaN/Inf/missing rejected, bit-for-bit future-mutation zero-leakage proved, top PSI culprit `gap_pct=0.8855` diagnosed |
| 6 | **Central ML Model Approval Registry (`GET /api/v1/ml/registry`)** | `END-TO-END TESTED` / `BROWSER VERIFIED` | — | `0 / 24` Live Approved | All 14 independent governance fields enforced backend-side across Candidate Engine, Daily Ops, and AI Context |
| 7 | **All 20 Intraday Strategies + Slippage Stress (`5/10/15/20 bps`)** | `UNIT TESTED` / `INTEGRATION TESTED` | `HISTORICAL` (25 stocks × 15 sessions) | `CODE VERIFIED` (`20/20`) · `BACKTESTED` (`20/20`) · **`REJECTED` (`20/20`)** | Debunked v0.7.0 `orb_breakout_v1` direction artifact (`-₹23,469.72` net under strict direction matching); `20/20` underperform `No Trade` after real NSE charges |
| 8 | **Economic Validation Lab & Persistent Forward Programme** | `END-TO-END TESTED` / `BROWSER VERIFIED` | `PAPER` / `GROWW LIVE` | **`INSUFFICIENT EVIDENCE`** (`1/30` live sessions, `0/100` completed outcomes) | Day-block bootstrap 95% CIs, leave-best-day/symbol gates, pre-registered criteria surfaced live on `/daily-ops` |
| 9 | **5-Ledger Portfolio Accounting & Dual Concentration Risk** | `LIVE PROVIDER VERIFIED` / `BROWSER VERIFIED` | `GROWW LIVE` + `PAPER` (Isolated) | — | `JPL` (`INE0BJO01010`, `53.42%`/`59.72%`) & `RELIANCE` (`INE002A01018`, `46.58%`/`40.28%`) BOTH flagged; `BBOX` `qty=0` `-₹38.20` GROSS separated; `GET /v1/order/trades/{id}` `200 OK` |
| 10 | **Central Candidate & Risk Engine + Read-Only AI Context** | `END-TO-END TESTED` / `BROWSER VERIFIED` | `GROWW LIVE` | `WAIT / NO TRADE` + `POSITION EXIT REVIEW` | Single authoritative `/api/v1/candidates` + `/api/v1/assistant/context` (`read_only: true`, `live_order_execution_enabled: false`) |
| 11 | **Interactive Charts & Institutional Multi-Viewport UI** | `BROWSER VERIFIED` | `GROWW LIVE` | — | `32/32` routes built (`0` lint/TS errors), `17/17` live APIs `200 OK`, `22/22` Chrome CDP viewports (`1440px`/`820px`/`390px`) `0px` overflow, `9/9` chart canvases verified |
| 12 | **Notification Lifecycle & Deduplication** | `UNIT TESTED` / `BROWSER VERIFIED` | `GROWW LIVE` | — | Stop, stale, disconnect & reconciliation alerts persisted with 15m deduplication & non-execution tagging |
| 13 | **Genuine Live NSE Regular-Session Canary (`09:15–15:30 IST`)** | `IMPLEMENTED` / `UNIT TESTED` | `GROWW LIVE` | **`PENDING LIVE SESSION`** | Immutable `LiveSessionCanaryRecorder` rejects off-hours/synthetic ticks; ready to capture genuine evidence on next open NSE session |
