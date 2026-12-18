# ArthaDesk v0.7.2 — Strategy Audit, Loss Diagnosis & Portfolio-Constrained Backtest

- **Release:** `ArthaDesk v0.7.2 — Reliability and Operational Hardening`
- **Timestamp (IST):** `2026-12-18 22:30 IST` (NSE Regular Cash Market CLOSED — next valid NSE trading day `2026-12-21 09:15 IST`)
- **Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent Read-Only Broker Connection · Real Order Execution Disabled)
- **Zero-Fabrication Rule:** All figures below come verbatim from live PostgreSQL 17, Groww Read-Only API records, `pytest` (`90/90`), and Headless Chrome CDP QA (`32` routes × `4` viewports).


## 1. Preserved Direction-Matched Execution & All-20 Verdict
- Preserved v0.7.1's corrected direction-matched execution (`BUY->LONG`, `SELL->SHORT`) and added strict target-geometry validation + single-source candle isolation in `backend/app/services/backtest_service.py`.
- Superseded v0.7.1 baseline docs (`V071_BASELINE_FORENSIC_AUDIT.md`, `V071_FORENSIC_AUDIT.md`) were explicitly annotated so pre-correction positive ORB artifacts can never be mistaken for current results.
- **All `20 / 20` intraday strategies remain `RESEARCH ONLY` / `REJECTED` (`0 / 20` economically validated).**

## 2. Genuine Capital-Constrained Portfolio Simulation (`POST /api/v1/research/backtests/portfolio`)
Executed on genuine single-source `groww_historical_candles` (`2026-12-01..2026-12-18`, 11 core NSE equities, 5 core strategies, Starting Capital `₹100,000.00`, `20%` per-trade allocation, `max_open_positions=3`, `80%` max exposure, `25%` max concentration, `2%` daily loss limit, `5 bps` one-way slippage + full NSE/Groww charges + IPFT):

- **Ending Equity / Cash:** `₹93,056.50` (**Net P&L `₹-6,943.50` / `-6.94%`**)
- **Gross P&L:** `₹-2,846.62` · **Total Charges & Slippage:** `₹4,096.88`
- **Executed Portfolio Trades:** `81` · **Win Rate:** `25.93%` · **Max Drawdown:** `₹6,964.15` (`6.96%`)
- **Signals Rejected by Capital/Risk Constraints:** `MAX_OPEN_POSITIONS=508`, `DUPLICATE_SYMBOL_EXPOSURE=34`

## 3. Automated Root-Cause Loss Diagnosis
- **Sideways/Uncertain Regime Trade Share:** **`58.02%`** (`47/81` trades entered in choppy regimes!)
- **Exit Mix:** Stop-Loss `38.27%` · Target Hit `16.05%` · EOD Square-Off `45.68%` · Avg Hold `174.1m`
- **Primary Drivers:** NEGATIVE_GROSS_EDGE (Gross ₹-2,846.62 before fees — entry signal lacks positive expectancy); SIDEWAYS_REGIME_CHURN (47/81 = 58.0% trades taken in SIDEWAYS/UNCERTAIN regimes); LOW_WIN_RATE (25.9% wins; insufficient reward-to-risk compensation)

| Strategy (Single-Source Groww Core-11) | Raw Trades | Raw Net P&L | Status | Primary Loss Drivers |
|---|---:|---:|---|---|
| `orb_breakout_v1` | `132` | `₹-25,246.01` | `RESEARCH ONLY / REJECTED` | NEGATIVE_GROSS_EDGE (Gross ₹-15,212.16 before fees — entry signal lacks positive expectancy); SIDEWAYS_REGIME_CHURN (66/132 = 50.0% trades taken in SIDEWAYS/UNCERTAIN regimes) |
| `orb_retest_v1` | `33` | `₹-11,903.90` | `RESEARCH ONLY / REJECTED` | NEGATIVE_GROSS_EDGE (Gross ₹-9,273.27 before fees — entry signal lacks positive expectancy); LOW_WIN_RATE (24.2% wins; insufficient reward-to-risk compensation) |
| `vwap_pullback_v1` | `151` | `₹-38,365.46` | `RESEARCH ONLY / REJECTED` | NEGATIVE_GROSS_EDGE (Gross ₹-27,252.67 before fees — entry signal lacks positive expectancy); HIGH_STOP_OUT_RATE (86/151 = 57.0% stopped out — tight stops or noisy entries) |
| `ema_trend_v1` | `154` | `₹-34,308.97` | `RESEARCH ONLY / REJECTED` | NEGATIVE_GROSS_EDGE (Gross ₹-22,663.16 before fees — entry signal lacks positive expectancy); SIDEWAYS_REGIME_CHURN (110/154 = 71.4% trades taken in SIDEWAYS/UNCERTAIN regimes) |
| `volume_breakout_v1` | `153` | `₹-41,481.77` | `RESEARCH ONLY / REJECTED` | NEGATIVE_GROSS_EDGE (Gross ₹-30,435.05 before fees — entry signal lacks positive expectancy); HIGH_STOP_OUT_RATE (97/153 = 63.4% stopped out — tight stops or noisy entries) |

- **Tests:** `test_portfolio_constrained_backtest_and_loss_diagnosis` (`PASS`), live `POST /api/v1/research/backtests/portfolio` (`200 OK`).
- **Readiness:** `RESEARCH-ONLY` (`0/20` strategies economically approved).
