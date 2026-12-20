# ArthaDesk v0.7.4.1 — Model & Strategy Intelligence Audit

- **Verification Level:** `IMPLEMENTED · UNIT TESTED · INTEGRATION TESTED`
- **Endpoints Verified (`HTTP 200`):** `GET /api/v1/ai/models/intelligence`, `GET /api/v1/ai/strategies/intelligence`

## 1. Live Database Model State (`2026-12-20 IST`)
- **Total Registered ML Artifacts:** `24`
- **Economically Approved:** **`0 / 24`**
- **Statistically Validated:** `18 / 24` (`6` rejected)
- **Drift-Blocked (`PSI >= 0.25`):** **`12 / 24`** (high-PSI features: `gap_pct`, `dist_pdl_pct`, `dist_pdh_pct`, `ema21_vs_50_pct`)
- **Majority-Class Zero-F1 Warning:** **`15 / 24`**
- **Forward Validation Progress:** `0 / 30` genuine live sessions, `0 / 100` completed genuine forward outcomes (`12` simulator trades strictly excluded).

## 2. Live Strategy State
- **Total Intraday Strategies:** `20`
- **Economically Validated:** **`0 / 20`** (`20 / 20` rejected — net-negative after Indian NSE statutory charges & 5–20 bps slippage stress).

## 3. Live FCC Streaming Proof (Scenario S4)
Asking `"Which models need validation and why?"` streamed `109` chunks from `FCC Server (NVIDIA NIM) / nvidia/nemotron-3.5-lightning-30b-a3b` via `get_model_intelligence`, explicitly identifying the `12` drift-blocked models, `0/30` forward sessions, and refusing to equate ROC-AUC with profitability.
