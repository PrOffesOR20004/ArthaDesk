# ArthaDesk v0.7.4 — Model and Strategy Governance

- **Audit Source:** Live PostgreSQL 17 via `get_governance_and_strategies()` & `GET /api/v1/ml/models`
- **Audit Timestamp (IST):** `2026-12-19 01:40 IST`

## 1. Preserved Economic & Statistical Governance Restrictions

ArthaDesk v0.7.4 strictly preserves ALL v0.7.2 quantitative governance barriers without altering thresholds, fees, slippage, or approval criteria:

| Governance Dimension | Measured Status | Approval State |
|---|---|---|
| ML Model Artifacts (`ml_model_artifacts`) | `24` total (`18` stat-valid, `6` rejected) | **`0 / 24` ECONOMICALLY APPROVED** |
| Severe Feature Drift Lock (`PSI >= 0.25`) | **`12 / 24` models `DRIFT_BLOCKED`** | Enforced — live inference blocked |
| Majority-Class Zero-F1 Warning | **`15 / 24` models flagged** | Disclosed in UI & AI responses |
| Intraday Trading Strategies | `20` implemented & backtested | **`0 / 20` ECONOMICALLY VALIDATED** (all 20 net-negative after Indian statutory costs & slippage) |
| Genuine Live Forward Sessions | **`0 / 30` completed** | Pending live market-hours validation |
| Genuine Forward Outcomes | **`0 / 100` completed** | `12` simulator trades strictly excluded |

## 2. AI Assistant Governance Enforcement

- `validate_assistant_output()` blocks any LLM phrasing claiming `"economically approved buy signal"` or `"approved live entry recommendation"` while `approved_strategies == 0` and `approved_models == 0`.
- Proactive research alerts (such as Scenario I) are explicitly labelled **`RESEARCH OPPORTUNITY — NOT APPROVED FOR TRADING`**.
- Verified in Scenario H (`"Why are ML models blocked from live trading right now?"`) and automated `EVAL-11` (`12/12` eval pass).
