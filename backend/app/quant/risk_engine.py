"""Central Risk Management Veto & Trade Plan Sizing Engine (Spec §§28–31).

Final authority over ALL trade candidates. A high directional score can NEVER override a risk veto.
Does NOT invent user capital or risk limits — rejects sizing if user capital is unconfigured.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from decimal import Decimal, ROUND_FLOOR, ROUND_HALF_UP
from typing import Any

from app.quant.costs import CostSchedule, calculate_roundtrip_charges


@dataclass
class RiskProfile:
    total_trading_capital: Decimal | None
    available_capital: Decimal | None
    max_risk_per_trade_amount: Decimal | None
    max_risk_per_trade_pct: float | None = None
    max_daily_loss: Decimal | None = None
    max_trades_per_day: int | None = None
    max_simultaneous_positions: int | None = None
    max_capital_exposure_pct: float | None = None
    max_sector_exposure_pct: float | None = None
    max_position_concentration_pct: float | None = None
    min_net_rr_ratio: float = 2.0
    max_consecutive_losses: int | None = None
    min_liquidity_traded_value: Decimal = Decimal("10000000")
    max_spread_pct: float = 0.25
    max_extension_pct: float = 1.2
    slippage_bps: float = 5.0  # One-way slippage per executed leg (5 bps = 0.05% per leg, 0.10% round-trip)


@dataclass
class TradeCandidateInput:
    symbol: str
    exchange: str
    direction: str  # BUY / SELL
    strategy_code: str
    entry_price: Decimal
    stop_loss: Decimal
    stop_method: str
    target_1: Decimal | None
    target_2: Decimal | None
    product: str = "INTRADAY"
    tick_size: Decimal = Decimal("0.05")
    data_fresh: bool = True
    volume_available: bool = True
    instrument_mapped: bool = True
    candle_complete: bool = True
    is_halted_or_circuit: bool = False
    market_tradable: bool = True
    model_approved: bool = True
    features_complete: bool = True
    is_out_of_distribution: bool = False
    has_conflicting_position: bool = False
    traded_value: Decimal | None = None
    spread_pct: float | None = None
    extension_pct: float | None = None
    current_daily_loss: Decimal = Decimal("0")
    trades_taken_today: int = 0
    open_positions_count: int = 0
    current_capital_deployed: Decimal = Decimal("0")
    current_sector_exposure: Decimal = Decimal("0")
    consecutive_losses: int = 0
    cooldown_active: bool = False
    invalidation_condition: str = ""


@dataclass
class EvaluatedTradePlan:
    symbol: str
    exchange: str
    direction: str
    strategy_code: str
    product: str
    approved: bool
    final_decision: str  # BUY CANDIDATE | SHORT CANDIDATE | WAIT | NO TRADE | REJECTED BY RISK
    quantity_status: str  # CALCULATED | QUANTITY NOT AVAILABLE
    entry_price: str
    stop_loss: str
    stop_method: str
    target_1: str | None
    target_2: str | None
    risk_per_share: str
    reward_per_share: str | None
    gross_rr: float | None
    net_rr: float | None
    suggested_quantity: int
    capital_allocation: str
    max_planned_loss: str
    estimated_charges: str
    estimated_slippage: str
    remaining_risk_capacity: str | None
    charge_breakdown: dict[str, Any]
    checks: list[dict[str, Any]] = field(default_factory=list)
    veto_reasons: list[str] = field(default_factory=list)
    invalidation_condition: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def evaluate_risk_and_trade_plan(
    candidate: TradeCandidateInput,
    profile: RiskProfile,
    cost_schedule: CostSchedule | None = None,
) -> EvaluatedTradePlan:
    checks: list[dict[str, Any]] = []
    veto_reasons: list[str] = []

    def _check(name: str, passed: bool, reason: str) -> None:
        checks.append({"check": name, "passed": passed, "detail": reason})
        if not passed:
            veto_reasons.append(f"[{name}] {reason}")

    # 1. Data Integrity & Market Gates (Spec §28)
    _check("data_freshness", candidate.data_fresh, "Market data is fresh" if candidate.data_fresh else "Market data is stale, disconnected, or invalid")
    _check("volume_availability", candidate.volume_available, "Required volume verified" if candidate.volume_available else "Required volume data is unavailable")
    _check("instrument_mapping", candidate.instrument_mapped, "Groww instrument mapping verified" if candidate.instrument_mapped else "Instrument mapping is uncertain or inactive")
    _check("candle_confirmation", candidate.candle_complete, "Completed candle confirmed" if candidate.candle_complete else "Candle confirmation is incomplete")
    _check("halt_and_circuit", not candidate.is_halted_or_circuit, "No halt or circuit restriction" if not candidate.is_halted_or_circuit else "Instrument is halted or at circuit limit")
    _check("market_tradable", candidate.market_tradable, "Market session is tradable" if candidate.market_tradable else "Market session is closed or non-tradable")
    _check("model_approval", candidate.model_approved, "Required model status approved" if candidate.model_approved else "Required ML model is not approved for this setup")
    _check("features_complete", candidate.features_complete, "All required features available" if candidate.features_complete else "Required model/strategy features are missing")
    _check("ood_and_drift", not candidate.is_out_of_distribution, "Observation within training distribution" if not candidate.is_out_of_distribution else "Out-of-distribution (OOD) / drift control rejected observation")
    _check("position_conflict", not candidate.has_conflicting_position, "No conflicting open position" if not candidate.has_conflicting_position else "Conflicting open position already exists")

    # 2. Liquidity, Spread & Extension Gates
    if candidate.traded_value is not None:
        liq_pass = candidate.traded_value >= profile.min_liquidity_traded_value
        _check(
            "liquidity_filter",
            liq_pass,
            f"Traded value ₹{candidate.traded_value:,.0f} vs min ₹{profile.min_liquidity_traded_value:,.0f}",
        )
    if candidate.spread_pct is not None:
        sp_pass = candidate.spread_pct <= profile.max_spread_pct
        _check("spread_filter", sp_pass, f"Bid-ask spread {candidate.spread_pct:.3f}% vs max {profile.max_spread_pct:.3f}%")
    if candidate.extension_pct is not None:
        ext_pass = candidate.extension_pct <= profile.max_extension_pct
        _check("entry_extension", ext_pass, f"Extension {candidate.extension_pct:.2f}% vs max {profile.max_extension_pct:.2f}%")

    # 3. Stop / Target Geometry
    entry = candidate.entry_price
    stop = candidate.stop_loss
    if candidate.direction.upper() == "BUY":
        risk_per_share = entry - stop
        target_ref = candidate.target_2 or candidate.target_1
        reward_per_share = (target_ref - entry) if target_ref is not None else None
    else:
        risk_per_share = stop - entry
        target_ref = candidate.target_2 or candidate.target_1
        reward_per_share = (entry - target_ref) if target_ref is not None else None

    geom_ok = risk_per_share > Decimal("0") and (reward_per_share is not None and reward_per_share > Decimal("0"))
    _check(
        "stop_target_geometry",
        geom_ok,
        f"Risk/share ₹{risk_per_share:.2f}, Reward/share ₹{reward_per_share:.2f}" if geom_ok else "Invalid stop-loss or unjustified target geometry",
    )

    # 4. Personal Capital & Account Limit Gates (Never invent capital!)
    capital_configured = profile.total_trading_capital is not None and profile.available_capital is not None and profile.total_trading_capital > 0
    _check(
        "capital_configured",
        capital_configured,
        f"Available capital ₹{profile.available_capital:,.2f}" if capital_configured else "Trading capital not configured in Settings (Spec §30 forbids inventing capital)",
    )

    allowed_risk: Decimal | None = None
    if profile.max_risk_per_trade_amount is not None and profile.max_risk_per_trade_amount > 0:
        allowed_risk = profile.max_risk_per_trade_amount
    elif profile.max_risk_per_trade_pct is not None and profile.total_trading_capital:
        allowed_risk = (profile.total_trading_capital * Decimal(str(profile.max_risk_per_trade_pct)) / Decimal("100")).quantize(Decimal("0.01"))
    _check(
        "risk_per_trade_configured",
        allowed_risk is not None and allowed_risk > 0,
        f"Max risk/trade ₹{allowed_risk:,.2f}" if allowed_risk else "Max risk per trade not configured in Settings",
    )

    if profile.max_daily_loss is not None:
        daily_ok = candidate.current_daily_loss < profile.max_daily_loss
        _check("daily_loss_limit", daily_ok, f"Daily loss ₹{candidate.current_daily_loss:,.2f} / limit ₹{profile.max_daily_loss:,.2f}")

    if profile.max_trades_per_day is not None:
        trades_ok = candidate.trades_taken_today < profile.max_trades_per_day
        _check("max_trades_per_day", trades_ok, f"Trades today {candidate.trades_taken_today} / max {profile.max_trades_per_day}")

    if profile.max_simultaneous_positions is not None:
        pos_ok = candidate.open_positions_count < profile.max_simultaneous_positions
        _check("max_simultaneous_positions", pos_ok, f"Open positions {candidate.open_positions_count} / max {profile.max_simultaneous_positions}")

    if profile.max_consecutive_losses is not None:
        cl_ok = candidate.consecutive_losses < profile.max_consecutive_losses and not candidate.cooldown_active
        _check(
            "consecutive_loss_cooldown",
            cl_ok,
            f"Consecutive losses {candidate.consecutive_losses} / max {profile.max_consecutive_losses}, cooldown={candidate.cooldown_active}",
        )

    # 5. Position Sizing & Realistic Cost + Net R:R Computation
    quantity = 0
    slippage_per_share = (entry * Decimal(str(profile.slippage_bps)) / Decimal("10000")).quantize(Decimal("0.01"))
    eff_risk_per_share = risk_per_share + (slippage_per_share * Decimal("2"))

    if geom_ok and capital_configured and allowed_risk and eff_risk_per_share > 0 and profile.available_capital:
        qty_by_risk = int((allowed_risk / eff_risk_per_share).to_integral_value(rounding=ROUND_FLOOR))
        qty_by_cash = int((profile.available_capital / entry).to_integral_value(rounding=ROUND_FLOOR))
        quantity = max(0, min(qty_by_risk, qty_by_cash))

        if profile.max_capital_exposure_pct and profile.total_trading_capital:
            max_cap = profile.total_trading_capital * Decimal(str(profile.max_capital_exposure_pct)) / Decimal("100")
            rem_cap = max(Decimal("0"), max_cap - candidate.current_capital_deployed)
            qty_by_exp = int((rem_cap / entry).to_integral_value(rounding=ROUND_FLOOR))
            quantity = min(quantity, qty_by_exp)

        if profile.max_sector_exposure_pct and profile.total_trading_capital:
            max_sec = profile.total_trading_capital * Decimal(str(profile.max_sector_exposure_pct)) / Decimal("100")
            rem_sec = max(Decimal("0"), max_sec - candidate.current_sector_exposure)
            qty_by_sec = int((rem_sec / entry).to_integral_value(rounding=ROUND_FLOOR))
            quantity = min(quantity, qty_by_sec)

        if profile.max_position_concentration_pct and profile.total_trading_capital:
            max_pos_val = profile.total_trading_capital * Decimal(str(profile.max_position_concentration_pct)) / Decimal("100")
            qty_by_conc = int((max_pos_val / entry).to_integral_value(rounding=ROUND_FLOOR))
            quantity = min(quantity, qty_by_conc)

    quantity_status = "CALCULATED" if (capital_configured and allowed_risk and allowed_risk > 0 and quantity >= 1) else "QUANTITY NOT AVAILABLE"

    _check(
        "position_sizing",
        quantity >= 1,
        f"Calculated quantity = {quantity} shares" if quantity >= 1 else "Calculated quantity is 0 under current risk/capital/exposure limits",
    )

    charges_obj = calculate_roundtrip_charges(
        entry_price=entry,
        exit_price=target_ref or entry,
        quantity=max(1, quantity),
        direction=candidate.direction,
        product=candidate.product,
        schedule=cost_schedule,
    )
    est_slippage_total = (slippage_per_share * Decimal("2") * Decimal(max(1, quantity))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    gross_rr: float | None = None
    net_rr: float | None = None
    if geom_ok and reward_per_share is not None and quantity >= 1:
        gross_risk = risk_per_share * Decimal(quantity)
        gross_reward = reward_per_share * Decimal(quantity)
        gross_rr = round(float(gross_reward / gross_risk), 2) if gross_risk > 0 else None
        net_risk = gross_risk + charges_obj.total_charges + est_slippage_total
        net_reward = gross_reward - charges_obj.total_charges - est_slippage_total
        net_rr = round(float(net_reward / net_risk), 2) if net_risk > 0 else None

        rr_pass = net_rr is not None and net_rr >= profile.min_net_rr_ratio
        _check(
            "min_net_risk_reward",
            rr_pass,
            f"Net R:R = 1:{net_rr:.2f} (Gross 1:{gross_rr:.2f}) after ₹{charges_obj.total_charges} charges + ₹{est_slippage_total} slippage vs min 1:{profile.min_net_rr_ratio:.2f}",
        )
    else:
        _check("min_net_risk_reward", False, "Cannot verify net R:R without valid geometry and positive quantity")

    capital_alloc = (entry * Decimal(quantity)).quantize(Decimal("0.01"))
    max_planned_loss = (
        (risk_per_share * Decimal(quantity) + charges_obj.total_charges + est_slippage_total).quantize(Decimal("0.01"))
        if quantity > 0
        else Decimal("0.00")
    )
    rem_risk = (
        str((profile.max_daily_loss - candidate.current_daily_loss).quantize(Decimal("0.01")))
        if profile.max_daily_loss is not None
        else None
    )

    is_approved = len(veto_reasons) == 0
    if is_approved:
        final_decision = "BUY CANDIDATE" if candidate.direction.upper() == "BUY" else "SHORT CANDIDATE"
    elif not candidate.market_tradable or not candidate.data_fresh:
        final_decision = "NO TRADE"
    elif not candidate.candle_complete:
        final_decision = "WAIT"
    else:
        final_decision = "REJECTED BY RISK"

    return EvaluatedTradePlan(
        symbol=candidate.symbol,
        exchange=candidate.exchange,
        direction=candidate.direction.upper(),
        strategy_code=candidate.strategy_code,
        product=candidate.product.upper(),
        approved=is_approved,
        final_decision=final_decision,
        quantity_status=quantity_status,
        entry_price=f"{entry:.2f}",
        stop_loss=f"{stop:.2f}",
        stop_method=candidate.stop_method,
        target_1=f"{candidate.target_1:.2f}" if candidate.target_1 is not None else None,
        target_2=f"{candidate.target_2:.2f}" if candidate.target_2 is not None else None,
        risk_per_share=f"{risk_per_share:.2f}",
        reward_per_share=f"{reward_per_share:.2f}" if reward_per_share is not None else None,
        gross_rr=gross_rr,
        net_rr=net_rr,
        suggested_quantity=quantity,
        capital_allocation=f"{capital_alloc:.2f}",
        max_planned_loss=f"{max_planned_loss:.2f}",
        estimated_charges=str(charges_obj.total_charges),
        estimated_slippage=str(est_slippage_total),
        remaining_risk_capacity=rem_risk,
        charge_breakdown=charges_obj.to_dict(),
        checks=checks,
        veto_reasons=veto_reasons,
        invalidation_condition=candidate.invalidation_condition or f"Breach of stop-loss ₹{stop:.2f}",
    )
