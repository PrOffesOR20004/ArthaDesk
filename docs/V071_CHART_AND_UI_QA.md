# ArthaDesk v0.7.1 — Interactive Chart Rendering & Multi-Viewport UI/UX QA Report

- **Timestamp (IST):** `2026-12-18 19:10 IST`
- **Software Version:** `ArthaDesk v0.7.1`
- **Safety Invariant:** `LIVE_ORDER_EXECUTION_ENABLED=false` (Permanent, Architectural & CI Enforced — Read-Only Groww Integration)
- **Instrument Snapshot Hash:** `b63975053b588953`
- **Verification Command:** `.\backend\.venv\Scripts\python.exe scratch/v071_visual_and_e2e_qa.py`
- **Approval / Evidence Status:** `BROWSER VERIFIED` (`22 / 22` Viewports PASS · `17 / 17` Live APIs `200 OK` · `0px` Overflow · `0` Console/API Errors)

---

## 1. Complete 22-Viewport Headless Chrome CDP Matrix (`1440px`, `820px`, `390px`)

| Route | Viewport | Overflow | Canvases (Max WxH, Non-Blank Samples) | Console Err | Failed Reqs | Result |
|---|---|---:|---|---:|---:|---|
| `/dashboard` | `1440x960` | `0px` | `7` (1092x392, px=2804) | `0` | `0` | `PASS` |
| `/dashboard` | `820x1024` | `0px` | `7` (712x392, px=2946) | `0` | `0` | `PASS` |
| `/dashboard` | `390x844` | `0px` | `7` (298x392, px=3106) | `0` | `0` | `PASS` |
| `/scanner` | `1440x960` | `0px` | `0` (0x0, px=0) | `0` | `0` | `PASS` |
| `/scanner` | `390x844` | `0px` | `0` (0x0, px=0) | `0` | `0` | `PASS` |
| `/daily-ops` | `1440x960` | `0px` | `0` (0x0, px=0) | `0` | `0` | `PASS` |
| `/daily-ops` | `390x844` | `0px` | `0` (0x0, px=0) | `0` | `0` | `PASS` |
| `/ml-lab` | `1440x960` | `0px` | `0` (0x0, px=0) | `0` | `0` | `PASS` |
| `/stock/JPL` | `1440x960` | `0px` | `7` (1092x412, px=2780) | `0` | `0` | `PASS` |
| `/stock/RELIANCE` | `1440x960` | `0px` | `7` (1092x412, px=1932) | `0` | `0` | `PASS` |
| `/stock/RELIANCE` | `390x844` | `0px` | `7` (298x412, px=2137) | `0` | `0` | `PASS` |
| `/stock/SIEMENS` | `1440x960` | `0px` | `7` (1092x412, px=1788) | `0` | `0` | `PASS` |
| `/stock/SBIN` | `1440x960` | `0px` | `7` (1092x412, px=2007) | `0` | `0` | `PASS` |
| `/stock/TCS` | `1440x960` | `0px` | `7` (1092x412, px=2631) | `0` | `0` | `PASS` |
| `/portfolio` | `1440x960` | `0px` | `0` (0x0, px=0) | `0` | `0` | `PASS` |
| `/portfolio` | `390x844` | `0px` | `0` (0x0, px=0) | `0` | `0` | `PASS` |
| `/market-overview` | `1440x960` | `0px` | `0` (0x0, px=0) | `0` | `0` | `PASS` |
| `/sectors` | `1440x960` | `0px` | `0` (0x0, px=0) | `0` | `0` | `PASS` |
| `/buy-opportunities` | `1440x960` | `0px` | `0` (0x0, px=0) | `0` | `0` | `PASS` |
| `/sell-opportunities` | `1440x960` | `0px` | `0` (0x0, px=0) | `0` | `0` | `PASS` |
| `/groww-connection` | `1440x960` | `0px` | `0` (0x0, px=0) | `0` | `0` | `PASS` |
| `/alerts` | `1440x960` | `0px` | `0` (0x0, px=0) | `0` | `0` | `PASS` |

## 2. Visual Screenshot Inspection Highlights

- **`scanner_1440.png` & `scanner_390.png`:** Confirmed Automated Rolling Universe Scheduler bar (`FULL LTP PARTIAL DEEP`, `Full Cycles: 1`, `98.43s`, `95.75%` emerald progress bar), `3,988 / 4,165` Live LTP, `56 / 56` Quote + Verified Volume, `25 / 13` 5m/1m candles, and real Groww exchange volumes (`RELIANCE 1,41,51,721`, `JPL 26,14,721`, `AXISBANK 78,46,008`).
- **`daily_ops_1440.png`:** Confirmed Economic Validation Lab (`PROGRAMME: INSUFFICIENT EVIDENCE`), Live NSE Canary (`CANARY: PENDING LIVE SESSION`), Central ML Registry (`0 / 24 Approved`, `Stat Valid: 18`, `Rejected: 6`), 20-Strategy Governance (`0 Validated`, `Rejected: 20`), and 3-tier readiness (`LIVE GROWW CONNECTED` / `DRIFT DETECTED` / `LIVE DATA PAPER TESTING`).
- **`dashboard_1440.png`, `stock_JPL_1440.png`, `stock_RELIANCE_1440.png`, `stock_SIEMENS_1440.png`:** Confirmed 7 layered TradingView Lightweight Charts canvases with IST axis, EMA 9/21/50, VWAP, ORH/ORL, and volume histogram (`1,788–3,106` non-blank samples).
