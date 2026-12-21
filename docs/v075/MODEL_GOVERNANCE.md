# ArthaDesk v0.7.5 — ML Model Laboratory & Strategy Governance Audit

- **Status:** **Verified · Zero Approval Gates Weakened**
- **ML Artifacts Registered:** `24` (`0/24` economically validated; `12/24` `DRIFT_BLOCKED`; `15/24` majority-class zero-F1 warnings)
- **Intraday Strategies Registered:** `20` (`0/20` economically validated; `0/30` genuine live forward sessions; `0/100` genuine forward outcomes)
- **Micro-Scalping Category (1–2m):** `2` strategies evaluated across 5 NSE equities (`0` approved; `REJECTED` / `INSUFFICIENT EVIDENCE`)

## Governance Rules Permanently Enforced in v0.7.5
1. Classification quality (`ROC-AUC`, `F1`) is strictly separated from economic profitability (`net expectancy > 0`, `PF >= 1.25` after full Indian charges + slippage + walk-forward OOS + forward proof).
2. Unapproved models (`MODEL NOT VALIDATED`, `DRIFT_BLOCKED`) and unapproved strategies are **programmatically barred** from entering `buy_candidates`, `short_candidates`, or `best_buy_candidates` in both `candidate_service.py` and `ranking_engine.py`.
3. Zero thresholds, fees, or date ranges were altered to manufacture green signals.
