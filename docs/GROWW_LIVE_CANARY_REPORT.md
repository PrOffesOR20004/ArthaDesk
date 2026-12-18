# ArthaDesk v0.6.2 — Groww Live Canary Report

**Canary Date:** 2026-12-18 (14:23–14:55 IST, during NSE Regular Market Session)  
**Active Data Mode:** `GROWW_LIVE` (Exclusive Groww Only — zero Yahoo fallback)  
**Execution Safety:** `LIVE_ORDER_EXECUTION_ENABLED=false` (read-only broker verification; zero real orders placed)

---

## 1. Live WebSocket Canary (`growwapi==1.5.0` `GrowwFeed`)

| Metric | Measured Live Result | Notes |
|---|---|---|
| Official SDK Installed | `growwapi==1.5.0` (`nats-py==2.17.0`, `nkeys==0.2.1`) | Thread-safe worker initialization inside FastAPI asyncio (`backend/app/providers/groww/feed.py`) |
| Connection State | `CONNECTED` (`Socket connection successful`) | Zero `RuntimeWarning`, zero reconnect drops |
| Equity Subscription Method | `subscribe_ltp` (`NSE`, `CASH`, `exchange_token`) | Verified on 11-stock core universe + actual holding (`SIEMENS=3150`, `RELIANCE=2885`, `TCS=11536`, etc.) |
| Index Subscription Method | `subscribe_index_value` (`NSE`/`BSE`, `CASH`, `exchange_token`) | Verified on `NIFTY`, `BANKNIFTY`, `FINNIFTY`, `SENSEX` |
| Initial 10-Second Script Canary | `81` equity ticks + `254` index ticks (`335` ticks total) | Genuine NSE live price updates |
| Live FastAPI Daemon Continuous Stream | **`3,542+` live ticks received** within first ~3 minutes | Live heartbeats and `GROWW_WS_TICK` pub/sub active |
| Measured Provider-to-App Delay | `-734.3 ms` average | Reveals ~0.73s local Windows clock skew vs Groww/NSE clock; reported transparently without hiding |
| WebSocket Volume Semantics | `volume_available = False` enforced | Verified raw `subscribe_ltp` sends `volume: 0.0` placeholder; strictly ignored — verified volume sourced only from REST quote & historical candles |

---

## 2. Live REST Quote & Portfolio Canary

| Check | Endpoint | Measured Result |
|---|---|---|
| Live Quotes (`17 / 17` symbols) | `GET /v1/live-data/quote` | `200 OK` on 11 NSE equities + 5 benchmark indices (`NIFTY`, `BANKNIFTY`, `FINNIFTY`, `MIDCPNIFTY`, `SENSEX`) + actual Groww holding `JPL` across consecutive 60-second cycles |
| Live LTP Batch (`4 / 4`) | `GET /v1/live-data/ltp` | `200 OK` (`NSE_SIEMENS`, `NSE_RELIANCE`, `NSE_TCS`, `NSE_NIFTY`) |
| Live OHLC Batch (`4 / 4`) | `GET /v1/live-data/ohlc` | `200 OK` (`4 / 4`) |
| Read-Only Holdings Sync | `GET /v1/holdings/user` | `200 OK` — `2` holdings (`RELIANCE`, `JPL`) synced |
| Read-Only Positions Sync | `GET /v1/positions/user?segment=CASH` | `200 OK` — `1` cash position synced |
| Read-Only Daily Order List | `GET /v1/order/list` | `200 OK` — `2` daily orders retrieved read-only |

---

## 3. Canonical Reconciliation & Live Forward Paper Logging Canary

- **1m → 5m Canonical Reconciliation:** **`894 / 894` (100.0%)** exact match across `SIEMENS` (`296/296`), `RELIANCE` (`299/299`), and `TCS` (`299/299`); `0` corrected, `0` unreliable, Candle Quality Grade **`HIGH`**.
- **ML Provenance Guard on `GROWW_LIVE`:** Verified live on `GET /api/v1/ml/predict/RELIANCE?mode=GROWW_LIVE`:
  - `candle_source = "groww_historical_candles"`
  - `model_validated_for_mode = false`
  - `entry_long.approval_status = "MODEL NOT VALIDATED"`
  - `entry_long.provenance_mismatch = true`
  - `entry_long.live_trade_blocked = true`
- **Immutable `GROWW_LIVE` Forward Prediction Logged:**
  - `prediction_id = 4` (`ml_forward_predictions`), `symbol = RELIANCE`, `data_mode = GROWW_LIVE`, `entry_price = ₹1,255.00`, `stop_loss = ₹1,251.23`, `target_price = ₹1,260.65`, `proposed_action = "WAIT / NO TRADE"` (strictly blocked by provenance guard), `outcome_status = "PENDING"`, logged at `2026-12-18 14:43:08 IST`.
