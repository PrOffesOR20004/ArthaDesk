# ArthaDesk v0.7.1 — Market Data Coverage Matrix (Reconciled With PostgreSQL)

- **Timestamp (IST):** `2026-12-18 19:10 IST`
- **Software Version:** `ArthaDesk v0.7.1`
- **Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent, Architectural & CI Enforced — Read-Only Groww Integration)
- **Instrument Snapshot Hash:** `b63975053b588953`
- **Verification Command:** `GET /api/v1/scanner/universe + PostgreSQL direct audit`
- **Approval / Evidence Status:** `LIVE PROVIDER VERIFIED` · `PARTIAL COVERAGE` (Honest Tiered Disclosure)

---

## 1. Reconciled 14-Metric Coverage Table (`GROWW_LIVE` Exclusive)

| Coverage Dimension | v0.7.0 Baseline | v0.7.1 Live Reconciled | Notes |
|---|---:|---:|---|
| Total `instrument_master` Active Rows | `12,855` | **`12,855`** | Official Groww CSV (`im_hash=b63975053b588953`) |
| Eligible Active NSE `CASH` `EQ` | `4,165` | **`4,165`** | Excludes Non-NSE (`8,461`), ETF/Fund (`197`), Indices (`31`), Incomplete (`1`) |
| Live LTP Covered (`groww_rest_ltp`/`quote`) | `143` (`3.43%`) | **`3,988` (`95.75%`)** | Full 84-batch automated rolling pass |
| Full Quote Covered (`groww_rest_quote`) | `1` | **`56`** | Tier 1 holdings/positions + Tier 2 leaders |
| Current-Session Volume Verified | `1` | **`56`** | Strictly non-null `volume > 0` from Groww quote |
| Historical Volume Available | `13` | **`25`** | Verified Groww historical OHLCV |
| Completed `1m` Groww Candles | `13` | **`13`** | Core 11 + `JPL` + `BBOX` |
| Completed `5m` Groww Candles (`>= 26` bars) | `13` | **`25`** | Expanded by `+12` NIFTY 50 leaders (`+17,937` candles) |
| Completed `15m` Groww Candles | `13` | **`25`** | Full 20-day 15m Groww history |
| Strategy-Evaluated Eligible Symbols | `13` | **`25`** | Only symbols with genuine completed 5m bars & volume |
| Insufficient Deep Data (`4,165 - 25`) | `4,152` | **`4,140`** | Honestly disclosed — never scored synthetically |
| Data Unavailable (No LTP From Provider) | `4,022` | **`177`** | Honest provider gap |
| Mapping Failures (`INCOMPLETE_MAPPING` + LTP Missing) | `1` | **`178`** | `1` (`TATAMOTORS`) + `177` LTP-missing |
| Total Groww Historical Candles in PostgreSQL | `88,193` | **`106,130`** | Preserved Yahoo research archive: `100,119` (strictly isolated) |
