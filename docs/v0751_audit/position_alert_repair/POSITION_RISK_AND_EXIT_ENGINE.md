# Deterministic Position Risk & Exit Intelligence Engine

**Verified:** 2026-12-22 10:51:34 IST  
**Severity Ladder:** `INFO → WATCH → WARNING → URGENT`  
**Supported Actions:** `HOLD`, `HOLD WITH CAUTION`, `EXIT REVIEW`, `URGENT EXIT REVIEW`, `REDUCE EXPOSURE REVIEW`, `TARGET REACHED`, `DATA STALE`, `BROKER RECONCILIATION REQUIRED`

## Deterministic Detectors Implemented (`backend/app/services/position_surveillance.py`)
1. Rapid adverse price decline (`recent_drop_pct_5m`)
2. Selling/adverse volume expansion accompanying decline
3. Expanding intraday volatility (`volatility_expanding`)
4. Momentum weakening (3 consecutive adverse completed closes)
5. Verified support/resistance breakdown (prior completed bars)
6. Intraday VWAP breakdown/rejection (strictly when verified-volume VWAP exists)
7. Configured stop-loss approach (`<= 0.35%`) and breach
8. Configured target achievement
9. Intraday MIS square-off window cutoff (`intraday_squareoff_time_ist`)
10. Stale live data suppression (`DATA STALE`, explicit `missing_inputs`, suppresses false stop alerts)
11. Broker disconnect/sync failure (`BROKER RECONCILIATION REQUIRED`)

## 8-Point Explanation Schema Returned on Every Position
`what_happened`, `latest_verified_price`, `entry_price`, `estimated_gross_pnl`, `estimated_net_pnl`, `technical_evidence`, `stop_loss_or_support`, `why_risky`, `review_immediately`.

Zero values are fabricated when VWAP, stop-loss, or target are unconfigured — they are explicitly surfaced in `missing_inputs`.
