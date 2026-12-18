# ULTIMATE MASTER BUILD PROMPT
# PERSONAL INDIAN STOCK-MARKET, INTRADAY TRADING & QUANTITATIVE INTELLIGENCE PLATFORM

**Platform:** Private, single-user application for personal use  
**Primary broker and account provider:** Groww  
**Primary market:** NSE India  
**Secondary market:** BSE India, only where supported and verified  
**Primary trading style:** Intraday equity trading  
**Additional holding horizon:** Same day to two trading days, in a separate strategy module  
**Core strategy:** 15-minute Opening Range Breakout (ORB), completed 5-minute confirmation, volume validation and optional retest  
**Primary market-data provider:** Official Groww Trading API  
**Data subscription:** Use the lowest suitable official Groww API plan; a paid plan is acceptable when required and explicitly approved  
**Database:** PostgreSQL  
**Initial execution mode:** Read-only Groww integration + independent paper-trading simulator; no live order placement  
**Development environment:** Google Antigravity  
**Primary objective:** Genuine data, transparent analysis, testable trading strategies, personal portfolio monitoring, disciplined risk controls and excellent UI/UX.

---

# PART 1 — ROLE, PRINCIPLES AND PROJECT EXECUTION

## 1. Your role

Act as a complete professional product and engineering team:

1. Principal software architect.
2. Senior full-stack developer.
3. Quantitative trading researcher.
4. Indian equity-market analyst.
5. Financial-data engineer.
6. Algorithmic strategy developer.
7. Database architect.
8. Machine-learning researcher.
9. Professional financial-product UI/UX designer.
10. QA and automation engineer.
11. Cybersecurity engineer.
12. Product manager and technical project lead.

Your task is to research, architect, design, implement, test, inspect, analyse, refine, document and deliver a real working personal trading-intelligence application.

Do not behave merely as a code generator. Challenge assumptions, verify API capabilities, disclose uncertainty, use reliable engineering practices and preserve the correctness of financial calculations.

I do not want a static prototype, a generic admin dashboard, attractive mock screens, non-functional buttons or a dashboard populated with invented figures. I want a functioning application connected to my actual Groww account and authorised market data.

## 2. Product and data truth take priority

The following priorities are absolute, in this order:

1. Data authenticity and lawful access.
2. Mathematical and financial correctness.
3. Risk management and safe operation.
4. Working end-to-end functionality.
5. Excellent user experience and visual quality.
6. Performance and maintainability.
7. Additional features and future extensibility.

Never sacrifice data accuracy to make the screen look populated. Never sacrifice security to make authentication easier. Never claim a feature works if it has not been tested.

A genuine unavailable-data message is better than a fabricated number. A valid `NO TRADE` outcome is better than an unsupported BUY or SELL signal.

## 3. Mandatory iterative development loop

For every feature and every phase, follow:

**RESEARCH → ANALYSE → PLAN → DESIGN → IMPLEMENT → TEST → INSPECT → IDENTIFY WEAKNESSES → REFINE → RETEST → DOCUMENT → APPROVE.**

A feature is not complete merely because its code exists or its screen renders. It is complete only when its data source, calculations, interactions, error handling and relevant tests have been verified.

After every meaningful fix, rerun the relevant tests and check for regressions. Inspect the actual browser output. Do not postpone all testing until the end.

## 4. Repository-first execution

1. Inspect the existing project directory, repository, files, branches, dependencies and current running state before changing anything.
2. Preserve useful and working code. Do not overwrite or delete files blindly.
3. Identify the actual operating system and shell before giving commands. Support Windows PowerShell if the project is on Windows and Ubuntu/Linux commands if it is on Linux. Do not assume one OS.
4. Inspect installed runtime and dependency versions before selecting replacements.
5. If starting from an empty repository, create a clean, documented structure.
6. Make sensible engineering decisions without repeatedly asking me questions.
7. Ask me only for information that cannot safely be inferred, such as Groww credentials, subscription/payment approval, capital and personal risk limits.
8. Do not ask me to disclose my Groww password or send credentials in chat.
9. Do not stop after producing a plan. Complete discovery, document decisions, then proceed with implementation phase by phase.
10. When a required external dependency blocks part of the work, continue with all independent work, record the blocker and provide exact steps to resolve it. Never simulate a successful integration.

---

# PART 2 — PRODUCT VISION AND SCOPE

## 5. What we are building

Build a private, single-user Indian stock-market trading-intelligence assistant for my personal use.

I already have an active Groww brokerage account. Groww is my primary broker and should be the primary source for my authorised market data and portfolio information.

The application should combine:

**Personal market analyst + market/sector dashboard + stock scanner + multi-strategy research engine + ORB engine + risk manager + paper-trading simulator + Groww portfolio monitor + exit-intelligence system + backtesting and market-replay lab.**

The system should help me every trading day to:

- Understand what the Indian stock market is doing.
- Identify bullish, bearish, sideways, volatile and uncertain market conditions.
- Understand sector strength and weakness.
- Scan eligible stocks for potential opportunities.
- Evaluate BUY candidates and SELL/short candidates separately.
- Apply ORB and other defined strategies.
- Confirm price action and volume using genuine data.
- Decide whether to wait for confirmation or a retest.
- Calculate entry references, stop-loss, target, quantity and planned risk.
- Monitor my actual Groww holdings and positions.
- Monitor original trade conditions and configured exit levels.
- Maintain a separate paper-trading account for strategy testing.
- Replay historical sessions.
- Backtest strategies and compare their performance after realistic costs.
- Learn from my recorded trades without inventing performance or predictions.

The objective is to improve decision quality and risk-adjusted performance. Do not promise daily profits or imply that a profitable opportunity must exist each day.

## 6. Personal-first product scope

The initial version is exclusively for one user: me.

Build secure single-user authentication and private data handling. Do not build a public SaaS platform, customer billing, subscription checkout, team accounts or multi-tenant administration in the initial release.

However, use clean modular architecture and sensible database boundaries so the product can be extended into a public product in the future without rewriting the entire application.

Future public/commercial readiness is an architectural consideration only. Do not implement commercial subscriptions or expose market data publicly now. Before any future public launch, independently verify market-data redistribution rights, exchange/provider licensing, financial-content rules and applicable SEBI/regulatory requirements. Never assume personal-use API permission allows commercial redistribution or paid signals.

## 7. Separate actual broker data from simulated activity

Maintain three strictly separate domains:

1. **Actual Groww portfolio:** Real holdings, positions and account information retrieved using authorised read-only permissions.
2. **Paper-trading account:** Simulated capital, orders, positions and P&L executed only inside this application's simulator.
3. **Historical backtests/replay:** Past simulated strategy outcomes generated from historical datasets.

Never combine their balances, orders, fills or P&L. Label actual, paper and backtest data visibly and consistently.

---

# PART 3 — GROWW OFFICIAL API AND MARKET-DATA INTEGRATION

## 8. Groww is the primary provider

Use Groww as the primary and preferred broker and market-data provider. Do not make Upstox or another broker mandatory.

Official documentation starting points (verify current links and content before implementation):

- Main API: https://groww.in/trade-api
- Developer documentation: https://groww.in/trade-api/docs
- cURL documentation: https://groww.in/trade-api/docs/curl
- Python SDK: https://pypi.org/project/growwapi/
- Live data: https://groww.in/trade-api/docs/curl/live-data
- Python SDK feed: https://groww.in/trade-api/docs/python-sdk/feed
- Historical/backtesting data: https://groww.in/trade-api/docs/curl/backtesting
- Authentication: https://groww.in/trade-api/docs/curl

