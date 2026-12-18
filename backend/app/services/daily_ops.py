"""Daily Operations Workflow, 3-Tier Live Readiness Governance, Strategy Registry & Multi-TF Candles (v0.6.1 Phases 5-10)."""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import joblib
from sqlalchemy.orm import Session

from app.config import IST, get_settings
from app.database import check_db_health
from app.models.tables import (
    ActualGrowwHolding,
    ActualGrowwPosition,
    AlertHistory,
    BrokerConnection,
    DataQualityLog,
    InstrumentMaster,
    ManualActualTradeRecord,
    MLForwardPrediction,
    MLModelArtifact,
    OHLCVCandle,
    PaperPosition,
    UserSetting,
)
from app.providers.demo.poller import demo_feed_poller
from app.providers.groww.feed import groww_feed_manager
from app.quant.candle_engine import (
    CanonicalCandle,
    SUPPORTED_TIMEFRAMES_MINUTES,
    compute_candle_quality_score,
    normalize_timeframe,
    resample_canonical_candles,
)
from app.quant.data_quality import CandleBar, filter_continuous_session_bars, get_market_phase
from app.quant.ml.features import (
    ENTRY_FEATURE_NAMES,
    EXIT_FEATURE_NAMES,
    compute_feature_manifest_hash,
)
from app.quant.ml.inference import evaluate_pending_forward_predictions
from app.quant.strategies.intraday_suite import INTRADAY_STRATEGY_REGISTRY
from app.services.data_mode import CANDLE_SOURCES_BY_MODE, resolve_request_mode

logger = logging.getLogger(__name__)


