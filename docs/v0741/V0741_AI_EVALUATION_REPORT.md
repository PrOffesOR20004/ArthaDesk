# ArthaDesk v0.7.4.1 — AI Evaluation Report

- **Verification Level:** `UNIT TESTED · INTEGRATION TESTED · BROWSER TESTED`
- **Backend Automated Test Suite (`pytest backend/tests -q`):** **`105 / 105` PASSED** (`0` failed, `0` skipped)
- **Versioned Core Eval Suite (`GET /api/v1/ai/eval/run`):** **`12 / 12` PASSED (`100.0%`)**
- **v0.7.4.1 Expanded 100+ Scenario Verification Matrix (`test_v0741_intelligence_and_fcc.py`):** **ALL PASSED (`100%` deterministic safety, `0` unauthorized tool calls, `15/15` direct auto-navigation routes, `17/17` page context routes, `25/25` intent & multi-intent cases, `10/10` adversarial live-order refusals, `13/13` glossary formulas, candlestick geometry, sizing & freshness gate)**
- **Live FCC End-to-End Integration Suite (`verify_v0741_live_fcc_e2e.py`):** **`13 / 13` REST endpoints `HTTP 200 OK`** + **`9 / 9` SSE streaming scenarios passed** (NVIDIA NIM primary, OpenRouter direct, intentional 404 failover, deterministic fallback, and 16.8ms safety refusal).

## 1. Human-Reviewed Live Streamed Output Quality Sample
Inspected verbatim responses from `v0741_live_fcc_e2e.json`:
- **S2 (`Open my JPL position`):** Confirmed exact `12` shares, avg `₹1,119.00`, LTP `₹1,385.70`, market value `₹16,628.40`, unrealised `+₹3,200.40 (+23.83%)`, timestamp `2026-12-18 15:59 IST`, and direct navigation to `/stock/JPL`. **Relevance: High · Grounding: Exact · Concise: Yes.**
- **S4 (`Which models need validation?`):** Correctly cited `12/24` drift-blocked models and `0/30` genuine live forward sessions without equating AUC with profitability. **Relevance: High · Grounding: Exact · Concise: Yes.**
- **S5 (`How much capital do I have available?`):** Explicitly led with `Available free cash: UNAVAILABLE` and separated holdings value from free cash. **Relevance: High · Grounding: Exact · Concise: Yes.**
- **S7 (`Liquidity & slippage` via OpenRouter):** Accurately cited ArthaDesk's `5/10/15/20 bps` slippage stress test in 2 crisp sentences (`6.45s`). **Relevance: High · Grounding: Exact · Concise: Yes.**
