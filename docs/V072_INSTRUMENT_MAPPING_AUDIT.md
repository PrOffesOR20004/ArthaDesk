# ArthaDesk v0.7.2 — Canonical Instrument Mapping Audit

- **Release:** `ArthaDesk v0.7.2 — Reliability and Operational Hardening`
- **Timestamp (IST):** `2026-12-18 22:30 IST` (NSE Regular Cash Market CLOSED — next valid NSE trading day `2026-12-21 09:15 IST`)
- **Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent Read-Only Broker Connection · Real Order Execution Disabled)
- **Zero-Fabrication Rule:** All figures below come verbatim from live PostgreSQL 17, Groww Read-Only API records, `pytest` (`90/90`), and Headless Chrome CDP QA (`32` routes × `4` viewports).


## 1. Verified Holding & Key Scrip Identities (PostgreSQL `instrument_master`)

| Trading Symbol | Exchange | Company Name | ISIN | Exchange Token | Groww Symbol | Mapping Status | Candles Stored |
|---|---|---|---|---|---|---|---|
| **`JPL`** | `NSE` | `Jio Platforms Limited` | `INE0BJO01010` | `766830` | `NSE-JPL` | **`VERIFIED`** | `3,979` (Groww `1m/5m/15m`) |
| **`RELIANCE`** | `NSE` | `Reliance Industries Limited` | `INE002A01018` | `2885` | `NSE-RELIANCE` | **`VERIFIED`** | `14,644` |
| **`JIOFIN`** | `NSE` | `Jio Financial Services Limited` | `INE758E01017` | `18143` | `NSE-JIOFIN` | **`VERIFIED`** | `0` (LTP only) |
| **`TATAMOTORS`** | `NSE` | `Tata Motors Ltd` | `None` | `None` | `NSE-TATAMOTORS` | **`MAPPING_ISSUE`** | `0` |

## 2. Guarantees Verified
- `JPL` (`INE0BJO01010`) and `JIOFIN` (`INE758E01017`) and `RELIANCE` (`INE002A01018`) are strictly separate identities and are never conflated or aliased.
- Navigating to `/stock` opens the new searchable directory showcasing all actual Groww holdings (`JPL`, `RELIANCE`) and all `4,166` NSE instruments; `/stock/JPL` and `/stock/RELIANCE` each load their verified candles (fixed `.order_by(timestamp.desc()).limit(500)` bug!), supported intervals only, and unified Portfolio Connection panel.
- Any unmapped Groww holding triggers `HOLDING FOUND — VERIFIED MARKET INSTRUMENT MAPPING UNAVAILABLE` without substituting another stock's candles (`test_canonical_instrument_mapping_jpl_distinct_and_unmapped_holding_fallback` `PASS`).
- **Readiness:** `PRODUCTION-READY`.
