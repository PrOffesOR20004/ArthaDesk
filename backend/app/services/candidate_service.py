"""One Authoritative Central Candidate & Risk Decision Service + Read-Only AI Companion Context (v0.7.0 Sections 9 & 19).

Guarantees:
- Dashboard, Full Market Scanner, Intraday Desk, Buy Opportunities, Sell/Short Opportunities,
  Stock Decision Engine, and Individual Stock Analysis ALL consume the exact same authoritative
  candidate status & risk veto result (zero cross-page contradiction!).
- Exact 12 Section 9.1 statuses:
  DISCOVERED | WATCH | SETUP DETECTED | RULES CONFIRMED | RISK APPROVED | PAPER ELIGIBLE |
  MODEL NOT VALIDATED | INSUFFICIENT DATA | STALE DATA | REJECTED BY RISK | POSITION EXIT REVIEW | NO TRADE
- Strictly separates Exit Monitoring of actual Groww holdings & open positions from new intraday SHORT candidates.
- Provides a clean, strictly read-only structured JSON snapshot for the future in-app AI Companion (Section 19).
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.config import IST
from app.models.tables import (
    AlertHistory,
    BrokerConnection,
    InstrumentMaster,
    MLModelArtifact,
    UserSetting,
)
from app.quant.costs import calculate_roundtrip_charges
from app.quant.ml.registry import get_central_model_registry
from app.quant.ranking_engine import build_whole_market_ranking
from app.services.data_mode import get_mode_info, resolve_request_mode
from app.services.market_service import get_market_overview, get_sector_analysis
from app.services.portfolio_service import evaluate_holding_review, get_portfolio_dashboard
from app.services.universe_scanner import search_eligible_universe, universe_rolling_scanner

VALID_CANDIDATE_STATUSES: tuple[str, ...] = (
    "DISCOVERED",
    "WATCH",
    "SETUP DETECTED",
    "RULES CONFIRMED",
    "RISK APPROVED",
    "PAPER ELIGIBLE",
    "MODEL NOT VALIDATED",
    "INSUFFICIENT DATA",
    "STALE DATA",
    "REJECTED BY RISK",
    "POSITION EXIT REVIEW",
    "NO TRADE",
)


def _compute_authoritative_trade_plan(
    card: dict[str, Any],
    *,
    configured_capital: Decimal | None,
    max_risk_per_trade_pct: float,
    data_mode: str,
) -> dict[str, Any]:
    """Build complete Section 9.2 trade plan with honest QUANTITY NOT AVAILABLE when capital is unconfigured."""
    sym = card.get("symbol") or ""
    ltp = card.get("reference_price")
    sl = card.get("stop_loss")
    t1 = card.get("target_1")
    t2 = card.get("target_2")
    direction = "LONG" if (card.get("composite_score") or 0) >= 0 else "SHORT"
    long_hits = card.get("long_strategy_hits") or []
    short_hits = card.get("short_strategy_hits") or []
    hits = long_hits if direction == "LONG" else short_hits
    primary_strategy = hits[0]["strategy"] if hits else "multi_factor_decision"
    primary_state = hits[0]["state"] if hits else card.get("classification", "NO TRADE")

    # Compute exact risk/reward & statutory fees when entry/SL/target exist
    risk_per_share: float | None = None
    reward_per_share: float | None = None
    est_qty: int | None = None
    qty_display: str = "QUANTITY NOT AVAILABLE"
    capital_required: float | None = None
    max_potential_loss: float | None = None
    est_charges: float | None = None
    est_net_profit_target: float | None = None
    net_rr: float | None = None

    if ltp is not None and sl is not None and float(ltp) > 0:
        rps = abs(float(ltp) - float(sl))
        risk_per_share = round(rps, 2) if rps > 0 else None
        if t1 is not None:
            rew = abs(float(t1) - float(ltp))
            reward_per_share = round(rew, 2) if rew > 0 else None

        if configured_capital is not None and configured_capital > 0 and risk_per_share and risk_per_share > 0:
            risk_budget = float(configured_capital) * (max_risk_per_trade_pct / 100.0)
            q_risk = int(risk_budget // risk_per_share)
            q_cap = int(float(configured_capital) // float(ltp))
            est_qty = max(0, min(q_risk, q_cap))
            qty_display = str(est_qty) if est_qty > 0 else "QUANTITY NOT AVAILABLE"
            if est_qty > 0:
                capital_required = round(est_qty * float(ltp), 2)
                max_potential_loss = round(est_qty * risk_per_share, 2)
                if t1 is not None:
                    ch = calculate_roundtrip_charges(
                        entry_price=Decimal(str(round(float(ltp), 4))),
                        exit_price=Decimal(str(round(float(t1), 4))),
                        quantity=est_qty,
                        direction="BUY" if direction == "LONG" else "SELL",
                        product="INTRADAY",
                    )
                    est_charges = round(float(ch.total_charges), 2)
                    gross_tgt = est_qty * (reward_per_share or 0.0)
                    est_net_profit_target = round(gross_tgt - est_charges, 2)
                    net_loss = max_potential_loss + est_charges
                    net_rr = round(est_net_profit_target / net_loss, 2) if net_loss > 0 else None

    # Map strictly to one authoritative Section 9.1 candidate status
    quality = str(card.get("data_quality") or "UNAVAILABLE").upper()
    classification = str(card.get("classification") or "NO TRADE").upper()
    ml_status = str(card.get("ml_approval_status") or "MODEL NOT VALIDATED").upper()
    is_held = bool(card.get("is_held_in_groww"))
    rejection_reasons: list[str] = list(card.get("contradicting_reasons") or [])

    if quality == "STALE":
        status = "STALE DATA"
        rejection_reasons.append("Market observation is STALE.")
    elif quality in ("UNAVAILABLE", "INVALID") or classification == "INSUFFICIENT DATA":
        status = "INSUFFICIENT DATA"
        rejection_reasons.append("Insufficient verified completed candles or volume.")
    elif is_held and classification == "HOLD / REVIEW":
        status = "POSITION EXIT REVIEW"
    elif classification == "AVOID":
        status = "REJECTED BY RISK"
        rejection_reasons.append("Central Risk Engine / Decision Engine classified AVOID.")
    elif primary_state == "CONFIRMED BY RULES" and classification == "CONSIDER":
        if ml_status not in ("ECONOMICALLY VALIDATED",):
            status = "MODEL NOT VALIDATED"
            rejection_reasons.append(
                f"Rules confirmed ({primary_strategy}), but ML model status is {ml_status} (not economically validated) — paper/research only."
            )
        elif data_mode != "GROWW_LIVE":
            status = "PAPER ELIGIBLE"
        else:
            status = "RISK APPROVED"
    elif primary_state in ("POTENTIAL BUY", "POTENTIAL SELL") or classification == "WATCH":
        status = "WATCH"
    else:
        status = "NO TRADE"

    return {
        "symbol": sym,
        "company_name": card.get("company_name") or sym,
        "exchange": card.get("exchange") or "NSE",
        "sector": card.get("sector") or "Unclassified",
        "direction": direction,
        "status": status,
        "strategy": primary_strategy,
        "strategy_state": primary_state,
        "provider": card.get("provider") or ("Groww Official Trading API" if data_mode == "GROWW_LIVE" else data_mode),
        "provider_timestamp": card.get("observation_timestamp"),
        "timeframe": "5m",
        "candle_quality": quality,
        "current_ltp": ltp,
        "entry_trigger": f"Completed 5m close confirmation ({primary_strategy})" if hits else "None",
        "entry_zone": card.get("entry_zone"),
        "stop_loss": sl,
        "target_1": t1,
        "target_2": t2,
        "risk_per_share": risk_per_share,
        "reward_per_share": reward_per_share,
        "net_rr_after_fees": net_rr,
        "estimated_quantity": est_qty,
        "quantity_display": qty_display,
        "capital_required": capital_required,
        "max_potential_loss": max_potential_loss,
        "estimated_charges": est_charges,
        "estimated_net_profit_at_target": est_net_profit_target,
        "model_probability": card.get("ml_probability"),
        "model_status": ml_status,
        "risk_veto_passed": status in ("RISK APPROVED", "PAPER ELIGIBLE", "RULES CONFIRMED"),
        "rejection_reasons": rejection_reasons[:5],
        "supporting_reasons": list(card.get("supporting_reasons") or [])[:5],
        "is_held_in_groww": is_held,
        "live_actionable": False,  # LIVE_ORDER_EXECUTION_ENABLED=false permanently
    }


def get_authoritative_candidates(
    db: Session,
    *,
    mode: str | None = None,
    interval: str = "5m",
) -> dict[str, Any]:
    """Single authoritative candidate & risk evaluation consumed across ALL pages."""
    active_mode = resolve_request_mode(db, mode)
    settings_row = db.query(UserSetting).first()
    configured_cap = settings_row.total_trading_capital if settings_row else None
    max_risk_pct = float(settings_row.max_risk_per_trade_pct) if (settings_row and settings_row.max_risk_per_trade_pct) else 1.0

    ranking = build_whole_market_ranking(db, mode=active_mode, stage=1, interval=interval)
    buckets = ranking.get("rankings") or ranking.get("buckets") or {}
    # Deduplicate all cards across ranking buckets by symbol
    raw_by_sym: dict[str, dict[str, Any]] = {}
    for b_key, b_items in buckets.items():
        if b_key in ("existing_holdings_action_required", "holdings_requiring_review"):
            continue
        if isinstance(b_items, list):
            for c in b_items:
                sym = c.get("symbol")
                if sym and sym not in raw_by_sym:
                    raw_by_sym[sym] = c

    all_plans = [
        _compute_authoritative_trade_plan(
            card,
            configured_capital=configured_cap,
            max_risk_per_trade_pct=max_risk_pct,
            data_mode=active_mode,
        )
        for card in raw_by_sym.values()
    ]

    # Strict v0.7.5 Governance Barrier (Sections 8, 9 & 22.15-16):
    # Unapproved models ("MODEL NOT VALIDATED") and unapproved rule matches MUST NEVER enter actionable
    # buy_candidates / short_candidates — they route strictly to watch_candidates with explicit gate notices.
    buy_candidates = [
        p for p in all_plans
        if p["direction"] == "LONG" and p["status"] in ("RISK APPROVED", "PAPER ELIGIBLE")
    ]
    short_candidates = [
        p for p in all_plans
        if p["direction"] == "SHORT" and p["status"] in ("RISK APPROVED", "PAPER ELIGIBLE")
    ]
    watch_candidates = [
        p for p in all_plans
        if p["status"] in ("WATCH", "SETUP DETECTED", "DISCOVERED", "RULES CONFIRMED", "MODEL NOT VALIDATED")
    ]
    rejected_by_risk = [p for p in all_plans if p["status"] in ("REJECTED BY RISK", "STALE DATA", "INSUFFICIENT DATA")]
    no_trade = [p for p in all_plans if p["status"] == "NO TRADE"]

    # Always include actual Groww holdings & open positions exit monitoring (Section 9.3)
    holding_review = evaluate_holding_review(db)
    portfolio = get_portfolio_dashboard(db)
    exit_monitoring = [
        {
            "type": "ACTUAL_GROWW_HOLDING",
            "symbol": r["symbol"],
            "display_name": next((h["display_name"] for h in portfolio["holdings"] if h["trading_symbol"] == r["symbol"]), r["symbol"]),
            "quantity": r["quantity"],
            "average_price": r["average_price"],
            "reference_price": r["reference_price"],
            "pnl_pct": r["pnl_pct_reference"],
            "weight_pct": r["portfolio_weight_pct"],
            "classification": r["classification"],
            "status": "POSITION EXIT REVIEW",
            "stop_loss": r["configured_stop_loss"],
            "target": r["configured_target"],
            "price_source": r["price_source"],
            "observation_timestamp": r["observation_timestamp"],
            "reasons": r.get("reasons", [])[:3],
            "risk_flags": r.get("risk_flags", [])[:3],
        }
        for r in (holding_review.get("reviews") or [])
    ]
    for p in portfolio.get("open_positions") or []:
        exit_monitoring.append(
            {
                "type": "ACTUAL_GROWW_OPEN_POSITION",
                "symbol": p["trading_symbol"],
                "display_name": p.get("display_name", p["trading_symbol"]),
                "quantity": p["quantity"],
                "average_price": p["average_price"],
                "reference_price": float(p["current_price"]) if p.get("current_price") else None,
                "pnl_pct": None,
                "classification": (p.get("exit_intelligence") or {}).get("status", "MONITOR"),
                "status": "POSITION EXIT REVIEW",
                "stop_loss": p.get("configured_stop_loss"),
                "target": p.get("configured_target"),
                "reasons": (p.get("exit_intelligence") or {}).get("reasons", [])[:3],
                "risk_flags": [],
            }
        )

    universe_cov = search_eligible_universe(db, limit=1, mode=active_mode)["coverage"]
    funnel_snap = universe_rolling_scanner.get_anomaly_funnel_snapshot(db, mode=active_mode)

    return {
        "generated_at_ist": datetime.now(IST).isoformat(),
        "data_mode": active_mode,
        "live_order_execution_enabled": False,
        "authoritative_source": "central_candidate_and_risk_engine_v070",
        "counts": {
            "buy_candidates": len(buy_candidates),
            "short_candidates": len(short_candidates),
            "exit_monitoring": len(exit_monitoring),
            "watch_candidates": len(watch_candidates),
            "rejected_by_risk": len(rejected_by_risk),
            "no_trade": len(no_trade),
            "total_evaluated": len(all_plans),
            "anomaly_promoted_stage2": funnel_snap["stocks_promoted_stage2"],
            "anomaly_validated_stage3": funnel_snap["stocks_passed_stage3"],
        },
        "buy_candidates": buy_candidates,
        "short_candidates": short_candidates,
        "exit_monitoring": exit_monitoring,
        "watch_candidates": watch_candidates,
        "rejected_by_risk": rejected_by_risk,
        "no_trade": no_trade,
        "all_candidates": all_plans,
        "universe_coverage": universe_cov,
        "anomaly_funnel": {
            "stocks_promoted_stage2": funnel_snap["stocks_promoted_stage2"],
            "stocks_validated_stage3": funnel_snap["stocks_validated_stage3"],
            "stocks_passed_stage3": funnel_snap["stocks_passed_stage3"],
            "promoted_shortlist": funnel_snap["promoted_shortlist"][:10],
            "stage3_candidates": funnel_snap["stage3_candidates"][:10],
        },
    }


def build_ai_companion_context(db: Session, mode: str | None = None) -> dict[str, Any]:
    """Section 19: Clean read-only structured context interface for future in-app Claude AI Companion.

    Strictly read-only. Never fabricates prices, overrides risk veto, approves trades, or places orders.
    """
    active_mode = resolve_request_mode(db, mode)
    overview = get_market_overview(db, universe_stage=1, mode=active_mode)
    portfolio = get_portfolio_dashboard(db)
    candidates = get_authoritative_candidates(db, mode=active_mode)
    alerts = (
        db.query(AlertHistory)
        .order_by(AlertHistory.triggered_at.desc())
        .limit(15)
        .all()
    )
    model_registry = get_central_model_registry(db)
    conn = db.query(BrokerConnection).filter_by(provider="groww").first()

    return {
        "schema_version": "arthadesk_ai_companion_context_v1",
        "read_only": True,
        "live_order_execution_enabled": False,
        "safety_constraints": [
            "Read-only observational context only.",
            "Must NOT fabricate prices, override central risk veto, approve unvalidated models, or place broker orders.",
        ],
        "generated_at_ist": datetime.now(IST).isoformat(),
        "active_data_mode": active_mode,
        "groww_connection": {
            "status": conn.status if conn else "DISCONNECTED",
            "entitlement_live_data": bool(conn and conn.entitlement_live_data),
            "entitlement_historical": bool(conn and conn.entitlement_historical),
            "entitlement_portfolio": bool(conn and conn.entitlement_portfolio),
            "token_expires_at": conn.token_expires_at.isoformat() if (conn and conn.token_expires_at) else None,
        },
        "market_summary": {
            "market_phase": overview.get("market_phase"),
            "indices": overview.get("indices"),
            "breadth": overview.get("breadth"),
            "regime": overview.get("regime"),
        },
        "actual_portfolio_summary": {
            "summary": portfolio.get("summary"),
            "five_ledgers": portfolio.get("five_ledgers"),
            "concentration_risk": (portfolio.get("analytics") or {}).get("concentration_risk"),
            "holdings": [
                {
                    "symbol": h["trading_symbol"],
                    "display_name": h["display_name"],
                    "quantity": h["quantity"],
                    "average_price": h["average_price"],
                    "current_price": h["current_price"],
                    "unrealised_pnl": h["unrealised_pnl"],
                    "pnl_pct": h["pnl_pct"],
                    "weight_pct": h["weight_pct"],
                    "concentration_breached": h.get("concentration_breached"),
                }
                for h in (portfolio.get("holdings") or [])
            ],
            "open_positions": portfolio.get("open_positions"),
            "closed_positions_today": portfolio.get("closed_positions"),
        },
        "authoritative_candidates": {
            "counts": candidates["counts"],
            "buy_candidates": candidates["buy_candidates"][:10],
            "short_candidates": candidates["short_candidates"][:10],
            "exit_monitoring": candidates["exit_monitoring"],
            "watch_candidates": candidates["watch_candidates"][:10],
        },
        "model_approval_registry": model_registry["summary"],
        "model_governance": model_registry["models"],
        "recent_alerts": [
            {
                "id": a.id,
                "symbol": a.trading_symbol,
                "severity": a.priority,
                "title": a.trigger_condition or a.event_type,
                "message": a.message,
                "triggered_at": a.triggered_at.isoformat() if a.triggered_at else None,
            }
            for a in alerts
        ],
    }
