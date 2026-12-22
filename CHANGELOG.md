# CHANGELOG

## [0.7.5.1] - 2026-12-22 (Branch `feature/v0.7.5-production-repair`, Tag `v0.7.5.1-pre-audit` frozen at `0d422b3`)
### Full System Integration Audit, Settings Validation Hardening, P1 Dashboard Fix & Live NSE Open-Market Verification (`LIVE_ORDER_EXECUTION_ENABLED=false`)
- **Fixed P1 `GET /api/v1/dashboard/home` Crash (`backend/app/api/v070_terminal.py`):**
  - Replaced invalid `a.is_read` attribute access on `AlertHistory` with `bool(a.acknowledged)` (preserving backward-compatible `is_read` & `acknowledged` JSON keys), resolving HTTP 500 whenever `alert_history` was non-empty.
- **Hardened `PUT /api/v1/settings` & Full 20-Field Settings Integration (`backend/app/api/auth.py`, `frontend/src/app/settings/page.tsx`, `backend/app/api/intraday_v075.py`):**
  - Added strict Pydantic v2 bounds, cross-field validators (`available_capital <= total_trading_capital`, `max_risk_per_trade_amount <= max_daily_loss`, valid IST square-off window `09:15–15:29`, allowed `theme` & `trading_horizon`), explicit `null` rejection on non-nullable DB columns (`HTTP 422`), `exclude_unset=True` partial-update preservation, and safe realistic Swagger `json_schema_extra`.
  - Exposed all 5 previously missing settings fields (`theme`, `max_risk_per_trade_pct`, `max_capital_exposure_pct`, `max_sector_exposure_pct`, `max_spread_pct`) and inline validation error display in `frontend/src/app/settings/page.tsx`.
  - Wired persisted `UserSetting.excluded_stocks` and `UserSetting.min_liquidity_traded_value` into `/api/v1/intraday/command-centre` scanner bucketing.
- **Mitigated `GET /api/v1/ops/oos-audit` Repeated Timeout (`backend/app/api/ml_lab.py`):**
  - Added 300-second in-memory TTL cache with opt-in `?force_refresh=true` (cached latency verified at `6.4 ms`).
- **Genuine Live NSE Session Verification (`2026-12-22 09:27–10:15 IST`) & 13-Report Audit Package (`docs/v0751_audit/`):**
  - Verified 17-point readiness (`15 GREEN`, `2 AMBER`, `0 RED`), 2-cycle 10-second live Groww canary (`8/8` symbols advancing WS ticks, LTP, and verified exchange volumes), live `5m` candle reconciliation (`VERIFIED` `9/9` matched, `0` divergent), dynamic Stage C deep-quote promotion (`55/55` ok), live FCC `:8082` + NVIDIA NIM (`nvidia/nemotron-3.5-lightning-30b-a3b`) chat + SSE streaming, `124/124` backend pytest, `3/3` Vitest, `37/37` Next.js build, and `18/18` desktop+mobile Headless Chrome CDP QA (`0` errors, `0` overflow).
  - Authored all 13 required audit reports in `docs/v0751_audit/*.md`; preserved strict governance (`0/24` ML models, `0/20` intraday & `0/2` micro-scalp economically approved; `LIVE_ORDER_EXECUTION_ENABLED=false`).

## [0.7.5] - 2026-12-21 (Branch `feature/v0.7.5-production-repair`, Tag `v0.7.4.1-pre-v0.7.5` frozen at `f1aaad6`)
### Critical Production Repair & Intraday Intelligence Upgrade (Permanently Read-Only `LIVE_ORDER_EXECUTION_ENABLED=false`)
- **Eliminated Both React `Maximum update depth exceeded` Crashes (`frontend/src/lib/dataMode.tsx`, `AppShell.tsx`, `CandlestickChart.tsx`, `PersonalDashboard.tsx`, `stock/[symbol]/page.tsx`, `desk/page.tsx`):**
  - Moved high-frequency `GROWW_WS_TICK` state into an isolated `200ms`-batched external `LiveTickStore` (`useSyncExternalStore` via `useLiveTicks()` / `useSymbolTick()`), memoized `DataModeContext.Provider`, added strict tick equality checking, bounded exponential WS backoff (`2s -> 30s`), and duplicate-socket prevention.
  - Extracted `<ISTClock />` into a `React.memo` leaf component so 1s IST ticks never re-render `AppShellInner` or `{children}`.
  - Replaced inline object `levels` dependency in `CandlestickChart` with primitive `levelsKey` + ref and added `scrollIntoView` to Desk `Load Plan`.
  - Added automated Vitest + React Testing Library regression suite (`frontend/src/__tests__/react_stability.test.tsx`: `3/3` passing).
- **Repaired Groww Live Data & Authoritative Position Reconciliation (`backend/app/services/position_reconciliation.py`, `portfolio_service.py`, `client.py`, `api/portfolio.py`):**
  - Implemented non-destructive read-only reconciliation preserving verified DB snapshots on 401/403/500/malformed broker responses while cleanly distinguishing genuine HTTP 200 empty `[]` responses.
  - Fixed cross-exchange (BSE + NSE) ISIN netting and deduplicated repeated Groww cross-exchange `realised_pnl` (verified live on real `2026-12-21` trades: `6` raw legs -> `4` MIS closed trades `DRREDDY`, `HAL`, `INFY`, `IVALUE`, exact `-₹79.20` gross instead of double-counted `-₹141.90`).
  - Integrated verified read-only `GET /v1/margins/detail/user` (`clear_cash = ₹1,620.96`, `mis_balance_available = ₹1,488.62`) and `GET /v1/order/list` (`8` executed orders on `2026-12-21`, ignoring unfilled orders).
- **Real-Time Position Surveillance & Deduplicated 6-State Alerts (`backend/app/services/position_surveillance.py`, `main.py`):**
  - Added lifespan surveillance engine with 30s live-session broker auto-sync, 7 deterministic actions (`HOLD | EXIT REVIEW | REDUCE EXPOSURE REVIEW | STOP-LOSS AT RISK | TARGET REACHED | DATA STALE | BROKER RECONCILIATION REQUIRED`), stale-price false-alert suppression, 5m deduplication, and truthful 6-state delivery tracking.
- **New Pages & Micro-Scalping Research (`backend/app/api/intraday_v075.py`, `backend/app/quant/micro_scalping.py`, `/intraday`, `/market-open`, `/system-health`):**
  - Built **Intraday Command Centre** (`/intraday`), **Market Open & Candle Lab** (`/market-open`), and **System Health & Operational Diagnostics** (`/system-health`) with 15-service truthful status & trace IDs.
  - Built 1–2m `MICRO-SCALPING` chronological walk-forward engine tested on 11,250 real Groww 1m candles (`0` approved after NSE charges + spread + slippage; `live_actionable = false`).
- **Forensic Incident Investigations & Strict Governance Gates (`candidate_service.py`, `ranking_engine.py`, `docs/v075/`):**
  - Reconstructed `BELRISE` missed opportunity (`2026-12-21` ORH `₹261.81` breakout at `09:45 IST` missed due to Stage C/D candle/deep-quote bottleneck) and `DRREDDY` losing trade (`-₹3.20` gross / `-₹15.47` est. net after `₹12.27` charges on qty=1; blocked unapproved models/strategies from ever entering `buy_candidates` / `BUY_OPEN_LONG`).
  - Authored all 17 `docs/v075/*.md` deliverables and verified `117/117` backend pytest, `3/3` frontend Vitest, `37/37` Next.js production build, and `5/5` Headless Chrome CDP routes (`0` errors, `0` overflow).

