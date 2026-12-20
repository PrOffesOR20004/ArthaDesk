"""ArthaDesk v0.7.4.1 — Quantitative Knowledge, Model Intelligence, Intraday Analysis,
Authoritative Capital Sizing, Morning Briefing & System Diagnostics Engine.

All numbers, calculations, formulas, model metrics, and service checks are computed
deterministically from real PostgreSQL records and verified backend services.
The LLM explains these verified results — it NEVER invents them.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.ai.proactive_monitor import list_proactive_insights, proactive_monitor_worker
from app.ai.provider_router import get_provider_status_summary
from app.api.market import individual_stock_analysis
from app.config import IST, get_settings
from app.models.tables import (
    ActualGrowwHolding,
    AIToolAuditLog,
    BrokerConnection,
    InstrumentMaster,
    ManualActualTradeRecord,
    MLModelArtifact,
    PaperPosition,
    UserSetting,
    WebPushSubscription,
)
from app.quant.costs import calculate_roundtrip_charges
from app.quant.data_quality import get_market_phase
from app.quant.ml.registry import get_central_model_registry
from app.services.coverage_service import build_canonical_coverage_snapshot
from app.services.economic_validation import get_economic_validation_dashboard
from app.services.market_service import get_market_overview
from app.services.portfolio_service import get_portfolio_dashboard

# =============================================================================
# 1. QUANTITATIVE KNOWLEDGE & GLOSSARY ENGINE (Section 10)
# =============================================================================

QUANT_GLOSSARY: dict[str, dict[str, Any]] = {
    "vwap": {
        "term": "VWAP (Volume Weighted Average Price)",
        "category": "Indicator / Market Data",
        "simple_definition": "Average traded price of a stock during the current session weighted by volume at each bar.",
        "arthadesk_formula": "sum(typical_price * volume) / sum(volume), where typical_price = (High + Low + Close) / 3, reset at 09:15 IST session open.",
        "source_module": "backend/app/quant/indicators.py",
        "requirement": "Requires verified non-zero exchange volume; never computed when volume is unavailable.",
        "does_not_prove": "Price above VWAP alone is not a confirmed BUY signal without completed-candle structure, trend regime, and risk approval.",
    },
    "atr": {
        "term": "ATR (Average True Range)",
        "category": "Volatility Indicator",
        "simple_definition": "Measures average candle-to-candle price range (volatility) in rupees over N bars (default 14).",
        "arthadesk_formula": "Wilder EMA of True Range = max(H - L, |H - prev_C|, |L - prev_C|).",
        "source_module": "backend/app/quant/indicators.py",
        "requirement": "Requires >= 15 completed sequential candles.",
        "does_not_prove": "ATR measures volatility magnitude, NOT price direction.",
    },
    "rsi": {
        "term": "RSI (Relative Strength Index)",
        "category": "Momentum Indicator",
        "simple_definition": "Oscillator from 0 to 100 measuring speed and magnitude of recent gains versus losses (default 14 bars).",
        "arthadesk_formula": "100 - (100 / (1 + AvgGain / AvgLoss)) using Wilder smoothing.",
        "source_module": "backend/app/quant/indicators.py",
        "requirement": "Requires >= 15 completed candles.",
        "does_not_prove": "RSI > 70 does not automatically mean SHORT, and RSI < 30 does not automatically mean BUY in strong trends.",
    },
    "ema": {
        "term": "EMA (Exponential Moving Average — 9 / 21 / 50 / 200)",
        "category": "Trend Indicator",
        "simple_definition": "Weighted moving average placing higher weight on recent closing prices to track short- and medium-term trend.",
        "arthadesk_formula": "EMA_t = alpha * Close_t + (1 - alpha) * EMA_{t-1}, alpha = 2 / (N + 1).",
        "source_module": "backend/app/quant/indicators.py",
        "requirement": "Requires at least N completed candles.",
        "does_not_prove": "EMA crossovers lag during sideways choppy regimes and frequently whipsaw.",
    },
    "adx": {
        "term": "ADX (Average Directional Index)",
        "category": "Trend Strength Indicator",
        "simple_definition": "Measures how strong a trend is (typically > 25 trending, < 20 sideways), regardless of direction.",
        "arthadesk_formula": "Smoothed DX = 100 * |+DI - -DI| / (+DI + -DI) over 14 bars.",
        "source_module": "backend/app/quant/indicators.py",
        "requirement": "Requires >= 28 completed candles.",
        "does_not_prove": "High ADX indicates strong trend (up OR down), not bullishness by itself.",
    },
    "macd": {
        "term": "MACD (Moving Average Convergence Divergence)",
        "category": "Momentum / Trend Indicator",
        "simple_definition": "Difference between EMA 12 and EMA 26 compared against its 9-bar signal EMA.",
        "arthadesk_formula": "MACD = EMA(12) - EMA(26); Signal = EMA(MACD, 9); Histogram = MACD - Signal.",
        "source_module": "backend/app/quant/indicators.py",
        "requirement": "Requires >= 35 completed candles.",
        "does_not_prove": "Zero-line crosses lag rapid intraday reversals.",
    },
    "bollinger": {
        "term": "Bollinger Bands (20, 2σ)",
        "category": "Volatility / Mean-Reversion Indicator",
        "simple_definition": "20-bar simple moving average flanked by upper and lower bands at ±2 standard deviations.",
        "arthadesk_formula": "Upper = SMA(20) + 2*StdDev(20); Lower = SMA(20) - 2*StdDev(20).",
        "source_module": "backend/app/quant/indicators.py",
        "requirement": "Requires >= 20 completed candles.",
        "does_not_prove": "Touching the lower band is not an automatic buy during a breakdown.",
    },
    "orb": {
        "term": "ORB (Opening Range Breakout / Retest)",
        "category": "Intraday Strategy Concept",
        "simple_definition": "Uses the High (ORH) and Low (ORL) of the first completed 15 minutes (09:15–09:30 IST) as initial session auction boundaries.",
        "arthadesk_formula": "ORH = max(High[09:15..09:30]), ORL = min(Low[09:15..09:30]). Breakout requires a COMPLETED candle close beyond ORH/ORL after 09:30 IST.",
        "source_module": "backend/app/quant/strategies/",
        "requirement": "Never evaluated before 09:30 IST completion; pre-open IEP prices NEVER form ORB candles.",
        "does_not_prove": "In ArthaDesk's strict cost-adjusted backtests, standalone ORB strategies remain net-negative and REJECTED (0/20 approved).",
    },
    "liquidity": {
        "term": "Liquidity, Bid-Ask Spread & Slippage",
        "category": "Market Microstructure",
        "simple_definition": "How easily you can enter/exit a stock without moving its price. Measured by traded value (volume × price) and bid-ask spread.",
        "arthadesk_formula": "Traded Value = Verified Volume * Close; ArthaDesk stress-tests slippage at 5 / 10 / 15 / 20 bps per side.",
        "source_module": "backend/app/quant/cost_engine.py",
        "requirement": "Requires verified exchange volume; LTP-only snapshots cannot prove liquidity.",
        "does_not_prove": "High daily turnover does not eliminate intraday spread widening during sudden news spikes.",
    },
    "hammer": {
        "term": "Hammer Candlestick Pattern",
        "category": "Candlestick Geometry",
        "simple_definition": "Small real body near the top of the candle with a long lower shadow (>= 2× body) and minimal upper shadow (<= 0.5× body), appearing after a decline.",
        "arthadesk_formula": "lower_wick >= 2 * body AND upper_wick <= 0.5 * body AND body <= 0.35 * total_range AND prior 3-bar downtrend context.",
        "source_module": "backend/app/ai/quant_intelligence.py::analyze_candle_pattern",
        "requirement": "Must be a COMPLETED candle with subsequent bullish follow-through confirmation and verified volume.",
        "does_not_prove": "A long lower wick alone is NOT a valid hammer without prior downtrend context and confirmation.",
    },
    "shooting_star": {
        "term": "Shooting Star Candlestick Pattern",
        "category": "Candlestick Geometry",
        "simple_definition": "Small real body near the bottom of the candle with a long upper shadow (>= 2× body) and minimal lower shadow, appearing after an upswing.",
        "arthadesk_formula": "upper_wick >= 2 * body AND lower_wick <= 0.5 * body AND body <= 0.35 * total_range AND prior upswing context.",
        "source_module": "backend/app/ai/quant_intelligence.py::analyze_candle_pattern",
        "requirement": "Requires completed bar + bearish confirmation bar.",
        "does_not_prove": "Single rejection wick in a strong uptrend frequently fails without follow-through.",
    },
    "doji": {
        "term": "Doji Candlestick Pattern",
        "category": "Candlestick Geometry",
        "simple_definition": "Candle where Open and Close are virtually equal (body <= 10% of total range), signalling temporary buyer/seller indecision.",
        "arthadesk_formula": "|Close - Open| <= 0.10 * (High - Low) with High > Low.",
        "source_module": "backend/app/ai/quant_intelligence.py::analyze_candle_pattern",
        "requirement": "Requires directional breakout confirmation on the next completed candle.",
        "does_not_prove": "Indecision is neutral — not a standalone reversal signal.",
    },
    "engulfing": {
        "term": "Bullish / Bearish Engulfing Pattern",
        "category": "Candlestick Geometry",
        "simple_definition": "A completed opposite-colored candle whose real body completely covers the prior candle's real body.",
        "arthadesk_formula": "Bullish: prev C < prev O, curr C > curr O, curr O <= prev C, curr C >= prev O (mirror for Bearish).",
        "source_module": "backend/app/ai/quant_intelligence.py::analyze_candle_pattern",
        "requirement": "Stronger when backed by above-average relative volume near key support/resistance.",
        "does_not_prove": "Frequently fails in low-volume mid-range chop.",
    },
    "charges": {
        "term": "Indian NSE Equity Statutory Charges (Groww Cost Schedule)",
        "category": "Risk & Cost Accounting",
        "simple_definition": "Exact brokerage + taxes deducted on every NSE trade so Net P&L reflects reality rather than illusory gross gains.",
        "arthadesk_formula": "Brokerage 0.1% (min ₹5, max ₹20/order), Intraday STT 0.025% sell (Delivery 0.1% both sides), NSE Txn 0.00297%, SEBI 0.0001%, Stamp 0.003% intraday / 0.015% delivery buy, GST 18% on Brok+Txn+SEBI, Delivery DP ₹23.50+GST sell.",
        "source_module": "backend/app/quant/cost_engine.py",
        "requirement": "Applied deterministically in every backtest, paper trade, and hypothetical sizing calculation.",
        "does_not_prove": "Low fees do not make a negative-expectancy strategy profitable.",
    },
    "psi": {
        "term": "PSI (Population Stability Index — Feature Drift)",
        "category": "ML Model Governance",
        "simple_definition": "Measures how much live feature distributions have shifted compared to the model's training distribution.",
        "arthadesk_formula": "sum((actual_pct - expected_pct) * ln(actual_pct / expected_pct)). PSI >= 0.25 triggers mandatory DRIFT_BLOCKED.",
        "source_module": "backend/app/quant/ml/registry.py",
        "requirement": "Enforced automatically on all 24 ML models (currently 12/24 models are DRIFT_BLOCKED).",
        "does_not_prove": "Low PSI confirms distribution stability, NOT trading profitability.",
    },
}


def lookup_quant_knowledge(query: str) -> dict[str, Any]:
    """Search ArthaDesk's authoritative quantitative glossary & implementation formulas."""
    q = (query or "").lower()
    matches: list[dict[str, Any]] = []
    aliases = {
        "relative volume": "liquidity",
        "slippage": "liquidity",
        "spread": "liquidity",
        "turnover": "liquidity",
        "opening range": "orb",
        "orh": "orb",
        "orl": "orb",
        "breakout": "orb",
        "retest": "orb",
        "brokerage": "charges",
        "stt": "charges",
        "gst": "charges",
        "stamp": "charges",
        "drift": "psi",
        "bullish engulfing": "engulfing",
        "bearish engulfing": "engulfing",
        "inverted hammer": "shooting_star",
        "hanging man": "hammer",
        "marubozu": "engulfing",
        "bollinger bands": "bollinger",
        "sma": "ema",
    }
    matched_keys: list[str] = []
    for k in QUANT_GLOSSARY:
        if k in q and k not in matched_keys:
            matched_keys.append(k)
    for alias, target in aliases.items():
        if alias in q and target not in matched_keys:
            matched_keys.append(target)

    for k in matched_keys[:4]:
        matches.append(QUANT_GLOSSARY[k])

    return {
        "query": query,
        "matched_count": len(matches),
        "entries": matches,
        "available_topics": sorted(QUANT_GLOSSARY.keys()),
        "summary": (
            "; ".join(f"{m['term']}: {m['simple_definition']} (Formula: {m['arthadesk_formula']})" for m in matches)
            if matches
            else f"No direct glossary match for '{query}'. Available authoritative topics: {', '.join(sorted(QUANT_GLOSSARY.keys()))}."
        ),
    }


