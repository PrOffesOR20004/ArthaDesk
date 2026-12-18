# ArthaDesk v0.7.2 — Canonical Market Data Coverage Audit

- **Release:** `ArthaDesk v0.7.2 — Reliability and Operational Hardening`
- **Timestamp (IST):** `2026-12-18 22:30 IST` (NSE Regular Cash Market CLOSED — next valid NSE trading day `2026-12-21 09:15 IST`)
- **Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent Read-Only Broker Connection · Real Order Execution Disabled)
- **Zero-Fabrication Rule:** All figures below come verbatim from live PostgreSQL 17, Groww Read-Only API records, `pytest` (`90/90`), and Headless Chrome CDP QA (`32` routes × `4` viewports).


## 1. Authoritative 10-Tier Coverage Hierarchy (`GET /api/v1/market/coverage?mode=GROWW_LIVE`)

| Tier | Description | Verified Count | Denominator / Note |
|---|---|---:|---|
| Tier 1 | Entire active `instrument_master` | `12,855` | Official Groww CSV + startup seeds |
| Tier 2 | Eligible active NSE `CASH` `EQ` | `4,165` | Excludes `8,461` BSE, `197` ETFs/funds, `31` indices, `1` incomplete mapping (`TATAMOTORS`) |
| Tier 3 | LTP covered (`LAST_SESSION_CLOSE`) | `3,988` (`95.75%`) | After-hours snapshot (`17:45 IST`), NOT live-session proof |
| Tier 4 | Complete quotes (`groww_rest_quote`) | `56` | Tier 1 holdings/watchlist + Tier 2 liquid leaders |
| Tier 5 | Verified exchange volume | `56` | Strictly from quote/candle volume (LTP pass preserves `volume=None`) |
| Tier 6 | Candles by interval | `1m: 13`, `3m: 13`, `5m: 25`, `10m: 25`, `15m: 25`, `30m: 25`, `60m: 25`, `1d: 3` | `106,130` Groww candles; `100,119` Yahoo research candles isolated |
| Tier 7 | Sufficient history for indicators (`>=26` 5m bars) | `25` | Required before computing EMA/RSI/MACD/ATR/VWAP |
| Tier 8 | Research eligible | `25` | Passes mapping, volume & `>=26` completed 5m bars |
| Tier 9 | Inside validated 11-symbol ML scope | `11 / 11` | `4,154` equities explicitly flagged `OUT_OF_MODEL_SCOPE` |
| Tier 10 | Live-approved strategies / models | `0 / 20` strategies · `0 / 24` models | All live signals remain `SIGNAL_BLOCKED` |

## 2. Exact Separation of Exclusions & Failures (Section 3.5)
- **`PROVIDER_NO_LTP_RETURNED`:** **`177`** eligible NSE EQ symbols (returned no quote from Groww `/v1/live-data/ltp`; explicitly NOT mislabelled as mapping failures).
- **`VERIFIED_MAPPING_FAILURES`:** **`1`** (`TATAMOTORS`, `exchange_token=None`, `isin=None` following corporate demerger).
- **`TEMPORARY_FETCH_FAILURES`:** **`0`**.

## 3. Data Freshness Audit (`22:30 IST` Market Closed)
- Freshness breakdown: `{'LAST_SESSION_CLOSE': 3988, 'UNAVAILABLE': 177}` — **`0` instruments falsely labelled `FRESH_LIVE`**.
- **Tests:** `test_data_freshness_policy_never_labels_closed_session_fresh_live`, `test_canonical_coverage_separates_no_ltp_from_mapping_failures` (`PASS`).
- **Readiness:** `PRODUCTION-READY` (coverage engine); deep-quote/candle backfill beyond 56/25 equities remains `PARTIAL` due to Groww API rate pacing.
