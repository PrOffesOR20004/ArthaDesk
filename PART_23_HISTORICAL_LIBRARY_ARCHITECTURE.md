# PART 23 — Historical Data Library Architecture

## Hybrid PostgreSQL 17 + Partitioned Parquet Design

- **PostgreSQL 17 (`127.0.0.1:5433/stockpredic`):** Preserves all 45 existing tables intact and adds 3 additive metadata tables:
  - `historical_data_manifests`: Tracks provider, exchange, symbol, interval, date bounds, row count, Parquet path, SHA-256 checksum, licence status, and quality summary.
  - `corporate_actions`: Stores splits and dividends separately from raw OHLCV bars.
  - `historical_universe_snapshots`: Stores universe snapshots with explicit survivorship-bias flags.
- **Partitioned Parquet Storage (`data/historical_warehouse/`):**
  - Layout: `data/historical_warehouse/{provider}/{interval}/symbol={SYMBOL}/data.parquet` (Snappy compressed).
  - Separate provider namespaces: `yahoo_finance_15yr_daily`, `yahoo_finance_2yr_60m`, `groww_historical_candles`, `groww_live_depth`.
- **Hardware Efficiency (Intel Core i5-12450H / 16 GB RAM):**
  - Per-symbol streaming ingestion & checkpointing (`artifacts/part23_download_checkpoint.json`).
  - Resumable downloader never re-fetches verified Parquet files.
- **Strict Live/Production Isolation:**
  - Groww remains the exclusive primary live/paper provider.
  - `LIVE_ORDER_EXECUTION_ENABLED=false` permanently enforced.