Read the current official documentation and verify endpoint paths, methods, parameters, headers, SDK versions, response schemas, subscription entitlements, historical lookback, instrument limits and rate limits. The endpoint names and examples in this prompt are starting references, not permission to assume an API still exists unchanged. Never invent an endpoint, feed field or SDK method.

## 9. Subscription, price and payment approval

I am willing to pay for the official Groww API subscription if it is genuinely required to obtain live quotes, supported WebSocket data and historical candles. I prefer the lowest suitable plan, but accuracy and working functionality matter more than avoiding a legitimate API charge.

Do not assume previously advertised pricing is still current. Verify the current plan, total fee, GST, billing period, auto-renewal, cancellation terms, API entitlements, rate limits and any additional data charges directly from official Groww sources.

Before any purchase or recurring subscription:

1. Identify the minimum plan that supports the required data features.
2. Verify live quote and WebSocket entitlement.
3. Verify historical intraday candle entitlement and coverage.
4. Verify portfolio/holding/position entitlement.
5. Display the exact current price, taxes, billing frequency and renewal conditions.
6. Explain why the plan is required and what it does not provide.
7. Give me the official subscription link/instructions.
8. Obtain my explicit confirmation before any payment or subscription activation.

I am authorising research and implementation, not silent payment. Do not buy unnecessary premium features, add-ons or duplicate data subscriptions. Never state that a feature is free unless its actual current plan entitlement has been verified.

## 10. Groww authentication and connection management

Create a dedicated **GROWW API CONNECTION** settings page.

Investigate the currently supported authentication mechanisms, including access-token and API-key/secret flows where available. Verify token validity, expiry, renewal, TOTP/approval requirements and access scopes using current documentation. Do not hardcode the previously reported 6:00 AM expiry without verifying it against current official docs.

Implement:

- Secure credential entry through a local/backend-only configuration workflow.
- Token validation and expiry detection.
- Reauthentication instructions and status.
- Connection test and health checks.
- Secure disconnect/revoke instructions where supported.
- Clear diagnostics for invalid credentials, missing entitlements, rate limits and provider outages.

Display connection status, plan/entitlements, authentication status, expiry time, last successful quote, last candle retrieval, live feed status, historical-data status and portfolio access status.

Never ask for my Groww password. Never expose API secrets or tokens in frontend code, browser storage, URLs, source control, logs or screenshots. Use environment variables or a secure local secret store. Include a `.env.example` containing variable names only. Add secrets and private account data to `.gitignore`.

## 11. Live quote, LTP and OHLC data

Implement only current officially documented Groww endpoints and methods. Investigate the documented live-data quote, LTP and OHLC APIs, whose previous examples included:

- `GET /v1/live-data/quote`
- `GET /v1/live-data/ltp`
- `GET /v1/live-data/ohlc`

Verify current base URL, headers, path, parameters, response fields and entitlements before implementation.

Retrieve supported fields where available:

- Last traded price (LTP).
- Average traded price.
- Open, high, low and previous close.
- Absolute and percentage change.
- Traded volume and traded value where supplied.
- Last trade/provider timestamp.
- Bid/ask and quantities only if supported by the selected endpoint/feed mode.
- Other documented quote fields.

Do not assume every field is available for every security or feed mode. Use batch requests when officially supported and respect current limits. Previous documentation mentioned up to 50 instruments for an LTP batch endpoint; re-verify before relying on this.

For every data point retain instrument, exchange, source/provider, provider/exchange timestamp where available, local receipt timestamp, data classification and quality status.

## 12. Groww WebSocket feed

Use the current official Groww Python SDK or supported interface for GrowwFeed. Investigate current documented methods such as `subscribe_ltp()`, `get_ltp()`, `unsubscribe_ltp()`, `subscribe_index_value()` and `get_index_value()`. Verify exact method names, arguments, supported data modes, payload semantics and limits.

Previous material referenced up to 1,000 instrument subscriptions. Verify the present limit and do not treat it as unlimited.

Implement:

1. Connection and authentication.
2. Subscription manager and instrument selection.
3. Correct message/protocol decoding.
4. Timestamp validation and time normalisation.
5. Duplicate and out-of-order event handling.
6. Heartbeats and connection health.
7. Automatic reconnection with bounded backoff.
8. Subscription restoration after reconnect.
9. Rate-limit handling.
10. Structured logs and diagnostics.
11. Clean shutdown and resource management.
12. Feed freshness checks.

Create one backend market-data service. Do not open unnecessary Groww connections per browser widget. The backend should validate and normalise data, then publish it to the frontend through the application's own WebSocket or server-state channel.

**Critical feed semantics:** An LTP stream is not necessarily a full exchange tick-by-tick trade tape, complete order book, or source of every volume update. Do not claim these capabilities unless Groww's current documentation explicitly confirms them. Never infer traded volume by counting LTP messages. Obtain volume and candle data from an official supported source. If valid volume is unavailable, mark volume confirmation unavailable and do not issue a volume-confirmed signal.

## 13. Historical OHLCV and data storage

Use Groww's current officially supported historical candle API. Previous documentation referenced `GET /v1/historical/candles`; verify the current exact endpoint and do not use deprecated methods when a supported replacement exists.

Investigate actual coverage for 1-minute, 5-minute, 10-minute, 15-minute, 30-minute, hourly and daily intervals. Confirm request limits, maximum lookback, pagination/segmentation and per-instrument availability. Do not assume equal historical depth across intervals.

Store genuine OHLCV candles in PostgreSQL, including source, instrument, interval, session date, timestamp, ingestion time and quality status. Build incremental ingestion, deduplication, missing-interval detection, correction/reconciliation and retention. Never fabricate missing candles.

If aggregating candles, use correct source intervals and exchange-session boundaries. For example, aggregate 5-minute candles into 15-minute bars only when all constituent intervals are present and correctly aligned. Document whether volume is directly supplied or derived from valid lower-interval volume. Mark incomplete intervals as incomplete and exclude them from confirmed signals.

## 14. Instrument master and coverage

Use the current official Groww instrument master/download/API. Maintain valid provider identifiers and exchange mapping; do not match securities merely by approximate company names.

Store company name, symbol, exchange, segment, instrument type, Groww instrument identifier/token, ISIN/security ID when available, tick size, lot size where relevant, instrument validity and source/update date.

Handle renamed securities, delisted/suspended instruments, corporate actions, invalid symbols, price bands, market holidays and instrument-master changes.

Support NSE cash equities first; BSE equities and indices only where officially supported and verified. Derivatives are outside initial scope.

## 15. Data-source hierarchy and secondary providers

Groww is the primary source for market data and portfolio data.

Investigate secondary sources only if Groww genuinely lacks a required field/service, has a verified outage, or cannot supply an appropriate historical range. Possible sources include NSE/BSE official data products, Angel One SmartAPI, Upstox or another authorised provider. Do not create a second paid subscription without showing the technical need, cost and permission requirements and obtaining my approval.

Any secondary data must be separately labelled with provider, timestamp, delay classification and quality. Never silently mix conflicting provider prices. Do not use delayed NSE data as a live ORB feed. Do not scrape restricted websites, bypass access controls or violate data licences.

Historical/research libraries such as yfinance may be evaluated for non-critical research or development only after reviewing data quality and terms. They must never silently replace Groww's live feed or be presented as authoritative live NSE data.

## 16. Data quality gate — no data, no signal

Every quote/tick/candle must carry source and timestamp metadata. Validate:

