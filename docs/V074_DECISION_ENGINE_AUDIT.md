# ArthaDesk v0.7.4 — Decision Engine & Pre-Market Audit

## 1. Dashboard Decision Centre (`frontend/src/components/PersonalDashboard.tsx`)

- Upgraded with the **ArthaDesk AI Assistant & Proactive Attention Strip** directly below the terminal header.
- Displays live verified AI provider banner (`Ollama (Local LLM) · gemma3:1b · CONNECTED`), unread proactive insight count, top active risk alert summary, and one-click `[Ask ArthaDesk AI]`, `[Review Holdings]`, and `[Proactive Insights]` actions.
- Preserves strict separation of Actual Groww Portfolio (`₹25,138.80` invested, `₹27,842.40` current, `+₹2,703.60` / `+10.75%`), Market Pulse (`NIFTY 50`, `NIFTY BANK`, `NIFTY FINANCIAL SERVICES`, `32 ADV / 21 DEC`), Live Interactive Candlestick Chart (`JPL 5m`), and Opportunity/Risk Tabs without fabricating missing candles or converting research matches into approved live trades.

## 2. Pre-Market Data Separation Fix (`frontend/src/app/pre-market/page.tsx`)

- Added explicit **Data Separation Disclosure Card** distinguishing:
  - `PREV SESSION REF: AVAILABLE` (previous-session close, PDH/PDL, prior breadth & sector leaders/laggards).
  - `LIVE AUCTION IEP / IEQ: UNAVAILABLE` outside the 09:00–09:15 IST exchange call-auction window.
- Replaced misleading `VERIFIED` / `VALID` badge on pre-market candidate rows when `iep` is absent with explicit amber **`PREV_SESSION_CLOSE_ONLY`** badge.
- Preserved the strict candle integrity rule: zero ordinary 1m/5m/15m OHLCV candles are ever constructed from pre-open indicative prices.

## 3. Governance & Trade Eligibility Preservation

- Decision outputs continue to honor `0/24` approved ML models and `0/20` economically validated strategies.
- Every research candidate carries traceable data source, observation timestamp, and missing-data disclosures.
