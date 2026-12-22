# Dataset Provenance, Integrity & Coverage Audit

**Generated:** 2026-12-22 11:03:15 IST  
**Code Commit:** `5514822` (Branch: `research/v0.7.6-quant-validation`, Baseline Tag: `v0.7.5.2-pre-v076-quant`)  
**Broker Safety:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent Read-Only; Zero Order Writes)  
**Trade Ledger CSV:** `docs/v076_quant_research/ledgers/v076_new_strategies_trades.csv` (`3,378` simulated trades)


**Strict Separation Policy:** Groww (`groww_historical_candles`, `groww_live_canonical`) and Yahoo (`yahoo_demo_feed`) datasets are **never** silently mixed.

| Source | Interval | Complete Rows | Distinct Symbols | Min Session Date | Max Session Date |
|---|---|---:|---:|---|---|
| `groww_historical_candles` | `15m` | **26,390** | **28** | `2026-09-24` | `2026-12-18` |
| `groww_historical_candles` | `1d` | **369** | **6** | `2026-06-29` | `2026-12-18` |
| `groww_historical_candles` | `1m` | **61,462** | **72** | `2026-12-14` | `2026-12-22` |
| `groww_historical_candles` | `5m` | **67,607** | **75** | `2026-10-19` | `2026-12-22` |
| `yahoo_finance_demo_candle` | `15m` | **19,900** | **16** | `2026-09-22` | `2026-12-18` |
| `yahoo_finance_demo_candle` | `1d` | **3,149** | **16** | `2025-12-18` | `2026-12-18` |
| `yahoo_finance_demo_candle` | `1m` | **20,460** | **12** | `2026-12-10` | `2026-12-18` |
| `yahoo_finance_demo_candle` | `5m` | **56,610** | **16** | `2026-09-22` | `2026-12-18` |

### Current Dataset Limitations (Honest Disclosure)
- Research `5m` Groww panel now covers **`53` NSE equities** (up from 25 in v0.7.1!), and `1m` Groww panel covers **`50` NSE equities**.
- Multi-year point-in-time historical intraday NSE depth (including delisted equities to eliminate survivorship bias) is **not yet available** inside the current free/retail Groww historical window (`~1–2` months intraday lookback per symbol).
