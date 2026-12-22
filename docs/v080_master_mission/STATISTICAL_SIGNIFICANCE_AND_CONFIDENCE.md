# Statistical Significance & Session-Level Block Bootstrap CIs

**Generated:** 2026-12-22 12:16:06 IST  
**Branch:** `feature/v0.8.0-master-mission` (Tag: `v0.7.6-pre-v080` frozen at `abcf9db`)  
**DB Backup:** `C:\Users\Hp\ArthaDesk_Backups\v080_master\stockpredic_pre_v080.dump` (`8,660,694` bytes)  
**Broker Safety:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent Read-Only; Zero Order Writes)


Using session-level block bootstrap (`2,000` resamples across trading dates to account for same-day cross-stock correlation):
- `v080_3class_logreg`: 95% CI **`[-44667.16, -1090.05]`** (`REJECTED`)
- `v080_3class_rf`: 95% CI **`[-11131.76, -171.52]`** (`REJECTED`)
- Best deterministic candidate `new_orb15_vol_retest_long`: 95% CI **`[-₹102.88, +₹61.40]`** at `5 bps/side` (`REJECTED`).
