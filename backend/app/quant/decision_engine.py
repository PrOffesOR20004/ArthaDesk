"""Central Stock Decision Intelligence Engine (Part 6).

Evaluates Indian equities consistently across all relevant pages using transparent, auditable factors:
  Trend | Momentum | Volume | Market Regime | Relative Strength | Liquidity | Risk

Classifications:
  CONSIDER | WATCH | AVOID | HOLD / REVIEW | INSUFFICIENT DATA | NO TRADE

Strict Honesty & Safety:
- Never invents fundamentals, analyst estimates, valuation ratios, or news.
- A score is NEVER presented as a probability of profit.
- Central Risk Veto holds final authority.
- Invalid, stale, delayed, historical, or simulated data NEVER produces live actionable recommendations.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.models.tables import ActualGrowwHolding, InstrumentMaster, MarketIndexSnapshot, MarketObservation, OHLCVCandle, UserSetting
from app.quant.accuracy_engine import evaluate_instrument_accuracy
from app.quant.costs import CostSchedule
from app.quant.data_quality import CandleBar
from app.quant.indicators import (
    compute_adx,
    compute_atr,
    compute_bollinger_bands,
    compute_ema,
    compute_macd,
    compute_relative_volume,
    compute_rsi,
    compute_support_resistance,
    compute_vwap,
)
from app.quant.market_regime import detect_market_regime
from app.quant.risk_engine import RiskProfile, TradeCandidateInput, evaluate_risk_and_trade_plan
from app.services.data_mode import (
    CANDLE_SOURCES_BY_MODE,
    INDEX_SOURCES_BY_MODE,
    OBSERVATION_SOURCES_BY_MODE,
    get_mode_info,
    resolve_request_mode,
)


def _get_user_prefs(settings_row: UserSetting | None) -> dict[str, Any]:
    if not settings_row or not isinstance(settings_row.cost_config, dict):
        return {}
    prefs = settings_row.cost_config.get("preferences")
    return dict(prefs) if isinstance(prefs, dict) else {}


def evaluate_stock_decision(
    db: Session,
    inst: InstrumentMaster,
    *,
    mode: str,
    interval: str = "5m",
    nifty_change_pct: float | None = None,
    nifty_regime: str = "UNCERTAIN",
    sector_avg_change_pct: float | None = None,
    is_held_in_groww: bool = False,
    settings_row: UserSetting | None = None,
) -> dict[str, Any]:
    mode_info = get_mode_info(mode)
    obs_sources = OBSERVATION_SOURCES_BY_MODE[mode]
    candle_sources = CANDLE_SOURCES_BY_MODE[mode]
    peer_sources = (
        OBSERVATION_SOURCES_BY_MODE["GROWW_LIVE"]
        if mode == "DEMO_FEED"
        else OBSERVATION_SOURCES_BY_MODE["DEMO_FEED"]
    )
    iv_mins = {"1m": 1, "5m": 5, "15m": 15, "1d": 1440}.get(interval, 5)

    obs = (
        db.query(MarketObservation)
        .filter(MarketObservation.instrument_id == inst.id, MarketObservation.source.in_(obs_sources))
        .order_by(MarketObservation.received_at.desc())
        .first()
    )
    peer_obs = (
        db.query(MarketObservation)
        .filter(MarketObservation.instrument_id == inst.id, MarketObservation.source.in_(peer_sources))
        .order_by(MarketObservation.received_at.desc())
        .first()
    )
    c_rows = (
        db.query(OHLCVCandle)
        .filter(
            OHLCVCandle.instrument_id == inst.id,
            OHLCVCandle.interval == interval,
            OHLCVCandle.source.in_(candle_sources),
        )
        .order_by(OHLCVCandle.timestamp.desc())
        .limit(250)
        .all()
    )
    c_rows.reverse()
    bars = [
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

    accuracy = evaluate_instrument_accuracy(
        inst, obs, bars, mode=mode, interval_minutes=iv_mins, peer_obs=peer_obs
    )
    quality = accuracy["quality_classification"]
    prefs = _get_user_prefs(settings_row)
    excluded_stocks = {s.upper() for s in prefs.get("excluded_stocks", [])}
    min_liq = (
        float(settings_row.min_liquidity_traded_value)
        if (settings_row and settings_row.min_liquidity_traded_value is not None)
        else 10_000_000.0
    )

    # Insufficient data / invalid / stale fail-closed early
    if len(bars) < 25 or quality in ("UNAVAILABLE", "INVALID", "STALE"):
        classification = "HOLD / REVIEW" if is_held_in_groww else ("NO TRADE" if quality in ("INVALID", "STALE") else "INSUFFICIENT DATA")
        return {
            "symbol": inst.trading_symbol,
            "company_name": inst.company_name,
            "exchange": inst.exchange,
            "sector": inst.sector or "Unclassified",
            "reference_price": float(obs.ltp) if obs else (bars[-1].close if bars else None),
            "provider": mode_info["provider_name"] if (obs or bars) else "UNAVAILABLE",
            "observation_timestamp": accuracy["observation_timestamp"],
            "retrieval_timestamp": accuracy["retrieval_timestamp"],
            "data_mode": mode,
            "data_classification": mode_info["data_classification"] if (obs or bars) else "UNAVAILABLE",
            "data_quality": quality,
            "source_verification_label": accuracy["source_verification_label"],
            "analysis_timeframe": interval,
            "classification": classification,
            "live_actionable": False,
            "live_action_status": "WAIT / NO TRADE",
            "supporting_reasons": [],
            "contradicting_reasons": accuracy["reasons"] or [f"Insufficient completed {interval} bars ({len(bars)} < 25 required)."],
            "factor_assessments": {},
            "composite_score": None,
            "score_disclaimer": "Transparent factor summary — NOT a probability of profit.",
            "entry_zone": None,
            "stop_loss": None,
            "target_zones": None,
            "risk_reward_net": None,
            "risk_veto_passed": False,
            "main_risks": ["Missing, stale, or invalid market data blocks automated evaluation."],
            "conditions_to_change": [f"Sync valid {interval} observations with complete OHLCV and volume."],
            "fundamentals_status": "UNAVAILABLE — Fundamental ratios, earnings estimates, and corporate filings are not supplied by the active feed (never fabricated).",
        }

    # Compute full technical indicator suite
    closes = [b.close for b in bars]
    last_close = closes[-1]
    ref_price = float(obs.ltp) if obs else last_close

    ema9 = compute_ema(closes, 9)[-1]
    ema21 = compute_ema(closes, 21)[-1]
    ema50 = compute_ema(closes, 50)[-1]
    ema200 = compute_ema(closes, 200)[-1] if len(closes) >= 200 else None
    rsi14 = compute_rsi(closes, 14)[-1]
    macd_pack = compute_macd(closes)
    macd_val = macd_pack["macd"][-1]
    macd_sig = macd_pack["signal"][-1]
    macd_hist = macd_pack["histogram"][-1]
    vwap_val = compute_vwap(bars)[-1]
    atr14 = compute_atr(bars, 14)[-1]
    adx_pack = compute_adx(bars, 14)
    adx14 = adx_pack["adx"][-1]
    pdi14 = adx_pack["plus_di"][-1]
    mdi14 = adx_pack["minus_di"][-1]
    bb = compute_bollinger_bands(closes, 20, 2.0)
    bb_width = bb["width_pct"][-1]
    rvol_res = compute_relative_volume(bars[-1], bars)
    sr = compute_support_resistance(bars)
    stock_regime = detect_market_regime(bars).regime

    supporting: list[str] = []
    contradicting: list[str] = []
    main_risks: list[str] = []
    conditions_to_change: list[str] = []

    # --- 1. TREND (-25..+25) ---
    trend_score = 0.0
    trend_notes: list[str] = []
    if ema9 is not None and ema21 is not None:
        if last_close > ema9 > ema21:
            trend_score += 12.0
            trend_notes.append(f"Bullish EMA stack (Close ₹{last_close:.2f} > EMA9 ₹{ema9:.2f} > EMA21 ₹{ema21:.2f})")
            supporting.append("Price trading above aligned EMA 9/21 stack.")
        elif last_close < ema9 < ema21:
            trend_score -= 12.0
            trend_notes.append(f"Bearish EMA stack (Close ₹{last_close:.2f} < EMA9 ₹{ema9:.2f} < EMA21 ₹{ema21:.2f})")
            contradicting.append("Price below bearish EMA 9/21 stack.")
    if ema50 is not None:
        if last_close > ema50:
            trend_score += 6.0
            trend_notes.append(f"Above EMA50 (₹{ema50:.2f})")
        else:
            trend_score -= 6.0
            trend_notes.append(f"Below EMA50 (₹{ema50:.2f})")
    if ema200 is not None:
        if last_close > ema200:
            trend_score += 4.0
            trend_notes.append(f"Above EMA200 (₹{ema200:.2f})")
        else:
            trend_score -= 4.0
            trend_notes.append(f"Below EMA200 (₹{ema200:.2f})")
    if vwap_val is not None:
        if last_close >= vwap_val:
            trend_score += 3.0
            trend_notes.append(f"Above session VWAP (₹{vwap_val:.2f})")
        else:
            trend_score -= 3.0
            trend_notes.append(f"Below session VWAP (₹{vwap_val:.2f})")
    else:
        trend_notes.append("VWAP unavailable (missing bar volume)")

    # --- 2. MOMENTUM (-20..+20) ---
    mom_score = 0.0
    mom_notes: list[str] = []
    if rsi14 is not None:
        if 52 <= rsi14 <= 70:
            mom_score += 10.0
            mom_notes.append(f"Healthy bullish RSI(14)={rsi14:.1f}")
            supporting.append(f"Constructive bullish RSI(14) at {rsi14:.1f}.")
        elif rsi14 > 75:
            mom_score -= 4.0
            mom_notes.append(f"Overbought RSI(14)={rsi14:.1f}")
            main_risks.append(f"Short-term exhaustion risk (RSI {rsi14:.1f} > 75).")
        elif rsi14 < 35:
            mom_score -= 10.0
            mom_notes.append(f"Weak/oversold RSI(14)={rsi14:.1f}")
            contradicting.append(f"Weak momentum (RSI(14)={rsi14:.1f}).")
        else:
            mom_notes.append(f"Neutral RSI(14)={rsi14:.1f}")
    if macd_val is not None and macd_sig is not None and macd_hist is not None:
        if macd_val > macd_sig and macd_hist > 0:
            mom_score += 6.0
            mom_notes.append(f"MACD bullish ({macd_val:.2f} > signal {macd_sig:.2f})")
        elif macd_val < macd_sig and macd_hist < 0:
            mom_score -= 6.0
            mom_notes.append(f"MACD bearish ({macd_val:.2f} < signal {macd_sig:.2f})")
    if adx14 is not None and pdi14 is not None and mdi14 is not None:
        if adx14 >= 22 and pdi14 > mdi14:
            mom_score += 4.0
            mom_notes.append(f"Strong bullish directional strength (ADX={adx14:.1f})")
        elif adx14 >= 22 and mdi14 > pdi14:
            mom_score -= 4.0
            mom_notes.append(f"Strong bearish directional strength (ADX={adx14:.1f})")

    # --- 3. VOLUME (-15..+15) ---
    vol_score = 0.0
    vol_notes: list[str] = []
    if rvol_res.available and rvol_res.relative_volume is not None:
        if rvol_res.relative_volume >= 1.5:
            vol_score = 12.0 if trend_score >= 0 else -12.0
            vol_notes.append(f"RVOL expansion {rvol_res.relative_volume:.2f}x ({rvol_res.method})")
            supporting.append(f"Confirmed relative volume expansion ({rvol_res.relative_volume:.2f}x).")
        elif rvol_res.relative_volume >= 0.9:
            vol_score = 4.0 if trend_score >= 0 else -4.0
            vol_notes.append(f"Normal RVOL {rvol_res.relative_volume:.2f}x")
        else:
            vol_score = -4.0
            vol_notes.append(f"Sub-average RVOL {rvol_res.relative_volume:.2f}x")
            contradicting.append(f"Below-average volume participation (RVOL {rvol_res.relative_volume:.2f}x).")
    else:
        vol_notes.append("Relative volume unavailable")
        main_risks.append("Missing volume confirmation blocks volume-gated setups.")

    # --- 4. MARKET REGIME (-15..+15) ---
    reg_to_use = nifty_regime if nifty_regime != "UNCERTAIN" else stock_regime
    regime_score = 0.0
    if reg_to_use == "TRENDING_BULLISH":
        regime_score = 12.0
        supporting.append("Broad market regime is TRENDING_BULLISH.")
    elif reg_to_use == "TRENDING_BEARISH":
        regime_score = -12.0
        contradicting.append("Broad market regime is TRENDING_BEARISH (headwind for longs).")
        main_risks.append("Counter-trend long entries carry heightened stop-out risk in bearish regime.")
    elif reg_to_use == "HIGH_VOLATILITY":
        regime_score = -8.0
        main_risks.append("HIGH_VOLATILITY regime increases whipsaw & slippage risk.")

    # --- 5. RELATIVE STRENGTH (-10..+10) ---
    rs_score = 0.0
    rs_notes: list[str] = []
    stock_chg = obs.change_pct if obs else None
    rs_vs_nifty = (
        round(stock_chg - nifty_change_pct, 2)
        if (stock_chg is not None and nifty_change_pct is not None)
        else None
    )
    if rs_vs_nifty is not None:
        if rs_vs_nifty >= 0.5:
            rs_score = 8.0
            rs_notes.append(f"Outperforming NIFTY by +{rs_vs_nifty:.2f}%")
            supporting.append(f"Positive relative strength vs NIFTY (+{rs_vs_nifty:.2f}%).")
        elif rs_vs_nifty <= -0.5:
            rs_score = -8.0
            rs_notes.append(f"Underperforming NIFTY by {rs_vs_nifty:.2f}%")
            contradicting.append(f"Negative relative strength vs NIFTY ({rs_vs_nifty:.2f}%).")
        else:
            rs_notes.append(f"In-line with NIFTY ({rs_vs_nifty:+.2f}%)")
    else:
        rs_notes.append("NIFTY benchmark comparison unavailable")
    if sector_avg_change_pct is not None:
        rs_notes.append(f"Sector ({inst.sector}) avg: {sector_avg_change_pct:+.2f}%")

    # --- 6. LIQUIDITY (-10..+10) ---
    liq_score = 0.0
    traded_val = float(obs.traded_value) if (obs and obs.traded_value is not None) else None
    spread_pct = (
        round(float((obs.ask_price - obs.bid_price) / obs.ltp * 100), 3)
        if (obs and obs.bid_price and obs.ask_price and obs.ltp > 0)
        else None
    )
    if traded_val is not None:
        if traded_val >= min_liq:
            liq_score = 8.0
            liq_note = f"Traded value ₹{traded_val / 1e7:.2f} Cr meets minimum ₹{min_liq / 1e7:.2f} Cr"
        else:
            liq_score = -10.0
            liq_note = f"Low liquidity: ₹{traded_val / 1e7:.2f} Cr < ₹{min_liq / 1e7:.2f} Cr minimum"
            contradicting.append(liq_note)
            main_risks.append("Low liquidity increases slippage risk.")
    else:
        liq_note = "Traded value unavailable"

    # --- 7. RISK & CENTRAL RISK VETO (-15..+5) ---
    atr_val = atr14 if (atr14 and atr14 > 0) else max(ref_price * 0.006, 1.0)
    direction = "BUY" if (trend_score + mom_score) >= 0 else "SELL"
    stop_price = round(ref_price - 1.5 * atr_val, 2) if direction == "BUY" else round(ref_price + 1.5 * atr_val, 2)
    t1_price = round(ref_price + 2.0 * atr_val, 2) if direction == "BUY" else round(ref_price - 2.0 * atr_val, 2)
    t2_price = round(ref_price + 3.5 * atr_val, 2) if direction == "BUY" else round(ref_price - 3.5 * atr_val, 2)

    risk_profile = RiskProfile(
        total_trading_capital=(
            settings_row.total_trading_capital
            if (settings_row and settings_row.total_trading_capital is not None)
            else Decimal("100000")
        ),
        available_capital=(
            settings_row.available_capital
            if (settings_row and settings_row.available_capital is not None)
            else Decimal("100000")
        ),
        max_risk_per_trade_amount=(
            settings_row.max_risk_per_trade_amount
            if (settings_row and settings_row.max_risk_per_trade_amount is not None)
            else Decimal("1000")
        ),
        min_net_rr_ratio=(
            settings_row.min_net_rr_ratio
            if (settings_row and settings_row.min_net_rr_ratio is not None)
            else 2.0
        ),
        min_liquidity_traded_value=Decimal(str(min_liq)),
    )
    risk_plan = evaluate_risk_and_trade_plan(
        TradeCandidateInput(
            symbol=inst.trading_symbol,
            exchange=inst.exchange,
            direction=direction,
            strategy_code="decision_intelligence_v1",
            entry_price=Decimal(str(ref_price)),
            stop_loss=Decimal(str(stop_price)),
            stop_method="1.5x ATR(14) structural invalidation",
            target_1=Decimal(str(t1_price)),
            target_2=Decimal(str(t2_price)),
            product="INTRADAY",
            data_fresh=(quality not in ("STALE", "INVALID", "UNAVAILABLE")),
            volume_available=rvol_res.available,
            candle_complete=True,
            traded_value=Decimal(str(traded_val)) if traded_val is not None else None,
            spread_pct=spread_pct,
        ),
        risk_profile,
        CostSchedule(),
    )
    risk_score = 5.0 if risk_plan.approved else -10.0
    if not risk_plan.approved:
        main_risks.extend(risk_plan.veto_reasons[:3])

    composite = round(trend_score + mom_score + vol_score + regime_score + rs_score + liq_score + risk_score, 1)

    # Final Decision Classification (NEVER forces every stock into BUY or AVOID!)
    if inst.trading_symbol in excluded_stocks:
        classification = "AVOID"
        contradicting.append("Stock is in user's Excluded Stocks list (Settings).")
    elif is_held_in_groww:
        classification = "HOLD / REVIEW"
        conditions_to_change.append("Inspect Holding Review Dashboard for concentration, thesis, and stop-loss rules.")
    elif quality in ("WARNING", "INVALID", "STALE"):
        classification = "NO TRADE"
        contradicting.append(f"Data accuracy classification is {quality}; trade decisions blocked.")
    elif not risk_plan.approved and composite < -15:
        classification = "AVOID"
    elif composite >= 28 and risk_plan.approved and quality == "VERIFIED" and mode == "GROWW_LIVE":
        classification = "CONSIDER"
    elif composite >= 22:
        # In DEMO_FEED / HISTORICAL / SIMULATION, constructive setups are capped at WATCH or CONSIDER (eval-only)
        classification = "CONSIDER" if (risk_plan.approved and mode == "DEMO_FEED") else "WATCH"
        if mode != "GROWW_LIVE":
            main_risks.append(f"{mode_info['label']} ({mode_info['data_classification']}): delayed/non-live feed — live execution blocked (WAIT / NO TRADE).")
    elif composite <= -22:
        classification = "AVOID"
    elif abs(composite) < 10:
        classification = "NO TRADE"
    else:
        classification = "WATCH"

    if classification != "CONSIDER":
        conditions_to_change.append("Requires aligned EMA 9/21/50 trend, confirmed RVOL >= 1.5x, favourable market regime, and Net R:R >= 1:2 after costs.")
    else:
        conditions_to_change.append(f"Invalidated if price breaches stop-loss ₹{stop_price:.2f} or market regime deteriorates.")

    live_actionable = classification == "CONSIDER" and mode == "GROWW_LIVE" and quality == "VERIFIED" and risk_plan.approved

    return {
        "symbol": inst.trading_symbol,
        "company_name": inst.company_name,
        "exchange": inst.exchange,
        "sector": inst.sector or "Unclassified",
        "reference_price": ref_price,
        "change_pct": stock_chg,
        "provider": mode_info["provider_name"],
        "observation_timestamp": accuracy["observation_timestamp"],
        "retrieval_timestamp": accuracy["retrieval_timestamp"],
        "data_mode": mode,
        "data_classification": mode_info["data_classification"],
        "data_quality": quality,
        "source_verification_label": accuracy["source_verification_label"],
        "analysis_timeframe": interval,
        "classification": classification,
        "direction_bias": direction,
        "live_actionable": live_actionable,
        "live_action_status": "CONSIDER" if live_actionable else "WAIT / NO TRADE",
        "composite_score": composite,
        "score_disclaimer": (
            "Experimental multi-factor summary (-100 to +100) for personal analysis only. "
            "NOT a probability of profit and NOT SEBI-registered investment advice."
        ),
        "factor_assessments": {
            "trend": {"score": round(trend_score, 1), "max": 25, "summary": "; ".join(trend_notes) or "Neutral"},
            "momentum": {"score": round(mom_score, 1), "max": 20, "summary": "; ".join(mom_notes) or "Neutral"},
            "volume": {"score": round(vol_score, 1), "max": 15, "summary": "; ".join(vol_notes)},
            "market_regime": {"score": round(regime_score, 1), "max": 15, "summary": f"Regime: {reg_to_use}"},
            "relative_strength": {"score": round(rs_score, 1), "max": 10, "summary": "; ".join(rs_notes)},
            "liquidity": {"score": round(liq_score, 1), "max": 10, "summary": liq_note + (f" · Spread: {spread_pct}%" if spread_pct is not None else "")},
            "risk": {
                "score": round(risk_score, 1),
                "max": 5,
                "summary": f"Risk Veto: {'APPROVED' if risk_plan.approved else 'VETOED'} · Net R:R {risk_plan.net_rr or 'N/A'}",
            },
        },
        "indicators": {
            "ema9": round(ema9, 2) if ema9 is not None else None,
            "ema21": round(ema21, 2) if ema21 is not None else None,
            "ema50": round(ema50, 2) if ema50 is not None else None,
            "ema200": round(ema200, 2) if ema200 is not None else None,
            "rsi14": round(rsi14, 2) if rsi14 is not None else None,
            "macd": round(macd_val, 3) if macd_val is not None else None,
            "macd_signal": round(macd_sig, 3) if macd_sig is not None else None,
            "macd_histogram": round(macd_hist, 3) if macd_hist is not None else None,
            "vwap": round(vwap_val, 2) if vwap_val is not None else None,
            "atr14": round(atr14, 2) if atr14 is not None else None,
            "adx14": round(adx14, 2) if adx14 is not None else None,
            "bb_width_pct": round(bb_width, 3) if bb_width is not None else None,
            "rvol": rvol_res.relative_volume if rvol_res.available else None,
            "prev_day_high": sr["prev_day_high"],
            "prev_day_low": sr["prev_day_low"],
            "supports": sr["supports"],
            "resistances": sr["resistances"],
        },
        "supporting_reasons": supporting,
        "contradicting_reasons": contradicting,
        "entry_zone": {"min": round(ref_price * 0.998, 2), "max": round(ref_price * 1.002, 2)} if classification in ("CONSIDER", "WATCH") else None,
        "stop_loss": stop_price if classification in ("CONSIDER", "WATCH") else None,
        "target_zones": {"t1": t1_price, "t2": t2_price} if classification in ("CONSIDER", "WATCH") else None,
        "risk_reward_net": risk_plan.net_rr,
        "risk_veto_passed": risk_plan.approved,
        "risk_veto_reasons": risk_plan.veto_reasons,
        "main_risks": main_risks or ["Standard market, gap, and slippage risks apply."],
        "conditions_to_change": conditions_to_change,
        "fundamentals_status": "UNAVAILABLE — Fundamental quality, valuation ratios, and verified corporate filings are not supplied by the active market feed (never invented).",
    }


def evaluate_universe_decisions(
    db: Session,
    *,
    mode: str | None = None,
    stage: int = 1,
    interval: str = "5m",
    sector: str | None = None,
    classification: str | None = None,
) -> dict[str, Any]:
    active_mode = resolve_request_mode(db, mode)
    mode_info = get_mode_info(active_mode)
    index_sources = INDEX_SOURCES_BY_MODE[active_mode]
    candle_sources = CANDLE_SOURCES_BY_MODE[active_mode]
    obs_sources = OBSERVATION_SOURCES_BY_MODE[active_mode]

    nifty_snap = (
        db.query(MarketIndexSnapshot)
        .filter(
            MarketIndexSnapshot.symbol == "NIFTY",
            MarketIndexSnapshot.exchange == "NSE",
            MarketIndexSnapshot.source.in_(index_sources),
        )
        .order_by(MarketIndexSnapshot.recorded_at.desc())
        .first()
    )
    nifty_chg = nifty_snap.change_pct if nifty_snap else None

    nifty_regime = "UNCERTAIN"
    nifty_inst = db.query(InstrumentMaster).filter_by(exchange="NSE", trading_symbol="NIFTY").first()
    if nifty_inst:
        n_rows = (
            db.query(OHLCVCandle)
            .filter(
                OHLCVCandle.instrument_id == nifty_inst.id,
                OHLCVCandle.interval == "5m",
                OHLCVCandle.source.in_(candle_sources),
            )
            .order_by(OHLCVCandle.timestamp.desc())
            .limit(80)
            .all()
        )
        n_rows.reverse()
        if n_rows:
            nifty_regime = detect_market_regime(
                [
                    CandleBar(
                        timestamp=r.timestamp.replace(tzinfo=timezone.utc) if r.timestamp.tzinfo is None else r.timestamp,
                        open=float(r.open),
                        high=float(r.high),
                        low=float(r.low),
                        close=float(r.close),
                        volume=r.volume,
                        is_complete=r.is_complete,
                        volume_source=r.volume_source,
                        source=r.source,
                    )
                    for r in n_rows
                ]
            ).regime

    held_symbols = {h.trading_symbol.upper() for h in db.query(ActualGrowwHolding).all()}
    settings_row = db.query(UserSetting).first()

    # ROOT-CAUSE FIX: Never restrict market-wide evaluation to only the 55 seeded universe_stage=1 stocks!
    # Include ALL eligible active NSE CASH EQ instruments that have genuine observations or 5m candles
    # in the active mode (catches mid-cap/small-cap movers like BOSCHLTD regardless of watchlist membership).
    from sqlalchemy import or_

    active_candle_inst_ids = {
        row[0]
        for row in db.query(OHLCVCandle.instrument_id)
        .filter(
            OHLCVCandle.interval == interval,
            OHLCVCandle.source.in_(candle_sources),
        )
        .distinct()
        .all()
    }
    active_quote_inst_ids = {
        row[0]
        for row in db.query(MarketObservation.instrument_id)
        .filter(
            MarketObservation.source.in_(("groww_rest_quote", "yahoo_finance_demo_quote") if active_mode != "GROWW_LIVE" else ("groww_rest_quote",)),
        )
        .distinct()
        .all()
    }
    dynamic_ids = list(active_candle_inst_ids | active_quote_inst_ids)

    q = db.query(InstrumentMaster).filter(
        InstrumentMaster.exchange == "NSE",
        InstrumentMaster.segment == "CASH",
        InstrumentMaster.is_index.is_(False),
        InstrumentMaster.is_active.is_(True),
        or_(
            InstrumentMaster.universe_stage <= stage,
            InstrumentMaster.id.in_(dynamic_ids) if dynamic_ids else False,
        ),
    )
    if sector:
        q = q.filter(InstrumentMaster.sector == sector)
    universe = q.order_by(InstrumentMaster.trading_symbol.asc()).all()

    # Precompute sector average % change from active mode observations
    sec_chgs: dict[str, list[float]] = {}
    for inst in universe:
        o = (
            db.query(MarketObservation)
            .filter(MarketObservation.instrument_id == inst.id, MarketObservation.source.in_(obs_sources))
            .order_by(MarketObservation.received_at.desc())
            .first()
        )
        if o and o.change_pct is not None and inst.sector:
            sec_chgs.setdefault(inst.sector, []).append(o.change_pct)
    sec_avg = {k: round(sum(v) / len(v), 2) for k, v in sec_chgs.items() if v}

    decisions: list[dict[str, Any]] = []
    counts = {
        "CONSIDER": 0,
        "WATCH": 0,
        "AVOID": 0,
        "HOLD / REVIEW": 0,
        "INSUFFICIENT DATA": 0,
        "NO TRADE": 0,
    }
    for inst in universe:
        dec = evaluate_stock_decision(
            db,
            inst,
            mode=active_mode,
            interval=interval,
            nifty_change_pct=nifty_chg,
            nifty_regime=nifty_regime,
            sector_avg_change_pct=sec_avg.get(inst.sector or ""),
            is_held_in_groww=(inst.trading_symbol.upper() in held_symbols),
            settings_row=settings_row,
        )
        counts[dec["classification"]] = counts.get(dec["classification"], 0) + 1
        if classification and dec["classification"] != classification.upper():
            continue
        if dec["classification"] != "INSUFFICIENT DATA" or classification == "INSUFFICIENT DATA":
            decisions.append(dec)

    decisions.sort(key=lambda d: d["composite_score"] if d["composite_score"] is not None else -999, reverse=True)
    return {
        "data_mode": active_mode,
        "data_mode_info": mode_info,
        "interval": interval,
        "nifty_regime": nifty_regime,
        "universe_total": len(universe),
        "summary_counts": counts,
        "evaluated_count": len(decisions),
        "decisions": decisions,
        "disclaimer": (
            "Personal analytical evaluation only — not SEBI-registered investment advice, "
            "not a probability of profit, and live order placement is disabled (LIVE_ORDER_EXECUTION_ENABLED=false)."
        ),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
