"""Market Regime Detection & Adaptive Strategy Prioritisation Engine (Spec §25, §26).

Deterministic, transparent rules across 5 initial states:
- TRENDING_BULLISH
- TRENDING_BEARISH
- SIDEWAYS
- HIGH_VOLATILITY
- UNCERTAIN (produced whenever evidence conflicts or inputs are insufficient)
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from app.quant.data_quality import CandleBar
from app.quant.indicators import (
    compute_adx,
    compute_atr,
    compute_bollinger_bands,
    compute_ema,
    compute_rsi,
    compute_vwap,
)

# Spec §26 initial adaptive strategy prioritisation hypothesis (validated via OOS backtesting)
REGIME_STRATEGY_MAP: dict[str, dict[str, Any]] = {
    "TRENDING_BULLISH": {
        "prioritised": ["orb_breakout_v1", "orb_retest_v1", "vwap_pullback_v1", "ema_trend_v1", "volume_breakout_v1"],
        "deprioritised": [],
        "action_guidance": "Evaluate bullish continuation setups (ORB Breakout/Retest, VWAP Pullback, EMA Trend).",
    },
    "TRENDING_BEARISH": {
        "prioritised": ["orb_breakout_v1", "orb_retest_v1", "ema_trend_v1", "volume_breakout_v1"],
        "deprioritised": ["vwap_pullback_v1"],
        "action_guidance": "Evaluate bearish breakdowns and retests; exercise caution on counter-trend longs.",
    },
    "SIDEWAYS": {
        "prioritised": ["vwap_pullback_v1"],
        "deprioritised": ["orb_breakout_v1", "ema_trend_v1"],
        "action_guidance": "Range-bound conditions: breakout follow-through is weaker; prioritise mean-reversion/wait.",
    },
    "HIGH_VOLATILITY": {
        "prioritised": ["volume_breakout_v1", "orb_retest_v1"],
        "deprioritised": ["ema_trend_v1"],
        "action_guidance": "Elevated volatility: enforce stricter ATR stops, reduced position size, and retest confirmation.",
    },
    "LOW_VOLATILITY": {
        "prioritised": ["support_bounce_long_v1"],
        "deprioritised": ["orb_breakout_v1", "volume_breakout_v1"],
        "action_guidance": "Compressed volatility: tight ranges reduce breakout follow-through after charges; wait for range expansion.",
    },
    "UNCERTAIN": {
        "prioritised": [],
        "deprioritised": ["orb_breakout_v1", "orb_retest_v1", "vwap_pullback_v1", "ema_trend_v1", "volume_breakout_v1"],
        "action_guidance": "WAIT / NO TRADE — mixed or insufficient market evidence.",
    },
}


@dataclass
class RegimeEvaluation:
    regime: str
    confidence_note: str
    metrics: dict[str, Any] = field(default_factory=dict)
    supporting_evidence: list[str] = field(default_factory=list)
    conflicting_evidence: list[str] = field(default_factory=list)
    prioritised_strategies: list[str] = field(default_factory=list)
    deprioritised_strategies: list[str] = field(default_factory=list)
    action_guidance: str = ""
    is_hypothesis: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def detect_market_regime(
    candles: list[CandleBar],
    ad_ratio: float | None = None,
    adx_trend_threshold: float = 22.0,
    high_vol_atr_pct: float = 0.85,
    high_vol_bb_width_pct: float = 4.5,
) -> RegimeEvaluation:
    """Classify market regime transparently from completed candles only."""
    completed = [c for c in candles if c.is_complete]
    if len(completed) < 30:
        mapping = REGIME_STRATEGY_MAP["UNCERTAIN"]
        return RegimeEvaluation(
            regime="UNCERTAIN",
            confidence_note=f"Insufficient completed bars ({len(completed)} < 30 required for ADX/EMA/BB regime classification).",
            metrics={"completed_bars": len(completed)},
            prioritised_strategies=mapping["prioritised"],
            deprioritised_strategies=mapping["deprioritised"],
            action_guidance=mapping["action_guidance"],
        )

    closes = [c.close for c in completed]
    ema9 = compute_ema(closes, 9)[-1]
    ema21 = compute_ema(closes, 21)[-1]
    ema50 = compute_ema(closes, 50)[-1] if len(closes) >= 50 else None
    rsi14 = compute_rsi(closes, 14)[-1]
    atr14 = compute_atr(completed, 14)[-1]
    adx_pack = compute_adx(completed, 14)
    adx14 = adx_pack["adx"][-1]
    plus_di = adx_pack["plus_di"][-1]
    minus_di = adx_pack["minus_di"][-1]
    bb = compute_bollinger_bands(closes, 20, 2.0)
    bb_width = bb["width_pct"][-1]
    vwap_val = compute_vwap(completed)[-1]

    last_close = closes[-1]
    atr_pct = (atr14 / last_close * 100.0) if (atr14 is not None and last_close > 0) else None

    metrics = {
        "last_close": round(last_close, 2),
        "ema9": round(ema9, 2) if ema9 is not None else None,
        "ema21": round(ema21, 2) if ema21 is not None else None,
        "ema50": round(ema50, 2) if ema50 is not None else None,
        "vwap": round(vwap_val, 2) if vwap_val is not None else None,
        "adx14": round(adx14, 2) if adx14 is not None else None,
        "plus_di": round(plus_di, 2) if plus_di is not None else None,
        "minus_di": round(minus_di, 2) if minus_di is not None else None,
        "rsi14": round(rsi14, 2) if rsi14 is not None else None,
        "atr14": round(atr14, 4) if atr14 is not None else None,
        "atr_pct": round(atr_pct, 3) if atr_pct is not None else None,
        "bb_width_pct": round(bb_width, 3) if bb_width is not None else None,
        "ad_ratio": round(ad_ratio, 3) if ad_ratio is not None else None,
    }

    bullish_votes: list[str] = []
    bearish_votes: list[str] = []

    if ema9 is not None and ema21 is not None:
        if ema9 > ema21 and (ema50 is None or ema21 >= ema50):
            bullish_votes.append("EMA stack bullish (EMA9 > EMA21)")
        elif ema9 < ema21 and (ema50 is None or ema21 <= ema50):
            bearish_votes.append("EMA stack bearish (EMA9 < EMA21)")

    if vwap_val is not None:
        if last_close > vwap_val:
            bullish_votes.append(f"Price ({last_close:.2f}) above VWAP ({vwap_val:.2f})")
        elif last_close < vwap_val:
            bearish_votes.append(f"Price ({last_close:.2f}) below VWAP ({vwap_val:.2f})")

    if plus_di is not None and minus_di is not None:
        if plus_di > minus_di + 3:
            bullish_votes.append(f"+DI ({plus_di:.1f}) > -DI ({minus_di:.1f})")
        elif minus_di > plus_di + 3:
            bearish_votes.append(f"-DI ({minus_di:.1f}) > +DI ({plus_di:.1f})")

    if rsi14 is not None:
        if rsi14 >= 55:
            bullish_votes.append(f"RSI(14) bullish ({rsi14:.1f})")
        elif rsi14 <= 45:
            bearish_votes.append(f"RSI(14) bearish ({rsi14:.1f})")

    if ad_ratio is not None:
        if ad_ratio >= 1.35:
            bullish_votes.append(f"Breadth A/D bullish ({ad_ratio:.2f})")
        elif ad_ratio <= 0.75:
            bearish_votes.append(f"Breadth A/D bearish ({ad_ratio:.2f})")

    # 1. High volatility override check (requires genuine per-bar ATR% expansion, not merely smooth trend BB width)
    is_high_vol = (atr_pct is not None and atr_pct >= high_vol_atr_pct) or (
        bb_width is not None
        and bb_width >= high_vol_bb_width_pct
        and atr_pct is not None
        and atr_pct >= 0.55
    )
    if is_high_vol:
        mapping = REGIME_STRATEGY_MAP["HIGH_VOLATILITY"]
        return RegimeEvaluation(
            regime="HIGH_VOLATILITY",
            confidence_note="Elevated volatility detected via ATR% and/or Bollinger Band Width expansion.",
            metrics=metrics,
            supporting_evidence=[
                f"ATR% = {atr_pct:.3f}%" if atr_pct is not None else "ATR% N/A",
                f"BB Width = {bb_width:.3f}%" if bb_width is not None else "BB Width N/A",
            ],
            conflicting_evidence=bullish_votes if len(bearish_votes) > len(bullish_votes) else bearish_votes,
            prioritised_strategies=mapping["prioritised"],
            deprioritised_strategies=mapping["deprioritised"],
            action_guidance=mapping["action_guidance"],
        )

    # 1b. Compressed / Low Volatility check
    if atr_pct is not None and bb_width is not None and atr_pct < 0.06 and bb_width < 0.35:
        mapping = REGIME_STRATEGY_MAP["LOW_VOLATILITY"]
        return RegimeEvaluation(
            regime="LOW_VOLATILITY",
            confidence_note=f"Compressed volatility (ATR%={atr_pct:.3f}% < 0.06%, BB Width={bb_width:.2f}% < 0.35%).",
            metrics=metrics,
            supporting_evidence=[f"ATR% = {atr_pct:.3f}%, BB Width = {bb_width:.2f}%"],
            conflicting_evidence=[],
            prioritised_strategies=mapping["prioritised"],
            deprioritised_strategies=mapping["deprioritised"],
            action_guidance=mapping["action_guidance"],
        )

    # 2. Sideways / low directional strength
    if adx14 is not None and adx14 < 18.0:
        mapping = REGIME_STRATEGY_MAP["SIDEWAYS"]
        return RegimeEvaluation(
            regime="SIDEWAYS",
            confidence_note=f"Weak trend strength (ADX={adx14:.1f} < 18); range-bound conditions.",
            metrics=metrics,
            supporting_evidence=[f"ADX(14) = {adx14:.1f} indicates non-trending market"],
            conflicting_evidence=bullish_votes + bearish_votes,
            prioritised_strategies=mapping["prioritised"],
            deprioritised_strategies=mapping["deprioritised"],
            action_guidance=mapping["action_guidance"],
        )

    # 3. Clear directional trends
    if (adx14 is None or adx14 >= adx_trend_threshold) and len(bullish_votes) >= 3 and len(bearish_votes) == 0:
        mapping = REGIME_STRATEGY_MAP["TRENDING_BULLISH"]
        return RegimeEvaluation(
            regime="TRENDING_BULLISH",
            confidence_note="Consistent bullish trend alignment across EMA, VWAP, DI, and momentum.",
            metrics=metrics,
            supporting_evidence=bullish_votes,
            conflicting_evidence=bearish_votes,
            prioritised_strategies=mapping["prioritised"],
            deprioritised_strategies=mapping["deprioritised"],
            action_guidance=mapping["action_guidance"],
        )

    if (adx14 is None or adx14 >= adx_trend_threshold) and len(bearish_votes) >= 3 and len(bullish_votes) == 0:
        mapping = REGIME_STRATEGY_MAP["TRENDING_BEARISH"]
        return RegimeEvaluation(
            regime="TRENDING_BEARISH",
            confidence_note="Consistent bearish trend alignment across EMA, VWAP, DI, and momentum.",
            metrics=metrics,
            supporting_evidence=bearish_votes,
            conflicting_evidence=bullish_votes,
            prioritised_strategies=mapping["prioritised"],
            deprioritised_strategies=mapping["deprioritised"],
            action_guidance=mapping["action_guidance"],
        )

    # 4. Conflicting or transitional evidence -> explicitly UNCERTAIN (Spec §25)
    mapping = REGIME_STRATEGY_MAP["UNCERTAIN"]
    return RegimeEvaluation(
        regime="UNCERTAIN",
        confidence_note="Conflicting or transitional directional evidence; avoiding forced certainty.",
        metrics=metrics,
        supporting_evidence=bullish_votes if len(bullish_votes) >= len(bearish_votes) else bearish_votes,
        conflicting_evidence=bearish_votes if len(bullish_votes) >= len(bearish_votes) else bullish_votes,
        prioritised_strategies=mapping["prioritised"],
        deprioritised_strategies=mapping["deprioritised"],
        action_guidance=mapping["action_guidance"],
    )
