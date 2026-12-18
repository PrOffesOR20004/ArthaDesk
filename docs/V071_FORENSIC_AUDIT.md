# ArthaDesk v0.7.1 — Forensic Audit (Canonical Alias)

> This document mirrors the Phase A Forensic Baseline Audit (`docs/V071_BASELINE_FORENSIC_AUDIT.md`) executed on `2026-12-18 17:38 IST` against live PostgreSQL (`instrument_master` snapshot SHA-256 `b63975053b588953`).

- **Exact Universe Reconciliation (`4,363` vs `4,165`):** `198` exact exclusions = `197` `ETF_OR_FUND_EXCLUDED` + `1` `INCOMPLETE_MAPPING` (`TATAMOTORS`, `exchange_token=null` post-demerger).
- **Exact 20-Strategy Reconciliation *(SUPERSEDED)*:** Pre-correction v0.7.0 figures (`orb_breakout_v1` `+₹1,763.84` PF `1.43`, `orb_retest_v1` `+₹157.87` PF `1.04`) were **debunked** as a direction-mismatch bug in the v0.7.0 harness. Corrected strict direction-matched results (`docs/V071_ALL_20_STRATEGIES.md`, `docs/V072_STRATEGY_VALIDATION.md`): **`orb_breakout_v1` `-₹23,469.72` (PF `0.14`), `orb_retest_v1` `-₹6,112.60` (PF `0.11`), ALL `20 / 20` strategies net-negative (`0 / 20` validated).**
- **Reproduced Inventory:** `88,193` Groww candles, `100,119` Yahoo candles (untouched), `24 / 24` active ML artifacts, `73 / 73` backend pytest passing, `LIVE_ORDER_EXECUTION_ENABLED=false`.
- See full reconciliation tables in [`docs/V071_BASELINE_FORENSIC_AUDIT.md`](./V071_BASELINE_FORENSIC_AUDIT.md).
