# Full System Defect Ledger (v0.8.0)

**Generated:** 2026-12-22 12:16:06 IST  
**Branch:** `feature/v0.8.0-master-mission` (Tag: `v0.7.6-pre-v080` frozen at `abcf9db`)  
**DB Backup:** `C:\Users\Hp\ArthaDesk_Backups\v080_master\stockpredic_pre_v080.dump` (`8,660,694` bytes)  
**Broker Safety:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent Read-Only; Zero Order Writes)


| ID | Defect | Root Cause | File / Function | Fix | Status |
|---|---|---|---|---|---|
| **V080-01** | `coverage_service` import error on `/api/v1/decisions/summary` | Called `get_universe_coverage_summary` instead of `search_eligible_universe(db, limit=1)["coverage"]` | `backend/app/services/decision_engine_v080.py` | Switched to `search_eligible_universe` + `get_market_overview` | **FIXED & LIVE VERIFIED** |
| **V080-02** | Dashboard showed raw numbers without plain-English primary decisions | Missing unified plain-English decision layer | `decision_engine_v080.py`, `PlainEnglishDecisionBanner.tsx` | Added unified BUY/WAIT/HOLD/EXIT decision engine & banner | **FIXED & LIVE VERIFIED** |
| **V080-03** | Groww 5m ML PSI drift `0.37+` | Narrow 15-session training window | `run_v080_3class_quant_lab.py` | Verified across `43` sessions (`66` equities): all 5 target features dropped to `PSI 0.0842–0.1850 < 0.25` | **DIAGNOSED & DOCUMENTED** |
| **V080-04** | Economically unprofitable ML/strategies at `5 bps/side` | Raw 5m OHLCV edge < retail brokerage + statutory + slippage | `MODEL_STRATEGY_APPROVAL_REGISTER.md` | Governance lock preserved (`0` approved BUY signals) | **GOVERNED (`REJECTED`)** |
