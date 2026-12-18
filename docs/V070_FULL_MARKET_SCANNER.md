# ArthaDesk v0.7.0 — Full NSE Cash-Equity Market Scanner Report

**Status:** `LIVE PROVIDER VERIFIED` · `END-TO-END TESTED` · `BROWSER VERIFIED`  
**Endpoints:** `GET /api/v1/scanner/universe`, `POST /api/v1/scanner/scan-batch`  
**UI Route:** `/scanner` + Global Search Bar in `AppShell.tsx`

---

## 1. Complete NSE Cash-Equity Universe Partition (Live PostgreSQL Audit)

ArthaDesk v0.7.0 removes any 55-stock hardcoded scanner ceiling. `partition_nse_cash_universe()` dynamically classifies every active row in `instrument_master` (synced from official Groww `instrument.csv`):

| Category | Count | Share of CSV | Rule / Verification |
|---|---:|---:|---|
| **Total `instrument_master` Active Rows** | **12,855** | `100.00%` | Official Groww public instrument CSV |
| **Eligible Active NSE `CASH` `EQ` Equities** | **4,165** | `32.40%` | `exchange == NSE`, `segment == CASH`, `EQ` equity, not index, not ETF/Fund, not halted, valid symbol + `groww_symbol` + `exchange_token` |
| **Excluded Total** | **8,690** | `67.60%` | Transparently disclosed in API and UI |
| └ `NON_NSE_EXCHANGE` (BSE Cash) | `8,461` | `65.82%` | Separate exchange — excluded from NSE cash-equity scanner |
| └ `ETF_OR_FUND_EXCLUDED` | `197` | `1.53%` | ETFs, Gold/Silver BeES, Liquid funds |
| └ `INDEX_NOT_EQUITY` | `31` | `0.24%` | Benchmark & sector indices tracked separately |
| └ `INCOMPLETE_MAPPING` | `1` | `0.01%` | Missing required symbol / token mapping |

---

## 2. Transparent 12-Metric Live Coverage Reporting

Measured live against PostgreSQL after running a rate-limited rolling batch scan (`POST /api/v1/scanner/scan-batch?batch_size=150`) via official Groww `GET /v1/live-data/ltp` (50 symbols per batch, respecting `groww_rate_limiter`):

| Metric | Live Measured Value | Disclosure |
|---|---:|---|
| `total_instrument_master_rows` | `12,855` | Full official Groww CSV |
| `total_eligible_nse_eq` | `4,165` | Dynamic NSE CASH EQ universe |
| `ltp_covered` | `143` (`3.43%`) | Genuine Groww REST `/v1/live-data/ltp` snapshots (zero synthetic data) |
| `quote_covered` | `1` | Full quote depth with bid/ask & volume (`groww_rest_quote`) |
| `valid_volume_covered` | `1` | **Volume is NEVER fabricated from LTP-only batches (`volume=None` -> UI displays `N/A`)** |
| `completed_1m_covered` | `13` | `11` core NSE equities + actual holdings/traded `JPL` & `BBOX` |
| `completed_5m_covered` | `13` | Full completed Groww 5m historical history (`>= 26` bars) |
| `strategy_evaluated_eligible` | `13` | Eligible for full 20-strategy & indicator evaluation |
| `insufficient_data_count` | `4,152` | Honestly disclosed — never silently scored or faked |
| `stale_count` | `0` | Market-session-aware freshness classification (`LAST_SESSION_CLOSE` after close) |
| `excluded_total` | `8,690` | Full breakdown returned on every API call |

---

## 3. Priority Ordering & Search Capabilities

- **Instant Search Across All `4,165` NSE EQ Stocks**: Searchable by `trading_symbol`, `company_name`, `ISIN`, or `sector` in both `/scanner` and the top-bar global search box.
- **Deterministic Priority Ranking**:
  1. Actual Groww Holdings (`JPL`, `RELIANCE`) & Open Positions pinned to the top with `HELD` badges.
  2. Live observations with verified volume.
  3. Live LTP-covered equities (`ADANIENT`, `ADANIPORTS`, `APOLLOHOSP`, `ASIANPAINT`, `AXISBANK`, `BAJAJ-AUTO`, `BAJAJFINSV`, etc.).
  4. Remaining NSE EQ universe ordered by stage and symbol.
- **On-Demand Rolling Discovery**: Clicking **"Scan Next 150 NSE Batch"** on `/scanner` advances `batch_offset` through the `4,165`-stock universe cleanly within Groww rate limits.