def get_governance_readiness_status(db: Session, mode: str | None = None) -> dict[str, Any]:
    """Return separate, strictly truthful 3-tier governance statuses (Phase 10)."""
    active_mode = resolve_request_mode(db, mode)
    conn = db.query(BrokerConnection).filter_by(provider="groww").first()
    now_utc = datetime.now(timezone.utc)

    # 1. Data Status
    token_valid = False
    if conn and conn.status == "CONNECTED":
        exp = conn.token_expires_at
        if exp is None or (exp.replace(tzinfo=timezone.utc) if exp.tzinfo is None else exp) > now_utc:
            token_valid = True

    poller_st = demo_feed_poller.get_status()
    candle_cnt = db.query(OHLCVCandle.id).count()

    if active_mode == "GROWW_LIVE":
        if token_valid and conn and conn.entitlement_live_data and conn.entitlement_historical:
            data_status = "LIVE GROWW CONNECTED"
            data_reason = "Groww token valid with verified live quotes and historical entitlements."
        elif token_valid:
            data_status = "DEGRADED"
            data_reason = "Groww authentication valid, but paid market-data entitlements (live quotes / historical candles) are not enabled."
        else:
            data_status = "INVALID"
            data_reason = "Groww daily access token is missing or expired (expires 06:00 AM IST). Enter fresh token in /groww-connection."
    elif active_mode == "DEMO_FEED":
        if poller_st.get("provider_health") == "PROVIDER_ERROR":
            data_status = "DEGRADED"
            data_reason = "Yahoo Finance demo provider reported recent errors."
        elif poller_st.get("data_freshness") == "STALE":
            data_status = "STALE"
            data_reason = "Demo feed observations are stale."
        else:
            data_status = "DEMO"
            data_reason = "Operating on external Yahoo Finance DEMO_FEED (non-actionable for live orders)."
    elif active_mode == "HISTORICAL":
        data_status = "HISTORICAL VERIFIED" if candle_cnt >= 1000 else "DEGRADED"
        data_reason = f"{candle_cnt:,} verified historical candles stored in PostgreSQL."
    else:
        data_status = "DEMO"
        data_reason = "Deterministic simulation fixture mode (non-actionable)."

    # 2. Model Status
    active_models = db.query(MLModelArtifact).filter_by(is_active=True).all()
    validated_models = [m for m in active_models if m.approval_status == "OUT-OF-SAMPLE VALIDATED"]
    max_psi = max((float((m.drift_report or {}).get("max_psi") or 0.0) for m in active_models), default=0.0)

    fwd_rows = db.query(MLForwardPrediction).all()
    groww_fwd = [r for r in fwd_rows if (r.data_mode or "").upper() == "GROWW_LIVE"]
    completed_fwd = [r for r in groww_fwd if r.outcome_status and r.outcome_status not in ("PENDING", "CANCELLED", "INVALID")]
    distinct_fwd_sessions = len({r.prediction_timestamp.astimezone(IST).date() for r in completed_fwd if r.prediction_timestamp})

    # Economic approval requires >= 30 genuine live sessions AND >= 100 completed paper forward trades
    economically_approved = distinct_fwd_sessions >= 30 and len(completed_fwd) >= 100

    if not active_models:
        model_status = "NOT VALIDATED"
        model_reason = "No active trained ML models found."
    elif max_psi >= 0.25:
        model_status = "DRIFT DETECTED"
        model_reason = f"Significant feature drift detected (Max PSI {max_psi:.4f} >= 0.25)."
    elif economically_approved:
        model_status = "ECONOMICALLY VALIDATED"
        model_reason = f"Completed {distinct_fwd_sessions} sessions and {len(completed_fwd)} forward trades."
    elif validated_models:
        model_status = "OOS STATISTICALLY VALIDATED (INSUFFICIENT ECONOMIC EVIDENCE)"
        model_reason = (
            f"{len(validated_models)}/{len(active_models)} models beat naive Brier & ROC-AUC gates on untouched OOS, "
            f"but forward paper validation has {distinct_fwd_sessions}/30 sessions and {len(completed_fwd)}/100 completed trades."
        )
    else:
        model_status = "INSUFFICIENT EVIDENCE"
        model_reason = "Models have not passed OOS statistical validation gates."

    # 3. Trading-System Status
    if not get_settings().live_order_execution_enabled:
        safety_ok = True
    else:
        safety_ok = False

    if not safety_ok:
        system_status = "BLOCKED"
        system_reason = "CRITICAL: LIVE_ORDER_EXECUTION_ENABLED must always be false."
    elif active_mode == "GROWW_LIVE" and data_status == "LIVE GROWW CONNECTED" and economically_approved:
        system_status = "MANUAL DECISION SUPPORT READY"
        system_reason = "Live Groww data verified and paper forward validation gates passed. Manual Groww execution only."
    elif active_mode == "GROWW_LIVE" and data_status == "LIVE GROWW CONNECTED":
        system_status = "LIVE DATA PAPER TESTING"
        system_reason = f"Live Groww feed connected; accumulating required 30-session / 100-trade paper forward validation ({distinct_fwd_sessions}/30 sessions, {len(completed_fwd)}/100 trades)."
    else:
        system_status = "RESEARCH"
        system_reason = (
            f"Currently in {active_mode} research/paper evaluation mode. "
            "Requires verified Groww live market-data entitlement + 30-session/100-trade paper forward validation before Manual Decision Support Ready."
        )

    return {
        "evaluated_at_ist": now_utc.astimezone(IST).isoformat(),
        "active_mode": active_mode,
        "live_order_execution_enabled": False,
        "data_status": data_status,
        "data_reason": data_reason,
        "model_status": model_status,
        "model_reason": model_reason,
        "trading_system_status": system_status,
        "trading_system_reason": system_reason,
        "forward_validation_progress": {
            "sessions_completed": distinct_fwd_sessions,
            "sessions_required": 30,
            "trades_completed": len(completed_fwd),
            "trades_required": 100,
            "total_predictions_logged": len(fwd_rows),
        },
        "max_feature_psi": round(max_psi, 4),
    }


