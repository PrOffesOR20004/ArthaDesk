# ArthaDesk v0.7.2 — Known Limitations & Remaining Blockers

- **Release:** `ArthaDesk v0.7.2 — Reliability and Operational Hardening`
- **Timestamp (IST):** `2026-12-18 22:30 IST` (NSE Regular Cash Market CLOSED — next valid NSE trading day `2026-12-21 09:15 IST`)
- **Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent Read-Only Broker Connection · Real Order Execution Disabled)
- **Zero-Fabrication Rule:** All figures below come verbatim from live PostgreSQL 17, Groww Read-Only API records, `pytest` (`90/90`), and Headless Chrome CDP QA (`32` routes × `4` viewports).


1. **Genuine Open-Market Live Canary Pending (`PENDING`):** v0.7.2 ran after NSE cash close (`22:09–22:30 IST` Friday). Live-session streaming tick → forming candle → completed candle → portfolio/alert propagation must be verified during the next open NSE session (`2026-12-21 09:15–15:30 IST`).
2. **Deep Market Coverage Remains Partial (`PARTIAL`):** While broad NSE EQ LTP coverage is `3,988 / 4,165` (`95.75%`), full quotes/verified volume cover `56` equities, 5m/15m historical candles cover `25` equities, and 1m candles cover `13` equities (`177` eligible symbols returned `PROVIDER_NO_LTP_RETURNED`; `1` `TATAMOTORS` has `MAPPING_ISSUE`).
3. **Zero Economically Approved Models (`0 / 24`) & Strategies (`0 / 20`):** All `12` Pure-Groww ML models are `DRIFT_BLOCKED` (`PSI 0.3696–0.3776`), `15/24` exhibit zero-F1 majority-class collapse on low intraday breakout base rates, all `20/20` standalone rule strategies are net-negative after Indian statutory charges/slippage, and genuine paper-forward progress stands at `0/30` sessions & `0/100` completed outcomes (`12` simulator trades strictly excluded).
4. **Unconfigured External Macro / News Feeds:** India VIX, GIFT NIFTY, NSE pre-open auction IEP/IEQ order books, overnight news, corporate announcements, earnings calendar, and commodities/USD-INR have no verified authorized data source configured and explicitly display `NOT AVAILABLE — VERIFIED DATA SOURCE NOT CONFIGURED`.
5. **External Telegram Notification Channel Unconfigured:** Optional `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` are not set (`CHANNEL_NOT_CONFIGURED`).
6. **Permanent Read-Only Broker Constraint:** `LIVE_ORDER_EXECUTION_ENABLED=false` is permanently enforced; all actual trades are placed manually by the user inside Groww.