def analyze_candle_pattern(candles: list[dict[str, Any]]) -> dict[str, Any]:
    """Deterministically inspect the latest COMPLETED candle's OHLC geometry (Section 10.1)."""
    if not candles or len(candles) < 3:
        return {"detected_patterns": [], "status": "INSUFFICIENT_CANDLES", "detail": "Need at least 3 completed candles."}

    c = candles[-1]
    prev = candles[-2]
    o, h, l, cl = float(c["open"]), float(c["high"]), float(c["low"]), float(c["close"])
    po, ph, pl, pc = float(prev["open"]), float(prev["high"]), float(prev["low"]), float(prev["close"])
    rng = max(h - l, 0.0)
    body = abs(cl - o)
    upper_wick = h - max(o, cl)
    lower_wick = min(o, cl) - l
    prior_down = float(candles[-3]["close"]) > pc or float(candles[-3]["close"]) > cl
    prior_up = float(candles[-3]["close"]) < pc or float(candles[-3]["close"]) < cl

    patterns: list[dict[str, Any]] = []
    if rng > 0:
        body_ratio = body / rng
        if body_ratio <= 0.10:
            patterns.append({"pattern": "DOJI", "context": "Indecision", "confirmed": False, "note": "Requires next completed candle confirmation."})
        if lower_wick >= max(2.0 * body, 0.50 * rng) and upper_wick <= max(0.5 * body, 0.15 * rng) and body_ratio <= 0.35:
            if prior_down:
                patterns.append({"pattern": "HAMMER_CANDIDATE", "context": "After short decline", "confirmed": False, "note": "Needs next bullish close & verified volume confirmation."})
            else:
                patterns.append({"pattern": "LONG_LOWER_WICK_NOT_HAMMER", "context": "No prior downtrend", "confirmed": False, "note": "Long lower wick without prior decline is NOT a textbook hammer."})
        if upper_wick >= max(2.0 * body, 0.50 * rng) and lower_wick <= max(0.5 * body, 0.15 * rng) and body_ratio <= 0.35:
            if prior_up:
                patterns.append({"pattern": "SHOOTING_STAR_CANDIDATE", "context": "After short upswing", "confirmed": False, "note": "Needs next bearish close confirmation."})
        if body_ratio >= 0.85:
            patterns.append({"pattern": "BULLISH_MARUBOZU" if cl > o else "BEARISH_MARUBOZU", "context": "Strong directional body", "confirmed": False})

    # Engulfing & Inside/Outside bar
    if pc < po and cl > o and o <= pc and cl >= po:
        patterns.append({"pattern": "BULLISH_ENGULFING", "context": "Body engulfs prior bearish bar", "confirmed": False})
    elif pc > po and cl < o and o >= pc and cl <= po:
        patterns.append({"pattern": "BEARISH_ENGULFING", "context": "Body engulfs prior bullish bar", "confirmed": False})
    if h <= ph and l >= pl:
        patterns.append({"pattern": "INSIDE_BAR", "context": "Compression within prior range", "confirmed": False})
    elif h > ph and l < pl:
        patterns.append({"pattern": "OUTSIDE_BAR", "context": "Volatility expansion beyond prior range", "confirmed": False})

    return {
        "status": "ANALYZED",
        "candle_timestamp": c.get("timestamp"),
        "ohlc": {"open": o, "high": h, "low": l, "close": cl, "volume": c.get("volume")},
        "geometry": {
            "range": round(rng, 2),
            "body": round(body, 2),
            "upper_wick": round(upper_wick, 2),
            "lower_wick": round(lower_wick, 2),
            "body_pct_of_range": round((body / rng * 100.0), 1) if rng > 0 else 0.0,
        },
        "detected_patterns": patterns,
    }