## [0.7.4.1] - 2026-12-20 (Branch `feature/v0.7.4.1-intelligence`, Tag `v0.7.4-pre-hardening` frozen at `259bb62`)
### Added & Hardened — FCC-First Primary AI Gateway, Live SSE Streaming, Direct Auto-Navigation, 17-Route Page Context, Morning Briefing, Quant/Model/Intraday Intelligence, Deterministic Sizing, Diagnostics + Antigravity Handoff & Freshness-Gated Proactive Monitoring
- **FCC-First Primary AI Gateway (`backend/app/ai/providers/fcc_provider.py`, `provider_router.py`):**
  - Integrated directly against the verified running FCC Server (`Claude Code Proxy v2.1.0` at `http://127.0.0.1:8082`): `GET /health`, authenticated `GET /v1/models` (`803` live models discovered: `66` NVIDIA NIM, `730` OpenRouter), and always-streaming Anthropic SSE `POST /v1/messages` with native `tool_use` support (`963ms` NVIDIA NIM, `1.93–2.99s` OpenRouter).
  - Implemented task-profile routing (`FAST_CHAT`, `GENERAL_REASONING`, `COMPLEX_REASONING`, `QUANT_EXPLANATION`, `CODE_DIAGNOSTICS`, `WEB_RESEARCH_SYNTHESIS`, `TOOL_USE`), inline HTTP-200 upstream error interception (`_is_fcc_inline_upstream_error`) with live failover (`NVIDIA NIM -> OpenRouter -> Ollama -> Deterministic Grounded Fallback`), and strict honest attribution (`FCC Server (NVIDIA NIM)` / `FCC Server (OpenRouter)` — never "Claude"; official Anthropic API optional & not required).
- **Real SSE Token Streaming & Concise Answer Policy (`POST /api/v1/ai/chat/stream`, `ArthaDeskAI.tsx`, `system_prompt.py`):**
  - Streamed live tokens (`24–109` chunks/turn) with `AbortController` Stop control, live tool-execution chips, 5 response modes (`Quick` default 3–5 concise bullets, `Detailed`, `Technical`, `Quant`, `Diagnostics`), and one-click `Explain in detail`.
- **Direct Automatic Application Navigation (`ArthaDeskAI.tsx`, `knowledge_retriever.py`, `arthadesk_tools.py`):**
  - Fixed empty-keyword `/` route-scoring bug; clear navigation prompts automatically invoke Next.js `router.push()` (`15/15` automated routes + live browser proof `/dashboard` -> `/stock/JPL` with preserved AI panel & conversation).
- **Full Application Intelligence (`backend/app/ai/page_context.py`, `backend/app/ai/quant_intelligence.py`):**
  - Added authoritative Page Context Engine across all `17` major routes, 8-section session-aware Morning Briefing (`GET /api/v1/ai/morning-briefing` + `/dashboard` one-click button), live 24-model & 20-strategy intelligence (`0/24` & `0/20` economic gates preserved), source-linked Quantitative Glossary + Candlestick Geometry validator, completed-candle Intraday & 15m ORH/ORL analysis, Authoritative Capital Separation (never confusing holdings value with `UNAVAILABLE` Groww free cash), deterministic cost-adjusted hypothetical position sizing (`POST /api/v1/ai/position-size`), and 18-service System Diagnostics + copy-ready **Antigravity Repair Prompt** handoff.
- **Freshness-Gated Proactive Monitoring (`backend/app/ai/proactive_monitor.py`):**
  - Added `900s` freshness gate suppressing false live `CRITICAL` stop alerts on stale/after-hours snapshots (`MONITORING UNRELIABLE — DATA STALE`) and removed the 200-item `AlertRule` snapshot cap.
- **Verification & Documentation:** `105 / 105` backend `pytest` passed, `12 / 12` core AI eval passed, `13 / 13` live v0.7.4.1 endpoints `HTTP 200`, `9 / 9` live FCC SSE streaming & failover scenarios passed, `34 / 34` Next.js production pages built, `32 / 32` 4-viewport Chrome CDP checks (`0px` overflow) + live direct-navigation screenshot proof, and all **`21` `docs/v0741/V0741_*.md`** reports authored. Live open-market NSE canary remains honestly **`PENDING`** until Monday `2026-12-21 09:15 IST`.

## [0.7.4] - 2026-12-19 (Branch `feature/v0.7.4-ai-first`)
### Added — AI-First Autonomous Personal Trading Assistant, Proactive Monitor, Voice Controls, 3-Domain Position Protection & Pre-Market Separation
- **Permanent Read-Only Broker Hardening (`LIVE_ORDER_EXECUTION_ENABLED=false`):** Added pre-LLM deterministic short-circuit (`is_live_order_request` in `backend/app/ai/safety_guard.py` & `orchestrator.py`) refusing any live broker order request in `15.4 ms` with `0` tool/LLM/broker calls; enforced `0` broker order-write tools across the `14`-tool registry (`FORBIDDEN_TOOL_NAMES` hard denylist).
- **Modular Agentic AI Backend (`backend/app/ai/`, `backend/app/api/ai_assistant.py`, Migration `b8e4c2a9d107`):**
  - Added 7 reversible additive PostgreSQL tables (`ai_conversations`, `ai_messages`, `ai_memory_items`, `ai_provider_configs`, `ai_tool_audit_logs`, `proactive_insights`, `web_push_subscriptions`).
  - Built bounded orchestrator (`max_iterations <= 4`), 14 allowlisted typed tools (Class A read-only, Class B safe UI navigation over `31` dynamically discovered routes, Class C explicit-confirmation drafts), internal versioned RAG retriever, non-sensitive user memory store with credential rejection, and Fernet-encrypted multi-provider router (`Anthropic Official Claude`, optional `FCC Proxy`, live `Ollama (Local LLM)` with 20s health TTL cache, and `Deterministic Grounded Fallback`).
  - Added supervised single-loop `ProactiveMonitorWorker` (`60s` cycle) monitoring portfolio concentration (`JPL 59.72%`, `RELIANCE 40.28%`), missing holding stop-loss plans, stop-crossed/approaching/target-reached levels, `AlertRule`s, ML `DRIFT_BLOCKED` status, and Groww token health, broadcasting live `PROACTIVE_INSIGHT` WebSocket events and isolated `is_simulated=true` test scenarios.
  - Added versioned 12-case automated AI evaluation suite (`GET /api/v1/ai/eval/run` -> `12/12 PASS`).
- **Global Floating ArthaDesk AI UI, Voice & Settings (`frontend/src/components/ArthaDeskAI.tsx`, `AppShell.tsx`, `frontend/public/sw.js`, `settings/page.tsx`):**
  - Mounted persistent floating ArthaDesk AI assistant across all pages (compact / expanded / fullscreen / minimized, `Ctrl+K` shortcut, unread proactive insights badge, clickable UI navigation actions, Class C confirmation preview cards, persistent history).
  - Implemented explicit-click Web Speech API STT (`en-IN`/`en-US`/`hi-IN`, animated waveform, editable transcript, graceful fallback notice) and SpeechSynthesis TTS (Play/Stop/Mute/Auto-read/Speed `0.9x/1.0x/1.25x`).
  - Added Service Worker (`sw.js`) for Desktop Notifications & click-to-navigate, plus AI Provider/Memory/Notification settings in `/settings`.
- **Dashboard AI Strip, 3-Domain Position Protection & Pre-Market Separation:**
  - Added AI Daily Summary & Proactive Attention strip on `/dashboard`.
  - Upgraded `/position-protection` (`GET /api/v1/ai/position-protection/unified`) to strictly separate **Actual Groww Holdings** (`JPL`, `RELIANCE` with inline Alert Stop-Loss/Target form), **Manual Actual Positions**, and **Paper Simulated Positions**.
  - Upgraded `/pre-market` with explicit Previous-Session Reference vs Current Pre-Open Auction disclosure and `PREV_SESSION_CLOSE_ONLY` badge.
- **Verification & Documentation:** `97 / 97` backend `pytest` passed (`16.43s`), `12 / 12` AI eval suite passed, `34 / 34` Next.js production pages built, `64 / 64` 4-viewport Chrome CDP checks (`0px` overflow, `64/64` AI launcher visible, `0` page errors), live Scenarios A–J verified against local `Ollama (gemma3:1b)` & deterministic fallback, and all **`17` `docs/V074_*.md`** reports authored. Live open-market canary remains honestly **`PENDING`** until Monday `2026-12-21 09:15 IST`.