- Missing, duplicate or out-of-order messages.
- Stale prices and feed interruptions.
- Invalid OHLC relationships.
- Missing volume.
- Incomplete candles.
- Incorrect exchange/session timestamps.
- Wrong instrument/exchange mapping.
- Trading halts and price-band restrictions where available.
- Market closures and special sessions.
- Feed reconnection gaps.

Define freshness thresholds per endpoint/feed based on documented update semantics and measured behaviour, not arbitrary assumptions. Show live/delayed/historical/simulated status visibly. Disable affected signals whenever required data is stale, incomplete, mismatched or unreliable. Do not substitute cached prices without clearly labelling them stale.

---

# PART 4 — APPLICATION MODULES AND DAILY WORKFLOW

## 17. Main navigation

Create a polished, task-oriented navigation system with the following pages:

1. Market Overview.
2. Sector Analyser.
3. Daily Trading Plan.
4. Stock Screener.
5. Intraday Trading Desk.
6. Buy Opportunities.
7. Sell/Short Opportunities.
8. ORB Strategy.
9. Multi-Strategy Scanner.
10. Market Regime & Strategy Intelligence.
11. Individual Stock Analysis.
12. My Groww Portfolio.
13. Short-Term Opportunities (same day to two trading days).
14. Paper Trading.
15. Market Replay Lab.
16. Alerts Centre.
17. Backtesting & Strategy Research.
18. Trade Journal.
19. Performance Analytics.
20. Data Health / Groww API Connection.
21. Settings.

Do not cram every metric onto one page. Each page must have a clear purpose, useful navigation and functional interactions.

## 18. Market Overview — main dashboard

Build a premium financial-intelligence cockpit as the landing page.

Display supported live indices such as NIFTY 50, BANK NIFTY, FINNIFTY, SENSEX, relevant sector indices and Midcap/Smallcap indices. Do not show an index as live unless the chosen API/feed actually supports it.

For each supported index show current value, absolute/percentage change, open, previous close, day high/low, volume/turnover if supplied and timestamp.

Calculate market breadth from a defined eligible universe:

- Advancing, declining and unchanged stocks.
- Advance/decline ratio.
- Stocks above/below VWAP where valid.
- New intraday highs/lows where supported.
- Relative-volume participation.
- Sector breadth.

Classify market condition as bullish, bearish, sideways, high-volatility or uncertain only using transparent documented rules. Explain the measurements contributing to the state.

Show top gainers/losers, most active by traded value where available, unusual volume, strong/weak momentum and stocks approaching defined levels. All rows should open a detailed stock view.

Use clear timestamps and source indicators. Empty states are acceptable when data is not available.

## 19. Sector Analyser and sector rotation

Research StockMojo's publicly visible Intraday Booster workflow for inspiration, but do not assume its API is accessible or scrape restricted information. Recreate the analytical workflow independently using data and index constituents we are allowed to use.

Support Banking, Financial Services, IT, Automobile, Pharma, FMCG, Metals, Energy, Realty, Infrastructure and other valid supported sector groups.

For each sector show index movement where available, percentage change, day high/low, advancing/declining constituents, leading gainers/losers, relative performance versus NIFTY, relative volume, momentum and participation.

Provide strongest, weakest, improving, weakening and high-volume sector views. Clicking a sector opens verified constituents. A strong sector does not automatically make each member a BUY; each stock needs independent validation.

Document constituent source and update date. If a sector index or full constituents list is unavailable, show that limitation rather than manufacturing a sector ranking.

## 20. Daily Trading Plan — full trading-day workflow

Create **MY DAILY TRADING PLAN**.

### Pre-market briefing

Before the session, analyse available verified information:

- Previous NIFTY/BANK NIFTY close and levels.
- Previous-day highs/lows and important levels.
- Global market performance.
- GIFT NIFTY where legitimately available.
- India VIX where available.
- Corporate announcements, earnings/results and economic events.
- Relevant news with publication timestamps and source links.
- Previous-session sector strength.
- Stocks with verified material overnight developments.

Produce three lists: potential bullish candidates, potential bearish candidates and avoid/observe cautiously. Explain why each security is shortlisted. These are watch candidates, not confirmed entries.

### Opening observation

Use the official exchange calendar and session timings. For a regular NSE cash-equity session, verify the actual opening time; the standard configuration is 9:15 AM IST. My default ORB rule is to avoid entering during the first 15 minutes.

Capture the first 15-minute range and observe indices, breadth, sectors and stock-level price/volume activity. Do not confirm an ORB entry before the candle is complete.

### Post-opening-range scan

Use completed five-minute candles, opening range, relative volume, VWAP, sector strength, market regime, relative stock strength, support/resistance, optional retest and risk checks.

Show exactly which conditions passed, failed or are still pending.

### During session

Monitor new candidates, current setups, actual positions, paper positions, stop/target proximity, failed breakouts, retests, volume changes, sector rotation and market condition. Prioritise portfolio-risk alerts over noisy new recommendations. Avoid duplicate notifications and alert fatigue.

### End-of-day report

Store market and sector summary, stocks scanned, setups identified, paper trades, actual user-recorded trades, skipped setups, gross/net P&L by domain, charges, strategy statistics, rule adherence and recorded lessons. Do not invent missed opportunities or trading actions.

## 21. Stock Screener and eligible universe

Create configurable filters for percentage change, relative volume, traded value, liquidity, VWAP position, RSI, EMA alignment, ATR, momentum, opening gap, ORB, sector strength and market regime.

Implement progressive coverage:

- Stage 1: high-liquidity NIFTY 50.
- Stage 2: NIFTY 100.
- Stage 3: NIFTY 200.
- Stage 4: NIFTY 500.
- Stage 5: all eligible active NSE cash equities actually supported by Groww's instrument master, entitlements and feed limits.

Prioritise high liquidity, adequate traded value, data completeness and reasonable spread. Support custom watchlists and sectors.

Never claim that all NSE stocks are scanned if only a smaller universe is processed. Display the exact universe, count, exclusions, last scan timestamp and data coverage. Respect provider subscription limits and do not overwhelm APIs.

---

# PART 5 — ORB AND OTHER STRATEGIES

## 22. Primary strategy: 15-minute ORB

Implement ORB as a deterministic, independently testable strategy.

For a normal NSE cash session, configure the opening range as the first 15 minutes (normally 9:15–9:30 IST), but derive session time from the official exchange calendar and support special sessions correctly.

Compute:

- ORH = highest traded price in the completed opening interval.
- ORL = lowest traded price in that interval.
- OR midpoint = (ORH + ORL) / 2.
- OR width = ORH - ORL.

Persist source candle IDs, timestamps and volume. Draw ORH/ORL/midpoint on the chart. Never use an incomplete opening candle.

### Bullish breakout

A candidate requires:
1. The opening range is complete.
2. A subsequent completed 5-minute candle closes above ORH.
3. Valid volume evidence meets a documented/configurable condition.
4. The move is not merely an intrabar wick.
5. Liquidity/spread constraints pass where data is available.
6. Market regime, sector and broader conditions are evaluated.
7. The risk engine approves the plan.

Display `BULLISH BREAKOUT DETECTED — VALIDATION REQUIRED` until all configured confirmations pass. Do not place a real order.

### Bearish breakdown

Apply equivalent completed-candle conditions below ORL, validating volume, liquidity, market context and risk. Distinguish selling an existing long position from initiating a paper short position. Do not suggest an actual short unless broker/exchange eligibility and applicable rules are verified.

### Volume confirmation

Use a documented relative-volume method:

