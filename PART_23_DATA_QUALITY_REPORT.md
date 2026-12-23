# PART 23 — Historical Data Quality & Integrity Report

- **Generated (UTC):** `2026-12-23T09:26:02.827877+00:00`
- **Total Verified Manifests:** `604`
- **NIFTY 50 Reference Calendar Trading Days:** `3681`
- **Duplicate Candles Rejected:** `0`
- **Invalid OHLC Bars Removed:** `0`
- **Unexplained Single-Day Price Jumps (>25%, non-split):** `27`
- **Aggregate Missing Daily Sessions (within listed lifespan vs NIFTY50):** `24`

## Reconciliation Rules & Timezone Standard

1. All Parquet timestamps are stored in **UTC** and converted to **Asia/Kolkata (IST)** for NSE session boundaries.
2. Raw OHLCV (`open`, `high`, `low`, `close`, `volume`) and corporate-action-adjusted prices (`adj_close`) are stored in separate columns.
3. **No silent provider mixing:** Groww live/historical data (`groww_historical_candles`) is never averaged with or overwritten by Yahoo Finance (`yahoo_finance_15yr_daily`).
4. **No synthetic bars:** Missing sessions are never forward-filled to fabricate candles.

## Cross-Provider Reconciliation Audit (Groww 5m EOD vs Yahoo 1d Close)

| Symbol | Overlapping Sessions | Mean Abs Diff (%) | Max Abs Diff (%) | Policy |
|---|---:|---:|---:|---|
| `ADANIENT` | 15 | 0.1171% | 0.5336% | `GROWW_PRIMARY_FOR_LIVE_AND_5M; YAHOO_SEPARATE_FOR_15YR_DAILY_RESEARCH; NEVER_AVERAGED` |
| `ADANIPORTS` | 15 | 0.1886% | 0.7287% | `GROWW_PRIMARY_FOR_LIVE_AND_5M; YAHOO_SEPARATE_FOR_15YR_DAILY_RESEARCH; NEVER_AVERAGED` |
| `APOLLOHOSP` | 18 | 0.2365% | 1.108% | `GROWW_PRIMARY_FOR_LIVE_AND_5M; YAHOO_SEPARATE_FOR_15YR_DAILY_RESEARCH; NEVER_AVERAGED` |
| `ASIANPAINT` | 15 | 0.2456% | 0.8249% | `GROWW_PRIMARY_FOR_LIVE_AND_5M; YAHOO_SEPARATE_FOR_15YR_DAILY_RESEARCH; NEVER_AVERAGED` |
| `AXISBANK` | 45 | 0.0832% | 0.6716% | `GROWW_PRIMARY_FOR_LIVE_AND_5M; YAHOO_SEPARATE_FOR_15YR_DAILY_RESEARCH; NEVER_AVERAGED` |
