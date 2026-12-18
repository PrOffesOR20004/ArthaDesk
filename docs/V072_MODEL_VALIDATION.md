# ArthaDesk v0.7.2 — ML Model Laboratory & Governance Validation

- **Release:** `ArthaDesk v0.7.2 — Reliability and Operational Hardening`
- **Timestamp (IST):** `2026-12-18 22:30 IST` (NSE Regular Cash Market CLOSED — next valid NSE trading day `2026-12-21 09:15 IST`)
- **Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent Read-Only Broker Connection · Real Order Execution Disabled)
- **Zero-Fabrication Rule:** All figures below come verbatim from live PostgreSQL 17, Groww Read-Only API records, `pytest` (`90/90`), and Headless Chrome CDP QA (`32` routes × `4` viewports).


## 1. Central Model Registry Summary (`GET /api/v1/ml/registry` & `GET /api/v1/ml/models`)
- **Total Active Artifacts:** **`24`** (`12` Pure-Groww + `12` Preserved Yahoo Research; `24/24` loaded, inferred, exact `33`/`42` feature parity, future-mutation zero-leakage proved).
- **Statistically Validated (OOS AUC & Brier):** `18 / 24`
- **Statistically Rejected:** `6 / 24` (4 Pure-Groww `EXIT_REVERSAL` + 2 Yahoo `EXIT_REVERSAL`)
- **Severe Feature Drift (`DRIFT_BLOCKED`, `Max PSI >= 0.25`):** **`12 / 24`** (all 12 Pure-Groww models: `PSI 0.3696–0.3776`, driven by `gap_pct=0.8855`, `dist_pdl_pct=0.4032`, `dist_pdh_pct=0.2836`, `ema21_vs_50_pct=0.2723`, `atr_pct=0.2365`).
- **Majority-Class / Zero-F1 Warning Flagged:** **`15 / 24`** — explicitly explains why `~88–91%` accuracy with `F1 = 0` reflects predicting the majority negative class (~9% positive breakout base rate) rather than trading profitability.
- **Economically Approved for Live Automation:** **`0 / 24`** (`ECONOMICALLY_UNAPPROVED` / `PAPER_FORWARD_PENDING`).

## 2. Separated 10-State Lifecycle Model (Section 6.1)
Every model now exposes independent statuses (`LOADED`, `INFERENCE_TESTED`, `STATISTICALLY_EVALUATED`, `OUT_OF_SAMPLE_VALIDATED` / `REJECTED`, `DRIFT_WARNING` / `DRIFT_BLOCKED`, `ECONOMICALLY_UNAPPROVED`, `PAPER_FORWARD_PENDING`, `ECONOMICALLY_APPROVED`). Neither backend nor `/ml-lab` UI merges statistical metrics into a green economic approval badge.

## 3. Paper Forward Validation Progress (Separated Counters — Section 8)
- `genuine_sessions_completed`: **`0 / 30`**
- `genuine_forward_outcomes_completed`: **`0 / 100`**
- `pending_outcomes`: `1` · `rejected_candidates`: `1` · `invalid_records`: `0`
- `simulator_trades` (strictly excluded from forward gate): `12` · `demo_or_test_fixture_predictions`: `3`
- **Tests:** `test_ml_registry_10_state_drift_blocked_and_majority_class_warning`, `test_forward_validation_separates_simulator_trades_from_genuine_outcomes` (`PASS`).
- **Readiness:** `RESEARCH-ONLY` (governance & diagnostics `PRODUCTION-READY`; `0/24` models approved economically; need `60–90` sessions of Groww history + `30` live forward sessions).
