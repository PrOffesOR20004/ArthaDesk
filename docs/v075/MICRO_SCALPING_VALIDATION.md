# ArthaDesk v0.7.5 — Micro-Scalping (1–2 Minute Holding Horizon) Research & Validation

- **Status:** **Implemented · Tested (Chronological Walk-Forward on 11,250 Real Groww 1-Minute Candles) · 0/5 Economically Approved (`live_actionable = false`)**
- **Module:** `backend/app/quant/micro_scalping.py` · **API:** `GET /api/v1/intraday/micro-scalping`

## Methodology (Zero Look-Ahead, Full Friction)
- **Horizon:** 1–2 minute holding window on completed 1-minute Groww candles (`2,249` completed bars per stock across Dec 14–21, 2026).
- **Execution Model:** Signal fires strictly on completed bar `t` close -> entry at bar `t+1` open + `4.0 bps` half-spread + `3.0 bps` execution delay/slippage per side (`14 bps` round-trip friction) + full Indian NSE equity intraday statutory charges (`Groww brokerage + STT + NSE txn + SEBI + GST + Stamp`).
- **Walk-Forward Split:** Strict chronological 60% In-Sample / 40% Out-of-Sample (no shuffling, no parameter peeking).

## Genuine Empirical Results (After Full Charges & Slippage)
| Symbol | Strategy | Bars | Total Trades | Gross P&L (₹) | Statutory Charges (₹) | Spread+Slip (₹) | Net P&L (₹) | OOS Trades | OOS Net Exp (₹) | Gross Profitable / Net Losing? | Governance Verdict |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| `RELIANCE` | `micro_vwap_momentum_1m` | 2249 | 56 | **+66.06** | 3624.36 | 3872.20 | **-7430.52** | 24 | -150.97 | **YES** | `INSUFFICIENT EVIDENCE` |
| `RELIANCE` | `micro_liquidity_sweep_1m` | 2249 | 21 | -91.77 | 1360.43 | 1457.13 | -2909.33 | 8 | -133.81 | False | `INSUFFICIENT EVIDENCE` |
| `INFY` | `micro_vwap_momentum_1m` | 2249 | 68 | -753.14 | 4401.84 | 4705.91 | -9860.89 | 33 | -143.47 | False | `REJECTED` |
| `BELRISE` | `micro_vwap_momentum_1m` | 2250 | 80 | 133.43 | 5191.47 | 5586.82 | -10644.86 | 33 | -135.97 | True | `REJECTED` |
| `DRREDDY` | `micro_vwap_momentum_1m` | 2250 | 64 | -202.02 | 4141.84 | 4424.25 | -8768.12 | 29 | -141.36 | False | `INSUFFICIENT EVIDENCE` |
| `HAL` | `micro_liquidity_sweep_1m` | 2250 | 22 | **+589.02** | 1418.37 | 1499.45 | **-2328.79** | 8 | -103.81 | **YES** | `INSUFFICIENT EVIDENCE` |

## Conclusion
This real-data test proves the core quantitative reality of Indian retail equity micro-scalping: even when raw 1–2m price direction is **gross-positive** (`RELIANCE +₹66.06`, `HAL +₹589.02`), round-trip Groww brokerage + NSE statutory taxes + realistic bid-ask spread & execution delay overwhelm 1–2m micro-moves and produce severe net losses. Therefore **all 1–2m micro-scalping strategies remain strictly `REJECTED` / `INSUFFICIENT EVIDENCE` and `live_actionable = false`**.
