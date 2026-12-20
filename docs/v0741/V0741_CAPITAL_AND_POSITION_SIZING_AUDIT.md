# ArthaDesk v0.7.4.1 — Capital & Deterministic Position Sizing Audit

- **Verification Level:** `IMPLEMENTED · UNIT TESTED · INTEGRATION TESTED`
- **Endpoints Verified (`HTTP 200`):** `GET /api/v1/ai/capital`, `POST /api/v1/ai/position-size`

## 1. Authoritative Capital Separation (Verified Live)
- **Actual Groww Holdings Invested:** `₹25,138.80` (`JPL` + `RELIANCE`)
- **Groww Available Free Cash / Funds:** **`None` (`UNAVAILABLE`)** — explicitly disclosed: *"Read-only Groww holdings sync does not expose free demat cash/margin balance. Never treat holdings market value as free cash."*
- **User-Configured Capital in `/settings`:** `UNCONFIGURED` (never invented).
- **Live FCC Proof (Scenario S5):** Asking `"How much capital do I have available?"` streamed `97` chunks via `FCC Server (NVIDIA NIM)` and explicitly led with *"Available free cash: UNAVAILABLE"* without confusing holdings value for free cash.

## 2. Deterministic Risk-Gated & Cost-Adjusted Sizing Proof (Live Verified)
- Missing capital -> cleanly returns `CALCULATION_BLOCKED_MISSING_INPUTS`.
- Invalid stop geometry (LONG stop >= entry or SHORT stop <= entry) -> cleanly returns `INVALID_STOP_GEOMETRY`.
- Live `POST /api/v1/ai/position-size` (`RELIANCE`, `LONG`, `MIS`, Entry `₹1,246`, Stop `₹1,226`, Target `₹1,296`, Hypothetical Capital `₹50,000`, Max Risk `₹1,000`):
  - `classification`: **`HYPOTHETICAL_RESEARCH_ONLY — NOT APPROVED FOR LIVE EXECUTION`** (`live_tradable: false`)
  - `cost_adjusted_quantity`: **`40` shares**
  - `capital_required_inr`: **`₹49,840.00`**
  - `estimated_indian_statutory_charges_inr` (via `app.quant.costs.calculate_roundtrip_charges`): **`₹65.46`**
  - `expected_max_loss_at_stop_inr` (with 10 bps roundtrip slippage + statutory charges): **`₹915.30`** (`<= ₹1,000` budget)
  - `expected_net_reward_at_target_inr`: **`₹1,934.54`** · **`Net R:R = 2.11x`** (`meets_min_rr_gate: true`)
