"""Complete 20-Strategy Intraday Suite (10 Long + 10 Dedicated Independent Short) & SEBI Short Eligibility (v0.6.0 Part 5)."""

from __future__ import annotations

from datetime import date
from typing import Any

from app.config import IST
from app.quant.data_quality import CandleBar
from app.quant.indicators import (
    compute_adx,
    compute_atr,
    compute_ema,
    compute_macd,
    compute_relative_volume,
    compute_rsi,
    compute_support_resistance,
    compute_vwap,
)
from app.quant.strategies.base import StrategyResult
from app.quant.strategies.ema_trend import evaluate_ema_trend
from app.quant.strategies.orb import compute_opening_range_15m, evaluate_orb_breakout, evaluate_orb_retest
from app.quant.strategies.volume_breakout import evaluate_volume_breakout
from app.quant.strategies.vwap_pullback import evaluate_vwap_pullback

INTRADAY_STRATEGY_REGISTRY: dict[str, dict[str, Any]] = {
    # --- 10 LONG STRATEGIES ---
    "orb_breakout_v1": {"name": "15m ORB Breakout (Long)", "side": "LONG", "order_action": "BUY_OPEN_LONG", "version": "1.0.0", "applicable_regimes": ["TRENDING_BULLISH"], "intervals": ["5m"], "requires_volume": True, "time_exit_ist": "15:10"},
    "orb_retest_v1": {"name": "15m ORB Retest (Long)", "side": "LONG", "order_action": "BUY_OPEN_LONG", "version": "1.0.0", "applicable_regimes": ["TRENDING_BULLISH"], "intervals": ["5m"], "requires_volume": True, "time_exit_ist": "15:10"},
    "vwap_pullback_v1": {"name": "VWAP Pullback (Long)", "side": "LONG", "order_action": "BUY_OPEN_LONG", "version": "1.0.0", "applicable_regimes": ["TRENDING_BULLISH", "SIDEWAYS"], "intervals": ["5m"], "requires_volume": True, "time_exit_ist": "15:10"},
    "ema_trend_v1": {"name": "EMA 9/21 Trend (Long)", "side": "LONG", "order_action": "BUY_OPEN_LONG", "version": "1.0.0", "applicable_regimes": ["TRENDING_BULLISH"], "intervals": ["5m", "15m"], "requires_volume": False, "time_exit_ist": "15:10"},
    "volume_breakout_v1": {"name": "Volume Breakout (Long)", "side": "LONG", "order_action": "BUY_OPEN_LONG", "version": "1.0.0", "applicable_regimes": ["TRENDING_BULLISH", "HIGH_VOLATILITY"], "intervals": ["5m"], "requires_volume": True, "time_exit_ist": "15:10"},
    "pdh_breakout_long_v1": {"name": "Previous-Day High Breakout (Long)", "side": "LONG", "order_action": "BUY_OPEN_LONG", "version": "1.0.0", "applicable_regimes": ["TRENDING_BULLISH"], "intervals": ["5m", "15m"], "requires_volume": True, "time_exit_ist": "15:10"},
    "gap_and_go_long_v1": {"name": "Gap and Go (Long)", "side": "LONG", "order_action": "BUY_OPEN_LONG", "version": "1.0.0", "applicable_regimes": ["TRENDING_BULLISH"], "intervals": ["5m"], "requires_volume": True, "time_exit_ist": "15:10"},
    "support_bounce_long_v1": {"name": "Support Bounce (Long)", "side": "LONG", "order_action": "BUY_OPEN_LONG", "version": "1.0.0", "applicable_regimes": ["TRENDING_BULLISH", "SIDEWAYS"], "intervals": ["5m", "15m"], "requires_volume": False, "time_exit_ist": "15:10"},
    "momentum_continuation_long_v1": {"name": "Momentum Continuation (Long)", "side": "LONG", "order_action": "BUY_OPEN_LONG", "version": "1.0.0", "applicable_regimes": ["TRENDING_BULLISH"], "intervals": ["5m"], "requires_volume": True, "time_exit_ist": "15:10"},
    "opening_gap_reversal_long_v1": {"name": "Opening Gap Reversal (Long)", "side": "LONG", "order_action": "BUY_OPEN_LONG", "version": "1.0.0", "applicable_regimes": ["SIDEWAYS", "TRENDING_BULLISH"], "intervals": ["5m"], "requires_volume": True, "time_exit_ist": "15:10"},
    # --- 10 DEDICATED INDEPENDENT SHORT STRATEGIES ---
    "orb_breakdown_short_v1": {"name": "15m ORB Breakdown (Short)", "side": "SHORT", "order_action": "OPEN_SHORT", "version": "1.0.0", "applicable_regimes": ["TRENDING_BEARISH"], "intervals": ["5m"], "requires_volume": True, "time_exit_ist": "15:10"},
    "bearish_orb_retest_short_v1": {"name": "Bearish ORB Retest (Short)", "side": "SHORT", "order_action": "OPEN_SHORT", "version": "1.0.0", "applicable_regimes": ["TRENDING_BEARISH"], "intervals": ["5m"], "requires_volume": True, "time_exit_ist": "15:10"},
    "vwap_rejection_short_v1": {"name": "VWAP Rejection (Short)", "side": "SHORT", "order_action": "OPEN_SHORT", "version": "1.0.0", "applicable_regimes": ["TRENDING_BEARISH", "SIDEWAYS"], "intervals": ["5m"], "requires_volume": True, "time_exit_ist": "15:10"},
    "ema_bearish_trend_short_v1": {"name": "EMA 9/21 Bearish Trend (Short)", "side": "SHORT", "order_action": "OPEN_SHORT", "version": "1.0.0", "applicable_regimes": ["TRENDING_BEARISH"], "intervals": ["5m", "15m"], "requires_volume": False, "time_exit_ist": "15:10"},
    "pdl_breakdown_short_v1": {"name": "Previous-Day Low Breakdown (Short)", "side": "SHORT", "order_action": "OPEN_SHORT", "version": "1.0.0", "applicable_regimes": ["TRENDING_BEARISH"], "intervals": ["5m", "15m"], "requires_volume": True, "time_exit_ist": "15:10"},
    "support_breakdown_short_v1": {"name": "Support Breakdown (Short)", "side": "SHORT", "order_action": "OPEN_SHORT", "version": "1.0.0", "applicable_regimes": ["TRENDING_BEARISH"], "intervals": ["5m", "15m"], "requires_volume": True, "time_exit_ist": "15:10"},
    "lh_ll_continuation_short_v1": {"name": "Lower-High / Lower-Low Continuation (Short)", "side": "SHORT", "order_action": "OPEN_SHORT", "version": "1.0.0", "applicable_regimes": ["TRENDING_BEARISH"], "intervals": ["5m", "15m"], "requires_volume": False, "time_exit_ist": "15:10"},
    "momentum_breakdown_short_v1": {"name": "Momentum Breakdown (Short)", "side": "SHORT", "order_action": "OPEN_SHORT", "version": "1.0.0", "applicable_regimes": ["TRENDING_BEARISH", "HIGH_VOLATILITY"], "intervals": ["5m"], "requires_volume": True, "time_exit_ist": "15:10"},
    "gap_down_continuation_short_v1": {"name": "Gap-Down Continuation (Short)", "side": "SHORT", "order_action": "OPEN_SHORT", "version": "1.0.0", "applicable_regimes": ["TRENDING_BEARISH"], "intervals": ["5m"], "requires_volume": True, "time_exit_ist": "15:10"},
    "failed_bullish_breakout_short_v1": {"name": "Failed Bullish Breakout (Short)", "side": "SHORT", "order_action": "OPEN_SHORT", "version": "1.0.0", "applicable_regimes": ["TRENDING_BEARISH", "SIDEWAYS"], "intervals": ["5m"], "requires_volume": True, "time_exit_ist": "15:10"},
}


