# ArthaDesk v0.7.4.1 — Proactive Monitoring & Data Freshness Audit

- **Verification Level:** `IMPLEMENTED · UNIT TESTED · INTEGRATION TESTED`
- **Module:** `backend/app/ai/proactive_monitor.py`

## 1. Critical Defects Closed in v0.7.4.1 (Section 14.1 & 14.2)
1. **Strict Freshness Gate on Stop/Target Alerts (`_is_quote_fresh_for_live_stop`):**
   - Previously, a stored quote below a holding's stop-loss could trigger a `CRITICAL` stop-crossed alert even if the quote was hours/days stale after market close.
   - Now, any quote older than `900s` (`15m`) suppresses false live `CRITICAL` alerts and instead records `STALE_STOP_UNRELIABLE` (`MONITORING UNRELIABLE — DATA STALE`).
   - Verified via automated regression test `test_v0741_proactive_freshness_gate_suppresses_stale_critical_stop` (14-hour-old quote suppresses `STOP_CROSSED` and emits `STALE_STOP_UNRELIABLE`, while fresh quotes still fire `CRITICAL STOP_CROSSED`).
2. **Removed Arbitrary 200-Item `AlertRule` Cap:**
   - Replaced the v0.7.4 `limit=200` coverage slice with direct indexed SQL lookup (`InstrumentMaster` -> latest `MarketObservation`) per active `AlertRule` across the entire `4,165+` eligible NSE universe, also gated by freshness.
3. **Deduplication & Isolated Simulation:**
   - Re-running cycles within cooldown produces `0` duplicate alerts. Simulated scenarios remain strictly tagged `is_simulated=true` and `broker_order_sent=false`.
4. **Local Host Caveat Disclosed:** Monitoring pauses if the local Windows workstation sleeps or powers off.
