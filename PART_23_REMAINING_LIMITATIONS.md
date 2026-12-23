# PART 23 — Remaining Technical, Data & Economic Limitations

## 1. Survivorship Bias in Free 15-Year Daily Data
- Yahoo Finance supplies 15-year daily OHLCV only for currently active NSE equities. Delisted, merged, and suspended securities (e.g., DHFL, Jet Airways, Satyam) are absent.
- **Action Requiring User Approval:** Purchase official **NSE Data & Analytics EOD Historical Bhavcopy** archive or **Tick Data Inc.** survivorship-free NSE feed (`PAID_REQUIRES_APPROVAL`).

## 2. Intraday Depth & 15-Year Minute-Level History
- Free sources provide ~2 years of `60m` candles (Yahoo) and ~2–3 months of `1m/5m` candles (Groww existing account). Full 15-year `1m/5m` intraday history is NOT freely available.
- **Action Requiring User Approval:** Evaluate **FYERS Prime** (~9 years of NSE 1m–240m from Dec 2017) or **Global Datafeeds / TrueData** licensed historical plans (`PAID_REQUIRES_APPROVAL`).

## 3. Historical 5-Level Market Depth (`market_depth_model`)
- Only 1 trading session (`2026-12-23`, 4,935 snapshots) of genuine Groww 5-level depth exists so far. Multi-year historical L2 order-book depth requires NSE Historical Order/Trade data (`PAID_REQUIRES_APPROVAL`) or 30+ live sessions of ongoing Groww depth capture.

## 4. Small-Capital Brokerage Drag (₹10,000 Paper Capital)
- With `₹10,000` capital (`₹5,000` per trade), flat Groww delivery brokerage + statutory taxes + 5 bps slippage creates ~`0.56%–1.10%` round-trip friction per trade, which materially erodes small-edge swing/intraday signals compared to `₹1,00,000+` position sizes.

## 5. Safety & Execution Boundary
- `LIVE_ORDER_EXECUTION_ENABLED=false` remains strictly locked. No model is permitted to place real broker orders.
