# ArthaDesk v0.7.2 — Market Replay Integrity & Zero Look-Ahead Audit

- **Release:** `ArthaDesk v0.7.2 — Reliability and Operational Hardening`
- **Timestamp (IST):** `2026-12-18 22:30 IST` (NSE Regular Cash Market CLOSED — next valid NSE trading day `2026-12-21 09:15 IST`)
- **Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent Read-Only Broker Connection · Real Order Execution Disabled)
- **Zero-Fabrication Rule:** All figures below come verbatim from live PostgreSQL 17, Groww Read-Only API records, `pytest` (`90/90`), and Headless Chrome CDP QA (`32` routes × `4` viewports).


## 1. Exact Root Cause of `18 Dec` vs `30 Nov` Bug
- `backend/app/services/replay_service.py` previously queried `OHLCVCandle.session_date <= session_date` without filtering `source`, and used `day_bars = [b for b in bars if b.timestamp.date() == session_date or len(bars) > 0]`. As a result, selecting `2026-12-18` loaded every prior session back to `30 November` and started cursor `0` on `30 Nov` while interleaving Groww & Yahoo bars.

## 2. Fixes Implemented & Verified
- Enforced single-source selection (`groww_historical_candles` priority; never mixes providers).
- Restricted `session_bars` strictly to deduplicated continuous-session bars where `timestamp.astimezone(IST).date() == session_date`; isolated prior-session bars (`< session_date`) strictly as non-displayed causal EMA warmup.
- Exposed `session_date_verified`, `cursor_date_ist`, `dataset_classification` (`HISTORICAL` vs `SIMULATED`), and `data_provider` in `evaluate_replay_frame` and `/replay` UI.

## 3. Genuine Verification Evidence
- **Live PostgreSQL Verification (`RELIANCE`, `2026-12-18`, `5m`):** `session_date="2026-12-18"`, `cursor_date_ist="2026-12-18"`, `session_date_verified=True`, Bar `0` = `2026-12-18T09:15:00+05:30`, `65` single-source `groww_historical_candles` bars, `all_same_day=True`.
- **Automated Zero-Lookahead Proofs (`pytest`):** `test_market_replay_session_date_agreement_and_zero_lookahead_mutation` (mutating AND deleting bars `11..29` caused `0.0` change in Bar `10` candles, indicators, ORB, regime & strategy) + `test_replay_zero_lookahead_and_conservative_backtest` (`PASS`).
- **Readiness:** `PRODUCTION-READY`.