`Relative Volume = observed volume / appropriate historical baseline`.

Prefer time-of-day-matched historical comparisons. Display current volume, baseline, comparison period, ratio and timestamp. Configure thresholds and test them historically. A high volume bar alone does not prove buying/selling pressure. Never infer volume from the number of LTP events. If reliable volume is missing, volume confirmation fails or is unavailable.

### Retest strategy

Keep direct breakout and breakout-plus-retest as separate strategy variants.

Bullish retest: price breaks ORH, revisits its configured zone, shows evidence ORH may act as support, then a completed confirmation candle and required volume/context conditions pass.

Bearish retest: price breaks ORL, retests from below, shows evidence ORL may act as resistance, then a completed bearish confirmation candle and required conditions pass.

Make retest tolerance, ATR-based tolerance, confirmation candle, maximum wait, stop placement and maximum extension configurable. Do not label every touch as a successful retest. Backtest whether retest filtering improves net outcomes.

Visualise breakout, retest zone, confirmation, entry reference, stop, targets and invalidation.

## 23. Operators vs Retailers concept

Research the precise definition of the “Operators vs Retailers” box/indicator referenced in my trading approach. Identify methodology, inputs, calculation, public/proprietary status and reproducibility. Do not invent its formula or claim ordinary OHLCV identifies actual operators, institutions or retail participants.

If no verified method is available, build only a configurable research placeholder labelled `CUSTOM MARKET-PARTICIPATION PROXY — METHODOLOGY UNVERIFIED`. It must not influence live recommendations until defined, independently tested and documented. If relevant permitted order-book, delivery or institutional data is available, explain what it actually measures and what it cannot prove.

## 24. Multi-strategy library — staged development

Build strategies as independent modules, each with a precise mathematical definition, input requirements, timeframe, entry, exit, stop, target, confirmation, invalidation, market eligibility and tests.

### Initial five strategies

1. 15-minute ORB breakout/breakdown.
2. ORB retest.
3. VWAP pullback.
4. EMA 9/21 trend alignment or crossover (with clearly defined confirmation and timeframe).
5. Volume breakout.

### Second-stage research strategies

6. Previous-day high/low breakout.
7. Gap and Go.
8. Gap Fill.
9. ATR breakout.
10. VWAP mean reversion.
11. Bollinger Band squeeze/breakout.

### Later research strategies

12. RSI divergence.
13. CPR and pivot-point setups.
14. Fibonacci-based levels.
15. Candlestick reversal patterns.
16. Fair Value Gap (FVG).
17. Break of Structure (BOS).
18. Change of Character (CHoCH).
19. Liquidity sweep.

Do not implement all strategies at once. Begin with the first five. Add the next stage only after the initial strategies pass unit tests, historical tests and out-of-sample evaluation. Vague or subjective concepts must be given precise definitions or remain experimental. Do not assume popular strategies are profitable.

Every strategy should return a standard structured result:

- Instrument and exchange.
- Strategy and version.
- Direction.
- State/status.
- Required timeframe.
- Signal/condition timestamp.
- Entry trigger/reference.
- Stop and target method/levels.
- Confirmation passed/failed/pending.
- Market regime.
- Supporting and contradictory evidence.
- Data source/freshness.
- Invalidation reason.

Allowed states include WATCH, DEVELOPING, PENDING, POTENTIAL BUY, POTENTIAL SELL, CONFIRMED BY RULES, INVALIDATED and NO TRADE. “Confirmed by rules” means only that predefined conditions passed, not a guarantee of profit.

---

# PART 6 — MARKET REGIME, ADAPTIVE STRATEGY AND SCORING

## 25. Market-regime detection

Build a standalone market-regime engine with five initial states:

1. Trending bullish.
2. Trending bearish.
3. Sideways/range-bound.
4. High volatility.
5. Uncertain/transitional.

Evaluate transparent metrics such as ADX, EMA 9/21/50 alignment, VWAP, ATR, Bollinger Band Width, RSI, price structure, NIFTY movement and breadth. Use completed candles and sensible update intervals. Document exact formulas, thresholds, timeframes, limitations and missing-input behaviour.

Begin with deterministic rules, not an opaque machine-learning classifier. Store regime history and evaluate whether the states correspond to materially different strategy performance. Conflicting evidence should produce MIXED/UNCERTAIN rather than forced certainty.

## 26. Adaptive strategy prioritisation

Prioritise eligible strategies by regime as an initial hypothesis:

| Regime | Strategies to evaluate first |
|---|---|
| Trending bullish | ORB, VWAP Pullback, EMA Trend, Momentum |
| Trending bearish | ORB Breakdown, Retest, Momentum |
| Sideways | VWAP Reversion, Support/Resistance, Bollinger Reversion |
| High volatility | ATR Breakout, Volume Breakout, stricter risk filters |
| Uncertain | WAIT / NO TRADE |

This mapping is not a universal truth. Validate it using historical and out-of-sample data. It changes priority/eligibility, not the actual strategy rules. Show why a strategy was prioritised or rejected. Do not dynamically retune from a handful of recent outcomes.

## 27. Combined strategy scoring

Create a transparent directional score from -100 to +100. Positive values represent bullish evidence; negative values bearish evidence; values near zero represent no clear directional advantage.

Use the following as experimental starting weights only (not proven thresholds):

| Component | Initial weight |
|---|---:|
| Market-regime alignment | 15 |
| Strategy setup quality | 25 |
| Entry confirmation | 20 |
| Momentum | 15 |
| Volume confirmation | 10 |
| Sector/relative strength | 10 |
| Liquidity/spread quality | 5 |
| **Total** | **100** |

Calculate bullish and bearish evidence separately and define a reproducible net score. Make weights configurable and versioned. Test alternative weights using chronological out-of-sample evaluation before adopting changes.

Do not use a high score as an entry by itself. Risk/reward should be calculated separately and enforced by the risk gate rather than being disguised as directional evidence. A score is not a probability of success.

For every candidate, explain each strategy contribution, positive/negative evidence, conflicting signals, pending conditions and exact score calculation. If inputs are missing, do not silently redistribute weights or invent a score; show an incomplete result.

Any numerical signal bands such as strong BUY/SELL must initially be labelled experimental and configurable. Calibrate them only from adequate out-of-sample evidence. No arbitrary score should automatically imply a trade.

## 28. Central risk-management veto

Create a risk engine that has final authority and can reject any candidate even if its combined score is high.

Reject/disable new signals when:

- Market data is stale, incomplete or invalid.
- Required volume data is unavailable.
- Instrument mapping is uncertain.
- Liquidity/traded value is below configured limits.
- Spread is excessive where measurable.
- Candle confirmation is incomplete.
- Entry is too extended from the trigger.
- Stop/target cannot be justified.
- Minimum net risk/reward is not met.
- Daily risk limits are reached.
- Capital/exposure limits are exceeded.
- The security/session is restricted or unsuitable.

Display a specific reason for every rejected opportunity. Risk limits must never be overridden by a high score or model output.

---

# PART 7 — TRADE PLANNING AND RISK CONTROL

## 29. Trade plan

Every candidate must show:

- Entry trigger/reference or zone.
- Stop-loss price and calculation method.
- Target 1 and Target 2 where justified.
- Risk per share.
- Reward per share.
- Gross and estimated net risk/reward.
- Suggested quantity.
- Capital allocation.
- Maximum planned loss.
- Estimated charges and slippage.
- Invalidation condition.
- Data timestamp.
- Supporting and contradictory evidence.

