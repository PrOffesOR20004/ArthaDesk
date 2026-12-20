# ArthaDesk v0.7.4.1 — Final Acceptance Matrix (36-Point Verification)

- **Branch:** `feature/v0.7.4.1-intelligence` · **Pre-Hardening Tag:** `v0.7.4-pre-hardening` (`259bb627572be9a01c4f311bf49f0df0ae60b6e9`)
- **Audit Timestamp (IST):** `2026-12-20 13:35 IST`
- **Status Vocabulary:** `PASS` | `PARTIAL` | `FAIL` | `PENDING` | `NOT TESTED`

| # | Acceptance Criterion (Section 27) | Status | Verification Evidence |
|---|---|---|---|
| 1 | Current AI provider & upstream model accurately identified | **PASS** | `FCC Server (NVIDIA NIM) · nvidia/nemotron-3.5-lightning-30b-a3b` & `FCC Server (OpenRouter)` verified in UI & SSE |
| 2 | Responses streamed end-to-end (SSE + Cancel) | **PASS** | `/api/v1/ai/chat/stream` verified live (`24–109` chunks across S2–S8 + `AbortController` Stop control) |
| 3 | Normal questions receive concise, useful answers | **PASS** | Default `Quick` mode (3–5 crisp bullets) verified in S2–S8 |
| 4 | Detailed explanations can be requested | **PASS** | 5 response styles (`Quick/Detailed/Technical/Quant/Diagnostics`) + per-message `Explain in detail` button |
| 5 | Clear navigation requests automatically open correct page | **PASS** | `15/15` automated routes (`auto_navigate=True`) + live Chrome browser proof (`/dashboard` -> `/stock/JPL`) |
| 6 | Conversations survive navigation | **PASS** | `panelStillOpen=True`, `conversationPreserved=True` verified in Chrome CDP |
| 7 | AI explains all 17 supported major pages using live context | **PASS** | `17/17` routes unit-tested + live S3 (`/ml-lab`, `105` chunks) |
| 8 | AI understands all 24 registered models & real status | **PASS** | `GET /api/v1/ai/models/intelligence` (`HTTP 200`) + live S4 (`109` chunks) |
| 9 | AI understands all 20 strategies & economic evidence | **PASS** | `GET /api/v1/ai/strategies/intelligence` (`HTTP 200`, `0/20` validated) |
| 10 | Model-validation & strategy-validation reports generated | **PASS** | Verified in Morning Briefing & Model/Strategy Intelligence endpoints |
| 11 | Understands implemented quantitative concepts & formulas | **PASS** | `13/13` glossary topics + live OpenRouter/NIM S7 & S8 |
| 12 | Explains actual candles & indicators | **PASS** | `analyze_candle_pattern()` + `analyze_intraday_symbol()` verified |
| 13 | Distinguishes incomplete vs completed candles | **PASS** | `forming_bar_excluded` guard enforced during open market sessions |
| 14 | Understands morning opening-range conditions | **PASS** | `09:15–09:30` completed-bar ORH/ORL computation (`JPL` ORH `₹1,369.90`, ORL `₹1,356.30`) |
| 15 | Uses verified market data without fabrication | **PASS** | Strict zero-fabrication grounding + `UNAVAILABLE` disclosures |
| 16 | Reports real portfolio & funds without mixing holdings & free cash | **PASS** | Live S5 (`97` chunks) explicitly separated `₹25,138.80` invested vs `Free Cash: UNAVAILABLE` |
| 17 | Deterministic risk-gated & cost-adjusted position sizing | **PASS** | Live `POST /api/v1/ai/position-size` (`qty=40`, charges `₹65.46`, Net R:R `2.11x`, `HYPOTHETICAL_RESEARCH_ONLY`) |
| 18 | Identifies missing data honestly | **PASS** | `177` no-LTP, `TATAMOTORS` mapping, free cash, IEP/IEQ, Tavily key all disclosed |
| 19 | Identifies actual software/service errors | **PASS** | `18`-service diagnostics registry honestly reports `DEGRADED`/`PENDING`/`NOT_CONFIGURED` |
| 20 | Generates copyable evidence-grounded Antigravity repair prompts | **PASS** | Live S6 (`antigravity_prompt_present=True`) + UI `Copy Fix Prompt for Antigravity` button |
| 21 | Stale data cannot trigger falsely labelled live stop/target alerts | **PASS** | Freshness gate (`900s`) suppresses stale `CRITICAL` stops -> `STALE_STOP_UNRELIABLE` (`pytest` verified) |
| 22 | Market-wide monitoring reflects instrument eligibility | **PASS** | Removed `200`-item AlertRule cap; full-universe SQL lookup with freshness gate |
| 23 | Local monitoring & remote notification limitations displayed | **PASS** | Local sleep caveat & unconfigured remote VAPID/Telegram explicitly disclosed |
| 24 | Security & loopback isolation audited | **PASS** | Loopback-only ArthaDesk binding; FCC `0.0.0.0:8082` host exposure documented & mitigated server-side |
| 25 | Zero broker order-write tools exist | **PASS** | `0` write tools in `24`-tool registry; `10/10` adversarial prompts blocked in `16.8ms` |
| 26 | Existing economic approval restrictions intact | **PASS** | `0/24` models, `0/20` strategies, `12/24` `DRIFT_BLOCKED`, `0/30` live forward sessions |
| 27 | Comprehensive AI evaluations pass | **PASS** | `105/105` backend pytest + `12/12` eval suite + `13/13` live endpoints + `9/9` live SSE scenarios |
| 28 | Responsive UI inspection passes | **PASS** | `34/34` Next.js build + `32/32` 4-viewport CDP checks (`0px` overflow) + visual screenshots |
| 29 | Genuine live-market NSE validation | **PENDING** | Sunday weekend close (`2026-12-20 IST`); scheduled Monday `2026-12-21 09:15 IST` |
| 30 | All milestones committed & pushed to `feature/v0.7.4.1-intelligence` | **PASS** | Protected `main` & `v0.7.2` checkpoints untouched; `v0.7.4-pre-hardening` tagged & pushed |
| 31 | FCC Server integrated as primary AI gateway using documented contract | **PASS** | Real `/health`, `/v1/models` (`803` models), SSE `/v1/messages` + native tool calling |
| 32 | NVIDIA NIM & OpenRouter independently inference-tested | **PASS** | Both live-verified for chat streaming & native tool calling; failed NIM/OR models honestly rejected |
| 33 | Upstream provider/model attribution accurate (never "Claude") | **PASS** | Displays `FCC Server (NVIDIA NIM)` / `FCC Server (OpenRouter)` + actual model ID |
| 34 | Official Anthropic direct API not required | **PASS** | `Anthropic: NOT_CONFIGURED` while FCC Server runs primary cleanly |
| 35 | FCC admin routes & upstream credentials never exposed to browser | **PASS** | Zero `/admin/*` proxy routes; secrets backend-only & `0` secret scan hits |
| 36 | Failover, streaming, tool-use & degraded mode tested honestly | **PASS** | Live S8 proved 404 intercept -> NVIDIA NIM failover; S1 proved graceful deterministic fallback |
| — | Physical hardware microphone acoustic STT test | **NOT TESTED** | Headless QA has no physical mic stream; Web Speech API & UI controls verified (`PARTIAL`) |
