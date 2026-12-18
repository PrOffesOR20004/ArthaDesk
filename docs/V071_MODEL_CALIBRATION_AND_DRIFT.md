# ArthaDesk v0.7.1 — ML Model Calibration, Per-Feature PSI Drift Diagnosis & Leakage Proof

- **Timestamp (IST):** `2026-12-18 19:10 IST`
- **Software Version:** `ArthaDesk v0.7.1`
- **Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent, Architectural & CI Enforced — Read-Only Groww Integration)
- **Instrument Snapshot Hash:** `b63975053b588953`
- **Verification Command:** `.\backend\.venv\Scripts\python.exe scratch/v071_phase_de_quant_forensic_audit.py`
- **Approval / Evidence Status:** `DRIFT WARNING` (Severe PSI on 15-Session Groww Window) · `ZERO-LEAKAGE VERIFIED`

---

## 1. Per-Feature PSI Drift Root-Cause Diagnosis (Groww 5m Chronological 60% Train vs Final 20% OOS)

Direct feature-level PSI computation identified the **exact features** causing `DRIFT DETECTED` (`Max PSI >= 0.25`) on the 15-session Groww panel:

| Rank | Feature Name | Measured PSI | Drift Tier |
|---:|---|---:|---|
| 1 | `gap_pct` | `0.8855` | `SEVERE DRIFT (>=0.25)` |
| 2 | `dist_pdl_pct` | `0.4032` | `SEVERE DRIFT (>=0.25)` |
| 3 | `dist_pdh_pct` | `0.2836` | `SEVERE DRIFT (>=0.25)` |
| 4 | `ema21_vs_50_pct` | `0.2723` | `SEVERE DRIFT (>=0.25)` |
| 5 | `atr_pct` | `0.2365` | `DRIFT WARNING (>=0.15)` |
| 6 | `intraday_range_pct` | `0.1643` | `DRIFT WARNING (>=0.15)` |
| 7 | `ema9_vs_21_pct` | `0.1212` | `STABLE (<0.15)` |
| 8 | `dist_orh_pct` | `0.1014` | `STABLE (<0.15)` |
| 9 | `bb_width_pct` | `0.1011` | `STABLE (<0.15)` |
| 10 | `dist_orl_pct` | `0.0981` | `STABLE (<0.15)` |
| 11 | `ema21_slope_pct` | `0.0942` | `STABLE (<0.15)` |
| 12 | `rsi_14` | `0.0792` | `STABLE (<0.15)` |
| 13 | `dist_vwap_pct` | `0.0747` | `STABLE (<0.15)` |
| 14 | `ema9_slope_pct` | `0.0544` | `STABLE (<0.15)` |
| 15 | `macd_hist_pct` | `0.0484` | `STABLE (<0.15)` |

**Scientific Root Cause:** The top 4 drifting features (`gap_pct` `0.8855`, `dist_pdl_pct` `0.4032`, `dist_pdh_pct` `0.2836`, `ema21_vs_50_pct` `0.2723`) are macro-session overnight-gap and multi-day trend-offset features whose distributions naturally shift across short 15-day windows. Purely intraday normalized features (`rsi14`, `vwap` ratios, `rvol`, candle body ratios) exhibit much lower drift (`<0.10`). Collecting `60–90` trading sessions of Groww history across multiple market regimes is required before retraining or promoting any Groww model.

## 2. Calibration & `EXIT_REVERSAL` Diagnosis

- **Pure-Groww `ENTRY_LONG` & `ENTRY_SHORT` (`8` models):** Isotonic calibration improves raw Brier scores and beats naive base-rate Brier (`BSS +1.57%` to `+4.01%`), earning `CALIBRATION ACCEPTABLE` and `STATISTICALLY VALIDATED`, while remaining blocked economically by PSI drift (`>=0.25`) and `0` live forward sessions.
- **Pure-Groww `EXIT_REVERSAL` (`4` models):** All 4 fail OOS skill (`AUC 0.5138–0.5436`, Brier `0.2493–0.2515` vs Naive `0.2494`). Kept strictly **`REJECTED`** — deterministic stop-loss, monotonic Chandelier trailing stops, and completed-bar rules remain the primary exit engine.

## 3. Zero-Lookahead Causality Proof

- Mutating all future candles (`open*1.35`, `high*1.40`, `low*0.65`, `close*1.38`, `volume*9`) after bar `t` produced **100.000000% bit-for-bit identical** 33-feature ENTRY and 42-feature EXIT_REVERSAL vectors at bar `t` (also enforced in CI pytest `test_future_mutation_zero_leakage_causality_proof`).
