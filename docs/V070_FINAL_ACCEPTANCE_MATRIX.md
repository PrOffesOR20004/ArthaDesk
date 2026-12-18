# ArthaDesk v0.7.0 — Final Acceptance Matrix (Strict Evidence Terminology)

**Release Date:** `2026-12-18 IST`  
**Mandatory Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent, Architecturally & CI Enforced)

---

## Complete Feature-by-Feature Acceptance Matrix

| # | Requirement / Domain | Software Status | Data / Provider Status | Model / Trading Status | Primary Verification Evidence |
|---:|---|---|---|---|---|
| 1 | **Permanent Read-Only Broker Guardrail (`LIVE_ORDER_EXECUTION_ENABLED=false`)** | `UNIT TESTED` / `INTEGRATION TESTED` | `LIVE` (Read-Only) | `WAIT / NO TRADE` (No Auto Orders) | `test_ci_read_only_broker_enforcement_and_no_order_write_paths`, `test_architectural_readonly_broker_enforcement` (`73/73` pass) |
| 2 | **Groww Auth, Encrypted Credentials & Daily 06:00 IST Token Expiry** | `LIVE PROVIDER VERIFIED` / `BROWSER VERIFIED` | `LIVE` | — | Live `POST /v1/token/api/access` approval flow, Fernet encryption, zero secret exposure, `groww_conn_1440.png` |
| 3 | **Exclusive `GROWW_LIVE` Isolation (Zero Yahoo Fallback)** | `UNIT TESTED` / `LIVE PROVIDER VERIFIED` | `LIVE` (Groww Only) | — | `test_exclusive_groww_live_source_isolation`, `test_ml_candle_loader_strict_source_isolation`; `100,119` Yahoo bars preserved separately |
| 4 | **Full NSE Cash-Equity Market Scanner (`4,165` Eligible NSE EQ)** | `LIVE PROVIDER VERIFIED` / `BROWSER VERIFIED` | `LIVE` (`143` LTP covered, `8,690` excluded) | — | `GET /api/v1/scanner/universe`, `POST /api/v1/scanner/scan-batch`, `scanner_1440.png`, `test_universe_scanner_partitions_exclusions_and_verifies_isin` |
| 5 | **ISIN-Verified Security Identities (`JPL` vs `JIOFIN`, `RELIANCE`, `BBOX`)** | `UNIT TESTED` / `LIVE PROVIDER VERIFIED` | `LIVE` | — | `JPL = Jio Platforms Limited (INE0BJO01010)`, `BBOX = Black Box Limited (INE676A01027)`, strictly distinct from `JIOFIN (INE758E01017)` |
| 6 | **5-Ledger Portfolio Accounting & Multi-Breach Concentration Risk** | `END-TO-END TESTED` / `BROWSER VERIFIED` | `LIVE` + `PAPER` (Isolated) | `HOLD / REVIEW` | `portfolio_1440.png`, `test_portfolio_five_ledgers_open_vs_closed_and_dual_concentration`; BOTH `JPL 53.42%` & `RELIANCE 46.58%` flagged; `BBOX -₹38.20` closed gross |
| 7 | **Canonical Multi-Timeframe Candle Engine (`88,193` Groww Candles)** | `UNIT TESTED` / `LIVE PROVIDER VERIFIED` | `HISTORICAL` / `LIVE` | — | `1m`–`1d` IST `09:15` anchoring, `894/894` 1m→5m reconciliation, `JPL` & `BBOX` Groww history ingested |
| 8 | **Clock-Skew Separation & Sector Provisional Coverage Guard** | `UNIT TESTED` / `BROWSER VERIFIED` | `LIVE` | — | `test_clock_skew_separation_and_sector_provisional_guard`; `median_latency_ms >= 0`, `clock_skew_ms` separated, `<50%` sectors marked `PROVISIONAL` / `INSUFFICIENT COVERAGE` |
| 9 | **All 20 Intraday Strategies (10 Long + 10 Short)** | `UNIT TESTED` / `INTEGRATION TESTED` | `HISTORICAL` (Groww 5m) | `1` Net-Positive Historical (`orb_breakout_v1` `+₹1,763.84`); `19` `NOT ECONOMICALLY VALIDATED` / `INSUFFICIENT EVIDENCE` | Fixed 2 runtime bugs (`compute_relative_volume`, `compute_adx`), backtested all 20 strategies with real NSE fees + IPFT + 5bps one-way slippage |
| 10 | **All 24 ML Artifacts (`12` Yahoo + `12` Pure-Groww)** | `UNIT TESTED` / `INTEGRATION TESTED` | `HISTORICAL` (Source-Isolated) | `ENTRY` (`8` Pure-Groww): `OOS STATISTICALLY VALIDATED` (`INSUFFICIENT EVIDENCE` economically); `EXIT_REVERSAL` (`4` Pure-Groww): `REJECTED` / `MODEL NOT VALIDATED` | `24/24` load & infer cleanly, `24/24` exact 33/42 feature parity, `0/24` economically approved (blocked from live automation) |
| 11 | **Authoritative Central Candidate & Risk Engine (`/api/v1/candidates`)** | `END-TO-END TESTED` / `BROWSER VERIFIED` | `LIVE` | `WAIT / NO TRADE` + `POSITION EXIT REVIEW` | Consumed by `/dashboard`, `/scanner`, `/buy-opportunities`, `/sell-opportunities`; `sell_opps_1440.png` preserves holding exit monitoring when `0` shorts qualify |
| 12 | **Institutional Personal Trading Dashboard & Interactive Charts** | `BROWSER VERIFIED` | `LIVE` | — | `19/19` Headless Chrome CDP viewport checks (`1440px`, `820px`, `390px`), `0px` overflow, `7` canvases / `1,788–3,106` non-blank samples on every chart route |
| 13 | **Controlled Dynamic Live-Update Propagation** | `UNIT TESTED` / `INTEGRATION TESTED` | `LIVE` (Simulated Sequence in Isolated DB) | — | `test_controlled_dynamic_live_update_propagation` (`PASSED` — tick -> forming bar -> completed bar -> exact P&L `+₹191.70` -> deduplicated alert) |
| 14 | **Read-Only AI Companion Context (`GET /api/v1/assistant/context`)** | `END-TO-END TESTED` | `LIVE` | Read-Only (`order_execution_permitted: false`) | Returns structured portfolio, market, candidates, models & alerts with `read_only: true`, `live_order_execution_enabled: false` |
| 15 | **30-Session / 100-Trade Live Paper Forward Economic Validation** | `IMPLEMENTED` | Pending Future Market Sessions | `INSUFFICIENT EVIDENCE` (Pending Live Forward Collection) | Honest limitation: requires 30+ future NSE live sessions of forward paper trades before any strategy or ML model can earn live economic approval |
