# ArthaDesk Daily Operations Runbook (`docs/DAILY_OPERATIONS_RUNBOOK.md`)

**Execution Safety:** `LIVE_ORDER_EXECUTION_ENABLED=false` (permanently read-only; all real trades are executed manually by the user inside Groww).

---

## 1. Exact Startup Commands (Windows PowerShell — `c:\Users\Hp\Desktop\StockPredic`)

```powershell
# 1. Start local PostgreSQL 17 cluster (port 5433)
& "C:\Program Files\PostgreSQL\17\bin\postgres.exe" -D "C:\Users\Hp\Desktop\StockPredic\.pgdata" -p 5433 -h 127.0.0.1

# 2. Start FastAPI backend + single-loop background demo poller & WebSocket hub (port 8000)
backend\.venv\Scripts\uvicorn.exe app.main:app --app-dir backend --host 127.0.0.1 --port 8000

# 3. Start Next.js production terminal UI (port 3000)
pnpm --dir frontend run start
```

---

## 2. Morning Pre-Market Workflow (`08:45–09:00 IST`)

1. Open **`http://127.0.0.1:3000/daily-ops`** and inspect the **12-Step Morning Start-Up Checklist** and **3-Tier Governance Cards** (`Data Status`, `Model Status`, `Trading-System Status`).
2. **Enter Fresh Daily Groww Token Securely:**
   - Groww official access tokens expire **daily at `06:00 AM IST`**.
   - Navigate to **`/groww-connection`**. If banner shows **`TOKEN EXPIRED / INVALID`**, paste the fresh token or click **API Key + Approval** / **API Key + TOTP** in the masked input form.
   - **Never** paste credentials into source code, Git, or browser `localStorage`. Secrets are encrypted server-side with Fernet and immediately cleared from React state on submit.
3. Click **Test Connection** — verify `TOKEN VALID` and confirm which independent probes pass (`Holdings`, `Live Quote`, `Live LTP`, `Live OHLC`, `Historical /v1/historical/candles`, `Order List Read-Only`).
4. Click **Sync Official Groww Instrument CSV** (once per morning) to refresh `instrument_master` and verify version date & SHA-256 hash.
5. Configure personal capital & risk limits in **`/settings`** (if unconfigured, position sizing displays `QUANTITY NOT AVAILABLE` rather than inventing capital).
6. Enable **Desktop Notifications** and **Sound Alerts** on `/daily-ops` (optional: set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in `.env` for Telegram alerts).

---

## 3. Detecting & Recovering from an Expired Token or Disconnected Feed

- **Expired Token:** Header pill turns red (`GROWW: EXPIRED`), `/daily-ops` Step 2 shows **`TOKEN EXPIRED / INVALID`**, and `Data Status` shows `INVALID`. Re-enter daily token in `/groww-connection` and click **Test Connection**.
- **Disconnected WebSocket / Stale Feed:**
  - Check `/groww-connection` WebSocket Diagnostics (`status`, `last_heartbeat_at`, `reconnect_attempts`). Note: an illiquid symbol with no recent trade while the socket heartbeat is alive shows `IDLE_NO_TRADE` (normal); a broken socket shows `DISCONNECTED` or `STALE`.
  - If Groww live feed drops, re-subscribe symbols via `POST /api/v1/groww/feed/subscribe` or switch to `DEMO_FEED` for non-actionable monitoring.
  - On `DEMO_FEED`, verify `active_loop_count == 1` and `provider_health == API_REACHABLE` in the Feed Monitor on `/groww-connection`.

---

## 4. Interpreting the 3-Tier Governance Statuses

- **1. Data Status:** `LIVE GROWW CONNECTED` (entitled live Groww), `DEMO` (Yahoo Finance evaluation only — non-actionable), `HISTORICAL VERIFIED`, `DEGRADED`, `STALE`, or `INVALID`.
- **2. Model Status:** `OOS STATISTICALLY VALIDATED (INSUFFICIENT ECONOMIC EVIDENCE)` (beats naive Brier & ROC-AUC on untouched OOS, but `< 30` sessions / `< 100` forward trades), `ECONOMICALLY VALIDATED`, `DRIFT DETECTED` (PSI `>= 0.25`), or `NOT VALIDATED`.
- **3. Trading-System Status:** `RESEARCH` (default until live Groww data + 30-session/100-trade paper forward gates pass), `LIVE DATA PAPER TESTING`, `MANUAL DECISION SUPPORT READY`, or `BLOCKED`.

---

## 5. End-of-Day Workflow (`15:35–16:00 IST`)

1. Ensure all simulated intraday paper positions are squared off before `15:10 IST` (ahead of Groww's `15:20 IST` intraday cutoff).
2. Click **Run EOD Reconciliation** on **`/daily-ops`** (`POST /api/v1/ops/eod-reconciliation`) to evaluate pending forward predictions, reconcile actual Groww vs manual vs paper ledgers separately, and review alerts & data-quality logs.