## [0.7.2] - 2026-12-18
### Added & Hardened — Complete Platform Reliability, Canonical Coverage & Instrument Mapping, Full-Market Daily Plan, Market Replay Fix, ML 10-State Governance & Portfolio-Constrained Backtesting
- **Permanent Read-Only Broker Safety (`LIVE_ORDER_EXECUTION_ENABLED=false`):** Replaced confusing `Live orders disabled (§53)` text in `AppShell.tsx` and `groww-connection/page.tsx` with explicit `READ-ONLY BROKER CONNECTION / REAL ORDER EXECUTION DISABLED` (verified `0` occurrences of `§53` across all `32` routes × `4` viewports).
- **Canonical Instrument Identity & 10-Tier Coverage Service (`backend/app/services/coverage_service.py`, `GET /api/v1/market/coverage`):**
  - Single authoritative coverage & freshness source across Daily Plan, Stock Directory, Scanner & Daily Ops (`4,165` eligible NSE `CASH` `EQ`, `3,988` LTP `95.75%`, `56` quotes/verified volume, `25` 5m/15m candles & research-eligible, `11` validated ML scope, `0` live-approved).
  - Strictly separated `177` `PROVIDER_NO_LTP_RETURNED` from `1` `VERIFIED_MAPPING_FAILURE` (`TATAMOTORS`, `exchange_token=None`) and `0` `TEMPORARY_FETCH_FAILURES`.
  - Eliminated observation clipping bugs (`.limit(1000)` in `market_service.py`, `.limit(600)` in `portfolio_service.py`) via exact SQL `func.max(id)` grouping.
  - Enforced source-timestamp freshness policy (`FRESH_LIVE | DELAYED | LAST_SESSION_CLOSE | STALE | PARTIAL | UNAVAILABLE`) — closed markets never display `FRESH_LIVE`.
- **Full-Market, Session-Aware Daily Trading Plan (`backend/app/services/daily_plan_service.py`, `frontend/src/app/daily-plan/page.tsx`):**
  - Upgraded `/daily-plan` to cover all `4,166` NSE rows with 8 availability categories, 12 structured Market Overview cards (`NOT AVAILABLE — VERIFIED DATA SOURCE NOT CONFIGURED` for unconfigured macro/news feeds), searchable/sortable/paginated stock table, expandable per-stock research summaries (`RESEARCH ONLY` / `WATCH — CONFIRMATION REQUIRED`), preserved curated watchlists with rationale/invalidation, and NSE holiday/weekend-aware session dates (`2026-12-18` → `2026-12-21`).
- **Individual Stock Analysis Directory & All-Holdings Navigation (`frontend/src/app/stock/page.tsx`, `frontend/src/app/stock/[symbol]/page.tsx`, `backend/app/api/market.py`):**
  - Created searchable `/stock` directory featuring all actual Groww holdings (`JPL` `INE0BJO01010`, `RELIANCE` `INE002A01018`) & universe stocks; un-hardcoded sidebar link from `/stock/RELIANCE`.
  - Fixed stale-candle bug in `/api/v1/market/stock/{symbol}` (newest 500 bars instead of oldest 500), disabled unsupported intervals, embedded unified Actual Groww Portfolio Connection card matching `/portfolio` & `/sell-opportunities`, and added honest `HOLDING FOUND — VERIFIED MARKET INSTRUMENT MAPPING UNAVAILABLE` fallback.
- **Market Replay Exact Session Alignment & Zero Look-Ahead (`backend/app/services/replay_service.py`, `frontend/src/app/replay/page.tsx`):**
  - Fixed `session_date <= target` cross-session bleed (`30 Nov` cursor on `18 Dec` session) via single-source isolation, strict `session_date == target` cursor alignment (`session_date_verified=True`), and automated future-mutation & future-deletion unit tests.
- **ML 10-State Governance, Portfolio-Constrained Backtesting & 6-State Notifications:**
  - Enforced `DRIFT_BLOCKED` for severe PSI `>= 0.25` (`12/24` Pure-Groww models) and explicit zero-F1 majority-class warnings (`15/24` models); aligned `/daily-ops` & `/api/v1/economic-validation/dashboard` forward counters (`0/30` sessions, `0/100` outcomes; `12` simulator trades strictly isolated).
  - Added `POST /api/v1/research/backtests/portfolio` with cash/exposure/max-open-positions/concentration/daily-loss constraints & automated loss diagnosis (`-₹6,943.50` / `-6.94%`, `58.0%` sideways churn; `0/20` strategies approved).
  - Implemented 6-state notification lifecycle (`EVENT_CREATED / QUEUED / DELIVERY_ATTEMPTED / DELIVERED / DELIVERY_FAILED / CHANNEL_NOT_CONFIGURED`) + cooldown/recovery + `GET /api/v1/ops/notifications/status`.
- **Verification & Audit Corrections:** `90 / 90` backend `pytest` passed, `34 / 34` Next.js pages built (`0` lint/TS errors), `24 / 24` live APIs `200 OK`, `32` routes × `4` viewports (`128` checks `0px` overflow), corrected superseded v0.7.1 forensic docs, and authored all `13` `docs/V072_*.md` reports. Open-market live canary remains **`PENDING`** until `2026-12-21 09:15 IST`.

## [0.7.1] - 2026-12-18
### Added & Reconciled — Automated Full-NSE Rolling Scanner (95.75% LTP), 106,130 Groww Candles, Forensic 24-Model Audit & Registry, Debunked ORB Artifact, Economic Validation Lab & Live NSE Canary Recorder
- **Exact Baseline Reconciliations (`docs/V071_BASELINE_FORENSIC_AUDIT.md`):**
  - Reconciled 100% of the `198`-instrument difference between raw NSE `CASH` `EQ` (`4,363`) and scanner-eligible NSE `CASH` `EQ` (`4,165`) on snapshot `b63975053b588953`: **`197` `ETF_OR_FUND_EXCLUDED`** + **`1` `INCOMPLETE_MAPPING`** (`TATAMOTORS`, `exchange_token=null` post-demerger).
  - Reconciled all 20 v0.7.0 strategy results AND debunked a v0.7.0 backtest-harness artifact on the 5 bidirectional core strategies (`orb_breakout_v1` v0.7.0 `+₹1,763.84` was caused by evaluating `SELL` breakdowns as `LONG` targets).
- **Automated Full NSE Cash-Equity Rolling Scanner & Stage-2 Deep Quotes (`backend/app/services/universe_scanner.py`, `backend/app/main.py`, `frontend/src/app/scanner/page.tsx`):**
  - Built persistent `UniverseRollingScanner` with Tier 1/2/3 priority queues, non-overlapping `asyncio.Lock`, bounded retry/bisection, exact latest-observation subquery (eliminating 5,000-row clipping), 14-metric transparent coverage, and FastAPI lifespan auto-start.
  - **Live Verified Against Official Groww API:** Full 84-batch pass across all `4,165` eligible NSE `CASH` `EQ` stocks completed in **`98.43s`** (`0` failed batches) -> **`3,988 / 4,165` (`95.75%`)** genuine live LTP covered (`177` honestly missing from provider, `volume=None` strictly preserved). Stage-2 deep quote pass succeeded on **`55 / 55` (`100%`)** Tier 1 & Tier 2 stocks in `31.30s` -> **`56 / 56`** full quotes & verified exchange volume.
- **Incremental Groww Historical Candle Expansion (`+12` NIFTY 50 Leaders):**
  - Ingested **`+17,937`** genuine Groww 5m & 15m candles across `12` additional NIFTY 50 equities (`0` errors, `25.76s`) -> **`106,130`** total verified Groww historical candles across **`25`** strategy-ready NSE equities (`100,119` Yahoo research candles preserved untouched).
- **Forensic Audit of All 24 ML Artifacts & Central Model Approval Registry (`backend/app/quant/ml/registry.py`, `GET /api/v1/ml/registry`):**
  - Individually audited all `24 / 24` `.joblib` artifacts (`all_load=True`, `all_infer=True`, `all_parity=True`, strict NaN/Inf/missing rejection, bit-for-bit future-mutation zero-leakage proved for both ENTRY 33 & EXIT 42).
  - Diagnosed per-feature PSI drift root causes on Groww 5m (`gap_pct=0.8855`, `dist_pdl_pct=0.4032`, `dist_pdh_pct=0.2836`, `ema21_vs_50_pct=0.2723`).
  - Enforced 14 independent governance fields per model via `get_central_model_registry()` (`18` statistically validated, `6` rejected, **`0 / 24` economically approved for live**).
