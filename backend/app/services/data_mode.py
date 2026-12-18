"""Central data-mode management & strict source isolation across GROWW_LIVE, DEMO_FEED, HISTORICAL, SIMULATION.

Guarantees:
1. Actual Groww data is NEVER overwritten or mixed with Demo or Simulation data.
2. Delayed Demo data NEVER masquerades as LIVE and NEVER produces live actionable trade recommendations.
3. Every observation and strategy result exposes explicit provenance, delay, and freshness metadata.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.models.tables import UserSetting
from app.quant.costs import CostSchedule

VALID_DATA_MODES = ("GROWW_LIVE", "DEMO_FEED", "HISTORICAL", "SIMULATION")

MODE_SPECS: dict[str, dict[str, Any]] = {
    "GROWW_LIVE": {
        "mode": "GROWW_LIVE",
        "label": "GROWW LIVE",
        "provider_name": "Groww Official Trading API",
        "data_classification": "LIVE",
        "badge": "LIVE",
        "is_delayed": False,
        "delay_minutes": 0,
        "delay_disclosure": "Official Groww Trading API · Exclusive Live Source (Read-Only · LIVE_ORDER_EXECUTION_ENABLED=false).",
        "live_actionable": True,
    },
    "DEMO_FEED": {
        "mode": "DEMO_FEED",
        "label": "DEMO FEED",
        "provider_name": "Yahoo Finance (NSE/BSE Demo Feed)",
        "data_classification": "DEMO",
        "badge": "DEMO",
        "is_delayed": None,
        "delay_minutes": None,
        "exchange_delay_policy": {
            "NSE": "Yahoo SLN2310 lists NSE (.NS) as Real-time (ICE Data Services); HTTP-polled (not tick-by-tick); timeliness verified per response timestamp during open hours, UNKNOWN off-hours.",
            "BSE": "Yahoo SLN2310 documents BSE (.BO) as 15 minutes delayed (ICE Data Services).",
        },
        "delay_disclosure": (
            "External DEMO HTTP-polled feed via Yahoo Finance Chart API v8 (SLN2310: BSE .BO 15m delayed; NSE .NS listed real-time via ICE Data Services, "
            "not tick-by-tick WebSocket, per-symbol timeliness verified as LIVE / DELAYED / UNKNOWN). Personal evaluation only; live actionable recommendations blocked."
        ),
        "live_actionable": False,
    },
    "HISTORICAL": {
        "mode": "HISTORICAL",
        "label": "HISTORICAL",
        "provider_name": "PostgreSQL Archived Historical Datasets",
        "data_classification": "HISTORICAL",
        "badge": "HISTORICAL",
        "is_delayed": True,
        "delay_minutes": None,
        "delay_disclosure": "Stored historical OHLCV observations (Groww historical range and/or Yahoo Finance historical candles) for replay, study, and backtesting only.",
        "live_actionable": False,
    },
    "SIMULATION": {
        "mode": "SIMULATION",
        "label": "SIMULATION",
        "provider_name": "Deterministic Simulation Fixtures",
        "data_classification": "SIMULATED",
        "badge": "SIMULATED",
        "is_delayed": False,
        "delay_minutes": None,
        "delay_disclosure": "Deterministic synthetic fixtures and manually supplied test prices for offline verification of strategies, indicators, and paper trading. Not real market observations.",
        "live_actionable": False,
    },
}

# Exact database `source` prefixes per mode to enforce strict isolation
OBSERVATION_SOURCES_BY_MODE: dict[str, tuple[str, ...]] = {
    "GROWW_LIVE": ("groww_rest_quote", "groww_ws_ltp", "groww_rest_ltp"),
    "DEMO_FEED": ("yahoo_finance_demo_quote",),
    "HISTORICAL": ("yahoo_finance_demo_quote", "groww_rest_quote"),
    "SIMULATION": ("simulation_fixture",),
}

CANDLE_SOURCES_BY_MODE: dict[str, tuple[str, ...]] = {
    "GROWW_LIVE": ("groww_historical_candles", "groww_historical_range", "groww_rest_quote", "groww_live_canonical"),
    "DEMO_FEED": ("yahoo_finance_demo_candle",),
    "HISTORICAL": ("groww_historical_candles", "groww_historical_range", "yahoo_finance_demo_candle"),
    "SIMULATION": ("simulation_fixture",),
}

INDEX_SOURCES_BY_MODE: dict[str, tuple[str, ...]] = {
    "GROWW_LIVE": ("groww_rest_quote", "groww_ws_ltp"),
    "DEMO_FEED": ("yahoo_finance_demo_quote",),
    "HISTORICAL": ("yahoo_finance_demo_quote", "groww_rest_quote"),
    "SIMULATION": ("simulation_fixture",),
}


def normalize_data_mode(mode: str | None, fallback: str = "GROWW_LIVE") -> str:
    if not mode:
        return fallback
    cleaned = mode.strip().upper().replace(" ", "_").replace("-", "_")
    if cleaned in VALID_DATA_MODES:
        return cleaned
    aliases = {
        "GROWW": "GROWW_LIVE",
        "LIVE": "GROWW_LIVE",
        "DEMO": "DEMO_FEED",
        "YAHOO": "DEMO_FEED",
        "DELAYED": "DEMO_FEED",
        "HIST": "HISTORICAL",
        "SIM": "SIMULATION",
        "SIMULATED": "SIMULATION",
    }
    return aliases.get(cleaned, fallback)


def get_active_data_mode(db: Session) -> str:
    row = db.query(UserSetting).first()
    if not row or not isinstance(row.cost_config, dict):
        return "GROWW_LIVE"
    return normalize_data_mode(row.cost_config.get("active_data_mode"), fallback="GROWW_LIVE")


def set_active_data_mode(db: Session, mode: str) -> dict[str, Any]:
    normalized = normalize_data_mode(mode, fallback="")
    if normalized not in VALID_DATA_MODES:
        raise ValueError(f"Unsupported data mode '{mode}'. Choose one of {VALID_DATA_MODES}.")
    row = db.query(UserSetting).first()
    if not row:
        row = UserSetting(cost_config=CostSchedule().to_dict())
        db.add(row)
        db.flush()
    cfg = dict(row.cost_config or CostSchedule().to_dict())
    cfg["active_data_mode"] = normalized
    cfg["active_data_mode_updated_at"] = datetime.now(timezone.utc).isoformat()
    row.cost_config = cfg
    db.commit()
    return get_mode_info(normalized)


def resolve_request_mode(db: Session, requested_mode: Any = None) -> str:
    if isinstance(requested_mode, str) and requested_mode.strip():
        return normalize_data_mode(requested_mode, fallback=get_active_data_mode(db))
    return get_active_data_mode(db)


def get_mode_info(mode: str) -> dict[str, Any]:
    norm = normalize_data_mode(mode)
    return dict(MODE_SPECS[norm])


def compute_freshness_status(
    provider_timestamp: datetime | None,
    mode: str,
    market_is_open: bool,
    now: datetime | None = None,
) -> str:
    """Explicit freshness classification so stale data is never mistaken for current."""
    if mode == "SIMULATION":
        return "SIMULATED_FIXTURE"
    if provider_timestamp is None:
        return "UNAVAILABLE"
    ref = now or datetime.now(timezone.utc)
    ts = provider_timestamp.replace(tzinfo=timezone.utc) if provider_timestamp.tzinfo is None else provider_timestamp.astimezone(timezone.utc)
    age_seconds = max(0.0, (ref - ts).total_seconds())

    if mode == "GROWW_LIVE":
        if market_is_open:
            return "FRESH_LIVE" if age_seconds <= 60 else ("DELAYED" if age_seconds <= 900 else "STALE")
        return "LAST_SESSION_CLOSE" if age_seconds <= 4 * 86400 else "STALE"

    if mode == "DEMO_FEED":
        if market_is_open:
            if age_seconds <= 180:
                return "FRESH_POLLED"
            if age_seconds <= 1800:
                return "DELAYED"
            return "STALE"
        return "LAST_SESSION_CLOSE" if age_seconds <= 4 * 86400 else "STALE"

    # HISTORICAL
    return "HISTORICAL_ARCHIVE"


def apply_signal_mode_safety(
    strategy_dict: dict[str, Any],
    mode: str,
    quality_passed: bool = True,
) -> dict[str, Any]:
    """Enforce Section 2.5 & Section 6 signal safety.

    Delayed DEMO_FEED, HISTORICAL, and SIMULATION data must NEVER produce actionable live trade signals.
    Preserves the deterministic rule evaluation clearly labelled for evaluation/simulation while
    blocking live actionable recommendations with WAIT / NO TRADE and an explicit reason.
    """
    out = dict(strategy_dict)
    info = get_mode_info(mode)
    raw_state = out.get("state", "NO TRADE")

    out["data_mode"] = info["mode"]
    out["data_classification"] = info["data_classification"]
    out["evaluated_rule_state"] = raw_state

    if info["mode"] == "GROWW_LIVE" and quality_passed:
        out["live_actionable"] = raw_state == "CONFIRMED BY RULES"
        out["live_action_status"] = raw_state
        out["live_block_reason"] = None
        out["signal_badge"] = "LIVE"
        return out

    if info["mode"] == "GROWW_LIVE" and not quality_passed:
        out["live_actionable"] = False
        out["live_action_status"] = "WAIT / NO TRADE"
        out["live_block_reason"] = "Data quality gate failed (stale, incomplete, or missing volume)."
        out["signal_badge"] = "UNAVAILABLE"
        return out

    # Non-live modes (DEMO_FEED / HISTORICAL / SIMULATION): strictly block live actionable signals
    out["live_actionable"] = False
    out["live_action_status"] = "WAIT / NO TRADE"
    if info["mode"] == "DEMO_FEED":
        out["signal_badge"] = "DEMO DATA"
        out["live_block_reason"] = (
            "DEMO DATA (~15m delayed Yahoo Finance feed): live actionable trading recommendations are blocked. "
            "Technical rule evaluation is shown strictly for demo evaluation and paper simulation."
        )
        out["status_banner"] = (
            f"DEMO DATA (DELAYED ~15m) — Live Action: WAIT / NO TRADE · Rule Evaluation: {raw_state}"
        )
    elif info["mode"] == "HISTORICAL":
        out["signal_badge"] = "HISTORICAL"
        out["live_block_reason"] = (
            "HISTORICAL DATA: live actionable trading recommendations are blocked. Permitted for study, replay, and backtesting only."
        )
        out["status_banner"] = f"HISTORICAL STUDY — Live Action: WAIT / NO TRADE · Rule Evaluation: {raw_state}"
    else:
        out["signal_badge"] = "SIMULATED"
        out["live_block_reason"] = (
            "SIMULATED FIXTURE: synthetic test data — live actionable trading recommendations are blocked."
        )
        out["status_banner"] = f"SIMULATED FIXTURE — Live Action: WAIT / NO TRADE · Rule Evaluation: {raw_state}"

    return out
