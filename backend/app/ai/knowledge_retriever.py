"""Versioned Internal ArthaDesk Knowledge Base (RAG) & Live Route Catalogue (Section 5 & 18).

Dynamically discovers actual frontend routes from `frontend/src/app/**/page.tsx` so the assistant
never fabricates non-existent links, and indexes verified project documentation while strictly
excluding `.env`, credentials, tokens, and private account files.
"""

from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.ai.safety_guard import redact_secrets
from app.config import IST, ROOT_DIR

KB_VERSION = "v0.7.5"

# Human-readable metadata for real verified routes (merged dynamically with discovered routes)
ROUTE_DESCRIPTIONS: dict[str, dict[str, Any]] = {
    "/dashboard": {"label": "My Dashboard", "keywords": ["home", "dashboard", "decision centre", "summary", "chart"], "purpose": "Unified personal trading terminal, live candlestick chart, holdings, and Decision Centre."},
    "/intraday": {"label": "Intraday Command Centre", "keywords": ["intraday", "intraday page", "intraday command centre", "command centre", "active intraday", "my intraday", "micro scalping"], "purpose": "Dedicated Intraday Command Centre with Live Market Overview, 09:15–09:30 Opening Range analysis, 8-bucket intraday scanner, MY ACTUAL OPEN GROWW INTRADAY TRADES surveillance, and actual-vs-paper performance."},
    "/market-open": {"label": "Market Open & Candle Lab", "keywords": ["market open", "candle lab", "opening timeline", "1m candle", "5m candle", "opening range lab"], "purpose": "Market Open & Candle Lab showing NSE opening timeline, 09:15–09:30 ORH/ORL, VWAP, EMA/RSI/ATR, breakout/retest markers, candle state differentiation, and historical replay."},
    "/system-health": {"label": "System Health", "keywords": ["system health", "service health", "diagnostics", "trace id", "system status"], "purpose": "Central 15-service health & operational diagnostics dashboard with truthful HEALTHY/DEGRADED/DOWN/STALE states."},
    "/daily-plan": {"label": "Daily Trading Plan", "keywords": ["daily plan", "full market", "briefing", "all stocks", "eod", "checklist", "watchlist"], "purpose": "Full available-market NSE briefing (4,165+ stocks), 8 availability categories, per-stock research summaries, curated watchlist, and session-aware EOD archive."},
    "/market-overview": {"label": "Market Overview", "keywords": ["market overview", "nifty", "banknifty", "breadth", "indices"], "purpose": "Benchmark indices, market breadth, top gainers/losers, and market regime."},
    "/scanner": {"label": "Full Market Scanner", "keywords": ["scanner", "rolling scan", "ltp pass", "universe", "4165"], "purpose": "Automated rolling NSE cash-equity scanner with 14-metric coverage and on-demand refresh controls."},
    "/sectors": {"label": "Sector Rotation", "keywords": ["sector", "rotation", "banking", "it", "pharma", "relative strength"], "purpose": "Sector performance, constituent coverage, and relative strength vs NIFTY."},
    "/pre-market": {"label": "Pre-Market / Session", "keywords": ["pre-market", "pre market", "auction", "iep", "ieq", "gap", "opening"], "purpose": "09:00–09:15 IST call-auction phases, previous-session levels, and pre-market data-quality separation."},
    "/screener": {"label": "Stock Screener", "keywords": ["screener", "filter stocks", "turnover"], "purpose": "Multi-stage NSE equity screener with percentage change and turnover filters."},
    "/stock": {"label": "Stock Directory", "keywords": ["stock directory", "all stocks", "find stock", "search stock", "individual stock"], "purpose": "Searchable directory of all actual Groww holdings, open positions, and 4,165 NSE equities."},
    "/stock/[symbol]": {"label": "Individual Stock Analysis", "keywords": ["stock detail", "chart", "candles", "jpl", "reliance", "tcs", "siemens"], "purpose": "Canonical stock detail page with multi-interval candlestick chart, indicators, research summary, and Groww holding card."},
    "/portfolio": {"label": "My Groww Portfolio", "keywords": ["portfolio", "holdings", "demat", "concentration", "pnl", "fifo"], "purpose": "Read-only Actual Groww holdings, 5-ledger accounting, concentration breach warnings, and FIFO CSV tradebook."},
    "/position-protection": {"label": "Positions & Protection", "keywords": ["position protection", "stop loss", "stop-loss", "trailing stop", "target", "protection plan"], "purpose": "Actual Groww holdings protection plans, manual positions, and paper position monotonic trailing-stop monitor."},
    "/sell-opportunities": {"label": "Sell / Exit & Short", "keywords": ["sell", "exit monitoring", "short", "short opportunities"], "purpose": "Actual Groww holdings exit monitoring separated strictly from intraday MIS short setups."},
    "/buy-opportunities": {"label": "Buy Opportunities", "keywords": ["buy", "buy opportunities", "long setups"], "purpose": "Central risk-vetoed intraday long research setups (blocked until economic approval)."},
    "/desk": {"label": "Intraday Risk Desk", "keywords": ["desk", "risk desk", "risk veto", "opportunities"], "purpose": "Intraday multi-strategy risk desk and candidate triage."},
    "/paper-trading": {"label": "Paper Trading", "keywords": ["paper trading", "simulator", "virtual"], "purpose": "Independent conservative paper trading simulator strictly isolated from Groww."},
    "/journal": {"label": "Trade Journal", "keywords": ["journal", "trade journal", "manual trade"], "purpose": "Manual actual trade logging and post-trade review journal."},
    "/alerts": {"label": "Alerts & Watchlists", "keywords": ["alerts", "notifications", "watchlists", "notification centre"], "purpose": "Alert history, proactive insights, watchlists, and alert rules."},
    "/strategy-lab": {"label": "Strategy Lab", "keywords": ["strategy lab", "20 strategies", "siemens"], "purpose": "20 intraday strategies workbench, loss diagnosis, and SIEMENS point-in-time replay."},
    "/ml-lab": {"label": "ML Model Laboratory", "keywords": ["ml lab", "models", "drift", "psi", "calibration", "zero f1"], "purpose": "All 24 ML artifacts with 10-state governance, DRIFT_BLOCKED indicators, and majority-class diagnostics."},
    "/backtesting": {"label": "Backtesting", "keywords": ["backtest", "backtesting", "portfolio simulation"], "purpose": "Single-source and capital-constrained portfolio backtesting with Indian statutory charges."},
    "/replay": {"label": "Market Replay", "keywords": ["replay", "market replay", "historical replay", "bar by bar"], "purpose": "Bar-by-bar zero-lookahead historical session replay with verified IST session dates."},
    "/orb": {"label": "ORB Strategy (15m)", "keywords": ["orb", "opening range", "breakout"], "purpose": "15-minute Opening Range Breakout / Retest research workbench."},
    "/regime": {"label": "Regime & Decisions", "keywords": ["regime", "decisions", "stock decision"], "purpose": "Deterministic market regime engine and 7-factor stock decision breakdown."},
    "/groww-connection": {"label": "Groww Connection", "keywords": ["groww", "token", "connection", "api key", "broker", "csv sync"], "purpose": "Read-only Groww authentication, daily 06:00 IST token refresh, entitlement checks, and instrument CSV sync."},
    "/data-accuracy": {"label": "Data Health", "keywords": ["data health", "data accuracy", "quality", "freshness"], "purpose": "Central Data Quality Engine, single-source vs multi-source checks, and anomaly diagnostics."},
    "/daily-ops": {"label": "Daily Ops", "keywords": ["daily ops", "checklist", "readiness", "canary", "forward validation", "eligibility"], "purpose": "12-step morning checklist, canonical 10-tier coverage, Economic Validation Lab, ML Registry, and Live Canary status."},
    "/settings": {"label": "Settings", "keywords": ["settings", "ai settings", "risk settings", "notification settings", "provider", "voice", "memory"], "purpose": "Risk/capital settings, AI Provider configuration (Claude/FCC/Ollama), voice/memory preferences, and notification channels."},
}

