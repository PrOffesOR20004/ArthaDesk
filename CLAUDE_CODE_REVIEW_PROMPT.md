# Independent Quantitative & Engineering Review Prompt for Claude Code (`CLAUDE_CODE_REVIEW_PROMPT.md`)

You are conducting a hostile, independent technical, quantitative, and risk-engineering audit of **ArthaDesk v0.6.1** in `c:\Users\Hp\Desktop\StockPredic`. Assume nothing works until you verify it in code, tests, database records, and model artifacts.

## Non-Negotiable Audit Scope

1. **Read-Only Broker Safety Barrier (`LIVE_ORDER_EXECUTION_ENABLED=false`):**
   - Inspect `backend/app/config.py`, `backend/app/providers/groww/client.py`, `backend/app/api/groww.py`, and `backend/tests/test_v061_readiness_and_ci_guards.py`.
   - Verify whether ANY code path, API endpoint, environment flag, or SDK wrapper can place, modify, or cancel a live Groww order.
   - Verify no credential or token can leak to API responses, `localStorage`, console logs, or tracebacks.

2. **Groww API Compliance & Rate Limiting:**
   - Audit `GrowwAPIClient` against current official Groww Trading API documentation (`GET /v1/historical/candles`, `groww_symbol`, `candle_interval`, `30d`/`90d`/`180d` chunking, `GET /v1/live-data/quote|ltp|ohlc`, `GET /v1/holdings/user`, `GET /v1/positions/user`, `GET /v1/order/list`, `GrowwCategoryRateLimiter`).
   - Flag any remaining legacy route assumptions or rate-limit bypasses.

3. **Canonical Multi-Timeframe Candle Engine & Data Quality:**
   - Audit `backend/app/quant/candle_engine.py` and `backend/app/quant/data_quality.py`.
   - Verify strict NSE `09:15 IST` anchoring across `1m, 3m, 5m, 10m, 15m, 30m, 60m, 1d`, zero holiday/cross-session leakage, NULL vs 0 volume semantics, cumulative volume delta resets/negatives, and live-vs-historical reconciliation without silent audit overwrites.

4. **ML Leakage, Feature Schema Parity & Validation Honesty:**
   - Inspect `backend/app/quant/ml/features.py`, `labels.py`, `trainer.py`, `inference.py`, `validation_audit.py`, `MODEL_CARD.md`, `MODEL_VALIDATION_REPORT.md`, and `backend/artifacts/models/*.joblib`.
   - Verify `TRAIN_FEATURE_NAMES == VALIDATION_FEATURE_NAMES == INFERENCE_FEATURE_NAMES` (`33` entry / `42` exit), zero look-ahead leakage, strict purging/embargo, Validation-only calibration, consistent `5 bps` one-way slippage (`10 bps` round-trip), and honest reporting of `ENTRY_SHORT` concentration and `EXIT_REVERSAL` `62%/65%/68%` threshold results.

5. **Strategy Engine, Cost Schedule, Risk Veto & SIEMENS 4-Scenario Replay:**
   - Audit `costs.py` (including IPFT), `risk_engine.py` (`QUANTITY NOT AVAILABLE` when unconfigured, non-overridable risk veto), `siemens_case_study.py` (4 independent scenarios + terminal `CLOSED` lock), and `daily_ops.py` (3-tier governance statuses).

6. **Run Verification Commands:**
   - `backend\.venv\Scripts\pytest.exe backend/tests -v`
   - `pnpm --dir frontend run lint`
   - `pnpm --dir frontend run typecheck`
   - `pnpm --dir frontend run build`

## Required Output Format
Produce a severity-ranked list of confirmed findings (`CRITICAL`, `HIGH`, `MEDIUM`, `LOW`) with exact file paths, line numbers, reproduction commands, and recommended minimal fixes, and write your report into `docs/CLAUDE_CODE_INDEPENDENT_REVIEW.md`.