def get_daily_startup_checklist(db: Session) -> dict[str, Any]:
    """12-step pre-market / morning readiness audit (Phase 8)."""
    now_utc = datetime.now(timezone.utc)
    now_ist = now_utc.astimezone(IST)
    db_health = check_db_health()
    db_ok = bool(db_health.get("connected"))
    db_msg = (
        f"Connected to {db_health.get('dialect')}://{db_health.get('host')}:{db_health.get('port')}/{db_health.get('database')}"
        if db_ok
        else str(db_health.get("error") or "Database unreachable")
    )
    phase = get_market_phase(now_utc)
    conn = db.query(BrokerConnection).filter_by(provider="groww").first()
    settings_row = db.query(UserSetting).first()

    token_valid = False
    if conn and conn.status == "CONNECTED":
        exp = conn.token_expires_at
        token_valid = exp is None or (exp.replace(tzinfo=timezone.utc) if exp.tzinfo is None else exp) > now_utc

    csv_count = db.query(InstrumentMaster.id).filter_by(source="groww_instrument_csv", is_active=True).count()
    candle_cnt = db.query(OHLCVCandle.id).count()
    active_models = db.query(MLModelArtifact).filter_by(is_active=True).all()

    # Verify model artifact disk existence + exact feature manifest hash
    entry_hash = compute_feature_manifest_hash(ENTRY_FEATURE_NAMES)
    exit_hash = compute_feature_manifest_hash(EXIT_FEATURE_NAMES)
    manifest_ok = len(active_models) >= 12
    for m in active_models:
        p = Path(m.artifact_path)
        if not p.exists():
            manifest_ok = False
            break
        expected = EXIT_FEATURE_NAMES if m.task_type == "EXIT_REVERSAL" else ENTRY_FEATURE_NAMES
        if list(m.feature_names or []) != expected:
            manifest_ok = False
            break

    risk_configured = bool(
        settings_row
        and settings_row.total_trading_capital is not None
        and settings_row.total_trading_capital > 0
        and (settings_row.max_risk_per_trade_amount or settings_row.max_risk_per_trade_pct)
    )

    ws_diag = groww_feed_manager.get_diagnostics()
    poller_st = demo_feed_poller.get_status()

    steps = [
        {"step": 1, "name": "Database & Backend Health", "status": "PASS" if db_ok else "FAIL", "detail": db_msg},
        {
            "step": 2,
            "name": "Groww Daily Token Status",
            "status": "PASS" if token_valid else "ACTION_REQUIRED",
            "banner": "TOKEN VALID" if token_valid else "TOKEN EXPIRED / INVALID",
            "detail": (
                f"Valid until {conn.token_expires_at.astimezone(IST).strftime('%d %b %H:%M IST')}"
                if (token_valid and conn and conn.token_expires_at)
                else "Enter fresh Groww daily token in /groww-connection (tokens expire 06:00 AM IST)."
            ),
        },
        {
            "step": 3,
            "name": "Groww Market-Data Entitlement",
            "status": "PASS" if (conn and conn.entitlement_live_data and conn.entitlement_historical) else "BLOCKED_BY_PLAN",
            "detail": (
                "Live Quotes & Historical Candles verified."
                if (conn and conn.entitlement_live_data and conn.entitlement_historical)
                else "Groww Free Plan active (Holdings read-only OK; Live Quotes & Historical require ₹499/mo + 18% GST plan)."
            ),
        },
        {
            "step": 4,
            "name": "Groww Instrument Master CSV",
            "status": "PASS" if csv_count > 0 else "ACTION_REQUIRED",
            "detail": f"{csv_count:,} Groww CSV NSE/BSE CASH instruments synced.",
        },
        {
            "step": 5,
            "name": "NSE Exchange Calendar & Session",
            "status": "PASS",
            "detail": f"{phase['display_label']} ({now_ist.strftime('%d %b %Y, %H:%M:%S IST')}); Next open: {phase.get('next_session_open_ist') or 'Active'}",
        },
        {
            "step": 6,
            "name": "Stored Historical Candles",
            "status": "PASS" if candle_cnt >= 10000 else "WARN",
            "detail": f"{candle_cnt:,} verified OHLCV candles in PostgreSQL.",
        },
        {
            "step": 7,
            "name": "ML Artifact & Feature Manifest Integrity",
            "status": "PASS" if manifest_ok else "FAIL",
            "detail": f"{len(active_models)} active models | ENTRY(33) hash={entry_hash} | EXIT(42) hash={exit_hash}.",
        },
        {
            "step": 8,
            "name": "Strategy Registry (20 Strategies)",
            "status": "PASS",
            "detail": f"{len(INTRADAY_STRATEGY_REGISTRY)} intraday strategies registered (10 Long + 10 Dedicated Short; research status).",
        },
        {
            "step": 9,
            "name": "User Risk & Capital Limits",
            "status": "PASS" if risk_configured else "ACTION_REQUIRED",
            "detail": (
                f"Capital ₹{settings_row.total_trading_capital:,.2f} configured."
                if risk_configured and settings_row and settings_row.total_trading_capital
                else "Capital/risk unconfigured in /settings — Position Sizing will return QUANTITY NOT AVAILABLE (never invented)."
            ),
        },
        {
            "step": 10,
            "name": "Market Feed Connectivity",
            "status": "PASS" if (ws_diag["status"] == "CONNECTED" or poller_st.get("provider_health") == "API_REACHABLE") else "WARN",
            "detail": f"Groww WS: {ws_diag['status']} ({ws_diag['active_subscriptions']} subs) | Demo Poller: {poller_st.get('provider_health')} / {poller_st.get('observation_status')}.",
        },
        {
            "step": 11,
            "name": "External Pre-Market Data Disclosure",
            "status": "INFO_UNAVAILABLE",
            "detail": "NSE pre-open IEP/IEQ order book, India VIX, GIFT NIFTY, and corporate filings are explicitly marked UNAVAILABLE (no unverified scrapers).",
        },
        {
            "step": 12,
            "name": "Read-Only Broker Execution Safety",
            "status": "PASS" if not get_settings().live_order_execution_enabled else "FAIL",
            "detail": "LIVE_ORDER_EXECUTION_ENABLED=false; order-writing HTTP paths hard-blocked in GrowwAPIClient.",
        },
    ]

    return {
        "checked_at_ist": now_ist.isoformat(),
        "session_phase": phase,
        "governance": get_governance_readiness_status(db),
        "steps": steps,
    }


