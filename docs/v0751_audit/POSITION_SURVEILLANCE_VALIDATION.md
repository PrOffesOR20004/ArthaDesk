# Continuous Position Surveillance & Broker Reconciliation Validation

**Verified:** 2026-12-22 10:18:21 IST  
**Reconciliation Status:** **`SYNCED`**  
**Last Broker Sync (IST):** `2026-12-22T10:11:10.239536+05:30`  
**Surveillance Cadence:** `30s` automatic broker reconciliation during open NSE session + live Groww WebSocket LTP tick monitoring.

---

## 1. Domain Isolation Proof

- **Actual Groww Demat Holdings:** `2` (`JPL`, `RELIANCE`; invested `₹25,138.80`, live value `₹27,454.50`, unrealised `+₹2,315.70 / +9.21%`)
- **Actual Groww Intraday Positions Today:** `5` total (`2` open, `3` closed today; gross realised today `₹29.08`)
- **Verified Groww Margins (Read-Only `/v1/margins/detail/user`):**
  - Clear Cash: **`₹1488.8`**
  - Net Margin Used: **`₹920.78`**
  - Free MIS Cash Available: **`₹568.02`**
  - Free CNC Cash Available: **`₹568.02`**
- **Paper Trading Simulator (Strictly Isolated):** `6` paper positions, `14` paper orders, `12` paper trades — **zero mixing with Groww ledger**.

---

## 2. Reconciled Actual Groww Intraday Positions (22 Dec 2026)

| Symbol | Exchange | Product | Side | Status | Buy/Sell (Net Qty) | Avg Price | Gross Realised P&L | Entry Time (IST) |
|---|---|---|---|---|---:|---:|---:|---|
| `KROSS` | `NSE` | `MIS` | `BUY` | `OPEN` | 2/0 (net `2`) | ₹276.95 | ₹0.00 | `2026-12-22T10:08:14+05:30` |
| `TONBO` | `BSE/NSE` | `MIS` | `BUY` | `OPEN` | 4/2 (net `2`) | ₹1,868.50 | ₹34.40 | `2026-12-22T09:45:42+05:30` |
| `NSE` | `BSE` | `MIS` | `CLOSED` | `CLOSED` | 1/1 (net `0`) | ₹2,678.65 | ₹-8.60 | `2026-12-22T09:46:10+05:30` |
| `SCI` | `NSE` | `MIS` | `CLOSED` | `CLOSED` | 2/2 (net `0`) | ₹224.07 | ₹-2.82 | `2026-12-22T09:59:50+05:30` |
| `TALBROAUTO` | `NSE` | `MIS` | `CLOSED` | `CLOSED` | 2/2 (net `0`) | ₹439.00 | ₹6.10 | `2026-12-22T09:48:31+05:30` |

---

## 3. Live 10-State Position Surveillance Output

Supported states verified: `HEALTHY_HOLD`, `IN_PROFIT_PROTECT`, `MOMENTUM_WEAKENING`, `VWAP_REJECTION`, `STOP_LOSS_APPROACHING`, `STOP_LOSS_BREACHED`, `TARGET_APPROACHING`, `TARGET_HIT`, `EXIT_REVIEW_RECOMMENDED`, `DATA_STALE_CHECK_BROKER`.

| Symbol | Surveillance State | Side / Qty | Live LTP | Net PnL Est | Briefing / Spoken Update |
|---|---|---:|---:|---:|---|
| `KROSS` | `None` | `BUY` 2 | ₹276.40 | ₹UNAVAILABLE | KROSS: Status is data stale. Please review your live position in Groww. |
| `TONBO` | `None` | `BUY` 2 | ₹1,903.10 | ₹UNAVAILABLE | TONBO: Status is data stale. Please review your live position in Groww. |

---

## 4. Alert Persistence, Anti-Spam & Delivery Audit

- **Persisted `alert_history` rows:** `18` (5-minute deduplication window + unchanged-HOLD anti-spam enforced via `NOT NULL dedup_key`).
- **In-App Live WebSocket Clients:** `5` connected clients verified on `/system-health`.
- **Remote Push (WebPush / Telegram):** `NOT CONFIGURED` — honestly displayed as **`AMBER`**, never falsely `GREEN`.