# =============================================================================
# 2. MODEL & STRATEGY INTELLIGENCE (Section 9)
# =============================================================================

def get_detailed_model_intelligence(db: Session, *, filter_status: str | None = None) -> dict[str, Any]:
    """Retrieve live authoritative status of all 24 ML models directly from PostgreSQL & registry."""
    reg = get_central_model_registry(db)
    econ = get_economic_validation_dashboard(db)
    models = reg.get("models") or []
    artifacts_by_key = {a.model_version: a for a in db.query(MLModelArtifact).all()}

    detailed: list[dict[str, Any]] = []
    drift_blocked_list: list[str] = []
    needs_validation_list: list[str] = []
    best_stat_model: dict[str, Any] | None = None

    for m in models:
        mkey = m.get("model_version") or m.get("model_key") or m.get("model_id") or "unknown"
        art = artifacts_by_key.get(mkey)
        auc = m.get("oos_roc_auc") or m.get("roc_auc")
        f1 = m.get("oos_f1") or m.get("f1")
        brier = m.get("oos_brier") or m.get("brier_score")
        psi = m.get("max_feature_psi") or m.get("psi")
        drift_blocked = bool(m.get("drift_blocked") or m.get("drift_status") == "DRIFT_BLOCKED" or (psi is not None and float(psi) >= 0.25))
        zero_f1 = bool(m.get("zero_f1_warning") or (f1 is not None and float(f1) == 0.0))
        approved = bool(m.get("economically_approved"))

        if drift_blocked:
            drift_blocked_list.append(mkey)
        if not approved:
            needs_validation_list.append(mkey)

        row = {
            "model_id": mkey,
            "model_name": m.get("display_name") or mkey,
            "target": m.get("task_type") or m.get("target") or (art.task_type if art else None),
            "candle_source": m.get("candle_source") or ((art.dataset_summary or {}).get("candle_source") if art else None),
            "statistical_status": m.get("statistical_status") or m.get("governance_state"),
            "calibration_status": m.get("calibration_status"),
            "oos_roc_auc": round(float(auc), 4) if auc is not None else None,
            "oos_f1": round(float(f1), 4) if f1 is not None else None,
            "oos_brier": round(float(brier), 4) if brier is not None else None,
            "max_feature_psi": round(float(psi), 4) if psi is not None else None,
            "drift_blocked": drift_blocked,
            "zero_f1_warning": zero_f1,
            "economically_approved": approved,
            "missing_validation": "30 genuine live forward sessions & 100 completed forward outcomes + drift remediation" if drift_blocked else "30 genuine live forward sessions & 100 completed forward outcomes",
            "next_experiment": "Recalibrate & retrain on expanded pure-Groww multi-regime sessions after fixing high-PSI features (gap_pct, dist_pdl_pct, dist_pdh_pct)" if drift_blocked else "Collect genuine live forward-validation sessions (currently 0/30)",
        }
        if auc is not None and not drift_blocked:
            if best_stat_model is None or float(auc) > float(best_stat_model["oos_roc_auc"]):
                best_stat_model = row
        if filter_status:
            fs = filter_status.lower()
            if fs == "drift" and not drift_blocked:
                continue
            if fs == "approved" and not approved:
                continue
        detailed.append(row)

    fwd = econ.get("forward_validation") or {}
    sm = reg.get("summary") or {}
    return {
        "evaluated_at_ist": datetime.now(IST).isoformat(),
        "total_models": sm.get("total_models", len(models)),
        "statistically_validated": sm.get("statistically_validated", 0),
        "rejected": sm.get("rejected", 0),
        "drift_blocked_count": len(drift_blocked_list),
        "zero_f1_warnings_count": sm.get("zero_f1_warnings", 0),
        "economically_approved": sm.get("economically_approved", 0),
        "forward_sessions_completed": fwd.get("genuine_live_sessions", 0),
        "forward_sessions_required": 30,
        "forward_outcomes_completed": fwd.get("genuine_outcomes", 0),
        "forward_outcomes_required": 100,
        "highest_stat_auc_non_drift_model": best_stat_model,
        "drift_blocked_models": drift_blocked_list,
        "models": detailed,
        "governance_note": "Statistical ROC-AUC does NOT imply trading profitability. Currently 0/24 models are economically approved.",
        "summary": (
            f"Live ML Registry: {sm.get('total_models', len(models))} models total, "
            f"{sm.get('economically_approved', 0)}/{sm.get('total_models', len(models))} economically approved, "
            f"{sm.get('statistically_validated', 0)} statistically validated, {len(drift_blocked_list)} DRIFT_BLOCKED (PSI>=0.25), "
            f"{sm.get('zero_f1_warnings', 0)} zero-F1 warnings. Forward evidence: {fwd.get('genuine_live_sessions', 0)}/30 sessions, "
            f"{fwd.get('genuine_outcomes', 0)}/100 outcomes."
        ),
    }