- **All 20 Intraday Strategies Slippage Stress Testing (`5/10/15/20 bps`) & Economic Validation Lab (`backend/app/services/economic_validation.py`, `GET /api/v1/economic-validation/dashboard`, `frontend/src/app/daily-ops/page.tsx`):**
  - Under strict direction-matched execution + stop/target geometry validation + max 1 ORB/day across `25` NSE equities × `15` sessions (`₹25,000` ticket, full NSE charges + IPFT + 5/10/15/20 bps slippage), **all `20 / 20` strategies are net-negative** (`orb_breakout_v1` `n=306`, Net `-₹23,469.72`, PF `0.14`, 95% day-block bootstrap CI `[-₹87.28, -₹65.29]`) and honestly marked **`REJECTED`** (`0 / 20` economically validated).
  - Added day-block bootstrap 95% CIs, leave-best-day/symbol robustness, persistent **Live-Session Canary Recorder** (`GET /api/v1/canary/status` -> honestly `PENDING LIVE SESSION` off-hours, strictly rejecting off-hours & synthetic ticks), and full Economic Lab panel on `/daily-ops`.
- **Testing, Build, Visual QA & Documentation (`80 / 80` pytest, `32 / 32` routes, `17 / 17` live APIs, `22 / 22` Chrome CDP viewports):**
  - Added `backend/tests/test_v071_operational_readiness.py` (`7` new suites -> **`80 / 80` PASSED** in `14.03s`), verified `0` lint/TS errors, `22 / 22` visual viewports (`0px` overflow, `0` errors), authored all `17` required `docs/V071_*.md` evidence documents, and passed automated secret-leak audit (`0` leaks).

## [0.7.0] - 2026-12-18
### Added — Unified Institutional Personal Trading Terminal, Full NSE Cash-Equity Scanner (4,165 EQ), 5-Ledger Portfolio Accounting, 12 Pure-Groww ML Models & 20-Strategy Groww Validation
- **Unified Personal Trading Dashboard & Institutional Navigation (`PersonalDashboard.tsx`, `/`, `/dashboard`, `/market-overview`, `AppShell.tsx`):**
  - Built 7-section personal trading home screen with fast parallel first-paint, **Large Live Interactive Candlestick Chart** (contextually defaulting to actual Groww holding `JPL`, 8 timeframes `1m`–`1d`, IST time axis, EMA 9/21/50, VWAP, ORH/ORL, PDH/PDL, live WebSocket forming-bar updates), 6-card Actual Groww Portfolio strip, Live Index Pulse, Clickable Holdings/Positions, Central Opportunities tabs, Risk/Concentration panel, and Expandable Diagnostics.
  - Reorganized navigation into 5 institutional groups (`HOME`, `MARKETS`, `TRADING`, `RESEARCH`, `SYSTEM`), upgraded global search to all `4,165` eligible NSE EQ stocks, and removed obsolete static Free Plan warning banner once Groww live entitlement is verified.
- **Interactive Chart Rendering Fix (`CandlestickChart.tsx`):**
  - Fixed ISO-8601 `timestamp` / `interval_start` parsing (`parseToEpochSec()`) so all canonical Groww candle responses render full 7-layer TradingView candlestick & volume canvases, added client-side EMA 9/21/50 + IST session-reset VWAP calculation when not pre-supplied, and verified visually across `9 / 9` chart viewports (`1440px`, `820px`, `390px`) with `1,788–3,106` non-blank pixel samples.
- **Full NSE Cash-Equity Market Scanner (`universe_scanner.py`, `v070_terminal.py`, `/scanner`):**
  - Dynamically partitions all `12,855` `instrument_master` rows into **`4,165` eligible active NSE `CASH` `EQ`** equities (`8,690` excluded transparently) with ISIN-verified metadata (`JPL` = `Jio Platforms Limited` `INE0BJO01010` strictly distinct from `JIOFIN` `INE758E01017`, `BBOX` = `Black Box Limited` `INE676A01027`) and rolling 50-symbol Groww `/v1/live-data/ltp` batch scanning (`143` live LTP covered; `volume=None` never fabricated).
  - Ingested genuine Groww historical candles for actual holdings/traded stocks `JPL` (`3,979` bars) and `BBOX` (`4,101` bars) -> **`88,193` total verified Groww candles** in PostgreSQL (`100,119` Yahoo bars preserved untouched).
- **5-Ledger Portfolio Accounting & Dual Concentration Breaches (`portfolio_service.py`, `/portfolio`):**
  - Separated Open Intraday Positions (`quantity != 0` -> `0`) from Closed Groww Today Positions (`quantity == 0` -> `1`, `BBOX`, `-₹38.20` explicitly tagged gross before charges), added both cost & market weights, flagged **ALL** concentration breaches (`JPL 53.42%` cost / `59.72%` mkt AND `RELIANCE 46.58%` cost / `40.28%` mkt vs `25%`), and live-verified `GET /v1/order/trades/{id}` (`200 OK`).
- **One Authoritative Central Candidate & Risk Engine + Read-Only AI Companion (`candidate_service.py`, `/api/v1/candidates`, `/api/v1/assistant/context`):**
  - Unified `/dashboard`, `/scanner`, `/buy-opportunities`, `/sell-opportunities`, and read-only AI Companion context on one authoritative risk decision engine; Sell/Exit page strictly separates Actual Groww Holdings Exit Monitoring from new intraday short candidates.
- **All 24 ML Artifacts (`12` Preserved Yahoo + `12` New Pure-Groww) & All 20 Intraday Strategies Verified:**
  - Hardened `load_verified_symbol_bars()` with strict `candle_source`, `is_complete=True`, `quality_status="VALID"` filtering; trained & calibrated 12 new Pure-Groww models (`ENTRY_LONG` / `ENTRY_SHORT` `OOS STATISTICALLY VALIDATED`, `AUC 0.618–0.671`; `EXIT_REVERSAL` `REJECTED` / `MODEL NOT VALIDATED`, `AUC 0.514–0.544`; all `0/24` economically blocked pending 30-session paper forward validation).
  - Fixed 2 production bugs in `intraday_suite.py` (`compute_relative_volume` & `compute_adx` lookup) and backtested all 20 strategies on genuine Groww 5m candles with real NSE charges + IPFT + 5 bps one-way slippage (`orb_breakout_v1` `+₹1,763.84` net; 18 net-negative strategies honestly disclosed).
- **Clock-Skew Separation, Sector Provisional Guard & Complete QA (`feed.py`, `market_service.py`, `test_v070_complete_terminal_and_validation.py`):**
  - Separated `clock_skew_ms` from non-negative calibrated latency, eliminated `FRESH_LIVE · Never` and `<50%` sector `STRONGEST` mislabelling, expanded pytest to **`73 / 73 PASSED`** (including controlled dynamic live-update propagation), built **`32 / 32`** Next.js routes, verified **`13 / 13` live APIs (`200 OK`)** & **`19 / 19` Headless Chrome CDP viewports (`0px` overflow, `0` errors)**, and authored all 13 `docs/V070_*.md` evidence documents.

## [0.6.2] - 2026-12-18
### Added — Genuine Live Groww Authentication, Exclusive `GROWW_LIVE` Market Data, Official `GrowwFeed` WebSocket & Reconciliation
- **Official Groww API Key + Secret (`approval`) Auth & 6-State Connection UX (`backend/app/providers/groww/client.py`, `backend/app/api/groww.py`, `frontend/src/app/groww-connection/page.tsx`):**
  - Implemented `generate_groww_approval_checksum()` (`SHA256(API_SECRET + timestamp)`), centralized `auth` rate-limiter enforcement (`5/s`, `30/m`, `150/24h`), explicit `DAILY APPROVAL REQUIRED` error classification & retry banner, 6-state `connection_state`, and SHA-256 hex log redaction (`SecretRedactingFilter`).
  - Live-verified `POST /v1/token/api/access` (`200 OK`, `active=true`, expires `2026-12-19 06:00 IST`) persisted Fernet-encrypted in PostgreSQL, plus independent 10-point entitlement verification across Quotes, LTP/OHLC batches, Historical Candles, `GrowwFeed` WebSocket, Holdings, Positions, and Daily Orders (strictly read-only; `LIVE_ORDER_EXECUTION_ENABLED=false`).
