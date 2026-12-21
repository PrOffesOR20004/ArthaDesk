# Forensic Incident Report — BELRISE Missed Opportunity (`2026-12-21`)

- **Instrument:** `BELRISE` (`NSE-BELRISE`, Belrise Industries, ISIN `INE894V01022`, exchange_token `757102`)
- **Status:** **Investigated on Genuine Groww Historical Data · Retrospective Replay Tested**

## Genuine Market Session Data (`2026-12-21`, Official Groww `GET /v1/historical/candles`)
- **Previous Session Close (`2026-12-18`):** `₹241.74`
- **Session Open (`09:15 IST`):** `₹258.02` (gap-up `+6.73%`)
- **Session High / Low / Close:** `₹282.79` / `₹250.11` / `₹275.10` (`+6.62%` from open; max intraday expansion `+9.6%`)
- **Total Session Volume:** `159,422,200` shares across `75` completed 5m bars (`375` 1m bars)
- **15m Opening Range (`09:15–09:30 IST`):** ORH `₹261.81` · ORL `₹250.11` · Midpoint `₹255.96` · Opening Vol `9,765,104`

## 15-Point Pipeline Diagnosis
1. **In eligible NSE universe?** **YES** (`instrument_master.id=3200`, active NSE CASH EQ, valid `groww_symbol=NSE-BELRISE` & `exchange_token=757102`).
2. **Had valid LTP data?** **YES** — `10` `groww_rest_ltp` snapshots were stored (`2026-12-18 17:44` through `2026-12-21 10:17:10 IST`).
3. **Had 1m and 5m candles during the session?** **NO** — `0` 1m candles and `0` 5m candles existed in PostgreSQL prior to this post-session forensic fetch.
4. **Was sufficient volume available?** **NO in DB at the time** (zero `groww_rest_quote` snapshots for BELRISE), though **real exchange volume was massive (`159.42M` shares)**.
5. **Was there an Opening-Range Breakout?** **YES** — confirmed at **`09:45 IST`** (`close ₹264.77 > ORH ₹261.81`, high `₹265.00`, volume `5,515,263`, RVOL `1.98x`).
6. **Was there a VWAP breakout?** **YES** — first closed above VWAP at **`09:30 IST`** (`₹255.99 > VWAP ₹255.33`), and remained above VWAP (`₹257.36`) at the `09:45` ORH breakout.
7. **Was there abnormal relative volume?** **YES** — peak 5m RVOL reached **`7.38x`** (`1.98x` right on the `09:45` ORH breakout bar).
8. **Did the scanner process BELRISE?** **ONLY Stage B (LTP-only).** Stage C (`groww_rest_quote`) stopped at `30` symbols and Stage D (`5m` candle expansion) stopped at `12` symbols (last run Friday `2026-12-18 17:46 IST`).
9. **Did a candidate-ranking rule reject it?** **NO** — it was excluded earlier as `INSUFFICIENT DATA` due to missing candles & volume.
10. **Did a model reject it?** Not reached (missing candles); note that `0/24` ML models are economically approved, so even with candles it would be `WATCH / MODEL NOT VALIDATED`, not an auto-BUY.
11. **Did a strategy reject it?** **NO in retrospective replay** — when supplied with genuine `2026-12-21` candles, `vwap_pullback_v1` confirmed at **`09:40 IST` (`₹259.38`)** and `orb_breakout_v1` confirmed at **`09:45 IST` (`₹264.77`, Stop-Loss `₹255.96`, Target 2 `₹282.39`)**.
12. **Did the risk engine reject it?** Not reached due to missing candles.
13. **Excluded because of missing data?** **YES — PRIMARY ROOT CAUSE (Stage C/D candle & deep-quote bottleneck).**
14. **Missing because of symbol mapping?** **NO** — mapping `NSE-BELRISE` (`757102`) was accurate.
15. **Actionable only after the move finished?** **NO** — at `09:45 IST` (`₹264.77`), a realistic post-ORB move to `₹282.79` (`+6.8%` further upside, `~2:1` R:R vs `₹255.96` SL) remained available, though we do NOT claim profit was guaranteed.

## Remediation Without Overfitting
- Ingested genuine `2026-12-21` 1m & 5m candles for `BELRISE` into PostgreSQL for visual replay inside `/market-open`.
- Added automated BELRISE retrospective replay test (`test_belrise_2026_12_21_retrospective_replay_detects_orh_breakout_when_candles_exist`) confirming both breakout detection when candles exist and honest `available=False` when candles are absent.
- Recommended next operational enhancement: promote top Stage B intraday `%` movers automatically into Stage C deep-quote & 5m candle fetch during live NSE hours (strictly within Groww's 10 req/s live-data rate limit).