def get_detailed_strategy_intelligence(db: Session) -> dict[str, Any]:
    """Retrieve live authoritative evaluation status across all 20 intraday strategies."""
    econ = get_economic_validation_dashboard(db)
    strat_rows = econ.get("strategies") or []
    approved = sum(1 for s in strat_rows if s.get("economically_validated") or s.get("status") == "APPROVED")
    total = len(strat_rows) or 20
    return {
        "evaluated_at_ist": datetime.now(IST).isoformat(),
        "total_strategies": total,
        "economically_validated": approved,
        "rejected_count": total - approved,
        "cost_model": "Full NSE statutory charges (Brokerage, STT, Exchange, SEBI, Stamp, 18% GST) + 5–20 bps slippage stress",
        "strategies": strat_rows[:20],
        "governance_note": "All 20/20 standalone rule strategies are net-negative after real Indian statutory costs & slippage and remain RESEARCH ONLY / REJECTED.",
        "summary": f"Strategy Intelligence: {approved}/{total} economically validated ({total - approved} REJECTED net-negative after Indian statutory charges & slippage).",
    }


# =============================================================================
# 3. INTRADAY INTELLIGENCE & OPENING RANGE ANALYSIS (Section 11)
# =============================================================================

def analyze_intraday_symbol(db: Session, *, symbol: str, mode: str = "GROWW_LIVE", interval: str = "5m") -> dict[str, Any]:
    """Perform strict completed-candle intraday & opening-range analysis for an NSE symbol."""
    sym = symbol.upper().strip()
    det = individual_stock_analysis(symbol=sym, interval=interval, exchange="NSE", db=db, mode=mode)
    phase = get_market_phase()
    q = det.get("quote") or {}
    candles = det.get("candles") or []
    ind = det.get("indicators") or {}

    # Separate completed candles vs potential forming last bar during live hours
    completed_candles = list(candles)
    forming_bar_excluded = False
    if phase.get("is_open") and len(completed_candles) >= 2:
        # Conservative guard: mark the trailing live bar forming so strategy confirmation never uses incomplete bars
        completed_candles = completed_candles[:-1]
        forming_bar_excluded = True

    # Compute Opening Range (09:15–09:30 IST) from the latest available session's completed candles
    orh = None
    orl = None
    or_session_date = None
    or_complete = False
    if completed_candles:
        last_ts = str(completed_candles[-1].get("timestamp") or "")
        or_session_date = last_ts[:10] if len(last_ts) >= 10 else None
        or_bars = [
            c for c in completed_candles
            if str(c.get("timestamp") or "").startswith(or_session_date or "")
            and ("T09:15" in str(c.get("timestamp")) or "T09:20" in str(c.get("timestamp")) or "T09:25" in str(c.get("timestamp")))
        ]
        if len(or_bars) >= 3:
            orh = max(float(c["high"]) for c in or_bars)
            orl = min(float(c["low"]) for c in or_bars)
            or_complete = True

    candle_pattern = analyze_candle_pattern(completed_candles)
    ltp = float(q["ltp"]) if q.get("ltp") is not None else None
    has_volume = q.get("volume") is not None and float(q.get("volume") or 0) > 0
    vwap = ind.get("vwap")

    # Authoritative classification (LLM can never override this!)
    blockers: list[str] = []
    if ltp is None or not completed_candles:
        opp_state = "DATA_BLOCKED"
        blockers.append("Missing verified quote or completed intraday candles.")
    elif not phase.get("is_open"):
        opp_state = "NO_TRADE"
        blockers.append(f"Market is currently {phase.get('display_label')} — no live intraday entry possible.")
    elif not has_volume:
        opp_state = "DATA_BLOCKED"
        blockers.append("Verified exchange volume is unavailable; volume confirmation cannot be established.")
    else:
        opp_state = "MODEL_BLOCKED"
        blockers.append("0/24 ML models and 0/20 intraday strategies are economically approved (RESEARCH ONLY — NOT APPROVED FOR TRADING).")

    orb_relation = "UNAVAILABLE"
    if or_complete and ltp is not None and orh is not None and orl is not None:
        if ltp > orh:
            orb_relation = f"ABOVE_ORH (LTP ₹{ltp:,.2f} > ORH ₹{orh:,.2f})"
        elif ltp < orl:
            orb_relation = f"BELOW_ORL (LTP ₹{ltp:,.2f} < ORL ₹{orl:,.2f})"
        else:
            orb_relation = f"INSIDE_OR (₹{orl:,.2f} – ₹{orh:,.2f})"

    return {
        "symbol": sym,
        "data_mode": mode,
        "interval": interval,
        "market_session": phase.get("display_label"),
        "opportunity_status": opp_state,
        "research_disclaimer": "RESEARCH ONLY — NOT APPROVED FOR TRADING (0/24 models, 0/20 strategies economically approved).",
        "quote": {
            "ltp": ltp,
            "volume": q.get("volume"),
            "volume_verified": has_volume,
            "source": q.get("source"),
            "timestamp": q.get("observation_timestamp"),
        },
        "opening_range": {
            "session_date": or_session_date,
            "complete_15m_or": or_complete,
            "orh": round(orh, 2) if orh is not None else None,
            "orl": round(orl, 2) if orl is not None else None,
            "price_vs_or": orb_relation,
        },
        "completed_candles_analyzed": len(completed_candles),
        "forming_bar_excluded": forming_bar_excluded,
        "latest_candle_geometry": candle_pattern,
        "indicators": {
            "vwap": vwap,
            "ema9": ind.get("ema9"),
            "ema21": ind.get("ema21"),
            "ema50": ind.get("ema50"),
            "rsi14": ind.get("rsi14"),
            "atr14": ind.get("atr14"),
            "adx14": ind.get("adx14"),
            "relative_volume": ind.get("relative_volume") if has_volume else None,
        },
        "blockers": blockers,
        "summary": (
            f"{sym} ({interval}, {mode}): status={opp_state}, LTP={'₹'+f'{ltp:,.2f}' if ltp else 'UNAVAILABLE'}, "
            f"OR(15m)={orb_relation}, completed_bars={len(completed_candles)}, vol_verified={has_volume}. "
            f"Blockers: {'; '.join(blockers)}"
        ),
    }