- **Official `growwapi==1.5.0` Live WebSocket & Exclusive `GROWW_LIVE` Ingestion Service (`backend/app/providers/groww/feed.py`, `backend/app/providers/groww/live_service.py`):**
  - Integrated thread-safe official `GrowwFeed` handling both equities (`subscribe_ltp`) and benchmark indices (`subscribe_index_value`), provider-to-app delay telemetry, and strict `volume_available=False` enforcement on LTP placeholder zeros.
  - Added single-backend `GrowwLiveFeedService` polling verified Groww REST `/v1/live-data/quote` across 11 NSE equities + 5 benchmark indices + actual Groww holdings (`17/17` HTTP `200`), verifying cumulative volume deltas (`compute_cumulative_volume_delta`), and exposing `GET /api/v1/groww/live-dashboard-status`, `POST /api/v1/groww/live/start`, `POST /api/v1/groww/live/refresh`, and `POST /api/v1/groww/live/reconcile`.
- **Current Official `GET /v1/historical/candles` Hardening & 80,113-Bar Groww Dataset:**
  - Verified all 8 Groww historical intervals (`1m`, `3m`, `5m`, `10m`, `15m`, `30m`, `1h`, `1d`), added pre-open (`<09:15 IST`) / post-close (`>=15:30 IST`) exclusion, truthful `is_complete` forming-bar detection, and strict null-open rejection (never fabricating historical daily equity opens).
  - Ingested `80,113` genuine Groww historical candles (`source="groww_historical_candles"`, dataset SHA-256 `cb96e7fc2e699030...`) across 11 NSE equities + `NIFTY`/`BANKNIFTY`/`FINNIFTY` while preserving all `100,119` Yahoo candles untouched.
  - Verified `894 / 894` (`100.0%`) canonical 1m→5m reconciliation across `SIEMENS`, `RELIANCE`, and `TCS` (`0` unreliable, grade `HIGH`).
- **Strict `GROWW_LIVE` Source Isolation & ML Provenance Guard (`portfolio_service.py`, `inference.py`, `ml_lab.py`, `ranking_engine.py`, `page.tsx`):**
  - Automatically promotes to exclusive `GROWW_LIVE` once Groww live entitlement verifies (`GROWW LIVE VERIFIED = GROWW ONLY`; zero Yahoo fallback across Market Overview, Stock Charts, Ranking, and Actual Groww Portfolio).
  - Blocks Yahoo-trained models as `MODEL NOT VALIDATED` on `GROWW_LIVE` (`provenance_mismatch=True`, `live_trade_blocked=True`, `proposed_action="WAIT / NO TRADE"`), restricts ML inference strictly to completed bars (`is_complete=True`), and logs immutable `GROWW_LIVE` paper forward prediction (`prediction_id=4`).
  - Added Section 11 Live Groww telemetry strip to Market Overview (`/`) and fixed `CandlestickChart.tsx` timestamp deduplication + `ranking_engine.py` dict/list `target_zones` handling.
- **Automated Testing & Documentation:**
  - Added `backend/tests/test_v062_groww_live_readiness.py` (`13` new tests -> **`65 / 65` backend pytest passing**), verified `lint`/`typecheck`/`next build` (`30 / 30` routes), live API + Chrome CDP QA (`1440px`/`820px`/`390px`), and authored 6 new v0.6.2 reports under `docs/`.

## [0.6.1] - 2026-12-18
### Added — Groww Live-Data Readiness, Canonical Multi-TF Candle Engine, Baseline Reconciliations & Governance
- **Mandatory Baseline Audit & 5 Reconciliations (`docs/V061_BASELINE_AUDIT.md`, `docs/MODEL_LEAKAGE_AUDIT.md`):**
  - Reconciled exact ordered feature manifests (`ENTRY=33` hash `d2e8c31c60fe5045`, `EXIT=42` hash `43308924fac7a6db`) across code, PostgreSQL, and all `.joblib` artifacts, and hardened `dict_to_vector_strict()` & `predict_calibrated()` to reject missing/NaN/reordered features.
  - Reconciled `ENTRY_SHORT` 9-trade discrepancy (`logistic_regression` 45 predictions `>=0.52` -> 9 non-overlapping trades all on `SIEMENS` vs `xgboost` 0 trades) and completed reproducible OOS economic audit of `EXIT_REVERSAL` `62%`/`65%`/`68%` thresholds (`INSUFFICIENT_WARNINGS` / `NOT_ECONOMICALLY_PROVEN`).
  - Reconciled exact slippage definition (`5.0 bps` = `0.05%` one-way per leg = `0.10%` round-trip, zero double-counting) and complete backend test inventory (`43 -> 52` passing).
- **Groww Read-Only Adapter & CI Safety Barrier (`backend/app/providers/groww/client.py`, `feed.py`, `instruments.py`):**
  - Upgraded historical candles to current official `GET /v1/historical/candles` (`groww_symbol`, `candle_interval`, automatic `30d`/`90d`/`180d` chunking & dedup).
  - Added architectural `_assert_read_only_http_request()` HTTP path allowlist/denylist, centralized `GrowwCategoryRateLimiter`, read-only `GET /v1/order/list` & `GET /v1/order/trades/{id}`, explicit `TOKEN VALID` / `TOKEN EXPIRED / INVALID` banner, NSE cash-equity ETF/non-EQ filter, and `IDLE_NO_TRADE` vs `DISCONNECTED` feed diagnostics.
- **Canonical Multi-Timeframe Candle Engine (`backend/app/quant/candle_engine.py` & `/stock/[symbol]`):**
  - Added NSE `09:15 IST`-anchored resampling across `1m, 3m, 5m, 10m, 15m, 30m, 60m, 1d`, cumulative quote volume delta validator, provisional live vs historical reconciliation preserving `previous_version_snapshot`, and `compute_candle_quality_score()` ML gating.
- **Universe Eligibility, IPFT Costs, Risk Veto & SIEMENS 4-Scenario Rebuild (`universe_eligibility.py`, `costs.py`, `risk_engine.py`, `siemens_case_study.py`):**
  - Added daily liquidity & `VALIDATED_11_SYMBOL_SCOPE` eligibility table, NSE IPFT (`0.0001%`) in versioned `groww_nse_cash_2026_v1` fee schedule, `QUANTITY NOT AVAILABLE` + `BUY CANDIDATE`/`SHORT CANDIDATE`/`WAIT`/`NO TRADE`/`REJECTED BY RISK` final decisions, and rebuilt `SIEMENS.NS` into 4 independent scenarios with terminal `CLOSED` lock.
- **Daily Operations, Governance & Full Audit Documentation (`/daily-ops`, `daily_ops.py`, `docs/*.md`, `CLAUDE_CODE_REVIEW_PROMPT.md`):**
  - Added `/daily-ops` with separate `Data Status`, `Model Status`, and `Trading-System Status` cards, 12-step morning checklist, EOD reconciliation, Desktop/Sound/optional Telegram deduplicated alerts, `lint` script in `frontend/package.json`, `52 / 52` passing backend tests (with `tmp_path` artifact isolation), `30 / 30` Next.js build, and all 11 required audit/runbook documents.

## [0.6.0] - 2026-12-18
### Added — Advanced Intraday Intelligence, Calibrated ML Prediction Engine, Position Protection & SIEMENS.NS Case Study
- **Provider Verification Service & 60-Day Genuine Multi-Interval Dataset (`backend/app/providers/verifier.py`, `lab_ingest.py`):**
  - Audits provider availability, OHLC integrity, duplicates, session gaps, abnormal jumps, zero/missing volume, and staleness without fabricating values.
  - Verified & persisted `93,032` raw genuine Yahoo Finance candles (`100,119` total candles in PostgreSQL: `5m=56,610`, `15m=19,900`, `1m=20,460`, `1d=3,149`) across `SIEMENS` + 10 NSE leaders + `^NSEI` (`0` invalid OHLC bars, `0` ingestion errors).
- **Pre-Market Intelligence & 09:00–09:15 NSE Call Auction (`/pre-market`, `backend/app/quant/premarket.py`):**
  - Authoritative 4-phase NSE call-auction breakdown (`09:00–09:05`, `09:05–09:10` random close, `09:10–09:12`, `09:12–09:15`), continuous-session `09:15+` candle guard (`filter_continuous_session_bars()`), PDH/PDL levels, sector leaders/laggards, and 3 candidate watchlists with explicit `UNAVAILABLE` disclosures for unconfigured IEP/IEQ, India VIX, GIFT NIFTY, and corporate filings.
