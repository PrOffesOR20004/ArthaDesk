# ArthaDesk v0.7.1 — Authoritative Central Candidate & Risk Engine Audit

- **Timestamp (IST):** `2026-12-18 19:10 IST`
- **Software Version:** `ArthaDesk v0.7.1`
- **Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent, Architectural & CI Enforced — Read-Only Groww Integration)
- **Instrument Snapshot Hash:** `b63975053b588953`
- **Verification Command:** `GET /api/v1/candidates + GET /api/v1/assistant/context + pytest test_central_candidates_exit_monitoring_and_readonly_ai_context`
- **Approval / Evidence Status:** `END-TO-END TESTED` · `BROWSER VERIFIED` · Single Source of Truth Enforced

---

## 1. Cross-Page Consistency Verification

- **Single Backend Authority:** `get_authoritative_candidates()` (`backend/app/services/candidate_service.py` -> `GET /api/v1/candidates`) is consumed by `/dashboard`, `/scanner`, `/buy-opportunities`, `/sell-opportunities`, and `/api/v1/assistant/context`.
- **Central Model Approval Registry Wired:** `build_ai_companion_context()` embeds the full 24-model `model_approval_registry` summary and per-model governance statuses directly from `backend/app/quant/ml/registry.py`.
- **Actual Holdings Exit Monitoring Preserved:** Even when `0` new buy or short candidates qualify, `/api/v1/candidates` and `/sell-opportunities` ALWAYS evaluate and surface Actual Groww Holdings (`JPL`, `RELIANCE`) separately from new intraday short candidates.
- **Capital-Unconfigured Honesty:** Returns `quantity_display="QUANTITY NOT AVAILABLE"` whenever user trading capital is unconfigured, and strictly enforces `live_order_execution_enabled=false` and `live_actionable=false`.
