# ArthaDesk v0.7.1 — Forensic Baseline Audit & Exact Reconciliations

**Audit Timestamp:** `2026-12-18 17:38 IST`  
**Baseline Software Version:** `0.7.0` -> Target `0.7.1`  
**Database Snapshot Hash (`instrument_master`):** `b63975053b588953`  
**Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent, Architecturally & CI Enforced)  
**Test Command:** `.\backend\.venv\Scripts\python.exe scratch/v071_phase_a_forensic_audit.py` + `.\backend\.venv\Scripts\pytest.exe backend/tests -v`

---

## 1. Reproduced Baseline Verification Against Live PostgreSQL

| Metric | v0.7.0 Reported | v0.7.1 Independently Reproduced | Verdict |
|---|---:|---:|---|
| Backend Automated Suite (`pytest`) | `73 / 73 PASSED` | `73 / 73 PASSED` (`0` failed, `0` skipped) | `REPRODUCED` |
| Eligible Active NSE `CASH` `EQ` Universe | `4,165` | `4,165` (of `12,855` active CSV rows) | `REPRODUCED` |
| Live LTP Covered (Pre-Phase B Baseline) | `143` (`3.43%`) | `143` (`3.43%`) | `REPRODUCED` — **Operational Gap (Closed in Phase B)** |
| Full Quote + Verified Volume Covered (Pre-Phase B) | `1` | `1` | `REPRODUCED` — **Operational Gap (Closed in Phase B/C)** |
| Completed 5m / 1m Groww Candles Covered | `13` symbols | `13` symbols | `REPRODUCED` — **Expanded in Phase C** |
| Groww Historical Candles (`groww_historical_candles`) | `88,193` | `88,193` | `REPRODUCED` |
| Yahoo Research Candles (`yahoo_finance_demo_candle`) | `100,119` | `100,119` (untouched) | `REPRODUCED` |
| Active ML Artifacts (`ml_model_artifacts`) | `24` (`12` Yahoo + `12` Groww) | `24 / 24` active (`file_exists=true`) | `REPRODUCED` |
| Groww Broker Connection State | `CONNECTED` (`api_secret`) | `CONNECTED` (exp `2026-12-19 06:00 IST`, all 3 entitlements active) | `REPRODUCED` |

---

## 2. Exact `198`-Instrument Reconciliation (`4,363` vs `4,165`)

Earlier v0.7.0 baseline notes cited `4,363` NSE `CASH` `EQ` rows, while the v0.7.0 scanner reported `4,165` eligible NSE equities — a difference of exactly **`198`** rows. Direct PostgreSQL auditing (`b63975053b588953`) accounts for **100% of all `198` instruments**:

| Stage / Filter | Count | Delta | Exact Reason |
|---|---:|---:|---|
| Active `instrument_master` rows (`is_active=true`) | `12,855` | — | Official Groww `instrument.csv` + startup seeds |
| Minus BSE (`NON_NSE_EXCHANGE`) | `4,394` | `-8,461` | BSE cash equities tracked separately |
| Minus NSE Indices (`INDEX_NOT_EQUITY`) | `4,363` | `-31` | Benchmark & sector indices (`NIFTY`, `BANKNIFTY`, etc.) |
| **Raw NSE `CASH` `EQ` Non-Index Rows** | **`4,363`** | — | **Source of the earlier `4,363` figure** |
| Minus ETFs & Funds (`ETF_OR_FUND_EXCLUDED`) | `4,166` | **`-197`** | Exchange-traded funds / Gold & Silver BeES / Liquid ETFs that carry `instrument_type='EQ'` on NSE |
| Minus Missing Token (`INCOMPLETE_MAPPING`) | `4,165` | **`-1`** | Legacy seed **`TATAMOTORS`** (`exchange_token=null`, `isin=null` — absent from current Groww CSV following Tata Motors demerger) |
| **Scanner-Eligible Active NSE `CASH` `EQ`** | **`4,165`** | **`-198` exact** | **Authoritative reproducible scanner universe** |

---

## 3. Exact 20-Strategy Count Reconciliation *(SUPERSEDED BY CORRECTED DIRECTION-MATCHED BACKTEST IN v0.7.1 PHASE E / v0.7.2)*