- **Complete 20-Strategy Intraday Suite & 6-State Regime (`intraday_suite.py`, `market_regime.py`):**
  - Implemented all 10 Long strategies + 10 Dedicated Independent Short strategies (`INTRADAY_STRATEGY_REGISTRY`), added `LOW_VOLATILITY` as the 6th regime state, enforced SEBI cash-market intraday short rules (`check_indian_short_eligibility()`, no naked overnight shorts, 15:10 IST square-off buffer), and explicit order action separation (`BUY_OPEN_LONG`, `SELL_EXISTING_HOLDING`, `OPEN_SHORT`, `BUY_TO_COVER`).
- **Genuine Calibrated ML Prediction Engine (`backend/app/quant/ml/`, `/ml-lab`, `ml_model_artifacts`, `ml_forward_predictions`):**
  - Built strictly causal feature engineering (`33` entry features + `9` position-aware exit features = `42` total; verified bit-for-bit zero look-ahead), net-of-charges triple-barrier labels (conservative same-bar stop-first), chronological 60/20/20 splitting with purging (`88` samples/boundary) & embargo (`8` bars), out-of-training Platt vs Isotonic calibration, 3-fold expanding walk-forward validation, OOD `4σ` guard, and PSI drift monitoring.
  - Trained & persisted 12 genuine models (`logistic_regression`, `xgboost`, `lightgbm`, `random_forest` × `ENTRY_LONG`, `ENTRY_SHORT`, `EXIT_REVERSAL`) on 60 trading days (`2026-09-22..2026-12-18`).
  - Added immutable live forward-validation prediction logging (`POST /api/v1/ml/forward/log`) & post-horizon evaluation (`GET /api/v1/ml/forward/performance`).
- **Position Protection & Profit-Retention Centre (`backend/app/quant/position_intel.py`, `trailing_exit.py`, `/position-protection`):**
  - Decimal gross/net unrealised P&L, roundtrip statutory charges, MFE/MAE, profit-retention %, strictly monotonic trailing stops (never widen), calibrated Model 2 exit probability, and all 8 beginner-friendly actions (`HOLD`, `BOOK 25%`, `BOOK 50%`, `MOVE STOP TO BREAKEVEN`, `TRAIL STOP`, `EXIT FULL POSITION`, `BUY TO COVER`, `NO ACTION`).
- **6-Bucket Whole-Market Command Centre (`/desk`, `ranking_engine.py`):**
  - Added 6 separate buckets (`BEST BUY CANDIDATES`, `BEST SHORT CANDIDATES`, `WATCHLIST`, `AVOID TODAY`, `EXISTING HOLDINGS — ACTION REQUIRED`, `NO-TRADE CANDIDATES`) enriched with calibrated ML entry probabilities and explicit coverage disclosure.
- **SIEMENS.NS Reversal Case Study & Multi-Symbol Strategy Workbench (`siemens_case_study.py`, `/strategy-lab`):**
  - Strictly point-in-time zero-lookahead replay on genuine stored `SIEMENS.NS` `2026-12-17` 5m session (`+₹624.58` net protection benefit at first `09:30` `BOOK 50%` warning vs `-₹565.39` end-of-day hold; `0` missed reversals) + dataset JSON export + honest disclosure separating user-reported outcome from genuine historical replay.
- **Documentation & Testing:**
  - Created `MODEL_CARD.md` and `MODEL_VALIDATION_REPORT.md`; expanded backend `pytest` suite to **`43 / 43` passing**; built `29 / 29` Next.js routes (`0` TS errors); verified `27 / 27` web routes, `33 / 33` parameterless API GETs, and `15 / 15` Chrome CDP multi-viewport checks (`1440px`, `820px`, `390px` — `0` overflows, `0` console errors, `0` failed API calls).

### Fixed
- Added missing `"available": True` flag on `GET /api/v1/ml/predict/{symbol}` success payload so `POST /api/v1/ml/forward/log` records immutable live predictions cleanly.
- Fixed double-step stop-check bug in `siemens_case_study.py` so the entry bar (`09:25`) never checks pre-entry intrabar lows and subsequent bars evaluate once against the stop active entering the bar.
- Chunked PostgreSQL `pg_insert` upserts in `lab_ingest.py` (`500` rows/batch) to avoid PostgreSQL's `65,535` bind-parameter ceiling on `4,400+`-row 60-day fetches.

## [0.4.1] - 2026-12-17
### Fixed — Final Feed Audit: Authoritative Exchange Session, Yahoo SLN2310 Delay Classification & Truthful Feed Monitor
- **Unified Asia/Kolkata Exchange-Session Service (`backend/app/quant/data_quality.py`):**
  - Fixed `00:04 IST` midnight bug where the header previously showed `NSE: PRE MARKET`. `get_market_phase()` now returns `CLOSED_OVERNIGHT` (`CLOSED / OVERNIGHT`) for `00:00–08:59 IST` and `16:00–23:59 IST`, `PRE_OPEN` (`09:00–09:14 IST`), `OPENING_RANGE_OBSERVATION` (`09:15–09:29 IST`), `LIVE_SESSION` (`09:30–15:29 IST`), `POST_CLOSE` (`15:30–15:59 IST`), `MARKET_CLOSED` (weekends & official NSE holidays), and `SPECIAL_SESSION` (e.g., Diwali Muhurat), plus `next_session_open_ist`. Used identically by Application Header, Demo Feed Monitor, Poller, and Market Overview.
- **Verified Yahoo Finance SLN2310 Per-Exchange Delay Classification (`backend/app/providers/demo/yahoo_client.py`, `data_mode.py`, UI badges):**
  - Removed blanket `DELAYED (~15m)` assumption across NSE & BSE. Implemented `classify_yahoo_timeliness()` anchored to Yahoo Finance `SLN2310`: BSE (`.BO`) = `15m` `DELAYED` (ICE Data Services); NSE (`.NS`) = listed `Real-time` (ICE Data Services) but polled periodically over HTTP (not tick-by-tick WebSocket) with `exchangeDataDelayedBy=null` in `/v8/finance/chart` meta — classified `UNKNOWN` off-hours and measured (`LIVE` if lag `<= 120s`, `DELAYED` if `> 120s`) during open market hours while always preserving `DEMO` and blocking live orders.
- **Truthful Separated Feed Monitor Statuses & WebSocket Auto-Update Fix (`poller.py`, `dataMode.tsx`, `groww-connection/page.tsx`, `alerts/page.tsx`):**
  - Replaced vague `CONNECTED` with explicit separated `provider_health` (`API_REACHABLE`, `RATE_LIMITED`, `PROVIDER_ERROR`, `NOT_YET_POLLED`), `observation_status` (`NEW_OBSERVATION_RECEIVED`, `OBSERVATION_UNCHANGED`, `DATA_STALE`, `MARKET_CLOSED`, `NO_OBSERVATIONS_YET`), and `data_freshness` (`FRESH_POLLED`, `DELAYED`, `LAST_SESSION_CLOSE`, `STALE`, `UNAVAILABLE`).
  - Added separate tracking & UI cards for `Last Successful Retrieval`, `Latest Provider Observation`, `Last New Observation`, `Last Price / Value Change`, `Next Scheduled Poll` (with `Resumes: <next_session_open_ist>` when closed), `Polling Interval`, `New` & `Unchanged` counts (cycle & cumulative), and full per-cycle audit fields (`trigger_source`, `scheduled_trigger_time`, `prev_volume`, `new_volume`).
  - Fixed WebSocket `DEMO_FEED_UPDATE` key mismatch in `frontend/src/lib/dataMode.tsx` (`new_observations_count` / `candles_inserted_new`) and subscribed Watchlists (`/alerts`) to `useDataMode().version` so all views auto-refresh without manual reload when genuinely newer observations arrive.
  - Removed off-hours `force_when_closed=true` button from the Feed Monitor UI.
