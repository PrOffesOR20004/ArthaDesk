"""Watchlists, Deduplicated Alerts Centre, Trade Journal, and Domain-Separated Performance Analytics (Spec §§37–40)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.models.tables import (
    AlertHistory,
    AlertRule,
    BacktestResult,
    PaperTrade,
    StrategyDefinition,
    StrategyVersion,
    TradeJournalEntry,
    Watchlist,
    WatchlistStock,
)

DEFAULT_WATCHLISTS: list[tuple[str, str, list[str]]] = [
    ("Intraday Candidates", "intraday", ["RELIANCE", "HDFCBANK", "ICICIBANK", "SBIN", "TCS", "INFY"]),
    ("ORB Breakouts", "orb", []),
    ("ORB Breakdowns", "orb", []),
    ("Banking", "sector", ["HDFCBANK", "ICICIBANK", "SBIN", "KOTAKBANK", "AXISBANK"]),
    ("IT", "sector", ["TCS", "INFY", "HCLTECH", "WIPRO", "TECHM"]),
    ("Pharma", "sector", ["SUNPHARMA", "DRREDDY", "CIPLA", "APOLLOHOSP"]),
    ("My Investments", "portfolio", []),
    ("Stocks Under Observation", "custom", ["LT", "MARUTI", "TATAMOTORS", "BHARTIARTL"]),
]

DEFAULT_STRATEGIES: list[tuple[str, str, str, str, str, str, dict[str, Any]]] = [
    (
        "orb_breakout_v1",
        "15-Minute Opening Range Breakout / Breakdown",
        "initial_5",
        "intraday",
        "5m",
        "Completed 15-minute OR (09:15–09:30 IST) + completed 5m close beyond ORH/ORL + verified relative volume.",
        {"or_minutes": 15, "rvol_threshold": 1.5, "rr_preference": 2.0, "max_extension_pct": 1.2},
    ),
    (
        "orb_retest_v1",
        "15-Minute ORB Breakout + Retest Confirmation",
        "initial_5",
        "intraday",
        "5m",
        "Breakout above ORH / below ORL, revisit of tolerance zone, and completed confirmation candle with volume.",
        {"or_minutes": 15, "tolerance_pct": 0.25, "rvol_threshold": 1.2, "max_wait_bars": 12},
    ),
    (
        "vwap_pullback_v1",
        "VWAP Pullback Continuation",
        "initial_5",
        "intraday",
        "5m",
        "EMA 9/21 trend alignment with pullback to session VWAP and directional rejection candle.",
        {"proximity_pct": 0.35, "rr_preference": 2.0},
    ),
    (
        "ema_trend_v1",
        "EMA 9/21 Trend Alignment & Crossover",
        "initial_5",
        "intraday",
        "5m",
        "Completed 5m EMA 9/21 directional stack/crossover filtered by RSI momentum.",
        {"fast_ema": 9, "slow_ema": 21, "rr_preference": 2.0},
    ),
    (
        "volume_breakout_v1",
        "Relative-Volume Range Breakout",
        "initial_5",
        "intraday",
        "5m",
        "Completed 5m range breakout backed by >= 2.0x verified relative volume expansion.",
        {"lookback_bars": 12, "rvol_threshold": 2.0, "rr_preference": 2.0},
    ),
    (
        "short_term_delivery_2d_v1",
        "Short-Term Delivery Momentum (Same Day to 2 Trading Days)",
        "short_term",
        "short_term_2d",
        "1d",
        "Separate delivery LONG-only breakout module (no overnight shorts); includes overnight & earnings risk disclosure.",
        {"min_daily_rvol": 1.25, "max_holding_days": 2},
    ),
]


def seed_initial_workspace_data(db: Session) -> None:
    """Seed system watchlists and initial strategy definitions idempotently."""
    for name, cat, symbols in DEFAULT_WATCHLISTS:
        wl = db.query(Watchlist).filter_by(name=name).first()
        if not wl:
            wl = Watchlist(name=name, category=cat, is_system=True, is_pinned=(name in ("Intraday Candidates", "ORB Breakouts")))
            db.add(wl)
            db.flush()
            for sym in symbols:
                db.add(WatchlistStock(watchlist_id=wl.id, trading_symbol=sym, exchange="NSE"))

    for code, name, stage, horizon, tf, desc, params in DEFAULT_STRATEGIES:
        sd = db.query(StrategyDefinition).filter_by(code=code).first()
        if not sd:
            sd = StrategyDefinition(
                code=code, name=name, stage=stage, horizon=horizon, timeframe=tf, description=desc, is_enabled=True
            )
            db.add(sd)
            db.flush()
            db.add(StrategyVersion(strategy_id=sd.id, version="1.0.0", default_params=params, is_active=True))

    db.commit()


def emit_alert(
    db: Session,
    event_type: str,
    trigger_condition: str,
    message: str,
    source: str,
    data_freshness: str,
    trading_symbol: str | None = None,
    observed_value: str | None = None,
    priority: str = "MEDIUM",
    dedup_window_seconds: int = 300,
    rule_id: int | None = None,
    setup_still_valid: bool | None = None,
) -> AlertHistory | None:
    """Emit deduplicated alert preventing alert fatigue (Spec §38)."""
    now = datetime.now(timezone.utc)
    dedup_key = f"{event_type}:{trading_symbol or 'SYSTEM'}:{trigger_condition[:48]}"
    cutoff = now - timedelta(seconds=dedup_window_seconds)

    recent = (
        db.query(AlertHistory)
        .filter(AlertHistory.dedup_key == dedup_key, AlertHistory.triggered_at >= cutoff)
        .first()
    )
    if recent:
        return None  # Deduplicated

    alert = AlertHistory(
        rule_id=rule_id,
        dedup_key=dedup_key,
        trading_symbol=trading_symbol,
        event_type=event_type,
        priority=priority,
        observed_value=observed_value,
        trigger_condition=trigger_condition,
        message=message,
        source=source,
        data_freshness=data_freshness,
        setup_still_valid=setup_still_valid,
        acknowledged=False,
        triggered_at=now,
    )
    db.add(alert)
    db.commit()
    db.refresh(alert)
    return alert


def compute_domain_performance(db: Session) -> dict[str, Any]:
    """Strictly domain-separated performance analytics (Spec §40).

    NEVER mixes Actual Groww, Manual Unverified, Paper Simulated, and Backtest P&L.
    """
    def _stats_from_pnls(records: list[dict[str, Any]]) -> dict[str, Any]:
        total = len(records)
        if total == 0:
            return {
                "total_trades": 0,
                "winners": 0,
                "losers": 0,
                "win_rate": None,
                "gross_pnl": 0.0,
                "total_charges": 0.0,
                "net_pnl": 0.0,
                "avg_winner": None,
                "avg_loser": None,
                "profit_factor": None,
                "expectancy": None,
                "rule_adherence_pct": None,
                "by_strategy": {},
            }

        wins = [r for r in records if r["net_pnl"] > 0]
        losses = [r for r in records if r["net_pnl"] <= 0]
        gross = sum(r["gross_pnl"] for r in records)
        chg = sum(r["charges"] for r in records)
        net = sum(r["net_pnl"] for r in records)
        sum_w = sum(r["net_pnl"] for r in wins)
        sum_l = abs(sum(r["net_pnl"] for r in losses))
        followed = [r for r in records if r.get("rule_followed") is not None]
        adherence = (
            round(sum(1 for r in followed if r["rule_followed"]) / len(followed) * 100.0, 1)
            if followed
            else None
        )

        by_strat: dict[str, dict[str, Any]] = {}
        for r in records:
            sc = r.get("strategy_code") or "untagged"
            b = by_strat.setdefault(sc, {"trades": 0, "wins": 0, "net_pnl": 0.0})
            b["trades"] += 1
            if r["net_pnl"] > 0:
                b["wins"] += 1
            b["net_pnl"] = round(b["net_pnl"] + r["net_pnl"], 2)

        return {
            "total_trades": total,
            "winners": len(wins),
            "losers": len(losses),
            "win_rate": round(len(wins) / total * 100.0, 2),
            "gross_pnl": round(gross, 2),
            "total_charges": round(chg, 2),
            "net_pnl": round(net, 2),
            "avg_winner": round(sum_w / len(wins), 2) if wins else None,
            "avg_loser": round(-sum_l / len(losses), 2) if losses else None,
            "profit_factor": round(sum_w / sum_l, 2) if sum_l > 0 else None,
            "expectancy": round(net / total, 2),
            "rule_adherence_pct": adherence,
            "by_strategy": by_strat,
        }

    journal_rows = db.query(TradeJournalEntry).filter(TradeJournalEntry.net_pnl.isnot(None)).all()
    actual_groww = [
        {
            "gross_pnl": float(j.gross_pnl or 0),
            "charges": float(j.charges or 0),
            "net_pnl": float(j.net_pnl or 0),
            "strategy_code": j.strategy_code,
            "rule_followed": j.rule_followed,
        }
        for j in journal_rows
        if j.domain == "ACTUAL_GROWW"
    ]
    manual_actual = [
        {
            "gross_pnl": float(j.gross_pnl or 0),
            "charges": float(j.charges or 0),
            "net_pnl": float(j.net_pnl or 0),
            "strategy_code": j.strategy_code,
            "rule_followed": j.rule_followed,
        }
        for j in journal_rows
        if j.domain == "MANUAL_ACTUAL"
    ]

    paper_trades = db.query(PaperTrade).all()
    # Closed paper trades have non-zero gross_pnl or exit legs
    paper_records = [
        {
            "gross_pnl": float(t.gross_pnl),
            "charges": float(t.charges),
            "net_pnl": float(t.net_pnl),
            "strategy_code": t.strategy_code,
            "rule_followed": None,
        }
        for t in paper_trades
        if t.gross_pnl != Decimal("0.00")
    ]

    backtests = db.query(BacktestResult).order_by(BacktestResult.run_at.desc()).limit(20).all()
    bt_summary = [
        {
            "result_id": b.id,
            "data_provider": b.data_provider,
            "total_trades": b.total_trades,
            "win_rate": b.win_rate,
            "gross_pnl": float(b.gross_pnl),
            "net_pnl": float(b.net_pnl),
            "profit_factor": b.profit_factor,
            "max_drawdown": float(b.max_drawdown),
            "run_at": b.run_at.isoformat(),
        }
        for b in backtests
    ]

    return {
        "strict_separation_notice": "Actual Groww, Manual Unverified, Paper Simulated, and Historical Backtest metrics are strictly separated and never combined.",
        "actual_groww": _stats_from_pnls(actual_groww),
        "manual_actual_unverified": _stats_from_pnls(manual_actual),
        "paper_simulated": _stats_from_pnls(paper_records),
        "historical_backtests": bt_summary,
    }
