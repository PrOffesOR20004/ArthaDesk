# ArthaDesk v0.7.1 — Full NSE Cash-Equity Market Scanner Validation

- **Timestamp (IST):** `2026-12-18 19:10 IST`
- **Software Version:** `ArthaDesk v0.7.1`
- **Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent, Architectural & CI Enforced — Read-Only Groww Integration)
- **Instrument Snapshot Hash:** `b63975053b588953`
- **Verification Command:** `.\backend\.venv\Scripts\python.exe scratch/v071_phase_bc_live_scan_and_candles.py`
- **Approval / Evidence Status:** `LIVE PROVIDER VERIFIED` · `END-TO-END TESTED` · `BROWSER VERIFIED` · `PARTIAL COVERAGE` (95.75% LTP / 56 Deep Quotes / 25 Strategy-Ready)

---

## 1. Automated Rolling Universe Pass Results (Live Groww API)

Executed live via `UniverseRollingScanner.run_full_universe_ltp_pass()` (`backend/app/services/universe_scanner.py`) using official Groww `GET /v1/live-data/ltp` (`50` symbols/batch, polite `0.22s` inter-batch pacing):

| Metric | Live Measured Value |
|---|---:|
| **Eligible Active NSE `CASH` `EQ` Universe** | **`4,165`** (of `12,855` active CSV rows) |
| **Priority Tiers** | Tier 1 (Holdings/Positions/Watchlists): `20` · Tier 2 (Liquid Stage-1): `36` · Tier 3 (All Remaining NSE EQ): `4,109` |
| **Batches Executed / Full Cycle** | **`84 / 84`** (`0` failed batches) |
| **Full-Cycle Wall-Clock Duration** | **`98.43 seconds`** (`completed_at_ist: 2026-12-18T17:45:17.679286+05:30`) |
| **Genuine LTP Succeeded (After-Hours `LAST_SESSION_CLOSE` Snapshot)** | **`3,988 / 4,165` (`95.75%`)** *(Executed at `17:45 IST` post-close — proves full-universe Groww batch retrieval, NOT live open-market price updates)* |
| **Missing From Groww LTP Endpoint (`PROVIDER_NO_LTP_RETURNED`)** | `177` (classified strictly as `PROVIDER_NO_LTP_RETURNED` — **NOT** mapping failures; verified mapping failures = `1` `TATAMOTORS`) |
| **Volume Integrity on LTP Pass** | Strictly `volume=None` (NEVER coerced to `0`, NEVER fabricated) |

## 2. Stage-2 Deep Quote & Verified Volume Pass (`GET /v1/live-data/quote`)

- **Requested:** `55` Tier 1 + Tier 2 leaders
- **Succeeded:** **`55 / 55` (`100%`)** in **`31.3s`** (`0` failed)
- **Verified Exchange Volume:** **`55 / 55`** (`quote_covered` & `valid_volume_covered` raised from `1` -> **`56`**)

## 3. Exact `198`-Instrument Reconciliation (`4,363` vs `4,165`)

- Raw active `NSE CASH EQ` non-index rows: `4,363`
- Excluded `ETF_OR_FUND_EXCLUDED`: `197`
- Excluded `INCOMPLETE_MAPPING`: `1` (`TATAMOTORS`, `exchange_token=null` post-demerger)
- Scanner-eligible active NSE `CASH` `EQ`: **`4,165`** (exact delta `198`, 100% reproducible)

## 4. Limitations & Honest Disclosure

- LTP coverage is **`95.75%`** (`3,988 / 4,165`), while deep quote/volume (`56`) and full 5m candle/strategy coverage (`25`) remain **`PARTIAL COVERAGE`** (`coverage_tier_status: FULL_LTP_PARTIAL_DEEP`). ArthaDesk explicitly separates broad LTP discovery from deep technical/volume-confirmed strategy coverage.
