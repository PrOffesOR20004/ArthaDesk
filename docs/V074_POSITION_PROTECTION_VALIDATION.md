# ArthaDesk v0.7.4 — Position Protection Validation

## 1. Root Cause Resolved (v0.7.2 -> v0.7.4)

In v0.7.2, `/position-protection` only queried `/api/v1/ml/position-protection` (open paper-simulator positions), causing the page to display zero positions even when real Groww delivery holdings existed.

## 2. Strictly Separated 3-Domain Protection Architecture

Implemented unified backend endpoint `GET /api/v1/ai/position-protection/unified` and `POST /api/v1/ai/position-protection/holding`, and upgraded `frontend/src/app/position-protection/page.tsx` to render all three domains under unmistakable domain banners:

### Domain 1 — Actual Groww Delivery Holdings (`ACTUAL_GROWW_HOLDING`)
Verified live against PostgreSQL 17 and visually confirmed via Chrome CDP screenshot (`v074_final_protection.png`):
- **`JPL` (Jio Platforms Limited):** `12 qty`, Avg `₹1,119.00`, LTP `₹1,385.70`, Invested `₹13,428.00`, Current `₹16,628.40`, Unrealised **`+₹3,200.40 (+23.83%)`**, Portfolio Weight **`59.72%`** (Concentration Breach flagged), Protection Status: `PROTECTION_NOT_CONFIGURED`.
- **`RELIANCE` (Reliance Industries Limited):** `9 qty`, Avg `₹1,301.20`, LTP `₹1,246.00`, Invested `₹11,710.80`, Current `₹11,214.00`, Unrealised **`-₹496.80 (-4.24%)`**, Portfolio Weight **`40.28%`** (Concentration Breach flagged), Protection Status: `PROTECTION_NOT_CONFIGURED`.
- Each holding includes an inline **Alert Stop-Loss / Target / Protection Note** editor (`Save Alert Plan`) and `[Ask AI About <SYM>]` button. Saving activates local ArthaDesk monitoring alerts ONLY — never places or modifies a Groww order.

### Domain 2 — Manual Actual Positions (`MANUAL_ACTUAL_POSITION`)
- Strictly separated from Groww synced holdings and paper trading (`0` open manual positions currently recorded).

### Domain 3 — Paper Simulated Positions (`PAPER_SIMULATED`)
- Preserves existing MFE/MAE analytics, strictly monotonic trailing stops (LONG stops only move up; SHORT stops only move down), ML exit risk, and manual paper exit confirmation (`0` open paper positions currently recorded).

## 3. Class C Conversational Confirmation Verification

- Asking ArthaDesk AI `"Set a stop-loss of 1280 and target 1520 on my JPL holding"` triggers `DRAFT_PROTECTION_PLAN` and returns an explicit `pending_confirmation` preview (`save_holding_protection_plan`) without mutating PostgreSQL until the user clicks `Confirm & Save` (`POST /api/v1/ai/confirm-action`). Verified in both pytest and live HTTP testing.
