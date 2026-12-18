# ArthaDesk v0.7.4 — Data Coverage Audit

- **Audit Source:** Live PostgreSQL 17 (`127.0.0.1:5433/stockpredic`) via canonical `get_coverage_summary(mode="GROWW_LIVE")`
- **Audit Timestamp (IST):** `2026-12-19 01:40 IST`

## 1. Canonical NSE Cash Equity Coverage Breakdown

| Metric | Verified Count | Share / Notes |
|---|---|---|
| Total `instrument_master` records | `12,855` | Official Groww instrument CSV (NSE/BSE cash & indices preserved) |
| Eligible NSE Cash Equity (`EQ`) Universe | `4,165` | Canonical filtered equity universe |
| LTP Covered (`GROWW_LIVE`) | `3,988` | **`95.75%`** of eligible NSE EQ universe |
| Complete Quotes & Verified Volume | `56` | Full quote depth & verified traded volume |
| 5-Minute Completed Candle Coverage | `25` | `25` research-eligible instruments (`11/11` in ML scope) |
| Provider No LTP Returned (`PROVIDER_NO_LTP_RETURNED`) | `177` | Explicitly disclosed; never ranked as weak stocks |
| Verified Mapping Failure | `1` | `TATAMOTORS` (explicitly tracked, not hidden) |

## 2. Data-Source Isolation Integrity

- `GROWW_LIVE`, `DEMO_FEED` (Yahoo), `HISTORICAL`, and `SIMULATION` remain strictly isolated with zero silent fallback from `GROWW_LIVE` to Yahoo Finance.
- Existing v0.7.2 PostgreSQL tables, Groww historical candles, Yahoo research candles, and all 24 ML model artifacts remain completely preserved following reversible migration `b8e4c2a9d107`.
- ArthaDesk AI tools always disclose exact source, timestamp, freshness, and coverage limitations when answering market or stock queries.
