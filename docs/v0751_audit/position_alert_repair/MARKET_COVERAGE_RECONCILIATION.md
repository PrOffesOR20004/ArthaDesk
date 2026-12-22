# Market Coverage & Candle Reconciliation Report (Exact Live Snapshot)

**Captured:** 2026-12-22T10:49:49.797277+05:30

## 1. Exact Stage A → E Funnel (`GET /api/v1/scanner/universe`)

| Stage | Count | Share of Eligible NSE EQ |
|---|---:|---:|
| Master (`instrument_master`) | **12,855** | — |
| Eligible NSE EQ (Stage A) | **4,165** | **100.00%** |
| LTP Covered (Stage B) | **3,989** | **95.77%** |
| Full Quote Covered (Stage C) | **105** | — |
| Completed `1m` Candles | **68** | — |
| Completed `5m` Candles | **64** | — |
| Strategy-Evaluated Eligible (Stage E) | **64** | — |
| Explicit `INSUFFICIENT DATA` | **4,101** | — |

## 2. Candle Reconciliation (Post `1m → 1minute` Bug Fix)
- **`5m` Live-vs-Historical Reconciliation:** **`VERIFIED`** (`compared=4`, `divergent=0`)
- **`1m` Live-vs-Historical Reconciliation:** **`VERIFIED`** (`compared=4`, `divergent=0`)
