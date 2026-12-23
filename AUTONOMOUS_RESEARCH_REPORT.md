# Part 21: Final Autonomous Quantitative Research & Economic Validation Report

**Generated:** 2026-12-23 (IST)  
**Machine-Readable Artifact:** `artifacts/autonomous_research_report.json`  
**Live API Endpoint:** `GET /api/v1/ml/autonomous-research/report`  
**Safety Policy:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Paper-trading research only · Zero fabricated data, depth, or profitability)

---

## 1. Executive Summary (Section 21.9 Metrics)

| # | Metric | Verified Result |
|---|---|---|
| 1 | **Total training iterations executed** | **21** (7 candle-backed models × 3 chronological iterations each) |
| 2 | **Total models evaluated** | **8 / 8** required specialized models |
| 3 | **Total configurations evaluated** | **42** (LR baseline, regularized HistGradientBoosting, Balanced RF + HGB soft-voting ensembles, validation threshold sweeps) |
| 4 | **Total datasets integrated** | **1** primary pure-Groww 5m dataset (`groww_historical_candles`: `66,620` causal samples across `50` NSE equities) + `1,615` live 5-level depth snapshots audited |
| 5 | **Additional data sources discovered / audited** | Groww 5m/1m/15m warehouse (`190,922` Groww bars) + Yahoo archive (`122,448` bars kept strictly isolated) + Groww live 5-level quote depth (`1,615` rows) |
| 6 | **Additional historical coverage obtained** | `50` NSE equities (`2026-10-19 → 2026-12-23`), `66,620` causally aligned 5m bars (`60%` Train / `20%` Val / `20%` Untouched OOS + `6-bar` purge/embargo) |
| 7 | **Data-quality improvements** | Zero-NaN/Inf filtering, strict `timestamp <= t` causal feature extraction, `t+1` next-bar open execution, 6-bar purge/embargo boundaries, explicit `market_depth_model` non-fabrication gate |
| 8 | **Models improved over Iteration-1 baseline** | **7 / 7** candle-backed models improved OOS Brier calibration & ROC-AUC in Iteration 2 (18 engineered features + regularized HGB) |
| 9 | **Models rejected** | **7 / 8** (`market_regime_model`, `breakout_prediction_model`, `momentum_continuation_model`, `volume_anomaly_model`, `volatility_expansion_model`, `reversal_prediction_model`, `liquidity_risk_model`) |
| 10 | **Models approved for paper trading (`PAPER APPROVED`)** | **0 / 8** (1 additional model — `market_depth_model` — remains `RESEARCH` due to single-session depth archive) |
| 11 | **Best-performing model (OOS Economics)** | `volume_anomaly_model` (`v21.iter2`: OOS AUC `0.9447`, Brier `0.0328`, PF `0.829`, DD `7.20%`, net expectancy `-₹5.00`/trade) |
| 12 | **Worst-performing model (OOS Economics)** | `volatility_expansion_model` (`v21.iter2`: OOS AUC `0.6992`, Brier `0.1675`, PF `0.254`, DD `14.16%`, net expectancy `-₹26.30`/trade) |

---

## 2. Model-by-Model Out-of-Sample & Economic Validation Matrix

**Acceptance Gates (Section 21.3):** Net Expectancy `> ₹0`, Profit Factor `> 1.30`, Max Drawdown `< 15%`, OOS Net Return `> 0%`, Cost-Stressed (`15 bps`) Expectancy `> ₹0`, OOS Trades `>= 20`, Leave-Best-Symbol-Out Net P&L `> ₹0`, Zero Leakage.

