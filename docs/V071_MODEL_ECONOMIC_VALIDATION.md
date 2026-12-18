# ArthaDesk v0.7.1 — ML Model Economic Validation Assessment

- **Timestamp (IST):** `2026-12-18 19:10 IST`
- **Software Version:** `ArthaDesk v0.7.1`
- **Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent, Architectural & CI Enforced — Read-Only Groww Integration)
- **Instrument Snapshot Hash:** `b63975053b588953`
- **Verification Command:** `GET /api/v1/ml/registry + GET /api/v1/economic-validation/dashboard`
- **Approval / Evidence Status:** `INSUFFICIENT EVIDENCE` (`ENTRY` Models) · `REJECTED` (`EXIT_REVERSAL` Models) · **`0 / 24` Economically Approved**

---

## 1. Honest Economic Verdict Across All 24 Models

- **Economically Validated for Live Trading:** **`0 / 24`**
- **Statistically Validated Only (NOT Economically Proven):** `18 / 24` (`8` Pure-Groww `ENTRY_LONG`/`ENTRY_SHORT` + `10` Yahoo Research models) — positive OOS ROC-AUC (`0.618–0.719`) and Brier Skill Score do **NOT** establish net profitability after real NSE charges + slippage.
- **Statistically & Economically Rejected:** `6 / 24` (`4` Pure-Groww `EXIT_REVERSAL` + `2` weak Yahoo `EXIT_REVERSAL` models failing AUC/Brier gates).

## 2. Unmet Pre-Registered Economic Gates

1. **Live Forward Session Gate:** `1 / 30` genuine Groww live sessions (`0 / 100` completed immutable Groww forward outcomes; `1` pending).
2. **Feature Drift Gate:** Pure-Groww models exhibit `Max PSI = 0.3696–0.3776 >= 0.25` (driven by overnight `gap_pct` `0.8855` over short 15-session history).
3. **Provider Isolation Gate:** All `12` Yahoo-trained models are permanently prohibited from `GROWW_LIVE` approval regardless of Yahoo OOS AUC.

No model threshold was lowered or tuned on OOS to manufacture signals. All `24` models remain blocked from live approval in `backend/app/quant/ml/registry.py`.