> **AUDIT CORRECTION (v0.7.2):** The pre-correction v0.7.0 figures below (`orb_breakout_v1 +₹1,763.84 PF 1.43`, `orb_retest_v1 +₹157.87 PF 1.04`) were subsequently **debunked** as a backtest-harness direction-mismatch bug (`SELL` breakdowns simulated on `side="LONG"`). Under corrected strict direction-matched execution (`BUY->LONG`, `SELL->SHORT`) + stop/target geometry validation (`docs/V071_ALL_20_STRATEGIES.md`, `docs/V072_STRATEGY_VALIDATION.md`): **`orb_breakout_v1` = `-₹23,469.72` net@5bps (PF `0.14`), `orb_retest_v1` = `-₹6,112.60` (PF `0.11`), and ALL `20 / 20` strategies are net-negative (`0 / 20` validated).**

Reconstructed verbatim from historical pre-correction `scratch/v070_phase_c_validation.json` (kept solely for forensic traceability):

| Category | Exact Count | Exact Strategies |
|---|---:|---|
| **Total Registered Strategies** | **`20`** | 10 LONG + 10 SHORT (`0` zero-trade, `0` runtime errors) |
| **Gross-Positive Before Charges** | **`7`** | `orb_breakout_v1`, `orb_retest_v1`, `ema_trend_v1`, `vwap_pullback_v1`, `volume_breakout_v1`, `opening_gap_reversal_long_v1`, `gap_down_continuation_short_v1` |
| **Gross-Positive Flipped Net-Negative by Charges** | **`5`** | `ema_trend_v1` (`+₹8,250.37` gross -> `-₹949.26` net), `vwap_pullback_v1` (`+₹3,081.13` -> `-₹5,169.30`), `volume_breakout_v1` (`+₹519.75` -> `-₹7,734.34`), `opening_gap_reversal_long_v1` (`+₹125.39` -> `-₹210.02`), `gap_down_continuation_short_v1` (`+₹26.92` -> `-₹307.42`) |
| **Net-Positive After Charges** | **`2`** | `orb_breakout_v1` (`98` trades, `+₹1,763.84`, PF `1.43`) AND `orb_retest_v1` (`110` trades, `+₹157.87`, PF `1.04`) |
| **Net-Negative After Charges** | **`18`** | All 10 SHORT strategies + 8 LONG strategies |
| **Passing Historical PF >= 1.15 Gate** | **`1`** | `orb_breakout_v1` *(still NOT live-approved — requires slippage stress tests, bootstrap CI > 0, and 30-session paper forward validation)* |
| **Failing Economic Gate** | **`19`** | `7` `INSUFFICIENT EVIDENCE` (`n < 30`) + `12` `NOT ECONOMICALLY VALIDATED` (incl. `orb_retest_v1` PF `1.04 < 1.15`) |

---

## 4. Confirmed v0.7.0 Weaknesses & Exact v0.7.1 Remediation Plan

1. **Manual-Only Scanner (`143 / 4,165` LTP, `1` full quote):** Close in **Phase B** by building an automated persistent `UniverseRollingScanner` with Tier 1/2/3 queues, fair full-cycle rotation across all `4,165` symbols, bounded rate limiting, and automatic two-stage deep quote/volume discovery.
2. **Narrow Groww Candle History (`13` equities):** Expand in **Phase C** via persistent incremental Groww historical candle ingestion across top liquid NSE equities + holdings + positions.
3. **High Pure-Groww ML Drift (`PSI = 0.3696`) & No Central Model Approval Registry:** Close in **Phase D** with a forensic 24-artifact audit (bootstrap AUC CI, ECE, reliability tables, per-feature PSI breakdown, future-mutation zero-leakage proof), Central Model Approval Registry consumed across backend services, and a justified versioned retraining experiment without overwriting the existing 24 artifacts.
4. **No Slippage Stress Tests or Bootstrap Confidence Intervals on Strategies:** Close in **Phase E & F** with `5/10/15/20 bps` slippage sensitivity analysis, block-bootstrap 95% CIs, leave-best-day-out & leave-best-symbol-out robustness, benchmark comparisons, and persistent Paper-Forward Economic Validation Lab.
5. **Post-Close Simulated Live-Update Test Only:** Close in **Phase F & I** by building an immutable, persistent **Live-Session Canary Recorder** ready to capture genuine NSE regular-session ticks automatically at the next 09:15 IST open (honestly labelled `PENDING LIVE SESSION` while NSE is closed at `17:38 IST`).