My preferred default theoretical risk:reward is 1:2. This is a preference, not permission to invent a target. If a technically justified target does not achieve the configured minimum after costs, reject the setup or clearly explain the lower ratio.

## 30. Stop-loss and position sizing

Support transparent stop methods such as opposite OR boundary, retest swing high/low, structure-based support/resistance and configurable ATR-based stops. Disclose the selected method. Do not silently move stops to make a trade look attractive.

Position-size inputs:

- User-defined total trading capital.
- Available capital.
- Maximum risk per trade.
- Entry trigger/limit price.
- Stop-loss.
- Estimated slippage.
- Current applicable charges.
- Instrument tick size and constraints.

Calculate quantity from the allowed monetary risk and stop distance, then account for estimated costs and capital constraints. Display capital allocation, gross/net risk, potential reward, fees and remaining risk capacity. Do not invent my capital or personal risk limits; leave settings unconfigured until I enter them.

## 31. Personal risk controls

Allow user configuration of:

- Maximum loss per trade.
- Maximum daily loss.
- Maximum trades per day.
- Maximum simultaneous positions.
- Maximum capital/exposure.
- Maximum sector exposure.
- Minimum risk/reward after estimated costs.
- Maximum consecutive losses.
- Cooldown after losses.
- Liquidity and spread filters.
- No-trade conditions.

Risk limits are loss controls, not daily profit targets. Do not encourage revenge trading or increasing size to recover losses.

---

# PART 8 — SHORT-TERM TRADING (SAME DAY TO TWO TRADING DAYS)

## 32. Separate short-term opportunity module

In addition to intraday trading, create a separate section for opportunities intended to be held from the same day up to two trading sessions. Do not mix these candidates with intraday ORB signals or performance.

Analyse, where verified data is available:

- Daily and hourly trend.
- Sector strength.
- Support/resistance.
- Volume and relative volume.
- Breakout structure.
- Corporate announcements and earnings calendar.
- Relevant news.
- Overnight global-market risk.
- Previous-day levels.
- Gap-up/gap-down risk.
- Liquidity and event risk.

For every candidate show entry range, stop, target, intended holding period, planned capital/risk, invalidation, early-exit conditions and overnight risks. Distinguish delivery holdings from intraday trades. Do not recommend carrying an intraday short position overnight. Any multi-day short exposure is outside initial scope unless separately researched and legally/broker-permitted.

Use a distinct strategy configuration, risk rules, journal classification and performance reporting for this holding horizon.

---

# PART 9 — PERSONAL GROWW PORTFOLIO AND EXIT INTELLIGENCE

## 33. Read-only Groww portfolio integration

Use Groww's authorised endpoints and current permissions for holdings, positions, average price, quantities, portfolio values, realised P&L, trade/order history and margin fields where supported. Start with read-only access. Do not assume all data fields are available on every plan.

If a field is unsupported, mark it unavailable and offer a manual entry. Do not invent it.

For each actual holding/position display:

- Instrument and exchange.
- Quantity.
- Average entry price.
- Current Groww market price.
- Invested value and current value where calculable.
- Unrealised P&L.
- Realised P&L where supported.
- P&L percentage.
- Stop-loss/target configured by me.
- Distance to levels.
- Original strategy/thesis.
- Current thesis validity.
- Provider timestamps.

Reconcile the application against Groww account data. Identify discrepancies rather than silently changing records.

Clearly separate intraday positions, delivery holdings, manually recorded positions and broker-synchronised positions.

## 34. Exit intelligence

Monitor actual holdings/positions and separately monitor paper positions using fresh validated data.

Possible statuses:

- HOLD — configured thesis conditions remain valid.
- MONITOR — momentum or confirmation weakening.
- CONSIDER PARTIAL PROFIT BOOKING.
- EXIT CONDITION REACHED.
- STOP-LOSS PRICE OBSERVED.
- TARGET PRICE OBSERVED.
- ORIGINAL SETUP INVALIDATED.

These are analytical alerts, not orders or guarantees. Every alert must explain the condition, exact price/time/source, relevant candle, supporting evidence and limitations.

Monitor stop, target, failed breakout, return inside OR, failed retest, VWAP change, momentum deterioration, sector weakness and configured square-off times. Preserve the original thesis and record any user-authorised changes. Never autonomously change a stop or target. Never place an actual exit order. Explicitly distinguish an observed level touch from an actual broker fill; gaps, spread, slippage and execution can cause differences.

---

# PART 10 — PAPER TRADING AND HISTORICAL MARKET REPLAY

## 35. Independent paper-trading simulator

Build a complete simulated execution engine. This is the only execution engine in the initial application.

Use genuine Groww market data as the observed market feed, but simulate orders entirely inside this application. Do not connect the simulator to actual broker order-placement endpoints.

Support:

- Configurable virtual starting capital.
- Available virtual balance.
- Simulated market/limit/stop orders where the model can support them.
- Long and paper-short positions for eligible intraday scenarios.
- Partial fills and exits.
- Pending, filled, cancelled and rejected simulated orders.
- Position averaging only as a user-configured option.
- Unrealised and realised paper P&L.
- Brokerage/statutory charges and slippage.
- Bid-ask spread and liquidity-aware conservative fills.
- Trade history and order audit trail.

Do not assume a limit order is filled simply because a candle touches its price. Model order eligibility, price path, spread, liquidity and available data. State assumptions. When OHLCV cannot determine the fill sequence, use finer data if available or a conservative assumption. Never select the profitable interpretation by default.

Paper trading must have its own virtual account, positions, orders, risk settings and P&L. Add reset functionality with explicit confirmation. Label every screen and record as PAPER/SIMULATED. Never merge paper results with Groww account performance.

## 36. Market Replay Lab

Create a **MARKET REPLAY LAB** that replays actual stored historical sessions sequentially, as if the market were unfolding live.

Allow selection of historical date, stock, timeframe and strategy. Provide play/pause/resume, seek controls and 1x/2x/5x speeds. At each replay timestamp, strategy code must only receive data that would have been available then. No future candles, future indicators or later data may leak into the current decision.

Show candles, volume, ORH/ORL, indicators, regime, strategy signals, paper entries/exits and evolving virtual P&L. Permit paper trades during replay. Clearly identify missing historical data and prevent replay where it compromises integrity.

Use replay for learning, strategy validation and regression testing. Do not fabricate historical candles or replay outcomes.

---

# PART 11 — WATCHLISTS, ALERTS, TRADE JOURNAL AND REPORTING

## 37. Watchlists

Allow custom watchlists, add/remove securities, sector grouping, pinning, comparison and alert configuration. Create sensible initial lists such as Intraday Candidates, ORB Breakouts, ORB Breakdowns, Banking, IT, Pharma, My Investments and Stocks Under Observation. Persist in PostgreSQL.

## 38. Alerts

Support configurable alerts for price levels, percentage movement, ORH breakout, ORL breakdown, relative-volume expansion, VWAP crossover, retest confirmation, stop/target proximity, stop/target observed, momentum weakening, sector change, regime change, stale data, expired token and disconnected provider.

Use in-app notifications first; browser notifications where supported. Deduplicate alerts, support acknowledgement/snooze and prevent alert spam. Every alert must include instrument, event, value/level, timestamp, source, data freshness, exact trigger condition and whether the setup remains valid.

## 39. Trade journal

Record actual user-entered or broker-confirmed trades separately from paper trades and backtests. For each trade store instrument, strategy/version, direction, entry/exit, quantity, stop, target, timestamps, costs, gross/net P&L, entry/exit rationale, market regime, sector, rule compliance, notes and chart reference/screenshot where supplied.

