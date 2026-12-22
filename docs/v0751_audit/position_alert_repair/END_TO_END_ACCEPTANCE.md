# End-to-End Acceptance Matrix (ArthaDesk v0.7.5.2 P0/P1 Repair)

**Verified:** 2026-12-22 10:51:34 IST  
**17-Point Readiness:** **`AMBER`** (`GREEN: 16`, `AMBER: 1`, `RED: 0`, `GREY: 0`)  
**Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (zero broker order-write paths)

| Requirement | Status | Evidence |
|---|---|---|
| Live monitoring of actual open Groww positions (`KROSS`, `TONBO`) | **GREEN** | Both streaming live over `groww_ws_ltp` (`0.1s` & `0.8s` age), valid VWAP (`₹271.47`, `₹1,836.84`), gross & net P&L, `WATCH / HOLD WITH CAUTION` & `INFO / HOLD`. |
| `MY LIVE POSITIONS` panel on `/dashboard`, `/intraday`, `/portfolio` | **GREEN** | Visually verified in Chrome CDP screenshots (`0` errors, `0` overflow). |
| Deterministic Risk & Exit Engine (`INFO → WATCH → WARNING → URGENT`) | **GREEN** | `129/129` backend pytest pass including all risk/stale/disconnect/exchange-split scenarios. |
| `1m` & `5m` Live-vs-Historical Candle Reconciliation | **GREEN** | `5m`: **`VERIFIED` (`4/4`, `0` div)**; `1m`: **`VERIFIED` (`4/4`, `0` div)** after fixing `1m → 1minute` bug. |
| Market Coverage Report Accuracy | **GREEN** | Reconciled directly from live API: `4,165` eligible → `3,989` LTP (`95.77%`) → `105` quotes → `64` 5m → `64` strategy-evaluated. |
| In-App & Browser Alert Delivery Pipeline | **AMBER** | WS + DB + browser receipt endpoint verified (`GREEN`); external WebPush / Telegram / Email remain **`NOT_CONFIGURED` (AMBER)**. |
| Spoken Voice Alerts (Web Speech Synthesis) | **AMBER** | Implemented with priority queue, DND, test button, 22 Chrome voices detected; **audible speaker verification requires user click in visible Chrome**. |
| ML Models (`0/24`) & Strategies (`0/20`, `0/2` micro-scalp) | **NOT APPROVED** | Governance locks preserved; zero unvalidated signals promoted. |