def check_indian_short_eligibility(
    *,
    symbol: str,
    exchange: str = "NSE",
    product: str = "INTRADAY",
    is_halted: bool = False,
    is_active: bool = True,
    ltp: float | None = None,
    upper_circuit: float | None = None,
    slb_verified: bool = False,
) -> dict[str, Any]:
    """Enforce Indian SEBI cash-market short-selling & intraday square-off rules."""
    reasons: list[str] = []
    eligible = True
    prod = (product or "INTRADAY").upper()

    if not is_active:
        eligible = False
        reasons.append(f"{symbol} is marked inactive in Instrument Master.")
    if is_halted:
        eligible = False
        reasons.append(f"{symbol} is halted / suspended; short selling prohibited.")
    if prod != "INTRADAY" and not slb_verified:
        eligible = False
        reasons.append(
            "SEBI prohibits naked overnight short selling. Overnight short positions require verified SLB borrowing eligibility (not active in this release)."
        )
    if ltp is not None and upper_circuit is not None and upper_circuit > 0:
        dist_uc_pct = (upper_circuit - ltp) / upper_circuit * 100.0
        if dist_uc_pct <= 0.75:
            eligible = False
            reasons.append(
                f"{symbol} is within {dist_uc_pct:.2f}% of upper circuit (₹{upper_circuit:.2f}) — short squeeze / auction delivery risk."
            )

    if eligible:
        reasons.append("Eligible for same-day intraday paper short simulation with mandatory pre-15:10 IST cover.")

    return {
        "symbol": symbol,
        "exchange": exchange,
        "product": prod,
        "eligible_for_paper_short": eligible,
        "action_code": "OPEN_SHORT" if eligible else "BLOCKED",
        "cover_action_code": "BUY_TO_COVER",
        "overnight_short_permitted": bool(slb_verified),
        "slb_verified": bool(slb_verified),
        "mandatory_squareoff_ist": "15:10",
        "broker_cutoff_reference_ist": "15:20 (Groww published equity intraday square-off; verify before any future live use)",
        "reasons": reasons,
    }