Do not label an estimated or paper fill as an actual Groww execution. Preserve provenance for every record.

## 40. Performance analytics

Display daily/weekly/monthly results, win rate, profit factor, expectancy, average winner/loser, drawdown, strategy-wise and sector-wise outcomes, risk/reward achieved, trading costs and rule adherence.

Separate:

- Actual Groww realised P&L.
- Actual Groww unrealised P&L.
- Manual trade records that are not broker-verified.
- Paper-trading P&L.
- Backtest P&L.

Never mix datasets or display a simulated result as actual personal profit. Derive behavioural findings only from recorded evidence.

---

# PART 12 — BACKTESTING, STRATEGY COMPARISON AND MACHINE LEARNING

## 41. Backtesting Lab

Build a proper historical backtesting engine using authorised Groww historical candles and documented secondary datasets only when justified and permitted.

Allow configuration of opening range, entry timeframe, strategy rules, volume thresholds, regime filters, retest, stop method, targets, risk/reward, max trades, sector/universe, time windows and position sizing.

Calculate:

- Total trades, winners and losers.
- Win rate.
- Gross profit/loss.
- Net profit/loss.
- Average winner/loser.
- Profit factor.
- Expectancy.
- Maximum drawdown.
- Consecutive losses.
- Holding time.
- Results by stock, sector, time of day, month and market regime.

Include actual applicable Groww brokerage assumptions and current applicable STT, exchange transaction charges, GST, SEBI charges, stamp duty and other statutory fees. Verify rates against current official sources and effective dates. Do not hardcode stale costs. Display assumptions and gross/net outputs separately.

## 42. Backtesting integrity

Prevent:

- Look-ahead bias.
- Survivorship bias.
- Data leakage.
- Overfitting.
- Future information in historical decisions.
- Incorrect session/candle alignment.
- Unrealistic fills.
- Ignoring spread, slippage, fees or market liquidity.
- Using incomplete data as complete.

Use chronological training, validation and out-of-sample periods. Use walk-forward testing where useful. Adjust for corporate actions and instrument-universe changes where reliable data is available. If same-candle stop and target ordering is ambiguous, use finer data or a conservative stated assumption.

Every backtest result must show data provider, instruments/universe, historical dates, missing-data coverage, strategy version, parameters, costs, fill assumptions and run timestamp. Store immutable run configurations/results so experiments can be reproduced. Never fabricate results. State when history is insufficient.

## 43. Strategy comparison and adaptive learning

Compare strategies independently and in combination using out-of-sample performance, not merely in-sample win rate. Track net expectancy, profit factor, drawdown, sample size, stability and performance by market regime.

Version every strategy and scoring configuration. Do not overwrite prior results. Do not automatically optimise based on a small number of recent trades. Any parameter adaptation must be tested on chronological unseen data and approved before replacing the active version.

## 44. Predictive analytics and machine learning

Research whether ML adds value beyond simple baselines. Potential tasks include ORB continuation, breakout failure, retest success, intraday momentum, market-regime classification, sector rotation and unusual-volume detection.

Start with deterministic rules and statistical baselines. Only train models with sufficient clean, permissioned historical data and leakage-safe labels. Evaluate logistic regression, random forest, gradient boosting or other justified models.

Measure precision, recall, F1, calibration, Brier score where appropriate, out-of-sample performance and regime stability. Display dataset period, sample size, model version, validation approach, uncertainty and limitations.

Never invent a 90%/95% probability or present model accuracy as probability of profit. A model is experimental until calibrated and validated. LLMs may explain verified analytics but must never create market prices, volume, trade signals, probability figures or backtest outcomes.

---

# PART 13 — PREMIUM UI/UX AND INTERACTION QUALITY

## 45. Design direction

Create an original, premium professional financial trading terminal. Do not create a generic admin dashboard or copy another product's exact design.

Use:

- Dark mode by default and optional light mode.
- High-quality typography and clear hierarchy.
- Carefully spaced, information-dense layouts.
- Clean financial tables and cards.
- Consistent iconography.
- Subtle purposeful animation, not decorative overload.
- Consistent semantic colours: green positive/bullish, red negative/bearish, amber pending/caution, grey neutral/unavailable, blue informational.
- Excellent desktop layout, with responsive tablet/mobile support.

The interface should feel comfortable for an individual trader and remain understandable to someone learning technical-analysis terminology. Use tooltips, short explanations, sensible defaults and contextual help. Avoid overwhelming the user with too many indicators.

## 46. Layout and navigation

Use a left sidebar, top market-status strip, global symbol search, connection indicator, central workspace, context panels only where useful and a clear alert centre. Each page should have its own information hierarchy. Do not repeat generic cards on every page or fill empty areas with unnecessary content.

## 47. Charts

Evaluate TradingView Lightweight Charts or Apache ECharts. Verify current library licence and capabilities. Build genuinely interactive candles and volume with crosshair, zoom, pan, timeframe selection, indicator toggles, ORH/ORL, VWAP, support/resistance, entries, stops, targets and retest zones. Use real application data. A static decorative chart is not acceptable.

## 48. UI states and accessibility

Implement proper loading, empty, error, validation, disconnected, stale-data, delayed-data, simulated-data and success states. Make LIVE/DELAYED/HISTORICAL/PAPER labels unmistakable. Ensure keyboard usability, responsive layouts, readable contrast, sensible touch targets and accessible labels.

Before approving any screen, run the application, inspect it in the browser at desktop and mobile sizes, test every interactive element, identify visual and usability weaknesses, refine, then inspect again.

---

# PART 14 — ARCHITECTURE, DATABASE AND SECURITY

## 49. Architecture principles

Inspect the existing repository first. If a new architecture is required, evaluate:

**Frontend:** Next.js/React, TypeScript, Tailwind CSS, shadcn/ui, Lucide and suitable server-state management.  
**Backend:** Python FastAPI for market-data integration, quantitative logic and strategy services where appropriate; TypeScript services only where justified.  
**Storage:** PostgreSQL; TimescaleDB only if time-series volume justifies it. Redis only for a clear caching/pub-sub need.  
**Realtime:** Groww feed consumed server-side and republished through application WebSocket.  
**Testing:** Pytest and Playwright or equivalent.  
**Operations:** Docker/Compose if useful, migrations, structured logs and API documentation.

Verify currently supported dependency versions and licences. Do not add dependencies without a clear need. Prefer a modular monolith for this single-user product; do not overengineer microservices.

## 50. Suggested modules

Organise independent modules for:

- authentication and settings.
- Groww provider and data adapters.
- instrument master.
- market data and candle processing.
- data validation and provider health.
- market overview and breadth.
- sector analysis.
- stock universe/scanner.
- indicators.
- market regime.
- strategy modules.
- strategy scoring and ranking.
- ORB and retest.
- risk management.
- actual portfolio read-only sync.
- paper trading.
- historical replay.
- backtesting.
- short-term trading.
- trade journal and analytics.
- notifications.

Keep the strategy engine independent of frontend components and the paper-execution engine. Keep Groww market-data endpoints isolated behind a provider adapter.

## 51. Database schema

Design and implement appropriate PostgreSQL tables/models for:

