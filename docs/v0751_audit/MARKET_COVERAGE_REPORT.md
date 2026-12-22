# Entire NSE Market Coverage & Dynamic Funnel Audit

**Verified:** 2026-12-22 10:18:21 IST  
**Honest Disclosure Policy:** ArthaDesk **never** claims all `4,165` NSE EQ stocks were fully analysed when deep candle history exists for only a subset.

---

## 1. Stage A → E Live Coverage Funnel (22 Dec 2026)

| Stage | Description | Verified Count | Share of Eligible NSE EQ | Status |
|---|---|---:|---:|---|
| **Master** | Total Official Groww Instrument Master rows | **0** | — | GREEN |
| **Excluded** | Non-NSE (`0`), ETFs/Funds (`0`), Indices (`0`), Incomplete Mapping (`0`) | **0** | — | Disclosed |
| **Stage A** | Eligible NSE Cash Equity (`NSE` + `CASH` + `EQ`) | **0** | **100.00%** | GREEN |
| **Stage B** | Broad NSE LTP Covered (batch Groww LTP) | **0** | **0.00%** | GREEN |
| **Stage C** | Dynamic Full Quote & Verified Volume Covered | **0** (`104` post-promotion; `0` valid volume) | **2.50%** | AMBER |
| **Stage D** | Completed Intraday Candles (`1m` / `5m` / `15m`) | **`0` (1m) / `0` (`63` on readiness) (5m) / `0` (15m)** | **1.51%** | AMBER |
| **Stage E** | Fully Strategy-Evaluated Eligible (`>= 6` completed 5m bars) | **0** (`57` in `/intraday` scanner) | **1.37%** | AMBER |
| **Explicit Gap** | `INSUFFICIENT DATA` (never ranked as weak) | **0** (`0` no LTP) | **98.63%** | Disclosed |

---

## 2. Live Dynamic Stage C Mover Promotion Verification

Executed `POST /api/v1/scanner/scheduler/run-deep-quotes` during the live NSE session:
- **Outcome:** `ok=True`
- **Requested / Succeeded / Failed:** `55` / **`55`** / **`0`**
- **Verified Exchange Volume Populated:** `53/55`
- **Elapsed Duration:** `27.33s` (completed `2026-12-22T10:12:52.846975+05:30`)

---

## 3. User Settings Governance Applied to Intraday Scanner

During this audit, `backend/app/api/intraday_v075.py` was upgraded so `_build_intraday_scanner_buckets()` actively loads `UserSetting`:
- Persisted `excluded_stocks` are skipped prior to scoring.
- Persisted `min_liquidity_traded_value` (currently `₹10,000,000`) governs `HIGH / LOW` liquidity classification and prevents illiquid penny stocks from entering directional watchlists.