def _split_prev_and_today(bars: list[CandleBar], target_date: date | None = None):
    if not bars:
        return [], [], None
    s_date = target_date or bars[-1].timestamp.astimezone(IST).date()
    today_bars = [b for b in bars if b.timestamp.astimezone(IST).date() == s_date]
    prev_bars = [b for b in bars if b.timestamp.astimezone(IST).date() < s_date]
    return prev_bars, today_bars, s_date


def _make_no_trade(symbol: str, exchange: str, code: str, direction: str, reason: str, bars: list[CandleBar], regime: str) -> StrategyResult:
    ts = bars[-1].timestamp.isoformat() if bars else None
    src = bars[-1].source if bars else "unavailable"
    return StrategyResult(
        instrument=symbol,
        exchange=exchange,
        strategy_code=code,
        strategy_version="1.0.0",
        direction=direction,
        state="NO TRADE",
        timeframe=bars[-1].interval if bars else "5m",
        signal_timestamp=ts,
        regime=regime,
        invalidation_reason=reason,
        data_source=src,
        data_freshness="VALID" if bars else "UNAVAILABLE",
        status_banner=reason,
    )


def _check_complete_and_volume(bars: list[CandleBar], require_vol: bool) -> str | None:
    if not bars:
        return "No candles available"
    if not bars[-1].is_complete:
        return "Latest candle is incomplete — completed-bar confirmation required"
    if require_vol and (bars[-1].volume is None or bars[-1].volume <= 0 or bars[-1].volume_source == "unavailable"):
        return "Required volume missing or unavailable — volume-confirmed signal blocked"
    return None


