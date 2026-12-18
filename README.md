# ArthaDesk — Personal Indian Stock-Market & Quantitative Trading Intelligence Platform

Private, single-user NSE/BSE market intelligence, 15-minute Opening Range Breakout (ORB) & multi-strategy quantitative engine, read-only Groww portfolio monitor, independent paper-trading simulator, zero-look-ahead market replay lab, and historical backtesting platform.

> **Safety & Truth Policy:**
> - **Zero Fabricated Data:** Never invents live prices, volume, signals, probabilities, or backtest outcomes. Disconnected states are displayed transparently.
> - **Read-Only Broker Scope:** Live order placement, modification, and cancellation are strictly disabled (`LIVE_ORDER_EXECUTION_ENABLED=false`, Spec §53).
> - **Three Strictly Separated Domains:** Actual Groww Portfolio, Independent Paper Simulator, and Historical Backtesting/Replay are never combined.

---

## Architecture

- **Backend (`backend/`):** Python 3.14, FastAPI, SQLAlchemy 2.0, Alembic, Pydantic v2, Fernet backend-only secret encryption, official Groww Trade API REST v1 + `growwapi==1.5.0` `GrowwFeed` live WebSocket + Automated Rolling Full-NSE Universe Scanner (`3,988 / 4,165` = `95.75%` live LTP covered in `98.43s` + `56 / 56` Stage-2 deep quotes & verified volume), Central ML Model Approval Registry (`24 / 24` artifacts with 14 governance fields), Economic Validation Lab (day-block bootstrap 95% CIs + `5/10/15/20 bps` slippage stress tests), Persistent Live-Session Canary Recorder, 5-Ledger Portfolio Accounting, and Read-Only AI Companion Context (`/api/v1/assistant/context`) (v0.7.1).
- **Database:** PostgreSQL 17 (all 34 tables across exclusive Groww live/historical data (`106,130` candles across `25` NSE equities + indices), preserved Yahoo demo research archive (`100,119` candles), 20 intraday strategies, risk veto, actual read-only Groww portfolio, paper trading, replay, backtesting, 24 ML artifacts, watchlists, alerts, and journal).
- **Frontend (`frontend/`):** Next.js 15 (App Router, TypeScript), Tailwind CSS, Lucide icons, TradingView Lightweight Charts v5 (Apache-2.0, IST axis + EMA/VWAP/OR overlays + live WebSocket ticks), Dark/Light mode, `32` compiled routes including the unified **Personal Trading Dashboard** (`/`, `/dashboard`), **Automated Full-NSE Market Scanner** (`/scanner`), **Economic Validation Lab & Daily Ops** (`/daily-ops`), **Market Overview** (`/market-overview`), **Read-Only Groww 5-Ledger Portfolio** (`/portfolio`), **Groww Live Health & Calibrated Latency Centre** (`/groww-connection`), **ML Model Laboratory** (`/ml-lab`), **Position Protection** (`/position-protection`), **Strategy Workbench** (`/strategy-lab`), **Data Accuracy Centre** (`/data-accuracy`), and **Stock Decision Intelligence** (`/decisions`).

---

## Quick Start (Windows PowerShell)

### 1. Environment Configuration
```powershell
Copy-Item .env.example .env
# Edit .env to set a strong APP_SECRET_KEY (and optional DATABASE_URL)
```

### 2. Start PostgreSQL 17
```powershell
.\scripts\start_postgres.ps1
```
*(Reads `POSTGRES_HOST_PORT` / `DATABASE_URL` from `.env`, defaulting to `5432` to match `.env.example` and Docker Compose. If a system Windows PostgreSQL service already occupies `5432`, set `POSTGRES_HOST_PORT=5433` and port `5433` in `DATABASE_URL` inside `.env` — both `start_postgres.ps1` and `docker compose up -d postgres` honor it.)*

### 3. Backend Setup & Run
```powershell
uv venv backend\.venv --python 3.14
uv pip install --python backend\.venv\Scripts\python.exe -e "backend[dev]"
backend\.venv\Scripts\uvicorn.exe app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```
API OpenAPI docs: `http://127.0.0.1:8000/docs`

### 4. Frontend Setup & Run
```powershell
pnpm --dir frontend install
pnpm --dir frontend run dev
```
Web Terminal UI: `http://127.0.0.1:3000`

---

## Running Tests

### Backend Unit, Edge-Case & Integration Tests
```powershell
backend\.venv\Scripts\pytest.exe backend/tests -v
```

### Frontend Typecheck & Production Build
```powershell
pnpm --dir frontend run typecheck
pnpm --dir frontend run build
```

---

## Multi-Provider Data Modes (Free-Plan Evaluation + Groww Official API)

ArthaDesk separates market data across four strictly isolated modes selectable in the application header:

| Mode | Provider | Timeliness | Live Actionable Signals | Notes |
|---|---|---|---|---|
| **GROWW LIVE** | Official Groww Trading API | Live (when entitled) | Permitted only when entitled & valid | Free Groww plan supports Auth, Read-Only Portfolio & Official Instrument CSV; Live Quotes/Candles/WS require Groww paid Market Data plan (`₹499/mo + 18% GST`). |
| **DEMO FEED** | Yahoo Finance Chart API v8 | **Delayed ~15m** | **Blocked (`WAIT / NO TRADE`)** | Free zero-key NSE (`.NS`), BSE (`.BO`), and all 5 Indian indices (`1m`/`5m`/`15m`/`1d`) for personal evaluation, charts, indicators, strategies, replay, backtesting, and paper trading. |
| **HISTORICAL** | PostgreSQL Archived Datasets | Historical | **Blocked (`WAIT / NO TRADE`)** | Stored historical OHLCV datasets with explicit `GENUINE_HISTORICAL` vs `DETERMINISTIC_FIXTURE` provenance. |
| **SIMULATION** | Deterministic Fixtures | Synthetic | **Blocked (`WAIT / NO TRADE`)** | Synthetic test sessions and manually supplied test prices; never mixed with Groww or Demo observations. |

---

## Connecting Your Official Groww Trading API Account

1. Review the verified Groww Trading API subscription pricing (`DATA_SOURCE_REGISTER.md` — currently **₹499/month + 18% GST**) directly at [groww.in/trade-api](https://groww.in/trade-api). This application **never** purchases subscriptions automatically.
2. Generate your daily Access Token (expires daily at **6:00 AM IST**) or API Key + TOTP secret at [groww.in/trade-api/api-keys](https://groww.in/trade-api/api-keys).
3. Open **Groww API & Health** (`/groww-connection`) in the app, save your token (encrypted backend-only via Fernet), and click **Test Connection** to verify entitlements, sync the official Groww `instrument.csv`, fetch live quotes, and ingest historical OHLCV candles.

---

## Project Documentation
- [`PROJECT_MASTER_SPEC.md`](PROJECT_MASTER_SPEC.md) — Authoritative specification
- [`IMPLEMENTATION_STATUS.md`](IMPLEMENTATION_STATUS.md) — Module-by-module verification matrix
- [`DATA_SOURCE_REGISTER.md`](DATA_SOURCE_REGISTER.md) — Verified Groww API endpoints, pricing, limits & statutory Indian charges
- [`DECISIONS.md`](DECISIONS.md) — Architecture & quant strategy decisions
- [`TEST_REPORT.md`](TEST_REPORT.md) — Real executed test evidence
- [`KNOWN_LIMITATIONS.md`](KNOWN_LIMITATIONS.md) — Transparent blockers & scope boundaries
- [`CHANGELOG.md`](CHANGELOG.md) — Material changes
