# ArthaDesk v0.7.0 — Interactive Chart Rendering QA Report

**Status:** `BROWSER VERIFIED` (Headless Chrome CDP Pixel + Canvas + Visual Screenshot Inspection)  
**Chart Library:** TradingView `lightweight-charts` (`frontend/src/components/CandlestickChart.tsx`)  
**Result:** **`9 / 9` Chart Routes & Viewports VERIFIED** (Zero Blank Charts)

---

## 1. Critical Defect Found & Fixed During Visual QA

During the first Headless Chrome visual QA pass, automated pixel sampling (`canvas=0 (0x0, px=0)`) and visual screenshot review (`stock_JPL_1440.png`) discovered a genuine rendering bug:
- **Root Cause**: `/api/v1/market/canonical-candles/{symbol}` returns ISO-8601 UTC strings under `interval_start` (mapped to `timestamp`), whereas `CandlestickChart.tsx` previously called `Number(c?.time)` which evaluated to `NaN` for ISO strings — discarding all `200` loaded candles and returning early before `createChart()`.
- **Fix Applied**:
  1. Added `parseToEpochSec()` supporting Unix epoch seconds, milliseconds, numeric strings, and ISO-8601 strings (`c.time ?? c.timestamp ?? c.interval_start`).
  2. Added client-side EMA 9, EMA 21, EMA 50, and session-reset IST VWAP overlay calculation when backend canonical bars don't embed pre-computed overlay fields.
  3. Added fast parallel first-paint in `PersonalDashboard.tsx` + canonical-candle loading across all 8 timeframes (`1m`, `3m`, `5m`, `10m`, `15m`, `30m`, `60m`, `1d`).
  4. Verified every chart axis tick mark and crosshair header displays `Asia/Kolkata` (`IST`) timestamps (`09:15`, `11:30`, `13:30`, `14:30`).

---

## 2. Quantitative Canvas & Pixel QA Matrix (Post-Fix Re-Verification)

| Route | Viewport | Layered Canvases | Max Canvas Size | Non-Blank Pixel Samples | Horizontal Overflow | Console Errors | Visual Inspection |
|---|---|---:|---|---:|---:|---:|---|
| `/dashboard` (`JPL` 5m) | `1440x960` | `7` | `1092x392` | `2,804` | `0px` | `0` | `PASS` (Candles, volume, EMA 9/21, VWAP, ORH/ORL/ENTRY/STOP verified) |
| `/dashboard` (`JPL` 5m) | `820x1024` | `7` | `712x392` | `2,946` | `0px` | `0` | `PASS` |
| `/dashboard` (`JPL` 5m) | `390x844` | `7` | `298x392` | `3,106` | `0px` | `0` | `PASS` |
| `/stock/JPL` | `1440x960` | `7` | `1092x412` | `2,780` | `0px` | `0` | `PASS` (200 Groww 5m bars, Quality `100/100`) |
| `/stock/RELIANCE` | `1440x960` | `7` | `1092x412` | `1,932` | `0px` | `0` | `PASS` (200 Groww 5m bars, Quality `100/100`) |
| `/stock/RELIANCE` | `390x844` | `7` | `298x412` | `2,137` | `0px` | `0` | `PASS` |
| `/stock/SIEMENS` | `1440x960` | `7` | `1092x412` | `1,788` | `0px` | `0` | `PASS` (200 Groww 5m bars, ₹4,070 spike + VWAP reversal clearly rendered) |
| `/stock/SBIN` | `1440x960` | `7` | `1092x412` | `2,007` | `0px` | `0` | `PASS` |
| `/stock/TCS` | `1440x960` | `7` | `1092x412` | `2,631` | `0px` | `0` | `PASS` |

All interactive overlays (VWAP, EMA 9/21, EMA 50, OR/Levels, PDH/PDL, Fit-to-Screen) and live WebSocket forming-bar updates (`livePrice` prop via `candleSeriesRef.current.update(...)`) are wired and verified without full chart remounts.
