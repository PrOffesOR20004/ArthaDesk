# PART 23 — Historical Coverage Report

- **Generated (UTC):** `2026-12-23T09:26:02.827877+00:00`
- **Target Window:** `2011-12-23` → `2026-12-23` (15 years)
- **Stage 6 Completion Gate:** **PASSED**
- **Corporate Actions Stored:** `1681` (`79` splits, `1602` dividends)

## Summary by Provider & Interval (Strict Source Separation)

| Provider | Interval | Symbols | Total Rows | Earliest Date | Latest Date | Valid | Warn | Fail |
|---|---|---:|---:|---|---|---:|---:|---:|
| `groww_historical_candles` | `15m` | 28 | 26,390 | 2026-09-24 | 2026-12-18 | 28 | 0 | 0 |
| `groww_historical_candles` | `1d` | 6 | 369 | 2026-06-29 | 2026-12-18 | 6 | 0 | 0 |
| `groww_historical_candles` | `1m` | 143 | 91,504 | 2026-12-14 | 2026-12-23 | 143 | 0 | 0 |
| `groww_historical_candles` | `5m` | 146 | 76,274 | 2026-10-19 | 2026-12-23 | 146 | 0 | 0 |
| `groww_live_depth` | `depth` | 1 | 5,132 | 2026-12-22 | 2026-12-23 | 1 | 0 | 0 |
| `yahoo_finance_15yr_daily` | `1d` | 81 | 283,689 | 2011-12-23 | 2026-12-23 | 80 | 1 | 0 |
| `yahoo_finance_15yr_daily` | `1mo` | 81 | 13,882 | 2011-12-31 | 2026-12-31 | 81 | 0 | 0 |
| `yahoo_finance_15yr_daily` | `1wk` | 81 | 60,123 | 2011-12-23 | 2026-12-25 | 81 | 0 | 0 |
| `yahoo_finance_2yr_60m` | `60m` | 37 | 187,587 | 2024-01-09 | 2026-12-23 | 37 | 0 | 0 |

## Stage 6 Completion Gate Checks

| Gate Check | Status |
|---|---|
| `has_15yr_daily_from_2011` | PASS |
| `has_broad_nse_equities_ge_50` | PASS |
| `has_benchmark_indices` | PASS |
| `has_corporate_actions` | PASS |
| `has_intraday_60m_2yr` | PASS |
| `has_groww_5m_verified` | PASS |
| `zero_silent_provider_mixing` | PASS |
| `survivorship_bias_documented` | PASS |

## Per-Symbol 15-Year Daily Coverage Sample (First 40 Symbols)

| Source | Instrument | Interval | Start Date | End Date | Rows | Missing Sessions | Quality |
|---|---|---|---|---|---:|---:|---|
| `yahoo_finance_15yr_daily` | `ABB` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `ADANIENT` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `ADANIPORTS` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `APOLLOHOSP` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `ASIANPAINT` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `AUROPHARMA` | `1d` | 2011-12-23 | 2026-12-23 | 3,699 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `AXISBANK` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `BAJAJ-AUTO` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `BAJAJFINSV` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `BAJFINANCE` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `BANKBARODA` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `BANKNIFTY` | `1d` | 2011-12-23 | 2026-12-23 | 3,693 | 1 | `VALID` |
| `yahoo_finance_15yr_daily` | `BBOX` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `BEL` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `BHARTIARTL` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `BOSCHLTD` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `BPCL` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `BRITANNIA` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `CANBK` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `CHOLAFIN` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `CIPLA` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `COALINDIA` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `COFORGE` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `CUMMINSIND` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `DIVISLAB` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `DIXON` | `1d` | 2017-09-18 | 2026-12-23 | 2,289 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `DLF` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `DRREDDY` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `EICHERMOT` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `FINNIFTY` | `1d` | 2026-12-23 | 2026-12-23 | 1 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `GAIL` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `GRASIM` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `HAL` | `1d` | 2018-04-02 | 2026-12-23 | 2,157 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `HAVELLS` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `HCLTECH` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `HDFCBANK` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `HDFCLIFE` | `1d` | 2017-11-17 | 2026-12-23 | 2,247 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `HEROMOTOCO` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `HINDALCO` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
| `yahoo_finance_15yr_daily` | `HINDUNILVR` | `1d` | 2011-12-23 | 2026-12-23 | 3,700 | 0 | `VALID` |
