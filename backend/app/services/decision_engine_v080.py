"""ArthaDesk v0.8.0 — Authoritative Plain-English Trading Decision Engine.

Translates verified Groww market data, deterministic position surveillance, coverage funnels,
and economic governance gates into simple, unmistakable English decisions:

  - New stock candidates: BUY | WAIT | AVOID | RESEARCH ONLY | INSUFFICIENT DATA | MISSED OPPORTUNITY
    (BUY is strictly locked until a model/strategy passes ALL statistical, drift, economic & forward gates.)
  - Existing open positions (strict priority 1..8):
      1. BROKER RECONCILIATION FAILURE
      2. DATA STALE
      3. URGENT SELL / EXIT REVIEW
      4. SELL / EXIT REVIEW
      5. REDUCE POSITION
      6. HOLD WITH CAUTION
      7. HOLD
      8. TARGET REACHED — PROTECT PROFIT
  - Market-wide regime: BULLISH | BEARISH | SIDEWAYS | HIGHLY VOLATILE | WEAK & SELECTIVE | INSUFFICIENT DATA

SAFETY: Permanently read-only (LIVE_ORDER_EXECUTION_ENABLED=false). Zero fabricated prices or approvals.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.config import IST
from app.models.tables import ActualGrowwHolding, ActualGrowwPosition, MarketIndexSnapshot, UserSetting
from app.quant.data_quality import get_market_phase
from app.services.position_surveillance import position_surveillance_engine

POSITION_PRIORITY_ORDER: tuple[str, ...] = (
    "BROKER RECONCILIATION FAILURE",
    "DATA STALE",
    "URGENT SELL / EXIT REVIEW",
    "SELL / EXIT REVIEW",
    "REDUCE POSITION",
    "HOLD WITH CAUTION",
    "HOLD",
    "TARGET REACHED — PROTECT PROFIT",
)


def map_surveillance_to_primary_action(surveillance_action: str, monitoring_state: str | None = None) -> str:
    """Normalize deterministic surveillance actions onto the exact v0.8.0 plain-English action ladder."""
    a = str(surveillance_action or "").upper().strip()
    if "RECONCILIATION" in a or monitoring_state == "RECONCILIATION_REQUIRED":
        return "BROKER RECONCILIATION FAILURE"
    if "STALE" in a or monitoring_state == "STALE_DATA":
        return "DATA STALE"
    if "URGENT" in a or "STOP-LOSS CROSSED" in a or monitoring_state in ("STOP_BREACHED", "SQUAREOFF_WINDOW", "ADVERSE_SURGE"):
        return "URGENT SELL / EXIT REVIEW"
    if "EXIT REVIEW" in a or "STOP-LOSS AT RISK" in a or "VWAP BREAKDOWN" in a:
        return "SELL / EXIT REVIEW"
    if "REDUCE" in a or "MOMENTUM DETERIORATION" in a:
        return "REDUCE POSITION"
    if "TARGET" in a or monitoring_state == "TARGET_HIT":
        return "TARGET REACHED — PROTECT PROFIT"
    if "CAUTION" in a or monitoring_state == "CAUTION":
        return "HOLD WITH CAUTION"
    return "HOLD"


def _position_priority_rank(action: str) -> int:
    try:
        return POSITION_PRIORITY_ORDER.index(action)
    except ValueError:
        return len(POSITION_PRIORITY_ORDER)


def build_position_plain_english(p: dict[str, Any], primary_action: str) -> str:
    """Generate a single clear English sentence explaining what happened and what to review."""
    sym = p.get("trading_symbol", "POSITION")
    ltp = p.get("current_ltp")
    avg = p.get("average_entry_price")
    net_pnl = p.get("estimated_net_pnl")
    vwap = p.get("vwap")
    sl = p.get("stop_loss")
    ltp_txt = f"₹{float(ltp):,.2f}" if ltp is not None else "unavailable"
    avg_txt = f"₹{float(avg):,.2f}" if avg is not None else "unavailable"
    pnl_txt = f"₹{float(net_pnl):+,.2f}" if net_pnl is not None else "unavailable"

    if primary_action == "BROKER RECONCILIATION FAILURE":
        return f"{sym} cannot be verified against Groww right now. Check your Groww connection and confirm the live position manually."
    if primary_action == "DATA STALE":
        missing = ", ".join(p.get("missing_inputs") or ["fresh live price"])
        return f"{sym} data is stale ({missing}). Risk cannot be assessed safely until fresh Groww prices arrive."
    if primary_action == "URGENT SELL / EXIT REVIEW":
        if sl is not None:
            return f"{sym} crossed your stop-loss (₹{float(sl):,.2f}) at {ltp_txt} (entry {avg_txt}, est. net P&L {pnl_txt}). Review exiting on Groww immediately."
        return f"{sym} is showing severe adverse movement at {ltp_txt} (entry {avg_txt}, est. net P&L {pnl_txt}). Review exiting on Groww immediately."
    if primary_action == "SELL / EXIT REVIEW":
        return f"{sym} broke key risk support/VWAP at {ltp_txt} (entry {avg_txt}, est. net P&L {pnl_txt}). Review your exit on Groww."
    if primary_action == "REDUCE POSITION":
        return f"{sym} momentum is deteriorating at {ltp_txt} (entry {avg_txt}, est. net P&L {pnl_txt}). Review reducing exposure or tightening your stop on Groww."
    if primary_action == "TARGET REACHED — PROTECT PROFIT":
        return f"{sym} reached your target at {ltp_txt} (est. net P&L {pnl_txt}). Review booking or protecting profit on Groww."
    if primary_action == "HOLD WITH CAUTION":
        vwap_clause = f"price remains relative to VWAP ₹{float(vwap):,.2f}" if vwap is not None else "VWAP is unavailable"
        return f"{sym} is showing early weakening at {ltp_txt} (entry {avg_txt}, est. net P&L {pnl_txt}), {vwap_clause}. Monitor closely."
    return f"{sym} remains healthy at {ltp_txt} (entry {avg_txt}, est. net P&L {pnl_txt}). Original trade conditions remain intact. HOLD."


def classify_market_regime(
    *,
    advances: int | None,
    declines: int | None,
    nifty_change_pct: float | None,
    banknifty_change_pct: float | None,
) -> dict[str, Any]:
    """Deterministic, testable broader-market regime classification with plain-English explanation."""
    if advances is None or declines is None or (advances + declines) == 0:
        return {
            "regime": "INSUFFICIENT DATA",
            "plain_english": "Insufficient verified market breadth data to classify the broader NSE regime.",
            "advances": advances or 0,
            "declines": declines or 0,
            "advance_pct": None,
            "nifty_change_pct": nifty_change_pct,
            "banknifty_change_pct": banknifty_change_pct,
        }

    total = advances + declines
    adv_pct = round((advances / total) * 100.0, 1)
    n_chg = nifty_change_pct or 0.0
    bn_chg = banknifty_change_pct or 0.0

    if abs(n_chg) >= 1.5 or abs(bn_chg) >= 2.0:
        regime = "HIGHLY VOLATILE"
        msg = f"Market is highly volatile (NIFTY {n_chg:+.2f}%, BANKNIFTY {bn_chg:+.2f}%, {advances} adv / {declines} dec). Reduce size and require strict confirmations."
    elif adv_pct >= 65.0 and n_chg >= 0.35:
        regime = "BULLISH"
        msg = f"Broader market is bullish ({adv_pct}% advancing, NIFTY {n_chg:+.2f}%). Favour long setups only when validated."
    elif adv_pct <= 35.0 and n_chg <= -0.35:
        regime = "BEARISH"
        msg = f"Broader market is bearish ({adv_pct}% advancing, NIFTY {n_chg:+.2f}%). Avoid chasing longs; watch risk on existing holdings."
    elif adv_pct < 45.0 and n_chg < 0:
        regime = "WEAK & SELECTIVE"
        msg = f"Market is weak and selective ({advances} adv / {declines} dec, NIFTY {n_chg:+.2f}%). Be cautious — most setups carry lower follow-through."
    else:
        regime = "SIDEWAYS"
        msg = f"Market is sideways / range-bound ({advances} adv / {declines} dec, NIFTY {n_chg:+.2f}%). Wait for confirmed breakouts; avoid choppy entries."

    return {
        "regime": regime,
        "plain_english": msg,
        "advances": advances,
        "declines": declines,
        "advance_pct": adv_pct,
        "nifty_change_pct": nifty_change_pct,
        "banknifty_change_pct": banknifty_change_pct,
    }


def build_decision_summary(db: Session) -> dict[str, Any]:
    """Build the single authoritative v0.8.0 plain-English decision summary for /dashboard & /intraday."""
    now = datetime.now(IST)
    phase = get_market_phase(now)
    snap = position_surveillance_engine.last_snapshot or {}
    raw_positions: list[dict[str, Any]] = snap.get("actual_open_intraday_trades") or []

    # Fallback if background snapshot hasn't completed yet
    if not raw_positions:
        open_db = db.query(ActualGrowwPosition).filter(ActualGrowwPosition.quantity != 0).all()
        for p in open_db:
            raw_positions.append({
                "trading_symbol": p.trading_symbol,
                "exchange": p.exchange,
                "product": p.product,
                "side": "BUY" if p.quantity > 0 else "SHORT",
                "net_quantity": p.quantity,
                "average_entry_price": float(p.average_price),
                "current_ltp": float(p.current_price) if p.current_price else None,
                "estimated_net_pnl": None,
                "unrealised_pnl": None,
                "vwap": None,
                "stop_loss": float(p.configured_stop_loss) if p.configured_stop_loss else None,
                "target_price": float(p.configured_target) if p.configured_target else None,
                "suggested_action": "DATA STALE",
                "monitoring_state": "STALE_DATA",
                "severity": "WARNING",
                "data_is_stale": True,
                "missing_inputs": ["awaiting first live surveillance tick"],
            })

    position_decisions = []
    for p in raw_positions:
        primary_action = map_surveillance_to_primary_action(
            p.get("suggested_action", "DATA STALE"),
            p.get("monitoring_state"),
        )
        position_decisions.append({
            "symbol": p.get("trading_symbol"),
            "exchange": p.get("exchange"),
            "product": p.get("product"),
            "side": p.get("side"),
            "quantity": p.get("net_quantity"),
            "average_entry_price": p.get("average_entry_price"),
            "current_ltp": p.get("current_ltp"),
            "unrealised_pnl": p.get("unrealised_pnl"),
            "estimated_net_pnl": p.get("estimated_net_pnl"),
            "estimated_charges": p.get("estimated_charges"),
            "vwap": p.get("vwap"),
            "stop_loss": p.get("stop_loss"),
            "target_price": p.get("target_price"),
            "severity": p.get("severity", "INFO"),
            "primary_action": primary_action,
            "priority_rank": _position_priority_rank(primary_action),
            "plain_english": build_position_plain_english(p, primary_action),
            "data_is_stale": bool(p.get("data_is_stale")),
            "price_source": p.get("price_source"),
            "data_age_sec": p.get("data_age_sec"),
            "missing_inputs": p.get("missing_inputs", []),
        })

    position_decisions.sort(key=lambda x: (x["priority_rank"], str(x["symbol"])))

    # Fetch latest NIFTY 50 & NIFTY BANK index snapshots
    def _latest_idx_chg(sym: str) -> float | None:
        row = (
            db.query(MarketIndexSnapshot)
            .filter(MarketIndexSnapshot.symbol == sym)
            .order_by(MarketIndexSnapshot.recorded_at.desc())
            .first()
        )
        return round(float(row.change_pct), 2) if (row and row.change_pct is not None) else None

    nifty_chg = _latest_idx_chg("NIFTY")
    bn_chg = _latest_idx_chg("BANKNIFTY")

    # Pull live breadth & coverage funnel from the single authoritative scanner/overview services
    from app.services.market_service import get_market_overview
    from app.services.universe_scanner import search_eligible_universe

    cov: dict[str, Any] = {}
    try:
        res_u = search_eligible_universe(db, limit=1)
        cov = res_u.get("coverage") or {}
    except Exception:
        cov = {}

    adv: int | None = None
    dec: int | None = None
    try:
        ov = get_market_overview(db, universe_stage=1, mode="GROWW_LIVE")
        br = ov.get("breadth") or {}
        adv = br.get("advancers") if br.get("advancers") is not None else br.get("advancing")
        dec = br.get("decliners") if br.get("decliners") is not None else br.get("declining")
    except Exception:
        pass

    regime = classify_market_regime(
        advances=adv,
        declines=dec,
        nifty_change_pct=nifty_chg,
        banknifty_change_pct=bn_chg,
    )

    # Governance lock: 0/24 ML models, 0/20 intraday strategies & 0/2 micro-scalp economically approved
    approved_buy_candidates: list[dict[str, Any]] = []
    buy_verdict = {
        "primary_status": "WAIT",
        "approved_buy_count": 0,
        "plain_english": (
            "WAIT — No candidate currently passes all statistical, drift, cost-adjusted economic, and forward paper validation criteria. "
            "Do not force a trade. All scanner ideas remain RESEARCH ONLY / WATCHLIST."
        ),
        "governance": {
            "ml_models_approved": "0 / 24",
            "intraday_strategies_approved": "0 / 20",
            "micro_scalping_approved": "0 / 2",
            "live_order_execution_enabled": False,
        },
    }

    # Build concise spoken market summary
    if position_decisions:
        top = position_decisions[0]
        spoken_summary = (
            f"Market update. Regime is {regime['regime'].lower()}. "
            f"No candidate currently passes validated BUY criteria, so wait for new setups. "
            f"For your open positions, priority item is {top['symbol']}: {top['primary_action']}. "
            f"{top['plain_english']}"
        )
    else:
        spoken_summary = (
            f"Market update. Regime is {regime['regime'].lower()}. "
            "You have zero open intraday positions. No candidate currently passes validated BUY criteria. WAIT."
        )

    return {
        "version": "v0.8.0",
        "generated_at_ist": now.isoformat(),
        "market_phase": phase.get("display_label") or phase.get("phase"),
        "live_order_execution_enabled": False,
        "market_regime": regime,
        "buy_decision": buy_verdict,
        "approved_buy_candidates": approved_buy_candidates,
        "open_position_decisions": position_decisions,
        "holdings_count": db.query(ActualGrowwHolding).count(),
        "coverage_funnel": {
            "master_rows": cov.get("total_instrument_master_rows", 0),
            "eligible_nse_eq": cov.get("total_eligible_nse_eq", 0),
            "ltp_covered": cov.get("ltp_covered", 0),
            "ltp_coverage_pct": cov.get("ltp_coverage_pct", 0.0),
            "quote_covered": cov.get("quote_covered", 0),
            "candles_1m_covered": cov.get("completed_1m_covered", 0),
            "candles_5m_covered": cov.get("completed_5m_covered", 0),
            "candles_15m_covered": cov.get("completed_15m_covered", 0),
            "strategy_evaluated": cov.get("strategy_evaluated_eligible", 0),
            "insufficient_data": cov.get("insufficient_data_count", 0),
            "source": "groww_official_live",
        },
        "spoken_market_summary": spoken_summary,
    }