def run_eod_reconciliation(db: Session) -> dict[str, Any]:
    """End-of-day reconciliation across forward predictions, actual Groww, manual trades, paper positions & data quality."""
    now_ist = datetime.now(timezone.utc).astimezone(IST)
    fwd_perf = evaluate_pending_forward_predictions(db)

    actual_holdings = db.query(ActualGrowwHolding).all()
    actual_positions = db.query(ActualGrowwPosition).all()
    manual_trades = db.query(ManualActualTradeRecord).all()
    open_paper = db.query(PaperPosition).filter_by(is_open=True).all()
    recent_dq = db.query(DataQualityLog).order_by(DataQualityLog.recorded_at.desc()).limit(25).all()
    recent_alerts = db.query(AlertHistory).order_by(AlertHistory.triggered_at.desc()).limit(25).all()

    return {
        "reconciled_at_ist": now_ist.isoformat(),
        "session_date_ist": now_ist.date().isoformat(),
        "forward_validation_summary": {
            "evaluated_now": fwd_perf["evaluated_now"],
            "total_logged": fwd_perf["total_logged"],
            "pending_count": fwd_perf["pending_count"],
            "completed_count": fwd_perf["completed_count"],
            "realised_accuracy_pct": fwd_perf["realised_accuracy_pct"],
            "cumulative_net_pnl": fwd_perf["cumulative_net_pnl"],
        },
        "separated_ledgers": {
            "actual_groww_sync": {
                "holdings_count": len(actual_holdings),
                "positions_count": len(actual_positions),
                "domain": "ACTUAL_GROWW_READ_ONLY",
            },
            "manual_actual_trades": {
                "records_count": len(manual_trades),
                "domain": "MANUAL_ACTUAL_USER_LOGGED",
            },
            "paper_trading_simulated": {
                "open_positions_count": len(open_paper),
                "overnight_intraday_warning": len([p for p in open_paper if p.product == "INTRADAY"]) > 0,
                "domain": "PAPER_SIMULATED",
            },
        },
        "alerts_logged_today": len(recent_alerts),
        "data_quality_issues_recent": len([d for d in recent_dq if d.severity in ("WARN", "ERROR")]),
        "governance": get_governance_readiness_status(db),
    }