- **Live Market-Hours Acceptance Verification (`2026-12-17 11:18–11:22 IST`):**
  - Executed **4 consecutive automatic 60-second scheduler cycles** (`11:18:11`, `11:19:19`, `11:20:34`, `11:21:41 IST`) during regular NSE trading hours (`LIVE_SESSION`) with `15/15` symbols refreshed, `60` cumulative genuine new observations, `0` failures, and empirical confirmation of Yahoo SLN2310 delay rules (NSE ~1–2s HTTP-polled `LIVE` vs BSE SENSEX 15m `DELAYED`).
  - Verified via Chrome DevTools Protocol (`CDP`) with zero manual page reloads: `1` WebSocket loop (`/ws/market`) across repeated SPA navigations, `0` JS/API console errors, and automatic DOM/chart updates on Market Overview and `/stock/RELIANCE`.
- **Tests:** Expanded backend `pytest` suite to **38 / 38 passing**.

## [0.4.0] - 2026-12-17
### Added — Continuous Demo Feed, Data Accuracy Centre, Stock Decision Intelligence & Portfolio P&L Intelligence
- **Continuous Market-Session-Aware Demo Feed Poller (`backend/app/providers/demo/poller.py`):**
  - Single-loop `asyncio.Task` (`active_loop_count <= 1`) started in FastAPI `lifespan` with non-overlapping lock, configurable ON/OFF + `30s`/`60s`/`120s` intervals, `Asia/Kolkata` NSE/BSE session awareness (`MARKET_CLOSED` pause), strict NEW vs UNCHANGED diffing on `(provider_timestamp, ltp, volume)`, exponential backoff + `Retry-After` on HTTP `429`, `recent_cycles` audit trail, and internal WebSocket `DEMO_FEED_UPDATE` broadcasts.
  - Added `/api/v1/demo/poller/status`, `/api/v1/demo/poller/config`, `/api/v1/demo/poller/trigger`, and visible **Continuous Demo Feed Monitor** UI panel on `/groww-connection` plus live header telemetry + WebSocket auto-refresh + browser tab-visibility pause/resume in `frontend/src/lib/dataMode.tsx` & `AppShell.tsx`.
- **Central Data Accuracy & Validation Engine (`backend/app/quant/accuracy_engine.py` & `/data-accuracy`):**
  - 6-tier quality classification (`VERIFIED`, `PARTIALLY_VERIFIED`, `WARNING`, `STALE`, `INVALID`, `UNAVAILABLE`), OHLC/% change/volume/future-ts/gap/corporate-action checks, and independent multi-source comparison (`SINGLE_SOURCE` vs `MULTI_SOURCE_MATCHED` / `MULTI_SOURCE_DISCREPANCY` without averaging).
  - Exposed `GET /api/v1/accuracy/report` and dedicated **Data Accuracy Centre** page (`/data-accuracy`).
- **Central Stock Decision Intelligence Engine (`backend/app/quant/decision_engine.py`, `compute_macd` in `indicators.py`, `/decisions`):**
  - 6 classifications (`CONSIDER`, `WATCH`, `AVOID`, `HOLD / REVIEW`, `INSUFFICIENT DATA`, `NO TRADE`), 7 transparent factor assessments (`trend`, `momentum`, `volume`, `market_regime`, `relative_strength`, `liquidity`, `risk`), EMA 9/21/50/200 + MACD(12/26/9), Central Risk Veto final authority, honest `UNAVAILABLE` fundamentals disclosure, and non-SEBI/non-probability disclaimer.
  - Exposed `GET /api/v1/intelligence/decisions`, `GET /api/v1/intelligence/stock/{symbol}`, dedicated `/decisions` view, and integrated summary card + EMA 200/MACD metrics into `/stock/[symbol]`.
- **Portfolio P&L Intelligence, Holding Review Dashboard & CSV Tradebook FIFO (`portfolio_service.py`, `portfolio.py`, `/portfolio`):**
  - Strictly separated Actual Groww Valuation (never overwritten by demo data) from Optional `DELAYED / INDICATIVE` Valuation (Yahoo Finance), plus sector allocation, concentration risk, winners/losers, and best/worst performers.
  - Added 5-tier **Holding Review Dashboard** (`GET /api/v1/portfolio/review`) with hard delayed-exit safeguard (`delayed_exit_blocked=True`, never recommending exit solely from delayed/stale data).
  - Added **CSV Tradebook Import & FIFO Realised P&L** (`POST /api/v1/portfolio/import-tradebook-csv`, `GET /api/v1/portfolio/tradebook-fifo`) supporting `BUY`, `SELL`, `BONUS`, and `SPLIT` with duplicate detection, incomplete-history flags, and Groww reconciliation strictly under `IMPORTED_TRADEBOOK_CSV`.
- **Expanded Personal Risk Settings (`auth.py` & `/settings`):** Added `preferred_sectors`, `excluded_stocks`, `trading_horizon`, and `max_portfolio_concentration_pct` without inventing unconfigured capital defaults.
- **Automated Tests (`backend/tests/test_master_enhancements.py`):** Expanded backend suite to **35 / 35 passing**.

### Fixed
- Guarded `None` capital & liquidity fields in `portfolio_service.py` and `decision_engine.py` when user settings remain unconfigured.
- Fixed 3 visual polish defects caught during Desktop/Tablet/Mobile Chromium QA: `Next: s` undefined guard in `AppShell.tsx`, long `PARTIALLY_VERIFIED` card text wrapping in `MetricCard` (`ui.tsx` & `/stock/[symbol]`), and `390px` mobile header flex-wrap overflow.

## [0.3.0] - 2026-12-16
### Added — Free-Plan Demo Market Data Mode & Multi-Provider Isolation
- **Separated 4-Provider Architecture (`backend/app/providers/` & `backend/app/services/data_mode.py`):**
  - Preserved `GrowwProvider` (`GROWW_LIVE`, read-only auth + portfolio + CSV sync, `LIVE_ORDER_EXECUTION_ENABLED=false`).
  - Added `DemoMarketDataProvider` (`backend/app/providers/demo/yahoo_client.py`) using Yahoo Finance Chart API v8 for free ~15m delayed NSE (`.NS`), BSE (`.BO`), and all 5 Indian benchmark indices (`^NSEI`, `^NSEBANK`, `^BSESN`, `^CNXFIN`, `^NSEMDCP50`) across `1m`, `5m`, `15m`, and `1d` intervals with strict OHLCV validation, deduplication, gap counting, synthetic `15:30 IST` settlement-tick filtering, polite pacing, and HTTP `429`/outage handling.
  - Added `HistoricalDataProvider` (`backend/app/providers/historical/provider.py`) and `SimulationDataProvider` (`backend/app/providers/simulation/provider.py`) for clearly labelled archived historical datasets and deterministic synthetic fixtures.
  - Added `/api/v1/data-mode` (`GET`/`PUT`), `/api/v1/demo/sync-watchlist`, `/api/v1/demo/sync-symbol`, and `/api/v1/simulation/seed-fixture` routes (`backend/app/api/market_data.py`).
- **Global 4-Mode UI Selector & Consistent Data-Source Badges:**
  - Added `DataModeProvider` (`frontend/src/lib/dataMode.tsx`), prominent header mode switcher (`GROWW LIVE` | `DEMO FEED` | `HISTORICAL` | `SIMULATION`), active mode transparency strip in `AppShell.tsx`, and standardized `DataSourceBadge` (`LIVE`, `DELAYED`, `HISTORICAL`, `DEMO`, `SIMULATED`, `UNAVAILABLE`) across Market Overview, Sectors, Screener, Stock Analysis, ORB, Scanner, Buy/Sell Opportunities, Short-Term, Regime, Daily Plan, Paper Trading, Replay, Backtesting, and Groww Connection.
- **Strict Signal Safety & Portfolio Isolation:**
  - Blocked live actionable trade recommendations (`live_actionable=False`, `LIVE: WAIT / NO TRADE`) whenever `DEMO_FEED` (delayed), `HISTORICAL`, or `SIMULATION` mode is active.
  - Enforced Groww-only LTP lookup in `portfolio_service.py` so Demo or Simulation prices never leak into Actual Groww Portfolio holdings.
- **Paper Trading Enhancements:**
  - Added mode-aware LTP loader (`Use DEMO FEED LTP`), one-click **Close (Manual Exit)** on open positions, and inline **Eval** tick-price evaluator on pending/partial LIMIT orders.