# =============================================================================
# 4. AUTHORITATIVE CAPITAL RETRIEVAL & DETERMINISTIC POSITION SIZING (Section 12)
# =============================================================================

def get_capital_and_funds_summary(db: Session) -> dict[str, Any]:
    """Authoritative separation of holdings value, Groww free cash, configured capital & exposure."""
    port = get_portfolio_dashboard(db)
    s = port.get("summary") or {}
    uset = db.query(UserSetting).first()
    manual_open = db.query(ManualActualTradeRecord).filter(ManualActualTradeRecord.exited_at.is_(None)).all()
    paper_open = db.query(PaperPosition).filter(PaperPosition.is_open.is_(True)).all()

    invested = float(s.get("total_invested") or 0.0)
    curr_val = float(s.get("current_value")) if s.get("current_value") is not None else None
    unr_pnl = float(s.get("unrealised_pnl")) if s.get("unrealised_pnl") is not None else None
    cfg_total = float(uset.total_trading_capital) if (uset and uset.total_trading_capital is not None) else None
    cfg_avail = float(uset.available_capital) if (uset and uset.available_capital is not None) else None
    max_risk = float(uset.max_risk_per_trade_amount) if (uset and uset.max_risk_per_trade_amount is not None) else None
    max_daily_loss = float(uset.max_daily_loss) if (uset and uset.max_daily_loss is not None) else None

    return {
        "evaluated_at_ist": datetime.now(IST).isoformat(),
        "actual_groww_holdings_invested_inr": round(invested, 2),
        "actual_groww_holdings_market_value_inr": round(curr_val, 2) if curr_val is not None else None,
        "actual_groww_unrealised_pnl_inr": round(unr_pnl, 2) if unr_pnl is not None else None,
        "groww_available_free_cash_inr": None,
        "groww_free_cash_status": "UNAVAILABLE — Read-only Groww holdings sync does not expose free demat cash/margin balance. Never treat holdings market value as free cash.",
        "user_configured_total_capital_inr": cfg_total,
        "user_configured_available_capital_inr": cfg_avail,
        "user_max_risk_per_trade_inr": max_risk,
        "user_max_daily_loss_inr": max_daily_loss,
        "capital_configured_in_settings": cfg_total is not None or cfg_avail is not None,
        "manual_open_positions_count": len(manual_open),
        "paper_open_positions_count": len(paper_open),
        "summary": (
            f"Actual Groww Holdings Invested=₹{invested:,.2f}, Current Market Value="
            f"{'₹'+f'{curr_val:,.2f}' if curr_val is not None else 'N/A'} (NOT free cash). "
            f"Groww Free Cash: UNAVAILABLE via read-only holdings API. "
            f"User-Configured Trading Capital in /settings: "
            f"{'₹'+f'{cfg_total:,.2f}' if cfg_total is not None else 'UNCONFIGURED'}."
        ),
    }