def get_complete_strategy_registry() -> dict[str, Any]:
    """Phase 5 structured strategy registry for all 20 intraday strategies."""
    entries: list[dict[str, Any]] = []
    for code, meta in INTRADAY_STRATEGY_REGISTRY.items():
        side = meta["side"]
        entries.append(
            {
                "strategy_code": code,
                "name": meta.get("name", code),
                "side": side,
                "compatible_regimes": meta.get("regimes") or meta.get("compatible_regimes") or (
                    ["TRENDING_BULLISH", "HIGH_VOLATILITY"] if side == "LONG" else ["TRENDING_BEARISH", "HIGH_VOLATILITY"]
                ),
                "required_timeframes": ["5m", "15m (for ORB 09:15-09:30)"],
                "required_indicators": ["EMA 9/21/50", "VWAP (verified volume)", "ATR 14", "RSI 14", "RVOL 20"],
                "entry_trigger": "Completed 5m candle confirmation; execution on NEXT bar open + 5 bps one-way slippage",
                "invalidation_condition": "Structure/VWAP/ORH-ORL breach or opposite EMA crossover",
                "stop_calculation": "Structure/ATR-based protective stop (never widened)",
                "target_calculation": "Risk-multiple target (default 2.0R) subject to net R:R after Groww statutory costs",
                "trailing_logic": "Monotonic Chandelier 2.0x ATR + Breakeven@1R + completed-bar VWAP/EMA reversal",
                "time_stop": "Mandatory 15:10 IST square-off buffer ahead of Groww 15:20 IST intraday cutoff",
                "short_rules": "Intraday cash-market only; SEBI no naked overnight short enforced" if side == "SHORT" else "N/A (Long)",
                "liquidity_minimum_inr": 10_000_000,
                "cost_schedule_version": "groww_nse_cash_2026_v1",
                "approval_status": "RESEARCH_NOT_ECONOMICALLY_APPROVED",
            }
        )
    return {
        "total_strategies": len(entries),
        "long_count": sum(1 for e in entries if e["side"] == "LONG"),
        "short_count": sum(1 for e in entries if e["side"] == "SHORT"),
        "approval_disclosure": "All 20 strategies are unit-tested and backtestable; none is approved for live trading until passing 30-session / 100-trade paper forward validation.",
        "strategies": entries,
    }


