# Execution Microstructure & Position-Size Sensitivity Matrix

**Generated:** 2026-12-22 12:16:06 IST  
**Branch:** `feature/v0.8.0-master-mission` (Tag: `v0.7.6-pre-v080` frozen at `abcf9db`)  
**DB Backup:** `C:\Users\Hp\ArthaDesk_Backups\v080_master\stockpredic_pre_v080.dump` (`8,660,694` bytes)  
**Broker Safety:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent Read-Only; Zero Order Writes)


Hypothetical `+1.0%` intraday move (`₹1,250 → ₹1,262.50`) across all 5 test sizes & 6 slippage scenarios (`0 / 2 / 5 / 10 / 15 / 20 bps/side`):

| Capital | Qty | Statutory Fees | Breakeven % | Net 0 bps | Net 2 bps | Net 5 bps | Net 10 bps | Net 15 bps | Net 20 bps |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| ₹5,000 | 4 | ₹13.65 | 0.273% | ₹36.35 | ₹34.34 | ₹31.33 | ₹26.30 | ₹21.28 | ₹16.25 |
| ₹10,000 | 8 | ₹27.30 | 0.273% | ₹72.70 | ₹68.68 | ₹62.65 | ₹52.60 | ₹42.55 | ₹32.50 |
| ₹20,000 | 16 | ₹54.35 | 0.272% | ₹145.65 | ₹137.61 | ₹125.55 | ₹105.45 | ₹85.35 | ₹65.25 |
| ₹50,000 | 40 | ₹65.08 | 0.13% | ₹434.92 | ₹414.82 | ₹384.67 | ₹334.42 | ₹284.17 | ₹233.92 |
| ₹100,000 | 80 | ₹82.97 | 0.083% | ₹917.03 | ₹876.83 | ₹816.53 | ₹716.03 | ₹615.53 | ₹515.03 |