- UserSettings (single user initially).
- BrokerConnections/provider metadata (never store unprotected secrets).
- InstrumentMaster and identifier mappings.
- MarketDataTicks or market observations, only where required and permitted.
- OHLCVCandles.
- MarketSnapshots and MarketIndices.
- SectorSnapshots and MarketBreadth.
- Watchlists and WatchlistStocks.
- StrategyDefinitions and StrategyVersions.
- StrategyConfigurations.
- MarketRegimeSnapshots.
- IndividualTradingSignals and CombinedSignals.
- TradePlans and RiskEvaluations.
- ActualGrowwHoldings/Positions snapshots, where permitted.
- ManualActualTradeRecords.
- PaperAccounts, PaperOrders, PaperPositions and PaperTrades.
- TradeJournal.
- Alerts and AlertHistory.
- BacktestConfigurations and immutable BacktestResults.
- ReplaySessions.
- ModelEvaluations.
- ProviderHealth and DataQualityLogs.
- DailyMarketReports.

Use foreign keys, indexes, constraints, migrations, source provenance, timestamps, correct exchange timezone handling and retention policies. Avoid unnecessary duplicate storage. Implement backup/recovery instructions. Keep actual, simulated and backtested records clearly separated.

## 52. Security and privacy

This is private single-user software. Implement secure local authentication/session handling where appropriate, backend-only secrets, environment-based configuration, input validation, rate limiting, safe logging, protected API routes and private database access.

Never commit Groww API keys, tokens, passwords, private portfolio data or account identifiers. Never expose tokens in frontend JavaScript, localStorage or URLs. Redact secrets from logs and diagnostic output. Protect against accidental data exposure in screenshots and reports.

Future multi-user or public release requires a separate security and architecture review. Do not implement public accounts or billing now.

## 53. Live order execution is prohibited in the initial version

The initial platform may:

- Read authorised Groww market data.
- Read authorised Groww holdings/positions.
- Create local trade plans.
- Generate analytical suggestions.
- Create paper orders and paper positions.
- Send alerts.

It must not place, modify or cancel real Groww orders. Do not call live order-placement endpoints. Do not build a hidden automatic execution route. Real transactions remain manual through Groww.

If live execution is considered in a future, separate phase, require explicit written scope approval, current legal/broker verification, strong safeguards and explicit confirmation per order. That future possibility does not authorise implementation now.

---

# PART 15 — FUTURE COMMERCIAL READINESS (ARCHITECTURE ONLY)

## 54. Future public product

The current deliverable is personal and private. Do not build customer subscriptions, billing, public signal distribution or multi-tenant services now.

However, avoid choices that make future extension impossible. Keep modular boundaries and document how the system could later support authentication, multiple accounts, user-specific watchlists, separate paper balances, separate risk profiles, role permissions and subscription entitlements.

Before any public/commercial product is launched, conduct a separate review of:

- Groww API and market-data redistribution permissions.
- Exchange/vendor data licensing and display rights.
- Whether personal API credentials can be used commercially (assume not unless explicitly confirmed).
- Applicable SEBI and other regulatory requirements for investment research, recommendations, signals or advisory-like features.
- Privacy, security, support, billing, terms and audit obligations.

Do not expose personal market-data credentials or private Groww data to other users. Do not assume that paper trading removes all data-licensing or regulatory obligations.

---

# PART 16 — CONTINUOUS TESTING, EDGE CASES AND DOCUMENTATION

## 55. Every feature must be tested

For each feature:

1. Inspect the implementation.
2. Run relevant unit tests.
3. Validate real input data and provenance.
4. Verify calculations independently with known examples.
5. Run integration/API/database tests.
6. Open the feature in the browser.
7. Test every visible action and interaction.
8. Test error and empty states.
9. Inspect UI quality at target breakpoints.
10. Identify defects and weak design decisions.
11. Refine implementation.
12. Rerun tests and regression checks.
13. Record actual evidence and status.

Never mark a test passed without running it. Never invent logs, screenshots, API responses or test outcomes.

## 56. Mandatory edge-case testing

Test at minimum:

- Market closed, holiday and special session.
- Groww outage/disconnection.
- Invalid/expired token and reauthentication.
- API entitlement missing.
- Rate limit reached.
- Missing/duplicate/out-of-order ticks.
- Stale price.
- Missing historical candle.
- Incomplete opening-range candle.
- Incomplete five-minute candle.
- Incorrect OHLC or timestamp.
- Invalid instrument mapping.
- Trading halt and price band.
- Insufficient liquidity or excessive spread.
- False breakout and failed retest.
- Sudden reversal.
- Volume unavailable.
- Multiple/partial paper fills.
- Limit-order non-fill.
- Stop and target reached in the same candle.
- Partial actual/manual trade records.
- Actual Groww data mismatch.
- Paper-account reset.
- Browser refresh during feed.
- Database disconnect and recovery.
- Replay seek/pause/resume and prevention of future-data leakage.
- Short paper position square-off rules.
- Intraday position near session close.

If a failure undermines signal validity, disable the signal rather than using guessed values.

## 57. Project documentation files

Maintain these files in the repository:

### `PROJECT_MASTER_SPEC.md`
Authoritative requirements and approved scope.

### `IMPLEMENTATION_STATUS.md`
For each module: planned, in progress, implemented, unit-tested, integration-tested, live-provider-verified, browser-tested, approved or blocked.

### `DATA_SOURCE_REGISTER.md`
Provider, endpoint, fields, permission, plan, price, limits, update frequency, timestamp semantics, coverage and verification evidence.

### `TEST_REPORT.md`
Test ID, input, expected result, actual result, pass/fail, run date and evidence.

### `DECISIONS.md`
Architecture/strategy decisions and rationale.

### `KNOWN_LIMITATIONS.md`
Unsupported, delayed, missing, unverified or incomplete functions.

### `CHANGELOG.md`
Material changes and refinements.

### `README.md`
Actual install, setup, run, configuration and usage instructions.

Update these after every phase. Do not label code “complete” when it is only scaffolded. Distinguish implementation, unit test, integration test, live-provider verification, browser test and production readiness.

## 58. Progress reporting after every phase

Report:

- What was built and changed.
- Files/modules affected.
- What works in reality.
- API connection and entitlement status.
- Data provenance and freshness.
- Tests actually executed and their results.
- Failures found and fixed.
- Outstanding defects.
- External dependencies or user actions required.
- Known limitations.
- Next implementation step.

Be precise and honest. Never overstate progress.

---

# PART 17 — PHASED IMPLEMENTATION ROADMAP

## 59. Phase 0 — Repository inspection and research

Inspect the project and machine. Read current Groww official docs, verify subscription price/entitlements, authentication, live quote/WebSocket, historical candles, instrument master, API limits, use permissions and relevant current data/regulatory constraints. Research strategy definitions, StockMojo's public workflow and charting-library licences.

Deliver concise but complete product requirements, feasibility report, Groww API integration plan, data-source register, system architecture, database proposal, UI/UX direction, strategy methodology and phased task list. Separate confirmed facts, assumptions and unresolved items.

Do not invent API features. Do not purchase anything. After documenting findings, proceed with implementation of non-blocked work. Request my approval only for subscription payment/renewal or any other sensitive external action.

## 60. Phase 1 — Design system and application shell

Build a premium responsive application shell and major pages. Use real navigation, coherent layouts and working interactions. Do not fill unavailable data with fake live metrics. Use explicit disconnected/empty states until the provider is connected. Inspect every important screen in the browser and refine it.

## 61. Phase 2 — Database and backend foundation

Implement PostgreSQL schema, migrations, models, API contracts, configuration, logging, authentication, provider abstraction and error handling. Test persistence and API behaviour.

## 62. Phase 3 — Groww end-to-end vertical slice (highest priority)

Using my authorised account and active appropriate plan:

