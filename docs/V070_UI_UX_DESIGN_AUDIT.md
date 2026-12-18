# ArthaDesk v0.7.0 — UI/UX Design Audit & Institutional Terminal Polish

**Status:** `BROWSER VERIFIED` (Headless Chrome CDP across `1440x960`, `820x1024`, and `390x844`)  
**Result:** **`19 / 19` PASS** · `0px` horizontal overflow on every viewport · `0` console errors · `0` failed API calls

---

## 1. Visual Architecture Transformation (v0.6.2 -> v0.7.0)

| Area | Before (v0.6.2) | After (v0.7.0) | Visual Evidence |
|---|---|---|---|
| **Landing Experience (`/`, `/dashboard`)** | Developer-style Market Overview without user's portfolio or main chart | Institutional 7-Section Personal Trading Dashboard with 6-card Actual Groww Portfolio Strip, Live Index Pulse, **Large Interactive Live Candlestick Chart** (defaulting contextually to user's holding `JPL`), Clickable Holdings, Authoritative Opportunities Tabs, and Collapsible Diagnostics | `dashboard_1440.png`, `dashboard_820.png`, `dashboard_390.png` |
| **Navigation Sidebar (`AppShell.tsx`)** | Flat long list of developer pages | Clean 5-group institutional hierarchy (`HOME`, `MARKETS`, `TRADING`, `RESEARCH`, `SYSTEM`) + full `4,165`-stock global search bar | Verified across all 19 screenshots |
| **Top Status Banner** | Showed obsolete static Free Plan warning even after paid Groww subscription was verified | Dynamic entitlement-aware bar: `Exclusive Groww Live Source (Zero Yahoo Fallback · Read-Only · LIVE_ORDER_EXECUTION_ENABLED=false)` | `dashboard_1440.png`, `groww_conn_1440.png` |
| **Portfolio Accounting (`/portfolio`)** | Single concentration warning (`JPL` only); mixed open/closed positions; Yahoo card shown prominently by default | 5-Ledger strip, dual concentration breach banner (BOTH `JPL 53.42%` & `RELIANCE 46.58%`), strict Open (`0`) vs Closed Today (`1`, `BBOX -₹38.20` gross) panels, full ISIN-verified company names, Yahoo indicative tucked behind opt-in checkbox | `portfolio_1440.png`, `portfolio_390.png` |
| **Groww Connection (`/groww-connection`)** | Yahoo Demo Monitor visually prominent above Groww cards; raw negative latency | Dedicated emerald **Groww Live Market-Data Health & Calibrated Latency Centre** (`88,193` historical bars, calibrated latency separated from clock skew); Yahoo Demo Monitor cleanly collapsed in separate `<details>` section | `groww_conn_1440.png`, `groww_conn_390.png` |
| **Sell / Exit Page (`/sell-opportunities`)** | Ambiguous empty state when 0 shorts qualified | Strictly separated **1. Actual Groww Holdings Exit Monitoring** (`JPL` & `RELIANCE` concentration & review cards always visible) + **2. New Intraday Short Candidates** (`WAIT / NO TRADE`) | `sell_opps_1440.png` |
| **Full Market Scanner (`/scanner`)** | Restricted to 55 Stage-1 stocks | Full `4,165` eligible NSE CASH EQ discovery with 12-metric coverage strip, `HELD` badges, and rolling 150-stock Groww LTP batch button | `scanner_1440.png` |

---

## 2. Responsive Layout & Accessibility Audit

| Route | Desktop (`1440x960`) | Tablet (`820x1024`) | Mobile (`390x844`) | Console / API Errors |
|---|---|---|---|---|
| `/dashboard` | `0px` overflow · `PASS` | `0px` overflow · `PASS` | `0px` overflow · `PASS` | `0` / `0` |
| `/stock/JPL`, `RELIANCE`, `SIEMENS`, `SBIN`, `TCS` | `0px` overflow · `PASS` | — | `0px` overflow (`RELIANCE`) · `PASS` | `0` / `0` |
| `/portfolio` | `0px` overflow · `PASS` | — | `0px` overflow · `PASS` | `0` / `0` |
| `/scanner`, `/market-overview`, `/desk`, `/buy-opportunities`, `/sell-opportunities`, `/alerts` | `0px` overflow · `PASS` | — | — | `0` / `0` |
| `/groww-connection` | `0px` overflow · `PASS` | — | `0px` overflow · `PASS` | `0` / `0` |