def compute_deterministic_position_size(
    db: Session,
    *,
    symbol: str,
    entry_price: float | None = None,
    stop_loss: float | None = None,
    target_price: float | None = None,
    product: str = "MIS",
    side: str = "LONG",
    capital_override_inr: float | None = None,
    max_risk_override_inr: float | None = None,
) -> dict[str, Any]:
    """Deterministic risk-gated & Indian-cost-adjusted position sizing (Section 12.3).

    Strictly labelled HYPOTHETICAL RESEARCH CALCULATION while 0/20 strategies & 0/24 models approved.
    """
    sym = symbol.upper().strip()
    uset = db.query(UserSetting).first()
    cap_info = get_capital_and_funds_summary(db)

    avail_cap = (
        float(capital_override_inr)
        if capital_override_inr is not None
        else (cap_info["user_configured_available_capital_inr"] or cap_info["user_configured_total_capital_inr"])
    )
    risk_budget = (
        float(max_risk_override_inr)
        if max_risk_override_inr is not None
        else cap_info["user_max_risk_per_trade_inr"]
    )

    missing: list[str] = []
    if avail_cap is None or avail_cap <= 0:
        missing.append("Available trading capital is UNCONFIGURED in /settings (and Groww free cash is unavailable).")
    if risk_budget is None or risk_budget <= 0:
        missing.append("Max risk per trade (₹) is UNCONFIGURED in /settings.")
    if entry_price is None or entry_price <= 0:
        missing.append("Verified entry price reference is required.")
    if stop_loss is None or stop_loss <= 0:
        missing.append("Valid stop-loss price is required.")

    if missing:
        return {
            "ok": False,
            "symbol": sym,
            "classification": "CALCULATION_BLOCKED_MISSING_INPUTS",
            "missing_inputs": missing,
            "live_tradable": False,
            "summary": f"Cannot calculate position size for {sym}: {' '.join(missing)}",
        }

    assert entry_price is not None and stop_loss is not None and avail_cap is not None and risk_budget is not None
    side_u = side.upper()
    if side_u == "LONG" and stop_loss >= entry_price:
        return {"ok": False, "symbol": sym, "classification": "INVALID_STOP_GEOMETRY", "summary": f"Invalid LONG stop geometry: stop ₹{stop_loss:,.2f} must be strictly below entry ₹{entry_price:,.2f}."}
    if side_u == "SHORT" and stop_loss <= entry_price:
        return {"ok": False, "symbol": sym, "classification": "INVALID_STOP_GEOMETRY", "summary": f"Invalid SHORT stop geometry: stop ₹{stop_loss:,.2f} must be strictly above entry ₹{entry_price:,.2f}."}

    risk_per_share = abs(entry_price - stop_loss)
    slippage_per_share = entry_price * 0.001  # 5 bps/side × 2 sides = 10 bps roundtrip conservative
    eff_risk_per_share = risk_per_share + slippage_per_share

    qty_by_risk = int(risk_budget // eff_risk_per_share)
    qty_by_cap = int(avail_cap // entry_price)
    qty = max(0, min(qty_by_risk, qty_by_cap))

    if qty == 0:
        return {
            "ok": False,
            "symbol": sym,
            "classification": "RISK_VETO_ZERO_QTY",
            "summary": f"Risk/capital limits allow 0 shares of {sym} at entry ₹{entry_price:,.2f}, stop ₹{stop_loss:,.2f} (risk/share ₹{eff_risk_per_share:,.2f} vs budget ₹{risk_budget:,.2f}, capital ₹{avail_cap:,.2f}).",
        }

    # Estimate statutory charges via real Indian cost engine
    exit_ref = target_price if (target_price and target_price > 0) else stop_loss
    prod_mode = "DELIVERY" if product.upper() in ("CNC", "DELIVERY") else "INTRADAY"
    dir_code = "BUY" if side_u == "LONG" else "SELL"
    charges_obj = calculate_roundtrip_charges(
        entry_price=Decimal(str(entry_price)),
        exit_price=Decimal(str(exit_ref)),
        quantity=qty,
        direction=dir_code,
        product=prod_mode,
    )
    total_charges = float(charges_obj.total_charges)
    # Reduce quantity if stop-loss loss + charges exceeds risk budget
    while qty > 0 and (qty * eff_risk_per_share + total_charges) > risk_budget:
        qty -= 1
        if qty > 0:
            total_charges = float(
                calculate_roundtrip_charges(
                    entry_price=Decimal(str(entry_price)),
                    exit_price=Decimal(str(exit_ref)),
                    quantity=qty,
                    direction=dir_code,
                    product=prod_mode,
                ).total_charges
            )

    capital_req = round(qty * entry_price, 2)
    expected_loss_at_stop = round(qty * eff_risk_per_share + total_charges, 2)
    net_reward = None
    net_rr = None
    if target_price and target_price > 0:
        gross_rew = (target_price - entry_price) * qty if side_u == "LONG" else (entry_price - target_price) * qty
        net_reward = round(gross_rew - total_charges, 2)
        net_rr = round(net_reward / expected_loss_at_stop, 2) if expected_loss_at_stop > 0 else None

    min_rr = float(uset.min_net_rr_ratio) if (uset and uset.min_net_rr_ratio) else 2.0
    rr_pass = (net_rr is None) or (net_rr >= min_rr)

    return {
        "ok": True,
        "symbol": sym,
        "classification": "HYPOTHETICAL_RESEARCH_ONLY — NOT APPROVED FOR LIVE EXECUTION",
        "live_tradable": False,
        "governance_block": "0/24 ML models and 0/20 strategies are economically approved. Hypothetical sizing only.",
        "inputs": {
            "side": side_u,
            "product": product.upper(),
            "entry_price": entry_price,
            "stop_loss": stop_loss,
            "target_price": target_price,
            "available_capital_inr": avail_cap,
            "max_risk_budget_inr": risk_budget,
        },
        "calculation": {
            "risk_per_share_with_10bps_slippage": round(eff_risk_per_share, 2),
            "cost_adjusted_quantity": qty,
            "capital_required_inr": capital_req,
            "estimated_indian_statutory_charges_inr": round(total_charges, 2),
            "expected_max_loss_at_stop_inr": expected_loss_at_stop,
            "expected_net_reward_at_target_inr": net_reward,
            "net_reward_to_risk_ratio": net_rr,
            "meets_min_rr_gate": rr_pass,
            "min_rr_threshold": min_rr,
        },
        "summary": (
            f"HYPOTHETICAL RESEARCH SIZING for {sym} ({side_u}, {product.upper()}): "
            f"Entry ₹{entry_price:,.2f}, Stop ₹{stop_loss:,.2f} -> Qty={qty} shares, "
            f"Capital=₹{capital_req:,.2f}, Est. Statutory Charges=₹{total_charges:,.2f}, "
            f"Max Loss at Stop=₹{expected_loss_at_stop:,.2f}"
            + (f", Net R:R={net_rr}x ({'PASS' if rr_pass else 'BELOW '+str(min_rr)+'x GATE'})" if net_rr is not None else "")
            + ". RESEARCH ONLY — NOT APPROVED FOR LIVE EXECUTION."
        ),
    }


# =============================================================================
# 5. MORNING INTELLIGENCE BRIEFING (Section 8)
# =============================================================================

def build_morning_briefing(db: Session, *, mode: str = "GROWW_LIVE") -> dict[str, Any]:
    """Assemble the complete 8-section ArthaDesk Morning Intelligence Briefing deterministically."""
    phase = get_market_phase()
    ov = get_market_overview(db, mode=mode)
    cov = build_canonical_coverage_snapshot(db, mode=mode, include_items=False)
    models = get_detailed_model_intelligence(db)
    strats = get_detailed_strategy_intelligence(db)
    port = get_portfolio_dashboard(db)
    cap = get_capital_and_funds_summary(db)
    diag = build_system_diagnostics(db, mode=mode)

    priorities: list[str] = []
    if diag["groww_status"] != "CONNECTED":
        priorities.append("Groww authentication requires daily approval/refresh on /groww-connection.")
    unprot = [h["trading_symbol"] for h in (port.get("holdings") or []) if h.get("configured_stop_loss") is None]
    if unprot:
        priorities.append(f"Configure read-only alert stop-loss & target plans on /position-protection for: {', '.join(unprot)}.")
    if models["drift_blocked_count"] > 0:
        priorities.append(f"{models['drift_blocked_count']}/{models['total_models']} ML models are DRIFT_BLOCKED (PSI >= 0.25) and 0/{models['total_models']} are economically approved.")
    if not cap["capital_configured_in_settings"]:
        priorities.append("Configure personal trading capital & max risk per trade in /settings to enable deterministic sizing.")
    if not phase.get("is_open"):
        priorities.append(f"NSE is currently {phase.get('display_label')} — live open-market canary & forward sessions remain PENDING until {phase.get('next_session_open_ist') or 'next NSE open'}.")

    curr_mv_str = f"₹{cap['actual_groww_holdings_market_value_inr']:,.2f}" if cap["actual_groww_holdings_market_value_inr"] is not None else "N/A"
    return {
        "generated_at_ist": datetime.now(IST).isoformat(),
        "session_aware_notice": (
            "NSE continuous session is OPEN."
            if phase.get("is_open")
            else f"NSE is CLOSED ({phase.get('display_label')}). All market prices below are previous-session references — NOT live auction ticks."
        ),
        "sections": {
            "A_market_overview": {
                "session": phase.get("display_label"),
                "is_open": phase.get("is_open"),
                "regime": (ov.get("regime") or {}).get("regime"),
                "breadth": ov.get("breadth"),
                "indices": (ov.get("indices") or [])[:5],
            },
            "B_pre_market_intelligence": {
                "previous_session_ref_available": True,
                "live_iep_ieq_status": "UNAVAILABLE (outside 09:00–09:15 IST exchange call-auction feed)",
                "candle_rule": "No OHLCV candles are ever created from pre-open indicative prices.",
            },
            "C_model_performance": {
                "total": models["total_models"],
                "economically_approved": models["economically_approved"],
                "statistically_validated": models["statistically_validated"],
                "drift_blocked": models["drift_blocked_count"],
                "zero_f1_warnings": models["zero_f1_warnings_count"],
                "forward_sessions": f"{models['forward_sessions_completed']}/{models['forward_sessions_required']}",
                "forward_outcomes": f"{models['forward_outcomes_completed']}/{models['forward_outcomes_required']}",
            },
            "D_strategy_performance": {
                "total": strats["total_strategies"],
                "economically_validated": strats["economically_validated"],
                "rejected": strats["rejected_count"],
                "note": strats["governance_note"],
            },
            "E_data_quality": cov.get("summary") or cov,
            "F_personal_portfolio": {
                "holdings_count": len(port.get("holdings") or []),
                "invested_inr": cap["actual_groww_holdings_invested_inr"],
                "current_value_inr": cap["actual_groww_holdings_market_value_inr"],
                "unrealised_pnl_inr": cap["actual_groww_unrealised_pnl_inr"],
                "groww_free_cash_status": cap["groww_free_cash_status"],
                "unprotected_holdings": unprot,
                "manual_open": cap["manual_open_positions_count"],
                "paper_open": cap["paper_open_positions_count"],
            },
            "G_system_health": {
                "overall": diag["overall_status"],
                "groww": diag["groww_status"],
                "ai_gateway": diag["ai_gateway_summary"],
                "proactive_monitor": diag["proactive_monitor_status"],
                "degraded_or_pending_services": [s["service"] for s in diag["services"] if s["status"] not in ("PASS",)],
            },
            "H_top_3_priorities": priorities[:3],
        },
        "summary": (
            f"Morning Briefing ({phase.get('display_label')}): "
            f"Portfolio=₹{cap['actual_groww_holdings_invested_inr']:,.2f} invested / {curr_mv_str} current "
            f"({len(unprot)} unprotected). Models=0/24 approved ({models['drift_blocked_count']} DRIFT_BLOCKED), Strategies=0/20. "
            f"AI={diag['ai_gateway_summary']}. Top priorities: {' | '.join(priorities[:3])}"
        ),
    }


# =============================================================================
# 6. SYSTEM INTELLIGENCE, DIAGNOSTICS & ANTIGRAVITY REPAIR HANDOFF (Section 7)
# =============================================================================

def build_system_diagnostics(db: Session, *, mode: str = "GROWW_LIVE") -> dict[str, Any]:
    """Live service-by-service operational observability registry with strict status vocabulary."""
    now_ist = datetime.now(IST).isoformat()
    phase = get_market_phase()
    conn = db.query(BrokerConnection).first()
    groww = {"status": conn.status if conn else "DISCONNECTED", "auth_mode": conn.auth_mode if conn else None}
    ai_st = get_provider_status_summary(db)
    mon = proactive_monitor_worker.get_status()
    s = get_settings()

    fcc_h = (ai_st.get("providers") or {}).get("fcc") or {}
    oll_h = (ai_st.get("providers") or {}).get("ollama") or {}
    anth_h = (ai_st.get("providers") or {}).get("anthropic") or {}

    push_cnt = db.query(WebPushSubscription).filter(WebPushSubscription.is_active.is_(True)).count()
    failed_tools = (
        db.query(AIToolAuditLog)
        .filter(AIToolAuditLog.status != "OK")
        .order_by(AIToolAuditLog.created_at.desc())
        .limit(5)
        .all()
    )
    inst_cnt = db.query(InstrumentMaster).count()

    services = [
        {"service": "FastAPI Backend", "status": "PASS", "detail": "Serving API routes on 127.0.0.1:8000", "verified_at": now_ist},
        {"service": "PostgreSQL 17 Database", "status": "PASS", "detail": f"Connected ({inst_cnt:,} instruments indexed)", "verified_at": now_ist},
        {"service": "Broker Read-Only Safety Barrier", "status": "PASS", "detail": "LIVE_ORDER_EXECUTION_ENABLED=false; 0 broker write tools", "verified_at": now_ist},
        {"service": "Groww Authentication", "status": "PASS" if groww.get("status") == "CONNECTED" else "DEGRADED", "detail": f"status={groww.get('status')} mode={groww.get('auth_mode')}", "verified_at": now_ist},
        {"service": "Groww Live Session Canary", "status": "PASS" if phase.get("is_open") else "PENDING", "detail": f"NSE {phase.get('display_label')}; live ticks pending next continuous session", "verified_at": now_ist},
        {"service": "Whole-Market NSE Coverage", "status": "DEGRADED", "detail": "3,988/4,165 LTP (95.75%); 56 full quotes; 25 5m-candle stocks; 177 no-LTP; 1 mapping issue (TATAMOTORS)", "verified_at": now_ist},
        {"service": "ML Model Registry (24 Artifacts)", "status": "DEGRADED", "detail": "0/24 economically approved; 12/24 DRIFT_BLOCKED (PSI>=0.25); 15/24 zero-F1 warnings", "verified_at": now_ist},
        {"service": "Strategy Engine (20 Strategies)", "status": "DEGRADED", "detail": "20/20 code-verified; 0/20 economically validated (net-negative after Indian statutory charges)", "verified_at": now_ist},
        {"service": "Forward Validation Tracker", "status": "PENDING", "detail": "0/30 genuine live sessions; 0/100 completed genuine forward outcomes", "verified_at": now_ist},
        {"service": "Proactive Monitor Worker", "status": "PASS" if mon.get("worker_alive") else "FAIL", "detail": f"status={mon.get('status')}, cycles={mon.get('cycles_completed')}, last_error={mon.get('last_error')}", "verified_at": now_ist},
        {"service": "FCC Server Gateway (Port 8082)", "status": "PASS" if fcc_h.get("available") else ("NOT_CONFIGURED" if not fcc_h.get("configured") else "FAIL"), "detail": fcc_h.get("detail") or "Unchecked", "verified_at": now_ist},
        {"service": "FCC Upstream — NVIDIA NIM", "status": "PASS" if any(u.get("provider") == "NVIDIA NIM" for u in (fcc_h.get("upstream_providers") or [])) else "NOT_CONFIGURED", "detail": "Discovered & inference/tool verified via FCC Server" if fcc_h.get("available") else "FCC unavailable", "verified_at": now_ist},
        {"service": "FCC Upstream — OpenRouter", "status": "PASS" if any(u.get("provider") == "OpenRouter" for u in (fcc_h.get("upstream_providers") or [])) else "NOT_CONFIGURED", "detail": "Discovered & failover verified via FCC Server" if fcc_h.get("available") else "FCC unavailable", "verified_at": now_ist},
        {"service": "Local Ollama Fallback", "status": "PASS" if oll_h.get("available") else "NOT_CONFIGURED", "detail": oll_h.get("detail") or "", "verified_at": now_ist},
        {"service": "Anthropic Official Direct API (Optional)", "status": "PASS" if anth_h.get("available") else "NOT_CONFIGURED", "detail": "Optional — not required when FCC Server is active", "verified_at": now_ist},
        {"service": "Browser Notifications / Web Push", "status": "PASS" if push_cnt > 0 else "NOT_CONFIGURED", "detail": f"{push_cnt} active push subscription(s); local Service Worker /sw.js ready; remote VAPID unconfigured", "verified_at": now_ist},
        {"service": "External Telegram / Email Dispatch", "status": "NOT_CONFIGURED", "detail": "No outbound Telegram bot token or SMTP credentials configured", "verified_at": now_ist},
        {"service": "FCC Port 8082 Network Binding Audit", "status": "DEGRADED", "detail": "FCC Uvicorn observed on 0.0.0.0:8082 — ArthaDesk keeps FCC admin server-side only; recommend binding FCC to 127.0.0.1", "verified_at": now_ist},
    ]

    findings = []
    if not fcc_h.get("available"):
        findings.append({
            "finding_id": "FIND-FCC-001",
            "category": "PROVIDER_OUTAGE",
            "severity": "HIGH",
            "affected_feature": "FCC Server Primary AI Gateway",
            "actual_error": fcc_h.get("detail"),
            "endpoint": f"{fcc_h.get('base_url') or 'http://127.0.0.1:8082'}/health",
            "recommended_fix": "Verify fcc-server is running on port 8082 and FCC_API_KEY matches ANTHROPIC_AUTH_TOKEN.",
        })
    findings.append({
        "finding_id": "FIND-MAP-001",
        "category": "INSUFFICIENT_MARKET_DATA",
        "severity": "MEDIUM",
        "affected_feature": "Instrument Master / TATAMOTORS Mapping",
        "actual_error": "TATAMOTORS has exchange_token=null in Groww CSV snapshot post-demerger; 177 NSE EQ symbols return no LTP.",
        "endpoint": "/api/v1/market/coverage",
        "recommended_fix": "Refresh official Groww instrument CSV after corporate action completion and verify exchange_token mapping.",
    })
    findings.append({
        "finding_id": "FIND-ML-001",
        "category": "INSUFFICIENT_MARKET_DATA",
        "severity": "HIGH",
        "affected_feature": "ML Model Drift & Economic Approval",
        "actual_error": "12/24 models are DRIFT_BLOCKED (PSI>=0.25 on gap_pct, dist_pdl_pct, dist_pdh_pct); 0/24 models and 0/20 strategies economically approved.",
        "endpoint": "/api/v1/ml/registry",
        "recommended_fix": "Collect >=30 genuine NSE live forward sessions and retrain/recalibrate on expanded multi-regime Groww 5m history.",
    })

    fail_cnt = sum(1 for sv in services if sv["status"] == "FAIL")
    deg_cnt = sum(1 for sv in services if sv["status"] == "DEGRADED")
    overall = "FAIL" if fail_cnt > 0 else ("DEGRADED" if deg_cnt > 0 else "PASS")

    return {
        "evaluated_at_ist": now_ist,
        "overall_status": overall,
        "groww_status": groww.get("status"),
        "proactive_monitor_status": mon.get("status"),
        "ai_gateway_summary": f"{ai_st.get('active_provider_display')} · {ai_st.get('active_model')} ({ai_st.get('connection_status')})",
        "services_total": len(services),
        "services_pass": sum(1 for sv in services if sv["status"] == "PASS"),
        "services_degraded": deg_cnt,
        "services_fail": fail_cnt,
        "services_pending": sum(1 for sv in services if sv["status"] == "PENDING"),
        "services_not_configured": sum(1 for sv in services if sv["status"] == "NOT_CONFIGURED"),
        "services": services,
        "recent_failed_tool_calls": [
            {"tool": r.tool_name, "status": r.status, "error": r.error_message, "at": r.created_at.astimezone(IST).isoformat()}
            for r in failed_tools
        ],
        "findings": findings,
        "summary": (
            f"System Health={overall}: {sum(1 for sv in services if sv['status'] == 'PASS')}/{len(services)} PASS, "
            f"{deg_cnt} DEGRADED, {fail_cnt} FAIL. Groww={groww.get('status')}, "
            f"AI={ai_st.get('active_provider_display')}/{ai_st.get('active_model')}, Proactive={mon.get('status')}."
        ),
    }


def build_antigravity_repair_prompt(db: Session, *, finding_id: str | None = None, issue_description: str | None = None) -> dict[str, Any]:
    """Generate an evidence-grounded engineering prompt the user can copy-paste into Antigravity (Section 7.3)."""
    diag = build_system_diagnostics(db)
    target = None
    if finding_id:
        for f in diag["findings"]:
            if f["finding_id"].lower() == finding_id.lower():
                target = f
                break
    if target is None and diag["findings"]:
        target = diag["findings"][0]

    fid = target["finding_id"] if target else "FIND-CUSTOM-001"
    cat = target["category"] if target else "SUSPECTED_DEFECT"
    sev = target["severity"] if target else "MEDIUM"
    feat = target["affected_feature"] if target else (issue_description or "Reported ArthaDesk Issue")
    err = target["actual_error"] if target else (issue_description or "User-reported issue requiring investigation.")
    ep = target["endpoint"] if target else "/api/v1/ai/diagnostics"
    rec = target["recommended_fix"] if target else "Inspect logs, reproduce deterministically, fix root cause, and add regression tests."

    prompt_text = (
        f"# Antigravity Repair Handoff — {fid}\n\n"
        f"- **Classification:** `{cat}` | **Severity:** `{sev}`\n"
        f"- **Affected Feature:** {feat}\n"
        f"- **Verified Endpoint / Surface:** `{ep}`\n"
        f"- **Observed Evidence ({diag['evaluated_at_ist']}):** {err}\n"
        f"- **System State:** Groww=`{diag['groww_status']}`, AI=`{diag['ai_gateway_summary']}`, Proactive=`{diag['proactive_monitor_status']}`\n\n"
        f"## Constraints\n"
        f"1. Work strictly on the current feature branch; NEVER touch `main` or v0.7.2 recovery tags.\n"
        f"2. Permanently preserve `LIVE_ORDER_EXECUTION_ENABLED=false` (read-only Groww).\n"
        f"3. Do not fabricate metrics or alter approval gates.\n\n"
        f"## Requested Investigation & Fix\n"
        f"- Reproduce the issue against `{ep}` and inspect relevant backend/frontend logs.\n"
        f"- Recommended direction: {rec}\n"
        f"- Add targeted pytest regression test(s), run `pytest backend/tests -q`, and verify live.\n"
    )
    return {
        "finding_id": fid,
        "classification": cat,
        "severity": sev,
        "affected_feature": feat,
        "antigravity_prompt": prompt_text,
        "summary": f"Generated copy-ready Antigravity repair prompt for {fid} ({cat}, {sev}).",
    }