_KB_CACHE: dict[str, Any] | None = None


def discover_live_routes() -> list[dict[str, Any]]:
    """Scan actual `frontend/src/app/**/page.tsx` files to produce a truthful route registry."""
    app_dir = ROOT_DIR / "frontend" / "src" / "app"
    discovered: list[dict[str, Any]] = []
    if not app_dir.exists():
        return [{"route": r, **meta} for r, meta in ROUTE_DESCRIPTIONS.items()]

    seen: set[str] = set()
    for page_file in sorted(app_dir.rglob("page.tsx")):
        rel_dir = page_file.parent.relative_to(app_dir).as_posix()
        route = "/" if rel_dir == "." else f"/{rel_dir}"
        if route in seen:
            continue
        seen.add(route)
        meta = ROUTE_DESCRIPTIONS.get(
            route,
            {
                "label": route.strip("/").replace("-", " ").title() or "Home",
                "keywords": [route.strip("/").replace("-", " ")] if route.strip("/") else ["home"],
                "purpose": f"ArthaDesk route {route}.",
            },
        )
        discovered.append({"route": route, "exists": True, **meta})
    return discovered


def resolve_route_from_query(query: str, symbol: str | None = None) -> dict[str, Any] | None:
    """Map natural-language navigation request to a verified real ArthaDesk route."""
    q = (query or "").lower()
    routes = discover_live_routes()

    if symbol and any(w in q for w in ("open", "take me", "go to", "navigate", "chart", "show", "analyze", "analyse", "detail", "stock", "position", "how is")):
        sym_u = symbol.upper()
        return {
            "route": f"/stock/{sym_u}",
            "label": f"{sym_u} Stock Analysis",
            "purpose": f"Individual Stock Analysis chart, indicators, and Groww holding context for {sym_u}.",
            "exists": True,
        }

    best = None
    best_score = 0
    for r in routes:
        if "[symbol]" in r["route"]:
            continue
        score = 0
        if r["route"].strip("/") and r["route"].strip("/") in q:
            score += 5
        if r["label"].lower() in q:
            score += 5
        for kw in r.get("keywords", []):
            if kw and kw.lower() in q:
                score += 3
        if score > best_score:
            best_score = score
            best = r
    return best if best_score > 0 else None


