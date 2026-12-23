"""Whole-Market 6-Bucket Stock Selection & ML-Integrated Ranking Engine (v0.6.0 Part 8).

Six explicit buckets:
1. best_buy_candidates (BEST BUY CANDIDATES)
2. best_short_candidates (BEST SHORT CANDIDATES)
3. watchlist (WATCHLIST)
4. avoid_today (AVOID TODAY)
5. existing_holdings_action_required (EXISTING HOLDINGS — ACTION REQUIRED)
6. no_trade_candidates (NO-TRADE CANDIDATES)

Never ranks missing-data instruments as weak stocks. Never marks DEMO_FEED predictions as live-actionable.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.config import IST
from app.models.tables import InstrumentMaster, MarketObservation, OHLCVCandle
from app.quant.data_quality import CandleBar, filter_continuous_session_bars
from app.quant.decision_engine import evaluate_universe_decisions
from app.quant.ml.features import extract_entry_features_series
from app.quant.ml.inference import predict_calibrated
from app.quant.strategies.intraday_suite import check_indian_short_eligibility, evaluate_any_intraday_strategy
from app.services.data_mode import CANDLE_SOURCES_BY_MODE, OBSERVATION_SOURCES_BY_MODE, resolve_request_mode
from app.services.portfolio_service import evaluate_holding_review

CORE_LONG_STRATEGIES = [
    "orb_breakout_v1",
    "orb_retest_v1",
    "vwap_pullback_v1",
    "ema_trend_v1",
    "volume_breakout_v1",
    "pdh_breakout_long_v1",
    "gap_and_go_long_v1",
    "support_bounce_long_v1",
    "momentum_continuation_long_v1",
]

CORE_SHORT_STRATEGIES = [
    "orb_breakdown_short_v1",
    "vwap_rejection_short_v1",
    "ema_bearish_trend_short_v1",
    "pdl_breakdown_short_v1",
    "failed_bullish_breakout_short_v1",
    "volume_breakdown_short_v1",
    "gap_down_continuation_short_v1",
    "resistance_rejection_short_v1",
    "momentum_continuation_short_v1",
]


def build_whole_market_ranking(
    db: Session,
    *,
    mode: str | None = None,
    stage: int = 1,
    interval: str = "5m",
) -> dict[str, Any]:
    active_mode = resolve_request_mode(db, mode)
    dec_pack = evaluate_universe_decisions(db, mode=active_mode, stage=stage, interval=interval)
    decisions = dec_pack.get("decisions", [])
    nifty_regime = dec_pack.get("nifty_regime", "UNCERTAIN")
    candle_sources = CANDLE_SOURCES_BY_MODE[active_mode]
    obs_sources = OBSERVATION_SOURCES_BY_MODE[active_mode]

    universe_total = len(decisions)
    insufficient_count = 0
    failed_validation_count = 0
    latest_obs_ts: str | None = None

    best_buy: list[dict[str, Any]] = []
    best_short: list[dict[str, Any]] = []
    watchlist: list[dict[str, Any]] = []
    avoid_today: list[dict[str, Any]] = []
    no_trade: list[dict[str, Any]] = []

    for dec in decisions:
        sym = dec["symbol"]
        if dec.get("classification") == "INSUFFICIENT DATA" or dec.get("data_quality") == "UNAVAILABLE":
            insufficient_count += 1
            continue
        if dec.get("data_quality") in ("INVALID", "STALE"):
            failed_validation_count += 1

        ts = dec.get("observation_timestamp")
        if ts and (latest_obs_ts is None or ts > latest_obs_ts):
            latest_obs_ts = ts

        inst = db.query(InstrumentMaster).filter_by(exchange=dec.get("exchange", "NSE"), segment="CASH", trading_symbol=sym).first()
        bars: list[CandleBar] = []
        if inst:
            c_rows = (
                db.query(OHLCVCandle)
                .filter(OHLCVCandle.instrument_id == inst.id, OHLCVCandle.interval == interval, OHLCVCandle.source.in_(candle_sources))
                .order_by(OHLCVCandle.timestamp.desc())
                .limit(80)
                .all()
            )
            c_rows.reverse()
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
                    data_classification=r.data_classification,
                    quality_status=r.quality_status,
                )
                for r in c_rows
            ]
            bars, _ = filter_continuous_session_bars(raw_bars)

        short_elig = check_indian_short_eligibility(
            symbol=sym,
            exchange=dec.get("exchange", "NSE"),
            is_halted=bool(inst.is_halted) if inst else False,
            is_active=bool(inst.is_active) if inst else True,
            ltp=dec.get("reference_price"),
            upper_circuit=float(inst.upper_circuit) if (inst and inst.upper_circuit) else None,
        )

        long_hits = []
        short_hits = []
        ml_long = None
        ml_short = None
        if bars:
            for code in CORE_LONG_STRATEGIES:
                r = evaluate_any_intraday_strategy(code, sym, bars, exchange=dec.get("exchange", "NSE"), regime=nifty_regime)
                if r.state in ("CONFIRMED BY RULES", "POTENTIAL BUY"):
                    long_hits.append({"strategy": code, "state": r.state, "entry": r.entry_reference, "stop_loss": r.stop_loss, "target_2": r.target_2})
            for code in CORE_SHORT_STRATEGIES:
                r = evaluate_any_intraday_strategy(code, sym, bars, exchange=dec.get("exchange", "NSE"), regime=nifty_regime, eligibility=short_elig)
                if r.state in ("CONFIRMED BY RULES", "POTENTIAL SELL"):
                    short_hits.append({"strategy": code, "state": r.state, "entry": r.entry_reference, "stop_loss": r.stop_loss, "target_2": r.target_2})
            if len(bars) >= 26:
                f_ser = extract_entry_features_series(bars)
                if f_ser and f_ser[-1]:
                    ml_long = predict_calibrated(db, task_type="ENTRY_LONG", features=f_ser[-1], data_mode=active_mode)
                    ml_short = predict_calibrated(db, task_type="ENTRY_SHORT", features=f_ser[-1], data_mode=active_mode)

        ref_px = dec.get("reference_price")
        sl_px = dec.get("stop_loss")
        t_zones = dec.get("target_zones")
        t_vals: list[float] = []
        if isinstance(t_zones, dict):
            t_vals = [float(v) for v in t_zones.values() if v is not None]
        elif isinstance(t_zones, (list, tuple)):
            t_vals = [float(v) for v in t_zones if v is not None]
        exp_net_rr = None
        if ref_px and sl_px and t_vals:
            risk = abs(float(ref_px) - float(sl_px))
            rew = abs(float(t_vals[-1]) - float(ref_px))
            if risk > 0:
                exp_net_rr = round(rew / risk, 2)

        ml_prob = (
            (ml_long.get("calibrated_probability") if ml_long else None)
            if (dec.get("composite_score") or 0) >= 0
            else (ml_short.get("calibrated_probability") if ml_short else None)
        )
        ml_status = (
            (ml_long.get("approval_status") if ml_long else "MODEL NOT VALIDATED")
            if (dec.get("composite_score") or 0) >= 0
            else (ml_short.get("approval_status") if ml_short else "MODEL NOT VALIDATED")
        )

        model_econ_approved = ml_status == "ECONOMICALLY VALIDATED"
        strategy_econ_approved = False  # 0/20 strategies economically validated; never manufacture approval
        actionable_approved = model_econ_approved and strategy_econ_approved

        if dec.get("direction_bias") == "BUY":
            order_action_label = "BUY_OPEN_LONG" if actionable_approved else "WATCH_LONG_UNAPPROVED"
        else:
            order_action_label = (
                ("OPEN_SHORT" if actionable_approved else "WATCH_SHORT_UNAPPROVED")
                if short_elig["eligible_for_paper_short"]
                else "BLOCKED"
            )

        card = {
            "symbol": sym,
            "company_name": dec.get("company_name"),
            "exchange": dec.get("exchange", "NSE"),
            "sector": dec.get("sector"),
            "reference_price": ref_px,
            "change_pct": dec.get("change_pct"),
            "composite_score": dec.get("composite_score"),
            "classification": dec.get("classification"),
            "data_quality": dec.get("data_quality"),
            "provider": dec.get("provider"),
            "observation_timestamp": ts,
            "market_regime": nifty_regime,
            "live_actionable": False,
            "actionable_recommendation": actionable_approved,
            "strategy_approval_status": "ECONOMICALLY VALIDATED" if strategy_econ_approved else "NOT VALIDATED (RESEARCH ONLY)",
            "order_action": order_action_label,
            "long_strategy_hits": long_hits,
            "short_strategy_hits": short_hits,
            "short_eligibility": short_elig,
            "ml_long_probability": ml_long.get("calibrated_probability") if ml_long else None,
            "ml_short_probability": ml_short.get("calibrated_probability") if ml_short else None,
            "ml_probability": ml_prob,
            "ml_approval_status": ml_status,
            "ml_uncertainty_note": (ml_long.get("uncertainty_warning") if (dec.get("composite_score") or 0) >= 0 and ml_long else (ml_short.get("uncertainty_warning") if ml_short else None)),
            "expected_rr": exp_net_rr,
            "supporting_reasons": (dec.get("supporting_reasons") or [])[:3],
            "contradicting_reasons": (dec.get("contradicting_reasons") or [])[:3],
            "entry_zone": dec.get("entry_zone"),
            "stop_loss": sl_px,
            "target_zones": t_zones,
            "invalidation_conditions": dec.get("conditions_to_change") or ["Breach of protective stop-loss or volume/VWAP failure"],
        }

        if dec.get("data_quality") in ("INVALID", "STALE"):
            avoid_today.append(card)
        elif dec.get("classification") == "NO TRADE":
            no_trade.append(card)
        elif dec.get("classification") in ("CONSIDER", "WATCH") and (dec.get("composite_score") or 0) > 0:
            # Strict v0.7.5 governance: only economically approved models + strategies enter best_buy;
            # unapproved setups stay strictly in watchlist (never misleadingly promoted as BUY_LONG!).
            if actionable_approved and (dec.get("classification") == "CONSIDER" or long_hits):
                best_buy.append(card)
            else:
                watchlist.append(card)
        elif (dec.get("composite_score") or 0) <= -20 and short_elig["eligible_for_paper_short"] and (short_hits or dec.get("direction_bias") == "SELL"):
            if actionable_approved:
                best_short.append(card)
            else:
                watchlist.append(card)
        elif dec.get("classification") == "AVOID":
            avoid_today.append(card)
        else:
            watchlist.append(card)

    best_buy.sort(key=lambda x: (len(x["long_strategy_hits"]), x["ml_long_probability"] or 0.0, x["composite_score"] or -999), reverse=True)
    best_short.sort(key=lambda x: (len(x["short_strategy_hits"]), x["ml_short_probability"] or 0.0, -(x["composite_score"] or 999)), reverse=True)
    watchlist.sort(key=lambda x: abs(x["composite_score"] or 0), reverse=True)

    holding_review = evaluate_holding_review(db)
    holdings_needing_action = [
        r for r in holding_review.get("reviews", []) if r.get("classification") != "HOLD / THESIS INTACT"
    ]

    stocks_scanned = universe_total - insufficient_count
    coverage_pct = round(stocks_scanned / universe_total * 100.0, 1) if universe_total > 0 else 0.0
    coverage_warning = (
        f"Partial universe coverage: only {stocks_scanned}/{universe_total} ({coverage_pct}%) instruments have valid {active_mode} observations. "
        f"{insufficient_count} missing instruments are excluded from ranking (never ranked as weak stocks)."
        if coverage_pct < 50.0
        else None
    )

    return {
        "data_mode": active_mode,
        "data_mode_info": dec_pack.get("data_mode_info"),
        "timeframe": interval,
        "current_regime": nifty_regime,
        "coverage": {
            "universe_total": universe_total,
            "stocks_scanned": stocks_scanned,
            "data_coverage_pct": coverage_pct,
            "missing_instruments_count": insufficient_count,
            "failed_validation_count": failed_validation_count,
            "coverage_warning": coverage_warning,
        },
        "last_update_time": latest_obs_ts,
        "methodology": (
            "6-Bucket Whole-Market Ranking combining Data Quality Gate, Liquidity, Regime, Relative Strength, "
            "20-Strategy Intraday Suite, Calibrated ML Entry Probabilities (when validated), and Central Risk Veto. "
            "DEMO_FEED predictions are strictly non-actionable for real orders."
        ),
        "rankings": {
            "best_buy_candidates": best_buy,
            "best_long_candidates": best_buy,  # backwards-compatible alias
            "best_short_candidates": best_short,
            "watchlist": watchlist,
            "best_watchlist_candidates": watchlist,  # backwards-compatible alias
            "avoid_today": avoid_today,
            "stocks_to_avoid": avoid_today,  # backwards-compatible alias
            "existing_holdings_action_required": holdings_needing_action,
            "holdings_requiring_review": holdings_needing_action,  # backwards-compatible alias
            "no_trade_candidates": no_trade,
        },
        "generated_at": datetime.now(timezone.utc).astimezone(IST).isoformat(),
    }
