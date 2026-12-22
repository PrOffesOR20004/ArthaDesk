# 3-Class Net-of-Cost Model Retraining Experiments (v0.8.0)

**Generated:** 2026-12-22 12:16:06 IST  
**Branch:** `feature/v0.8.0-master-mission` (Tag: `v0.7.6-pre-v080` frozen at `abcf9db`)  
**DB Backup:** `C:\Users\Hp\ArthaDesk_Backups\v080_master\stockpredic_pre_v080.dump` (`8,660,694` bytes)  
**Broker Safety:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent Read-Only; Zero Order Writes)


- **Dataset:** `66` Groww `5m` NSE equities, **`21,191`** rows across **`43`** sessions (global chronological 60/20/20 split, stride 2).
- **CSV Ledger:** `docs/v080_master_mission/ledgers/v080_3class_rf_holdout.csv`

| Model | Train/Val/Test | Holdout AUC (+1) | LogLoss | Trades (p≥0.40) | Net PnL (5 bps) | PF | Session Block Bootstrap 95% CI | Verdict |
|---|---|---:|---:|---:|---:|---:|---|---|
| `v080_3class_logreg` | 7846/5723/7622 | 0.6282 | 0.9217 | 408 | ₹-150,540.82 | 0.564 | `[-44667.16, -1090.05]` | **`REJECTED`** |
| `v080_3class_rf` | 7846/5723/7622 | 0.6005 | 0.8444 | 266 | ₹-40,531.07 | 0.573 | `[-11131.76, -171.52]` | **`REJECTED`** |

## Feature-Level PSI Drift (Train vs Untouched Holdout — 43 Sessions)
- `gap_pct`: **`0.1261`**
- `dist_pdh_pct`: **`0.1618`**
- `dist_pdl_pct`: **`0.185`**
- `ema21_vs_50_pct`: **`0.1424`**
- `atr_pct`: **`0.0842`**
All 5 previously high-drift features drop below the `0.25` PSI gate once history expands to `43` sessions.