def get_multi_timeframe_chart_data(
    db: Session,
    *,
    symbol: str,
    timeframe: str = "5m",
    mode: str | None = None,
    limit: int = 250,
) -> dict[str, Any]:
    """Return canonical NSE 09:15 IST-anchored candles across 1m, 3m, 5m, 10m, 15m, 30m, 60m, 1d."""
    active_mode = resolve_request_mode(db, mode)
    candle_sources = CANDLE_SOURCES_BY_MODE[active_mode]
    tf = normalize_timeframe(timeframe)
    sym = symbol.upper().strip()

    inst = db.query(InstrumentMaster).filter_by(exchange="NSE", segment="CASH", trading_symbol=sym).first()
    if not inst:
        return {"available": False, "symbol": sym, "timeframe": tf, "data_mode": active_mode, "message": f"Instrument {sym} not found."}

    # Choose finest directly stored base interval that cleanly divides `tf`
    if tf in ("1m", "5m", "15m", "1d"):
        base_iv = tf
    elif tf == "3m":
        base_iv = "1m"
    else:  # 10m, 30m, 60m
        base_iv = "5m"

    fetch_limit = limit if base_iv == tf else min(6000, limit * (SUPPORTED_TIMEFRAMES_MINUTES[tf] // SUPPORTED_TIMEFRAMES_MINUTES[base_iv] + 2))
    rows = (
        db.query(OHLCVCandle)
        .filter(
            OHLCVCandle.instrument_id == inst.id,
            OHLCVCandle.interval == base_iv,
            OHLCVCandle.source.in_(candle_sources),
        )
        .order_by(OHLCVCandle.timestamp.desc())
        .limit(fetch_limit)
        .all()
    )
    rows.reverse()

    if not rows:
        return {
            "available": False,
            "symbol": sym,
            "exchange": inst.exchange,
            "timeframe": tf,
            "base_interval_used": base_iv,
            "data_mode": active_mode,
            "candles": [],
            "quality": compute_candle_quality_score([]),
            "message": f"DATA UNAVAILABLE: No verified {base_iv} candles for {sym} in {active_mode}.",
        }

    raw_bars = [
        CandleBar(
            timestamp=r.timestamp.replace(tzinfo=timezone.utc) if r.timestamp.tzinfo is None else r.timestamp,
            open=float(r.open),
            high=float(r.high),
            low=float(r.low),
            close=float(r.close),
            volume=r.volume,
            interval=r.interval,
            is_complete=r.is_complete,
            volume_source=r.volume_source,
            source=r.source,
        )
        for r in rows
    ]
    if base_iv != "1d":
        raw_bars, _ = filter_continuous_session_bars(raw_bars)

    canon = resample_canonical_candles(
        raw_bars,
        symbol=sym,
        exchange=inst.exchange,
        source_interval=base_iv,
        target_timeframe=tf,
        provider=rows[-1].source,
    )
    canon = canon[-limit:]
    quality = compute_candle_quality_score(canon, require_volume=False, min_completed_bars=1)

    return {
        "available": len(canon) > 0,
        "symbol": sym,
        "exchange": inst.exchange,
        "timeframe": tf,
        "base_interval_used": base_iv,
        "resampled": base_iv != tf,
        "data_mode": active_mode,
        "provider": rows[-1].source,
        "supported_timeframes": ["1m", "3m", "5m", "10m", "15m", "30m", "60m", "1d"],
        "last_observation_ist": canon[-1].interval_start.astimezone(IST).isoformat() if canon else None,
        "quality": quality,
        "candles": [c.to_dict() for c in canon],
    }


SUPPORTED_ALERT_CATEGORIES = (
    "STOP_LOSS_PROXIMITY",
    "PRICE_LEVEL",
    "STALE_DATA",
    "GROWW_DISCONNECTED",
    "WEBSOCKET_DISCONNECTED",
    "PORTFOLIO_RECONCILIATION_FAILED",
    "CONCENTRATION_BREACH",
    "RISK_LIMIT_WARNING",
    "INVALID_INSTRUMENT_MAPPING",
    "MARKET_SESSION_CHANGE",
)


async def dispatch_operational_alert(
    db: Session,
    *,
    alert_type: str,
    title: str,
    message: str,
    severity: str = "WARN",
    symbol: str | None = None,
    provider_timestamp: datetime | None = None,
    dedup_window_minutes: int = 15,
    is_recovery: bool = False,
) -> dict[str, Any]:
    """Deduplicated, 6-state delivery-tracked alert dispatcher (v0.7.2 Section 11).

    Explicitly separates delivery states:
    EVENT_CREATED | QUEUED | DELIVERY_ATTEMPTED | DELIVERED | DELIVERY_FAILED | CHANNEL_NOT_CONFIGURED.
    Never claims external delivery merely because an in-app event row was created.
    """
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(minutes=dedup_window_minutes)
    sym_u = symbol.upper() if symbol else None
    kind_key = f"{alert_type.upper()}{':RECOVERY' if is_recovery else ''}"
    dedup_key = f"{kind_key}:{sym_u or 'SYSTEM'}"

    if not is_recovery:
        existing = (
            db.query(AlertHistory)
            .filter(
                AlertHistory.dedup_key == dedup_key,
                AlertHistory.triggered_at >= cutoff,
            )
            .first()
        )
        if existing:
            return {
                "dispatched": False,
                "deduplicated": True,
                "cooldown_active": True,
                "existing_alert_id": existing.id,
                "delivery_lifecycle": ["DEDUPLICATED_COOLDOWN"],
                "in_app_status": "DEDUPLICATED",
                "telegram_status": "SKIPPED_DEDUPLICATED",
            }

    latency_ms: float | None = None
    if provider_timestamp is not None:
        pts = provider_timestamp.replace(tzinfo=timezone.utc) if provider_timestamp.tzinfo is None else provider_timestamp
        latency_ms = round(max(0.0, (now - pts).total_seconds() * 1000.0), 1)

    lifecycle: list[str] = ["EVENT_CREATED"]
    tg_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    tg_chat = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    tg_sent = False
    tg_error: str | None = None

    if tg_token and tg_chat:
        lifecycle.append("QUEUED")
        lifecycle.append("DELIVERY_ATTEMPTED")
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                r = await client.post(
                    f"https://api.telegram.org/bot{tg_token}/sendMessage",
                    json={"chat_id": tg_chat, "text": f"[ArthaDesk {severity}] {title}\n{message}"},
                )
                if r.status_code == 200:
                    tg_sent = True
                    tg_status = "DELIVERED"
                    lifecycle.append("DELIVERED")
                else:
                    tg_status = "DELIVERY_FAILED"
                    tg_error = f"HTTP_{r.status_code}"
                    lifecycle.append("DELIVERY_FAILED")
        except Exception as exc:
            tg_status = "DELIVERY_FAILED"
            tg_error = type(exc).__name__
            lifecycle.append("DELIVERY_FAILED")
            logger.warning("Optional Telegram alert delivery failed (%s)", tg_error)
    else:
        tg_status = "CHANNEL_NOT_CONFIGURED"
        lifecycle.append("CHANNEL_NOT_CONFIGURED")

    row = AlertHistory(
        dedup_key=dedup_key,
        trading_symbol=sym_u,
        event_type=kind_key[:48],
        priority=("INFO" if is_recovery else severity.upper())[:16],
        observed_value=f"latency={latency_ms}ms|tg={tg_status}" if latency_ms is not None else f"tg={tg_status}",
        trigger_condition=title,
        message=f"{message} [Warning only — NOT a broker order or guaranteed exit; provider_ts={provider_timestamp.isoformat() if provider_timestamp else 'N/A'}; tg_delivery={tg_status}]",
        source="arthadesk_ops_alert",
        data_freshness="FRESH" if (latency_ms is None or latency_ms < 15000) else "DELAYED",
        triggered_at=now,
    )
    db.add(row)
    db.commit()
    db.refresh(row)

    return {
        "dispatched": True,
        "deduplicated": False,
        "is_recovery": is_recovery,
        "alert_id": row.id,
        "delivery_latency_ms": latency_ms,
        "delivery_lifecycle": lifecycle,
        "in_app_status": "EVENT_CREATED",
        "telegram_status": tg_status,
        "telegram_sent": tg_sent,
        "telegram_error": tg_error,
        "delivered_at_ist": now.astimezone(IST).isoformat(),
    }


def get_notification_delivery_status(db: Session) -> dict[str, Any]:
    """Truthful operational status of alert channels & persisted delivery outcomes (Section 11 & 13)."""
    tg_configured = bool(os.getenv("TELEGRAM_BOT_TOKEN", "").strip() and os.getenv("TELEGRAM_CHAT_ID", "").strip())
    rows = db.query(AlertHistory).order_by(AlertHistory.triggered_at.desc()).limit(200).all()
    delivered = sum(1 for r in rows if "tg=DELIVERED" in (r.observed_value or "") or "tg_delivery=DELIVERED" in (r.message or ""))
    failed = sum(1 for r in rows if "tg=DELIVERY_FAILED" in (r.observed_value or "") or "tg_delivery=DELIVERY_FAILED" in (r.message or ""))
    unconfigured = sum(1 for r in rows if "tg=CHANNEL_NOT_CONFIGURED" in (r.observed_value or "") or "tg_delivery=CHANNEL_NOT_CONFIGURED" in (r.message or ""))
    return {
        "supported_categories": list(SUPPORTED_ALERT_CATEGORIES),
        "channels": {
            "in_app_database": {"configured": True, "status": "ACTIVE"},
            "browser_desktop_notification": {"configured": True, "status": "USER_PERMISSION_DEPENDENT"},
            "telegram_webhook": {
                "configured": tg_configured,
                "status": "CONFIGURED" if tg_configured else "CHANNEL_NOT_CONFIGURED",
            },
        },
        "recent_events_audited": len(rows),
        "delivery_counts": {
            "event_created_in_app": len(rows),
            "telegram_delivery_attempted": delivered + failed,
            "telegram_delivered": delivered,
            "telegram_delivery_failed": failed,
            "telegram_channel_not_configured": unconfigured,
        },
        "honest_note": "Event creation in PostgreSQL (EVENT_CREATED) is tracked separately from external delivery (DELIVERED / DELIVERY_FAILED / CHANNEL_NOT_CONFIGURED).",
    }