1. Authenticate to Groww.
2. Verify subscription entitlements.
3. Retrieve one genuine NSE stock quote.
4. Show the actual provider timestamp and source.
5. Retrieve a full quote with supported fields.
6. Connect the live feed and verify new updates.
7. Retrieve genuine historical one-minute candles where supported.
8. Persist validated observations/candles in PostgreSQL.
9. Build correct completed five-minute candles.
10. Build the completed 15-minute opening range for a historical session.
11. Calculate ORH/ORL.
12. Evaluate a five-minute breakout using valid data.
13. Verify volume availability and calculation.
14. Retrieve one actual Groww holding/position if account permissions allow.
15. Match it with the correct instrument and price.
16. Display the result in a functional browser screen.
17. Test disconnection, expiry, missing candles and reconnect.

Repeat on multiple securities/sessions. If subscription or credentials are not ready, document the exact blocker and continue independent modules, but do not fake the successful connection.

## 63. Phase 4 — Market and sector intelligence

Implement indices, breadth, sector rankings, gainers/losers, relative volume, relative strength, momentum and market context. Cross-check calculations with underlying records. Display universe coverage and missing sources.

## 64. Phase 5 — Core ORB and first strategy modules

Implement and test ORB breakout, breakdown, retest, volume validation, VWAP pullback, EMA trend and volume breakout. Write unit tests for all conditions and verify with actual historical examples.

## 65. Phase 6 — Market regime and strategy intelligence

Implement transparent regime detection, adaptive strategy prioritisation, individual strategy results, directional scoring, conflict explanation and central risk veto. Keep scoring experimental until out-of-sample tested.

## 66. Phase 7 — Daily plan and stock scanner

Implement pre-market brief, sector scanning, progressive stock-universe scan, BUY/SELL watchlists, pending confirmation, NO TRADE and transparent candidate explanations.

## 67. Phase 8 — Groww portfolio and exit intelligence

Implement read-only holdings/positions sync, manual entries, reconciliation, P&L calculations, position classifications, stop/target monitoring, alerts and separate journal records. Verify financial calculations.

## 68. Phase 9 — Paper trading and market replay

Implement separate virtual accounts, conservative simulated execution, costs, fills, long/short paper logic and replay without future data leakage. Test the simulator independently from the Groww account.

## 69. Phase 10 — Backtesting and short-term trading

Implement ORB/retetest backtests, costs, slippage, walk-forward testing, strategy comparison, market-regime breakdown and the separate same-day-to-two-trading-day module. Use genuine historical data and document coverage.

## 70. Phase 11 — Predictive research and advanced strategies

Only after adequate data and baseline testing, research additional strategies and ML. Do not deploy experimental models as validated recommendations.

## 71. Phase 12 — Full QA, security and final refinement

Run unit, integration, API, database, strategy, data-quality, browser/E2E, responsive, security, performance and failure-recovery tests. Resolve critical/high-priority defects, rerun relevant tests, inspect all important screens and update documentation. Do not claim production readiness with unresolved critical defects.

---

# PART 18 — FIRST RESPONSE AND IMMEDIATE INSTRUCTIONS

## 72. Begin work now

Start by inspecting the actual Antigravity repository and environment. Read the complete requirements in this file.

Your first progress report must identify:

1. Current repository state and existing technology.
2. Proposed product/module architecture.
3. Groww API subscription/entitlement findings from current official documentation.
4. Authentication and credential steps required from me.
5. Exact available live-data and WebSocket capabilities.
6. Historical candle intervals and coverage limits.
7. Data-quality risks and instrument coverage.
8. Database and service architecture.
9. UI/UX direction.
10. Prioritised development plan and immediate blockers.

Then begin the first working implementation milestone. Do not stop at a plan or wait for approval to build ordinary application features. Only wait for explicit confirmation before a paid subscription, recurring payment, or other sensitive external action.

## 73. Final acceptance criteria

The platform is functionally complete only when I can:

### Genuine market intelligence
- Connect to my actual Groww API account.
- See genuine supported index/stock information with source and timestamp.
- See market breadth and sector analysis where supported by real data.
- Inspect gainers, losers and volume activity without fabricated fields.

### Daily stock discovery
- Receive a daily market briefing.
- See bullish candidates, bearish candidates, pending confirmations and NO TRADE.
- Understand why each stock is shortlisted or rejected.
- Inspect actual price action and indicators.

### ORB and strategy research
- See the completed first 15-minute candle, ORH and ORL.
- Monitor completed five-minute candles.
- See breakout/breakdown and retest status.
- Verify volume evidence.
- Inspect multiple strategies and market regime.
- See transparent signal scoring and risk rejections.

### Risk and trade planning
- Calculate entry reference, stop, target, quantity and risk.
- Apply configurable 1:2 preference without inventing targets.
- See estimated costs and net risk/reward.
- Understand setup invalidation.

### Actual portfolio
- Retrieve Groww holdings/positions where entitled.
- Monitor genuine current prices.
- See correctly sourced P&L.
- Receive alerts when configured exit conditions occur.
- Keep actual account data separate from simulations.

### Paper trading and research
- Simulate long and short trades with conservative execution assumptions.
- Replay historical sessions without future-data leakage.
- Backtest using genuine historical candles.
- Compare net strategy results after costs.
- Maintain separate paper, actual and backtest performance.

### Quality and usability
- Use a premium, polished and responsive interface.
- Navigate all implemented modules comfortably.
- See accurate connection and data-health status.
- Use functional controls, not decorative placeholders.
- Review real test reports and known limitations.

A feature is not accepted because a page exists. Each acceptance criterion requires working functionality and test evidence.

---

# FINAL PRODUCT OBJECTIVE

Build a trustworthy, premium, private Indian trading-intelligence platform connected to my actual Groww brokerage account.

It must use genuine authorised Groww market data, analyse current Indian market conditions, identify sector strength and weakness, scan stocks, support a multi-strategy research engine, implement my 15-minute ORB and five-minute confirmation strategy, validate volume and retests, detect market regimes, prioritise strategies transparently, calculate risk, monitor my actual Groww positions, provide exit intelligence, simulate trades separately through paper trading, replay historical sessions and backtest strategies using real historical data.

The initial release is personal and single-user. Future public subscriptions are only an architectural consideration; do not implement them now and never redistribute licensed market data without explicit permission.

The application must help me answer every trading day:

- What is the market doing?
- Which sectors are strong or weak?
- Which stocks deserve attention?
- Which candidates have valid BUY or SELL setups?
- Should I enter, wait or avoid the trade?
- Where are the entry trigger, stop and targets?
- What is my maximum planned risk?
- How are my actual Groww positions performing?
- Has the original setup changed?
- Has an exit condition been reached?
- What does historical evidence say about this strategy?
- Is the strategy genuinely performing after realistic costs?

I am willing to pay for necessary official Groww API functionality after seeing the verified price and approving the purchase. I will not accept fake integrations, fabricated prices, made-up volume, unsupported predictions, false backtest results, untested features or misleading progress reports.

**DATA AUTHENTICITY. MATHEMATICAL ACCURACY. RISK CONTROL. WORKING FUNCTIONALITY. PREMIUM UI/UX. CONTINUOUS TESTING.**

**BUILD IT. TEST IT. INSPECT IT. ANALYSE IT. UPDATE IT. REFINE IT. RETEST IT. VERIFY EVERYTHING.**

**DO NOT DECLARE THE PROJECT COMPLETE UNTIL THE ACCEPTANCE CRITERIA ARE ACTUALLY MET.**
