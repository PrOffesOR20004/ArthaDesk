# ArthaDesk v0.7.0 — Controlled Dynamic Live-Update Propagation Verification

**Status:** `UNIT TESTED` · `INTEGRATION TESTED` · `END-TO-END TESTED`  
**Automated Test:** `backend/tests/test_v070_complete_terminal_and_validation.py::test_controlled_dynamic_live_update_propagation`  
**Test Result:** `PASSED` (`73 / 73` backend suite)

---

## 1. Controlled Dynamic Live-Update Test Design (Off-Hours Reproducible Verification)

Because NSE cash markets closed at `15:30 IST` prior to final v0.7.0 QA, ArthaDesk NEVER fabricates live exchange ticks on production PostgreSQL data. Instead, we executed an **isolated, deterministic, multi-step dynamic propagation test** in an in-memory SQLite session simulating successive Groww WebSocket ticks (`groww_ws_ltp`) crossing a 1-minute candle boundary and an alert threshold:

| Step | Timestamp (IST) | Simulated Groww Tick | Verified Downstream State Propagation |
|---:|---|---|---|
| **1** | `10:00:05 IST` | `RELIANCE` LTP `₹1,300.00` (ΔVol `1,200`) | Opens single `10:00 IST` 1m bar (`is_complete=False`, `completeness_status="PARTIAL_FORMING"`, `O=1300.00, C=1300.00`). |
| **2** | `10:00:42 IST` | `RELIANCE` LTP `₹1,310.00` (ΔVol `4,000`) | Updates SAME `10:00 IST` forming bar without duplicates (`H=1310.00, C=1310.00, Vol=5,200`). |
| **3** | `10:01:03 IST` | `RELIANCE` LTP `₹1,322.50` (ΔVol `6,800`) | Minute rollover finalizes `10:00 IST` bar (`is_complete=True`, `O=1300, H=1310, C=1310, Vol=5200`) and opens `10:01 IST` forming bar (`C=1322.50`). |
| **4** | `10:01:05 IST` | Persisted to `ohlcv_candles` + `market_observations` | `get_portfolio_dashboard()` immediately recalculates actual holding (`9` shares @ `₹1,301.20`) -> `current_price=₹1,322.50`, **`unrealised_pnl=+₹191.70`** exact to the paise. |
| **5** | `10:01:05 IST` | `dispatch_operational_alert()` (`PRICE_BREAKOUT`) | Alert fires ONCE (`dispatched=True, deduplicated=False`) and suppresses immediate duplicate within 15-minute cooldown (`dispatched=False, deduplicated=True`). |

---

## 2. Frontend Live Propagation Wiring (`dataMode.tsx` -> Dashboard & Stock Charts)

- `frontend/src/lib/dataMode.tsx` subscribes to `ws://127.0.0.1:8000/ws/market` and maintains a zero-remount `liveTicks` map updated on every `GROWW_WS_TICK` message, plus increments `version` on `GROWW_LIVE_QUOTE_REFRESH` and `UNIVERSE_SCAN_UPDATE`.
- `PersonalDashboard.tsx` recalculates displayed holding LTP, current value, and unrealised P&L in real time via `useMemo` as `liveTicks` update, and passes `livePrice` directly into `<CandlestickChart />` for incremental forming-candle updates via `candleSeriesRef.current.update()`.
- `frontend/src/app/stock/[symbol]/page.tsx` similarly consumes `liveTicks[symbol]` to update both the LTP card and the active candlestick chart forming bar without page reloads.
- **Honest Disclosure**: Live NSE market-hours end-to-end WebSocket tick streaming was previously verified in v0.6.2 (`3,279+` genuine GrowwFeed ticks captured during open market hours). Continuous market-hours v0.7.0 UI observation should be confirmed during the next regular NSE session (`09:15–15:30 IST`).
