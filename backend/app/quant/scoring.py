"""Combined Multi-Strategy Directional Scoring Engine (-100 to +100, Spec §27).

CRITICAL SAFEGUARDS:
- Weights are configurable, versioned, and explicitly labelled EXPERIMENTAL until out-of-sample calibrated.
- Bullish and bearish evidence are calculated separately; net_score = bullish - bearish.
- A score is NEVER a probability of profit and NEVER overrides the Central Risk Veto.
- If required inputs are missing, returns INCOMPLETE with net_score=None (never silently redistributes weights).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from app.quant.strategies.base import StrategyResult

DEFAULT_EXPERIMENTAL_WEIGHTS: dict[str, float] = {
    "market_regime_alignment": 15.0,
    "strategy_setup_quality": 25.0,
    "entry_confirmation": 20.0,
    "momentum": 15.0,
    "volume_confirmation": 10.0,
    "sector_relative_strength": 10.0,
    "liquidity_spread_quality": 5.0,
}


@dataclass
class ComponentScore:
    name: str
    weight: float
    bullish_points: float | None
    bearish_points: float | None
    available: bool
    explanation: str


@dataclass
class CombinedScoreResult:
    symbol: str
    direction: str  # BUY / SELL / NEUTRAL
    bullish_score: float | None
    bearish_score: float | None
    net_score: float | None  # -100 to +100
    score_status: str        # EXPERIMENTAL_COMPLETE / INCOMPLETE
    experimental_band: str   # Clearly labelled experimental
    weights_version: str
    components: list[dict[str, Any]] = field(default_factory=list)
    strategy_contributions: list[dict[str, Any]] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    missing_inputs: list[str] = field(default_factory=list)
    disclaimer: str = (
        "EXPERIMENTAL UNCALIBRATED SCORE — Not a probability of profit and not an entry trigger. "
        "Subject to Central Risk Veto."
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compute_combined_score(
    symbol: str,
    strategy_results: list[StrategyResult],
    regime: str,
    rsi14: float | None,
    rvol: float | None,
    sector_rel_strength_pct: float | None,
    liquidity_ok: bool | None,
    spread_ok: bool | None = True,
    weights: dict[str, float] | None = None,
    weights_version: str = "v1_experimental",
) -> CombinedScoreResult:
    w = weights or DEFAULT_EXPERIMENTAL_WEIGHTS
    missing: list[str] = []
    conflicts: list[str] = []
    components: list[ComponentScore] = []

    buy_strats = [s for s in strategy_results if s.direction == "BUY" and s.state in ("CONFIRMED BY RULES", "POTENTIAL BUY")]
    sell_strats = [s for s in strategy_results if s.direction == "SELL" and s.state in ("CONFIRMED BY RULES", "POTENTIAL SELL")]

    if buy_strats and sell_strats:
        conflicts.append(
            f"Conflicting strategies: BUY ({', '.join(s.strategy_code for s in buy_strats)}) vs "
            f"SELL ({', '.join(s.strategy_code for s in sell_strats)})"
        )

    # 1. Market-regime alignment (15)
    w_reg = w["market_regime_alignment"]
    if regime == "TRENDING_BULLISH":
        reg_b, reg_s, reg_exp = w_reg, 0.0, "Market regime is TRENDING_BULLISH"
    elif regime == "TRENDING_BEARISH":
        reg_b, reg_s, reg_exp = 0.0, w_reg, "Market regime is TRENDING_BEARISH"
    elif regime == "SIDEWAYS":
        reg_b, reg_s, reg_exp = w_reg * 0.25, w_reg * 0.25, "Sideways regime offers limited directional edge"
    elif regime == "HIGH_VOLATILITY":
        reg_b, reg_s, reg_exp = w_reg * 0.2, w_reg * 0.2, "High volatility regime requires strict confirmation"
    else:
        reg_b, reg_s, reg_exp = 0.0, 0.0, "Regime is UNCERTAIN — zero directional regime credit"
    components.append(ComponentScore("market_regime_alignment", w_reg, reg_b, reg_s, True, reg_exp))

    # 2. Strategy setup quality (25)
    w_setup = w["strategy_setup_quality"]
    if not strategy_results:
        missing.append("strategy_results")
        components.append(ComponentScore("strategy_setup_quality", w_setup, None, None, False, "No strategy evaluations supplied"))
    else:
        total_s = max(1, len(strategy_results))
        b_setup = min(w_setup, w_setup * (len(buy_strats) / min(3, total_s)))
        s_setup = min(w_setup, w_setup * (len(sell_strats) / min(3, total_s)))
        components.append(
            ComponentScore(
                "strategy_setup_quality",
                w_setup,
                round(b_setup, 2),
                round(s_setup, 2),
                True,
                f"{len(buy_strats)} bullish setups, {len(sell_strats)} bearish setups across {len(strategy_results)} strategies",
            )
        )

    # 3. Entry confirmation (20)
    w_conf = w["entry_confirmation"]
    b_conf_count = sum(1 for s in buy_strats if s.state == "CONFIRMED BY RULES")
    s_conf_count = sum(1 for s in sell_strats if s.state == "CONFIRMED BY RULES")
    b_conf = min(w_conf, w_conf * (0.75 if b_conf_count == 1 else (1.0 if b_conf_count >= 2 else (0.35 if buy_strats else 0.0))))
    s_conf = min(w_conf, w_conf * (0.75 if s_conf_count == 1 else (1.0 if s_conf_count >= 2 else (0.35 if sell_strats else 0.0))))
    components.append(
        ComponentScore(
            "entry_confirmation",
            w_conf,
            round(b_conf, 2),
            round(s_conf, 2),
            True,
            f"Confirmed-by-rules count: BUY={b_conf_count}, SELL={s_conf_count}",
        )
    )

    # 4. Momentum (15)
    w_mom = w["momentum"]
    if rsi14 is None:
        missing.append("rsi14")
        components.append(ComponentScore("momentum", w_mom, None, None, False, "RSI(14) unavailable"))
    else:
        if rsi14 >= 60:
            mb, ms = w_mom, 0.0
        elif rsi14 >= 52:
            mb, ms = w_mom * 0.6, 0.0
        elif rsi14 <= 40:
            mb, ms = 0.0, w_mom
        elif rsi14 <= 48:
            mb, ms = 0.0, w_mom * 0.6
        else:
            mb, ms = 0.0, 0.0
        components.append(ComponentScore("momentum", w_mom, round(mb, 2), round(ms, 2), True, f"RSI(14) = {rsi14:.1f}"))

    # 5. Volume confirmation (10)
    w_vol = w["volume_confirmation"]
    if rvol is None:
        missing.append("relative_volume")
        components.append(ComponentScore("volume_confirmation", w_vol, None, None, False, "Relative volume unavailable"))
    else:
        vol_mult = 1.0 if rvol >= 1.8 else (0.7 if rvol >= 1.4 else (0.3 if rvol >= 1.0 else 0.0))
        vb = round(w_vol * vol_mult, 2) if len(buy_strats) >= len(sell_strats) and buy_strats else 0.0
        vs = round(w_vol * vol_mult, 2) if len(sell_strats) >= len(buy_strats) and sell_strats else 0.0
        components.append(ComponentScore("volume_confirmation", w_vol, vb, vs, True, f"RVOL = {rvol:.2f}x"))

    # 6. Sector / relative strength (10)
    w_sec = w["sector_relative_strength"]
    if sector_rel_strength_pct is None:
        missing.append("sector_relative_strength")
        components.append(ComponentScore("sector_relative_strength", w_sec, None, None, False, "Sector relative strength unavailable"))
    else:
        if sector_rel_strength_pct >= 0.5:
            sb, ss = w_sec, 0.0
        elif sector_rel_strength_pct > 0.1:
            sb, ss = w_sec * 0.5, 0.0
        elif sector_rel_strength_pct <= -0.5:
            sb, ss = 0.0, w_sec
        elif sector_rel_strength_pct < -0.1:
            sb, ss = 0.0, w_sec * 0.5
        else:
            sb, ss = 0.0, 0.0
        components.append(
            ComponentScore("sector_relative_strength", w_sec, round(sb, 2), round(ss, 2), True, f"Sector RS vs NIFTY = {sector_rel_strength_pct:+.2f}%")
        )

    # 7. Liquidity / spread quality (5)
    w_liq = w["liquidity_spread_quality"]
    if liquidity_ok is None:
        missing.append("liquidity_quality")
        components.append(ComponentScore("liquidity_spread_quality", w_liq, None, None, False, "Liquidity data unavailable"))
    else:
        ok = bool(liquidity_ok and (spread_ok if spread_ok is not None else True))
        lb = w_liq if (ok and buy_strats) else 0.0
        ls = w_liq if (ok and sell_strats) else 0.0
        components.append(
            ComponentScore(
                "liquidity_spread_quality",
                w_liq,
                lb,
                ls,
                True,
                "Liquidity & spread within configured limits" if ok else "Liquidity/spread below quality threshold",
            )
        )

    strat_contribs = [
        {
            "strategy_code": s.strategy_code,
            "direction": s.direction,
            "state": s.state,
            "passed": len(s.confirmations_passed),
            "failed": len(s.confirmations_failed),
        }
        for s in strategy_results
    ]

    if missing:
        return CombinedScoreResult(
            symbol=symbol,
            direction="NEUTRAL",
            bullish_score=None,
            bearish_score=None,
            net_score=None,
            score_status="INCOMPLETE",
            experimental_band="INCOMPLETE — MISSING REQUIRED INPUTS",
            weights_version=weights_version,
            components=[asdict(c) for c in components],
            strategy_contributions=strat_contribs,
            conflicts=conflicts,
            missing_inputs=missing,
        )

    bullish_total = round(sum(c.bullish_points or 0.0 for c in components), 2)
    bearish_total = round(sum(c.bearish_points or 0.0 for c in components), 2)
    net = round(max(-100.0, min(100.0, bullish_total - bearish_total)), 2)

    if net >= 60:
        band, direction = "EXPERIMENTAL: STRONG BULLISH EVIDENCE", "BUY"
    elif net >= 30:
        band, direction = "EXPERIMENTAL: MODERATE BULLISH EVIDENCE", "BUY"
    elif net <= -60:
        band, direction = "EXPERIMENTAL: STRONG BEARISH EVIDENCE", "SELL"
    elif net <= -30:
        band, direction = "EXPERIMENTAL: MODERATE BEARISH EVIDENCE", "SELL"
    else:
        band, direction = "NO CLEAR DIRECTIONAL ADVANTAGE", "NEUTRAL"

    return CombinedScoreResult(
        symbol=symbol,
        direction=direction,
        bullish_score=bullish_total,
        bearish_score=bearish_total,
        net_score=net,
        score_status="EXPERIMENTAL_COMPLETE",
        experimental_band=band,
        weights_version=weights_version,
        components=[asdict(c) for c in components],
        strategy_contributions=strat_contribs,
        conflicts=conflicts,
        missing_inputs=[],
    )