| Model | Selected Version | OOS ROC-AUC | OOS Brier | OOS Trades | Net Expectancy (5 bps) | Cost-Stressed (15 bps) | Profit Factor | Max DD | Status |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| `volume_anomaly_model` | `v21.iter2` (HGB 18f) | `0.9447` | `0.0328` | `63` | `-₹5.00` | `-₹22.62` | `0.829` | `7.20%` | **REJECTED** |
| `liquidity_risk_model` | `v21.iter2` (HGB 18f) | `0.9987` | `0.0097` | `80` | `-₹11.72` | `-₹18.43` | `0.427` | `10.52%` | **REJECTED** *(useful as risk filter, not alpha)* |
| `market_regime_model` | `v21.iter2` (HGB 18f) | `0.7975` | `0.1412` | `73` | `-₹13.19` | `-₹26.63` | `0.537` | `10.58%` | **REJECTED** |
| `momentum_continuation_model` | `v21.iter2` (HGB 18f) | `0.9375` | `0.0364` | `56` | `-₹13.79` | `-₹29.06` | `0.534` | `10.72%` | **REJECTED** |
| `breakout_prediction_model` | `v21.iter2` (HGB 18f) | `0.7117` | `0.1058` | `65` | `-₹16.82` | `-₹27.76` | `0.369` | `13.14%` | **REJECTED** |
| `reversal_prediction_model` | `v21.iter2` (HGB 18f) | `0.9700` | `0.0204` | `44` | `-₹26.00` | `-₹45.17` | `0.279` | `11.44%` | **REJECTED** |
| `volatility_expansion_model` | `v21.iter2` (HGB 18f) | `0.6992` | `0.1675` | `50` | `-₹26.30` | `-₹39.02` | `0.254` | `14.16%` | **REJECTED** |
| `market_depth_model` | `v21.depth_audit` | `N/A` | `N/A` | `0` | `N/A` | `N/A` | `N/A` | `N/A` | **RESEARCH** *(1,615 live depth snapshots; needs multi-session depth)* |

---

## 3. Why High Classification AUC Did NOT Produce Positive Net Expectancy (Root-Cause Diagnosis)

1. **Fixed Minimum Brokerage Friction on `₹10,000` Capital:** Groww's `min(₹20, max(₹5, 0.1%))` brokerage per leg (`₹10 + 18% GST = ₹11.80` minimum) plus STT (`0.025%` sell), NSE txn, SEBI fee, and stamp duty creates a **~₹13–₹16 fixed round-trip hurdle** on small intraday tickets. On a `30-minute` (`6-bar`) 5m horizon, that fixed fee + `5–15 bps` slippage exceeds average gross edge — turning near-breakeven gross signals (`volume_anomaly_model`, PF `0.829`) net-negative.
2. **Short 2-Month Single-Regime Historical Window:** Groww's historical 5m database currently spans `2026-10-19 → 2026-12-23` (~2 months), preventing multi-year regime diversification (bull, bear, sideways, high-VIX crash).
3. **High False-Positive Cost Under Asymmetric Intraday Noise:** Even at `AUC > 0.90`, the low base rate of net-of-cost `+0.55%` breakouts within 30 minutes causes small false positives to compound fixed statutory charges.

---

## 4. `BOSCHLTD` & `TONBO` Chronological Case-Study Audit (Section 21.7)

- **`BOSCHLTD`** (`universe_stage=5`, `2026-12-23`, `225` total 5m bars, `9` morning bars captured before candle-refresh fix): Open `₹2,815.00`, morning high `₹2,935.00`, close `₹2,905.00` (`+3.20%`), **3 bullish impulse legs** (`09:25`, `09:40`, `09:55 IST`), holding above VWAP (`₹2,866.46`). Confirmed our root-cause fix: previously blocked by `universe_stage <= 1` and the `10:00 IST` candle-refresh freeze.
- **`TONBO`** (`universe_stage=5`, `2026-12-22`, `289` total 5m bars, `74` session bars): Open `₹1,746.70`, high `₹2,044.60`, close `₹1,885.00` (`+7.92%`), **11 bullish impulse legs** (`09:55`, `10:15`, `11:10`, `11:25`, `12:00`, `12:25 IST`), `1.54x` RVOL, detected as **`FRESH_CONTINUATION_ENTRY`** (`entry ₹1,885.00`, `SL ₹1,877.60`, `target ₹1,899.80`, `R:R 2.0`) without hardcoding `TONBO`.

---

## 5. Remaining Data Limitations & Next Research Steps

1. **Multi-Year Intraday History (2–5 Years):** Groww caps intraday history at ~3 months; achieving multi-year regime robustness requires continuous daily EOD accumulation into PostgreSQL or an authorized historical vendor (TrueData / Global Datafeeds / NSE Data).
2. **Multi-Session 5-Level Order-Book Depth:** `1,615` genuine depth snapshots have been collected today — continue accumulating across 20–30 sessions before training `market_depth_model`.
3. **Longer Holding Horizon / Higher Target-to-Cost Ratio:** Future research iterations should test `15m / 30m` swing-intraday horizons (targeting `1.5%–3.0%` moves) where fixed `₹12–₹16` brokerage is `< 0.10%` of target profit instead of `> 30%`.
4. **Corporate Actions, Earnings Calendar, India VIX & F&O OI:** Still unavailable from Groww Cash API and required to eliminate earnings-gap false positives.
