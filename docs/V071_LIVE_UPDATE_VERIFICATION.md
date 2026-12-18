# ArthaDesk v0.7.1 — Live-Update Propagation Verification (Controlled Test vs Live NSE Canary)

- **Timestamp (IST):** `2026-12-18 19:10 IST`
- **Software Version:** `ArthaDesk v0.7.1`
- **Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent, Architectural & CI Enforced — Read-Only Groww Integration)
- **Instrument Snapshot Hash:** `b63975053b588953`
- **Verification Command:** `pytest test_controlled_dynamic_live_update_propagation + test_live_session_canary_rejects_offhours_and_synthetic_records_genuine_open`
- **Approval / Evidence Status:** Code Path: `UNIT TESTED` / `INTEGRATION TESTED` · Live NSE Market-Hours Canary: `PENDING LIVE SESSION`

---

## 1. Honest Separation of Controlled Test vs Live Market-Hours Proof

1. **Controlled Deterministic Code-Path Test (`PASSED`):** `test_controlled_dynamic_live_update_propagation` verifies tick -> forming 1m bar -> rollover completed 1m bar -> portfolio P&L update (`+₹191.70`) -> deduplicated alert in an isolated in-memory test DB.
2. **Genuine Live NSE Market-Hours Canary (`PENDING LIVE SESSION`):** Because NSE closed at `15:30 IST` prior to v0.7.1 final QA, live browser propagation of real-time GrowwFeed WebSocket ticks on v0.7.1 UI components is honestly kept **`PENDING LIVE SESSION`** (not substituted by the SQLite test!). `LiveSessionCanaryRecorder` (`artifacts/live_session_canary.jsonl`) is deployed and verified to automatically capture genuine `09:15–15:30 IST` ticks on the next NSE trading session.
3. **Frontend Zero-Remount Live Propagation:** `dataMode.tsx` subscribes to one `/ws/market` hub, propagates `liveTicks` directly into `PersonalDashboard.tsx`, `stock/[symbol]/page.tsx`, and `CandlestickChart.tsx` (`candleSeriesRef.current.update(...)`), and `AppShell.tsx` + `groww-connection/page.tsx` display separated `clock_skew_ms` and calibrated non-negative latency (`median_latency_ms >= 0`).