def _tokenize(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9_]+", (text or "").lower()) if len(w) >= 2]


def _load_knowledge_chunks() -> dict[str, Any]:
    global _KB_CACHE
    if _KB_CACHE is not None:
        return _KB_CACHE

    doc_files = [
        ROOT_DIR / "README.md",
        ROOT_DIR / "KNOWN_LIMITATIONS.md",
        ROOT_DIR / "MODEL_CARD.md",
        ROOT_DIR / "DATA_SOURCE_REGISTER.md",
        ROOT_DIR / "CHANGELOG.md",
        ROOT_DIR / "docs" / "BACKUP_AND_RECOVERY.md",
    ]
    docs_dir = ROOT_DIR / "docs"
    if docs_dir.exists():
        for p in sorted(docs_dir.glob("V072_*.md")):
            doc_files.append(p)
        for p in sorted(docs_dir.glob("V074_*.md")):
            doc_files.append(p)
        v0741_dir = docs_dir / "v0741"
        if v0741_dir.exists():
            for p in sorted(v0741_dir.glob("V0741_*.md")):
                doc_files.append(p)

    chunks: list[dict[str, Any]] = []
    for path in doc_files:
        if not path.exists() or not path.is_file():
            continue
        if path.name.startswith(".env"):
            continue
        rel = path.relative_to(ROOT_DIR).as_posix()
        raw = redact_secrets(path.read_text(encoding="utf-8", errors="ignore"))
        # Split by markdown section headers
        sections = re.split(r"\n(?=#{1,3}\s+)", raw)
        mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).astimezone(IST).isoformat()
        for idx, sec in enumerate(sections):
            clean = sec.strip()
            if len(clean) < 40:
                continue
            title_line = clean.splitlines()[0].lstrip("# ").strip()[:120]
            excerpt = clean[:750]
            tokens = _tokenize(excerpt)
            chunks.append(
                {
                    "id": f"{rel}#{idx}",
                    "source": rel,
                    "title": title_line,
                    "excerpt": excerpt,
                    "tokens": set(tokens),
                    "updated_at_ist": mtime,
                    "kb_version": KB_VERSION,
                }
            )

    # Also index the live route registry as searchable chunks
    for r in discover_live_routes():
        txt = f"Route {r['route']} ({r['label']}): {r['purpose']} Keywords: {', '.join(r.get('keywords', []))}"
        chunks.append(
            {
                "id": f"route_registry:{r['route']}",
                "source": "live_route_registry",
                "title": f"Page: {r['label']} ({r['route']})",
                "excerpt": txt,
                "tokens": set(_tokenize(txt)),
                "updated_at_ist": datetime.now(IST).isoformat(),
                "kb_version": KB_VERSION,
            }
        )

    _KB_CACHE = {
        "kb_version": KB_VERSION,
        "indexed_at_ist": datetime.now(IST).isoformat(),
        "total_chunks": len(chunks),
        "chunks": chunks,
    }
    return _KB_CACHE


def refresh_knowledge_base() -> dict[str, Any]:
    global _KB_CACHE
    _KB_CACHE = None
    kb = _load_knowledge_chunks()
    return {
        "kb_version": kb["kb_version"],
        "indexed_at_ist": kb["indexed_at_ist"],
        "total_chunks": kb["total_chunks"],
        "routes_discovered": len(discover_live_routes()),
    }


def search_knowledge_base(query: str, *, top_k: int = 4) -> list[dict[str, Any]]:
    """Retrieve the top-k relevant internal ArthaDesk documentation & route chunks."""
    kb = _load_knowledge_chunks()
    q_tokens = set(_tokenize(query))
    if not q_tokens:
        return []

    scored: list[tuple[float, dict[str, Any]]] = []
    for ch in kb["chunks"]:
        overlap = len(q_tokens & ch["tokens"])
        if overlap == 0:
            continue
        score = overlap / math.sqrt(max(1, len(ch["tokens"])))
        if "V072_" in ch["source"] or "V074_" in ch["source"] or ch["source"] == "live_route_registry":
            score *= 1.25
        scored.append((score, ch))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [
        {
            "source": ch["source"],
            "title": ch["title"],
            "excerpt": ch["excerpt"],
            "updated_at_ist": ch["updated_at_ist"],
            "kb_version": ch["kb_version"],
            "relevance_score": round(sc, 3),
        }
        for sc, ch in scored[:top_k]
    ]
