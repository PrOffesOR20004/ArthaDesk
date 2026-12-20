# ArthaDesk v0.7.4.1 — Quantitative Glossary & Knowledge Audit

- **Verification Level:** `IMPLEMENTED · UNIT TESTED · INTEGRATION TESTED`
- **Module:** `backend/app/ai/quant_intelligence.py` (`QUANT_GLOSSARY`, `lookup_quant_knowledge`, `analyze_candle_pattern`)
- **Endpoint Verified (`HTTP 200`):** `GET /api/v1/ai/quant-glossary?q=...`

## 1. Source-Linked ArthaDesk Quantitative Knowledge Base
Every definition pairs plain-language explanation with the **exact ArthaDesk implementation formula**, **source code module**, **data requirements**, and **what it does NOT prove**:
- **Indicators:** VWAP, ATR, RSI, EMA (9/21/50/200), ADX, MACD, Bollinger Bands (`backend/app/quant/indicators.py`).
- **Microstructure & Costs:** Liquidity, Bid-Ask Spread, Slippage (`5/10/15/20 bps`), Indian NSE Statutory Cost Schedule (`backend/app/quant/costs.py`).
- **Intraday & Governance:** ORB / ORH / ORL (`09:15–09:30 IST` completed bars only), PSI Feature Drift (`>= 0.25` -> `DRIFT_BLOCKED`).
- **Candlestick Geometry (`analyze_candle_pattern`):** Deterministic OHLC validator for Hammer (requires prior decline + `lower_wick >= 2*body` + minimal upper wick — long lower wick in an uptrend is explicitly labelled `LONG_LOWER_WICK_NOT_HAMMER`), Shooting Star, Doji (`body <= 10%` of range), Bullish/Bearish Engulfing, Marubozu, Inside Bar, Outside Bar.

## 2. Live FCC Verification
- `S7_openrouter_override_fcc` (`FCC Server (OpenRouter) / prime-intellect/intellect-4:free`, `6.45s`): Accurately explained liquidity & slippage using ArthaDesk's exact `5/10/15/20 bps` stress-test parameters.
- `S8_upstream_failover_fcc` (`FCC Server (NVIDIA NIM)`, `fb=True`): Accurately defined ATR citing `backend/app/quant/indicators.py` and the `>= 15` completed-candle requirement.