def _build_confirmed(
    *,
    symbol: str,
    exchange: str,
    code: str,
    direction: str,
    bar: CandleBar,
    sl: float,
    rr: float,
    stop_method: str,
    passed: list[str],
    evidence: list[str],
    regime: str,
    extra_meta: dict[str, Any] | None = None,
) -> StrategyResult:
    entry = bar.close
    risk = abs(entry - sl)
    if risk <= 0.05:
        return _make_no_trade(symbol, exchange, code, direction, "Stop distance too small for valid sizing.", [bar], regime)
    if direction == "BUY":
        t1 = round(entry + risk * 1.5, 2)
        t2 = round(entry + risk * rr, 2)
    else:
        t1 = round(entry - risk * 1.5, 2)
        t2 = round(entry - risk * rr, 2)
    return StrategyResult(
        instrument=symbol,
        exchange=exchange,
        strategy_code=code,
        strategy_version="1.0.0",
        direction=direction,
        state="CONFIRMED BY RULES",
        timeframe=bar.interval,
        signal_timestamp=bar.timestamp.isoformat(),
        entry_reference=round(entry, 2),
        stop_loss=round(sl, 2),
        stop_method=stop_method,
        target_1=t1,
        target_2=t2,
        confirmations_passed=passed,
        supporting_evidence=evidence,
        regime=regime,
        data_source=bar.source,
        data_freshness="VALID",
        status_banner=f"{code} CONFIRMED ({direction})",
        metadata=extra_meta or {},
    )