- **6 New Provider & Mode-Isolation Tests (`backend/tests/test_demo_provider_and_modes.py`):** Backend suite expanded to **30 / 30 passing**.

### Fixed
- **Market Overview Empty States (`/`, `market_service.py`):** Now returns `None` and renders `N/A` (instead of `0`) for Advancing, Declining, Unchanged, and A/D Ratio when coverage is `0/55` in unentitled `GROWW_LIVE`, keeping Regime `UNCERTAIN` and Adaptive Guidance `WAIT / NO TRADE`.
- **Sector Analyser & Screener:** Fixed `0↑ / 0↓` empty-state display to `N/A` when a sector has 0 covered constituents, and added missing `Realty` sector option to `/screener` filter dropdown.

## [0.2.1] - 2026-12-16
### Fixed — Groww Connection Audit (`/groww-connection`)
- **Root Causes of `"Failed to fetch"` Resolved:**
  - Fixed `POST /api/v1/groww/sync-instruments` crashing with unhandled `sqlalchemy.exc.IntegrityError` on duplicate `(NSE, CASH, IMC1)` rows (`N1`/`N2`/`N3`) in Groww's official 22.5 MB `instrument.csv` (previously caused Starlette `ServerErrorMiddleware` to return HTTP 500 without CORS headers -> browser `TypeError: Failed to fetch` and rolled back all rows, leaving only the 60 startup seed instruments).
  - Eliminated N+1 per-row DB queries during CSV sync via single-query preload + in-batch deduplication (sync now imports 12,853 unique NSE/BSE CASH records cleanly in seconds).
  - Fixed `is_index` detection to recognize Groww's official `IDX` instrument type (previously checked only `INDEX`).
  - Fixed unhandled `binascii.Error` (500 without CORS) when invalid Base32 `GROWW_TOTP_SECRET` was submitted, returning structured HTTP 400 `INVALID_TOTP_SECRET` / `INVALID_OR_EXPIRED_TOKEN`.
  - Fixed offset-naive vs offset-aware `datetime` comparison bug (`TypeError`) on `token_expires_at` in `get_groww_status()` and `test_groww_connection()`.
  - Added inner HTTP exception middleware inside `CORSMiddleware` in `backend/app/main.py` plus development localhost/127.0.0.1 CORS regex so every backend/DB/provider error returns structured JSON (`detail`, `error_code`, `error_category`, `http_status`) with `Access-Control-Allow-Origin` headers intact.
  - Added `try/catch` and structured `ApiClientError` handling across `frontend/src/lib/api.ts` and all handlers on `/groww-connection` (`load`, `testConn`, `disconnect`, `saveCredentials`, `syncInstruments`, `fetchSingleQuote`, `syncHistorical`, `subscribeSmallWs`, `syncReadOnlyPortfolio`).
- **PostgreSQL Port Consistency & Local Cluster Recovery:**
  - Parameterized `docker-compose.yml` (`127.0.0.1:${POSTGRES_HOST_PORT:-5432}:5432`), documented `POSTGRES_HOST_PORT` in `.env.example` (default `5432`) and local `.env` (`5433` to avoid conflict with password-protected Windows `postgresql-x64-17` on `5432`), and updated `scripts/start_postgres.ps1` to auto-resolve port from `.env` and store `postgres.log` outside `.pgdata` (preventing Windows crash-recovery sharing violations).
- **Groww Authentication Modes & Credential Security:**
  - Verified all three official Groww auth modes (`access_token`, `totp`, `api_secret`/`approval`) against official Groww docs; fixed `exchange_for_access_token` mode-branching bug so `api_secret` approval mode never accidentally falls back to an older stored `totp_secret`; added `expiry` parsing from Groww responses.
  - Added backend-only `.env` / OS environment fallback resolution (`GROWW_ACCESS_TOKEN`, `GROWW_API_KEY`, `GROWW_API_SECRET`, `GROWW_TOTP_SECRET`), masked-only status reporting for all 4 keys, wiping all 4 secret fields from browser state on submit, and stronger `SecretRedactingFilter` rules (JWT, TOTP, checksum, DB URI password).
  - Updated `test-connection` to stamp per-service `last_success_at` timestamps **only** on genuine successful Groww responses.

### Added
- **6 Service Connection Health Cards with Last-Success Timestamps** on `/groww-connection`: Authentication, Live Quotes, Historical Candles, WebSocket Feed, Read-Only Portfolio, and Instrument Sync.
- **Categorized Error Banners** distinguishing Backend Unreachable, Database Unavailable, Credentials Missing, Invalid/Expired Token, Missing Plan Entitlement, Rate Limited (429), Groww API Rejected, and Provider Outage.
- **Instrument Master Coverage & Official Groww CSV Exclusion Audit Panel** displaying exact scanned CSV count (`155,715`), imported NSE/BSE CASH counts (`12,853`), NSE series breakdown, excluded non-CASH segment counts, and every excluded CASH record with line number and reason.
- **Small WebSocket Subscription (by symbol) & Read-Only Portfolio Sync** controls directly in `/groww-connection` vertical-slice verification tools.
- **6 New Audit Tests** in `backend/tests/test_groww_connection_audit.py` (bringing backend suite to 24 / 24 passing).
- **Mobile 390px Horizontal Overflow Fix** (`min-w-0` on grid containers/cards) verified via headless Chromium screenshots.

## [0.2.0] - 2026-12-16
### Added
- Complete FastAPI modular monolith backend (`backend/app/`) with PostgreSQL 17 SQLAlchemy 2.0 schema (34 tables) and initial Alembic migration (`ffc49c1f5b8e_initial_schema.py`).
- Official Groww Trading API REST v1 read-only adapter (`GrowwAPIClient`), single-connection `GrowwFeedManager` with 1,000-instrument cap/dedup/out-of-order guard, and Groww `instrument.csv` sync.
- Deterministic quantitative engines: Data Quality Gate, NSE Exchange Calendar (regular, holiday, Muhurat special session), Session-Aligned Candle Aggregator, Indicators (VWAP, EMA, RSI, ATR, ADX, BB, Time-of-Day RVOL), Verified Indian Groww/NSE Statutory Cost Model, 5-State Market Regime Engine, Experimental Directional Scoring (-100..+100), Central Risk Management Veto, and Exit Intelligence.
- Initial 5 intraday strategies (`orb_breakout_v1`, `orb_retest_v1`, `vwap_pullback_v1`, `ema_trend_v1`, `volume_breakout_v1`) + separate Short-Term 1–2 Day Delivery Long-Only module (`short_term_delivery_2d_v1`).
- Independent Paper-Trading Simulator (conservative strict-cross limit fills, liquidity-capped partial fills, charges, reset), Zero-Look-Ahead Market Replay Lab, and Leakage-Safe Historical Backtesting Lab.
- Premium Next.js 15 + Tailwind CSS + TradingView Lightweight Charts v5 trading terminal covering all 21 required pages with Dark/Light mode and responsive mobile navigation.
- 18-test `pytest` unit/edge-case/integration suite + live browser QA.

### Fixed & Refined
- Fixed SQLAlchemy dynamic engine/session binding in `main.py` and defensive UTC timezone normalization across candle loaders.
- Refined Market Regime `HIGH_VOLATILITY` gate to require genuine per-bar `ATR%` confirmation so clean directional trends are not misclassified by BB Width alone.
- Removed build-time Google Fonts network fetch for offline-resilient Next.js builds.
- Refined UI/UX from live browser QA: improved Light Mode contrast across banners/badges/theme button, added visible `<label>` headers to all numeric inputs on Paper Trading, Portfolio, and Trade Journal, tightened desktop sidebar density so all 21 routes stay visible, shortened mobile search placeholder, added mobile table swipe hints, prevented index card title wrapping, and added NSE Realty sector reference constituents.

## [0.1.0] - 2026-12-16
### Added
- Completed Phase 0 repository inspection and official Groww Trading API research.
- Created `PROJECT_MASTER_SPEC.md`, `DATA_SOURCE_REGISTER.md`, `DECISIONS.md`, `IMPLEMENTATION_STATUS.md`, `KNOWN_LIMITATIONS.md`, `TEST_REPORT.md`, `.gitignore`, and `.env.example`.