def evaluate_any_intraday_strategy(
    strategy_code: str,
    symbol: str,
    bars: list[CandleBar],
    *,
    exchange: str = "NSE",
    regime: str = "UNCERTAIN",
    rvol_threshold: float = 1.5,
    rr_preference: float = 2.0,
    target_date: date | None = None,
    eligibility: dict[str, Any] | None = None,
) -> StrategyResult:
    """Unified evaluator across all 20 registered intraday strategies (10 Long + 10 Dedicated Short)."""
    code = strategy_code.strip()

    # 1. Original 5 Long/core strategies
    if code == "orb_breakout_v1":
        return evaluate_orb_breakout(symbol, bars, exchange=exchange, target_date=target_date, rvol_threshold=rvol_threshold, rr_preference=rr_preference, regime=regime)
    if code == "orb_retest_v1":
        return evaluate_orb_retest(symbol, bars, exchange=exchange, target_date=target_date, rvol_threshold=rvol_threshold, rr_preference=rr_preference, regime=regime)
    if code == "vwap_pullback_v1":
        return evaluate_vwap_pullback(symbol, bars, exchange=exchange, regime=regime)
    if code == "ema_trend_v1":
        return evaluate_ema_trend(symbol, bars, exchange=exchange, regime=regime)
    if code == "volume_breakout_v1":
        return evaluate_volume_breakout(symbol, bars, exchange=exchange, regime=regime, rvol_threshold=rvol_threshold)

    meta = INTRADAY_STRATEGY_REGISTRY.get(code)
    if not meta:
        return _make_no_trade(symbol, exchange, code, "WAIT", f"Unknown strategy code: {code}", bars, regime)

    is_short = meta["side"] == "SHORT"
    direction = "SELL" if is_short else "BUY"

    # Enforce SEBI short-selling eligibility on all 10 Short strategies
    if is_short:
        elig = eligibility or check_indian_short_eligibility(symbol=symbol, exchange=exchange, ltp=bars[-1].close if bars else None)
        if not elig.get("eligible_for_paper_short", False):
            return _make_no_trade(symbol, exchange, code, "SELL", "; ".join(elig.get("reasons", ["Ineligible for short selling"])), bars, regime)

    gate_err = _check_complete_and_volume(bars, bool(meta["requires_volume"]))
    if gate_err:
        return _make_no_trade(symbol, exchange, code, direction, gate_err, bars, regime)

    prev_bars, today_bars, s_date = _split_prev_and_today(bars, target_date)
    if len(today_bars) < 2:
        return _make_no_trade(symbol, exchange, code, direction, "Insufficient current-session completed bars", bars, regime)

    last = today_bars[-1]
    prev = today_bars[-2]
    closes = [b.close for b in bars]
    ema9 = compute_ema(closes, 9)[-1]
    ema21 = compute_ema(closes, 21)[-1]
    rsi14 = compute_rsi(closes, 14)[-1]
    atr14 = compute_atr(bars, 14)[-1] or max(0.5, last.high - last.low)
    vwap_series = compute_vwap(today_bars)
    vwap = vwap_series[-1]
    rvol = compute_relative_volume(last, bars[:-1])
    rvol_val = rvol.relative_volume if rvol.available else None
    rvol_ok = (rvol_val is not None and rvol_val >= rvol_threshold)
    pdh = max(b.high for b in prev_bars) if prev_bars else None
    pdl = min(b.low for b in prev_bars) if prev_bars else None
    prev_close = prev_bars[-1].close if prev_bars else None
    orb = compute_opening_range_15m(today_bars, s_date) if s_date else None

    # --- 5 NEW LONG STRATEGIES ---
    if code == "pdh_breakout_long_v1":
        if pdh is None:
            return _make_no_trade(symbol, exchange, code, "BUY", "Previous-day high (PDH) unavailable", bars, regime)
        ext_pct = (last.close - pdh) / pdh * 100.0
        if last.close > pdh and prev.close <= pdh * 1.003 and 0 < ext_pct <= 1.5 and rvol_ok:
            sl = min(last.low, pdh - 0.5 * atr14)
            return _build_confirmed(symbol=symbol, exchange=exchange, code=code, direction="BUY", bar=last, sl=sl, rr=rr_preference, stop_method="PDH / ATR Buffer", passed=[f"Close ₹{last.close:.2f} > PDH ₹{pdh:.2f}", f"RVOL {rvol_val:.2f}x >= {rvol_threshold}x"], evidence=[f"PDH breakout (+{ext_pct:.2f}% above PDH)"], regime=regime)
        return _make_no_trade(symbol, exchange, code, "BUY", "No confirmed PDH breakout with volume", bars, regime)

    if code == "gap_and_go_long_v1":
        if prev_close is None or not orb or not orb.is_complete or orb.orh is None:
            return _make_no_trade(symbol, exchange, code, "BUY", "Requires previous close and completed 15m OR", bars, regime)
        gap_pct = (today_bars[0].open - prev_close) / prev_close * 100.0
        if 0.5 <= gap_pct <= 3.5 and last.close > orb.orh and (vwap is None or last.close > vwap) and rvol_ok:
            sl = max(orb.midpoint or orb.orl or last.low, last.close - 1.5 * atr14)
            return _build_confirmed(symbol=symbol, exchange=exchange, code=code, direction="BUY", bar=last, sl=sl, rr=rr_preference, stop_method="OR Midpoint / ATR", passed=[f"Gap-up {gap_pct:+.2f}%", f"Close > ORH ₹{orb.orh:.2f}", f"RVOL {rvol_val:.2f}x"], evidence=["Controlled gap-and-go continuation"], regime=regime)
        return _make_no_trade(symbol, exchange, code, "BUY", "Gap-and-go criteria not met", bars, regime)

    if code == "support_bounce_long_v1":
        sr = compute_support_resistance(bars[-60:])
        supports = sr.get("supports") or []
        near_sup = next((s for s in supports if abs(last.low - s) / last.close <= 0.004 and last.close > last.open and last.close > s), None)
        if near_sup is not None and (rsi14 is None or rsi14 <= 60):
            sl = round(min(last.low, near_sup) - 0.5 * atr14, 2)
            return _build_confirmed(symbol=symbol, exchange=exchange, code=code, direction="BUY", bar=last, sl=sl, rr=rr_preference, stop_method="Support Low - 0.5 ATR", passed=[f"Bullish rejection from support ₹{near_sup:.2f}"], evidence=["Price bounced from verified swing support"], regime=regime)
        return _make_no_trade(symbol, exchange, code, "BUY", "No confirmed bullish bounce off verified support", bars, regime)

    if code == "momentum_continuation_long_v1":
        adx_res = compute_adx(bars, 14)
        adx = (adx_res.get("adx") or [None])[-1] if isinstance(adx_res, dict) else (adx_res[-1] if adx_res else None)
        if ema9 and ema21 and ema9 > ema21 and last.close > ema9 and (rsi14 is not None and 55 <= rsi14 <= 75) and (adx is None or adx >= 20) and rvol_ok:
            sl = round(min(ema21, last.low - 0.5 * atr14), 2)
            return _build_confirmed(symbol=symbol, exchange=exchange, code=code, direction="BUY", bar=last, sl=sl, rr=rr_preference, stop_method="EMA 21 / ATR", passed=[f"EMA9 > EMA21, RSI {rsi14:.1f}, RVOL {rvol_val:.2f}x"], evidence=["Trend & volume momentum continuation"], regime=regime)
        return _make_no_trade(symbol, exchange, code, "BUY", "Momentum continuation conditions not aligned", bars, regime)

    if code == "opening_gap_reversal_long_v1":
        if prev_close is None or vwap is None:
            return _make_no_trade(symbol, exchange, code, "BUY", "Requires previous close & valid VWAP", bars, regime)
        gap_pct = (today_bars[0].open - prev_close) / prev_close * 100.0
        if gap_pct <= -0.6 and prev.close <= vwap and last.close > vwap and last.close > last.open and rvol_ok:
            sl = round(min(b.low for b in today_bars[-3:]) - 0.3 * atr14, 2)
            return _build_confirmed(symbol=symbol, exchange=exchange, code=code, direction="BUY", bar=last, sl=sl, rr=rr_preference, stop_method="Session Reversal Low", passed=[f"Gap-down {gap_pct:.2f}% reclaimed VWAP ₹{vwap:.2f}", f"RVOL {rvol_val:.2f}x"], evidence=["Opening gap-down failed and reclaimed VWAP"], regime=regime)
        return _make_no_trade(symbol, exchange, code, "BUY", "No opening gap-down VWAP reclaim", bars, regime)

    # --- 10 DEDICATED INDEPENDENT SHORT STRATEGIES ---
    if code == "orb_breakdown_short_v1":
        if not orb or not orb.is_complete or orb.orl is None or orb.midpoint is None:
            return _make_no_trade(symbol, exchange, code, "SELL", "15m opening range incomplete", bars, regime)
        ext_pct = (orb.orl - last.close) / orb.orl * 100.0
        if last.close < orb.orl and 0 < ext_pct <= 1.5 and (vwap is None or last.close < vwap) and rvol_ok:
            sl = round(max(orb.midpoint, last.high + 0.3 * atr14), 2)
            return _build_confirmed(symbol=symbol, exchange=exchange, code=code, direction="SELL", bar=last, sl=sl, rr=rr_preference, stop_method="OR Midpoint (Short)", passed=[f"Close ₹{last.close:.2f} < ORL ₹{orb.orl:.2f}", f"RVOL {rvol_val:.2f}x"], evidence=[f"Confirmed ORB breakdown (-{ext_pct:.2f}% below ORL)"], regime=regime)
        return _make_no_trade(symbol, exchange, code, "SELL", "No confirmed ORB breakdown below ORL with volume", bars, regime)

    if code == "bearish_orb_retest_short_v1":
        if not orb or not orb.is_complete or orb.orl is None or len(today_bars) < 5:
            return _make_no_trade(symbol, exchange, code, "SELL", "Insufficient post-OR bars for bearish retest", bars, regime)
        prior_broke = any(b.close < orb.orl for b in today_bars[3:-1])
        retested = last.high >= orb.orl * 0.998 and last.close < orb.orl and last.close < last.open
        if prior_broke and retested and rvol_ok:
            sl = round(max(last.high, orb.midpoint or orb.orl) + 0.3 * atr14, 2)
            return _build_confirmed(symbol=symbol, exchange=exchange, code=code, direction="SELL", bar=last, sl=sl, rr=rr_preference, stop_method="Retest High + ATR", passed=["Prior ORL breakdown + bearish retest rejection", f"RVOL {rvol_val:.2f}x"], evidence=["ORL acted as resistance on retest"], regime=regime)
        return _make_no_trade(symbol, exchange, code, "SELL", "No bearish ORL retest rejection", bars, regime)

    if code == "vwap_rejection_short_v1":
        if vwap is None:
            return _make_no_trade(symbol, exchange, code, "SELL", "VWAP unavailable (missing volume)", bars, regime)
        touched_vwap = last.high >= vwap * 0.9985 and last.close < vwap and last.close < last.open
        if touched_vwap and (ema9 is None or ema21 is None or ema9 <= ema21) and rvol_ok:
            sl = round(max(last.high, vwap) + 0.5 * atr14, 2)
            return _build_confirmed(symbol=symbol, exchange=exchange, code=code, direction="SELL", bar=last, sl=sl, rr=rr_preference, stop_method="Above VWAP + 0.5 ATR", passed=[f"Rejected VWAP ₹{vwap:.2f}", f"RVOL {rvol_val:.2f}x"], evidence=["Bearish supply rejection at VWAP"], regime=regime)
        return _make_no_trade(symbol, exchange, code, "SELL", "No confirmed bearish VWAP rejection", bars, regime)

    if code == "ema_bearish_trend_short_v1":
        if ema9 and ema21 and ema9 < ema21 and last.close < ema9 and last.close < last.open and (vwap is None or last.close < vwap):
            sl = round(max(ema21, last.high + 0.5 * atr14), 2)
            return _build_confirmed(symbol=symbol, exchange=exchange, code=code, direction="SELL", bar=last, sl=sl, rr=rr_preference, stop_method="Above EMA 21", passed=[f"EMA9 (₹{ema9:.2f}) < EMA21 (₹{ema21:.2f})", "Bearish close below EMA9"], evidence=["Sustained bearish intraday trend"], regime=regime)
        return _make_no_trade(symbol, exchange, code, "SELL", "EMA 9/21 bearish alignment not met", bars, regime)

    if code == "pdl_breakdown_short_v1":
        if pdl is None:
            return _make_no_trade(symbol, exchange, code, "SELL", "Previous-day low (PDL) unavailable", bars, regime)
        ext_pct = (pdl - last.close) / pdl * 100.0
        if last.close < pdl and 0 < ext_pct <= 1.5 and rvol_ok:
            sl = round(max(last.high, pdl + 0.5 * atr14), 2)
            return _build_confirmed(symbol=symbol, exchange=exchange, code=code, direction="SELL", bar=last, sl=sl, rr=rr_preference, stop_method="Above PDL + 0.5 ATR", passed=[f"Close ₹{last.close:.2f} < PDL ₹{pdl:.2f}", f"RVOL {rvol_val:.2f}x"], evidence=[f"PDL breakdown (-{ext_pct:.2f}% below PDL)"], regime=regime)
        return _make_no_trade(symbol, exchange, code, "SELL", "No confirmed PDL breakdown with volume", bars, regime)

    if code == "support_breakdown_short_v1":
        sr = compute_support_resistance(bars[-60:-1])
        supports = sr.get("supports") or []
        broken = next((s for s in supports if prev.close >= s and last.close < s), None)
        if broken is not None and rvol_ok:
            sl = round(max(last.high, broken + 0.5 * atr14), 2)
            return _build_confirmed(symbol=symbol, exchange=exchange, code=code, direction="SELL", bar=last, sl=sl, rr=rr_preference, stop_method="Broken Support + ATR", passed=[f"Broke verified support ₹{broken:.2f}", f"RVOL {rvol_val:.2f}x"], evidence=["Structural support breakdown"], regime=regime)
        return _make_no_trade(symbol, exchange, code, "SELL", "No verified support breakdown", bars, regime)

    if code == "lh_ll_continuation_short_v1":
        if len(today_bars) >= 5:
            b1, b2, b3 = today_bars[-3], today_bars[-2], today_bars[-1]
            if b3.high < b2.high < b1.high and b3.low < b2.low < b1.low and b3.close < b3.open:
                sl = round(b2.high + 0.3 * atr14, 2)
                return _build_confirmed(symbol=symbol, exchange=exchange, code=code, direction="SELL", bar=last, sl=sl, rr=rr_preference, stop_method="Prior Lower-High + ATR", passed=["3-bar strict Lower-High / Lower-Low cascade"], evidence=["Clean bearish price-action cascade"], regime=regime)
        return _make_no_trade(symbol, exchange, code, "SELL", "No Lower-High / Lower-Low sequence", bars, regime)

    if code == "momentum_breakdown_short_v1":
        macd = compute_macd(closes)
        hist = macd["histogram"][-1] if macd["histogram"] else None
        if rsi14 is not None and 25 <= rsi14 <= 45 and (hist is not None and hist < 0) and last.close < last.open and rvol_ok:
            sl = round(last.high + 0.8 * atr14, 2)
            return _build_confirmed(symbol=symbol, exchange=exchange, code=code, direction="SELL", bar=last, sl=sl, rr=rr_preference, stop_method="Bearish Bar High + 0.8 ATR", passed=[f"RSI {rsi14:.1f}, MACD hist {hist:.3f}, RVOL {rvol_val:.2f}x"], evidence=["Accelerating bearish momentum breakdown"], regime=regime)
        return _make_no_trade(symbol, exchange, code, "SELL", "Bearish momentum breakdown criteria not met", bars, regime)

    if code == "gap_down_continuation_short_v1":
        if prev_close is None or not orb or not orb.is_complete or orb.orl is None:
            return _make_no_trade(symbol, exchange, code, "SELL", "Requires previous close and completed 15m OR", bars, regime)
        gap_pct = (today_bars[0].open - prev_close) / prev_close * 100.0
        if -3.5 <= gap_pct <= -0.5 and last.close < orb.orl and (vwap is None or last.close < vwap) and rvol_ok:
            sl = round(min(orb.midpoint or orb.orh or last.high, last.close + 1.5 * atr14), 2)
            if sl <= last.close:
                sl = round(last.close + atr14, 2)
            return _build_confirmed(symbol=symbol, exchange=exchange, code=code, direction="SELL", bar=last, sl=sl, rr=rr_preference, stop_method="OR Midpoint / ATR (Short)", passed=[f"Gap-down {gap_pct:.2f}%", f"Close < ORL ₹{orb.orl:.2f}", f"RVOL {rvol_val:.2f}x"], evidence=["Controlled gap-down continuation"], regime=regime)
        return _make_no_trade(symbol, exchange, code, "SELL", "Gap-down continuation conditions not met", bars, regime)

    if code == "failed_bullish_breakout_short_v1":
        if not orb or not orb.is_complete or orb.orh is None or len(today_bars) < 5:
            return _make_no_trade(symbol, exchange, code, "SELL", "Insufficient post-OR bars for failed breakout", bars, regime)
        had_breakout = any(b.close > orb.orh or b.high > orb.orh * 1.002 for b in today_bars[3:-1])
        collapsed_inside = last.close < orb.orh and last.close < last.open
        if had_breakout and collapsed_inside and rvol_ok:
            sl = round(max(b.high for b in today_bars[3:]) + 0.25 * atr14, 2)
            return _build_confirmed(symbol=symbol, exchange=exchange, code=code, direction="SELL", bar=last, sl=sl, rr=rr_preference, stop_method="Failed Breakout High + ATR", passed=[f"Failed breakout back below ORH ₹{orb.orh:.2f}", f"RVOL {rvol_val:.2f}x"], evidence=["Bull trap / failed bullish ORB breakout"], regime=regime)
        return _make_no_trade(symbol, exchange, code, "SELL", "No failed bullish breakout detected", bars, regime)

    return _make_no_trade(symbol, exchange, code, direction, "Strategy conditions not met", bars, regime)
