"""Intelligent Monotonic Trailing Exit, Profit Protection & MAE/MFE Lifecycle Engine (v0.6.0 Part 7).

Key invariants:
- Protective stop-loss NEVER widens (LONG stops only move UP; SHORT stops only move DOWN).
- Hard stop checked BEFORE advancing stop on the same bar (zero look-ahead, conservative).
- Supports ATR / Chandelier / Swing-structure trailing stops, Breakeven@1R, Partial Profit Booking,
  completed-bar VWAP + EMA reversal protection, and mandatory 15:10 IST intraday square-off
  (safety buffer ahead of Groww's published 15:20 IST equity intraday cutoff).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class TrailingExitState:
    symbol: str
    side: str  # LONG | SHORT
    entry_price: float
    initial_stop_loss: float
    current_stop_loss: float
    target_price: float | None = None
    highest_price_since_entry: float | None = None
    lowest_price_since_entry: float | None = None
    partial_booked_1r: bool = False
    mae_abs: float = 0.0
    mae_pct: float = 0.0
    mfe_abs: float = 0.0
    mfe_pct: float = 0.0
    atr_multiplier: float = 2.0
    partial_1r_fraction: float = 0.5
    squareoff_ist_hhmm: str = "15:10"

    def __post_init__(self) -> None:
        self.side = self.side.upper()
        if self.highest_price_since_entry is None:
            self.highest_price_since_entry = self.entry_price
        if self.lowest_price_since_entry is None:
            self.lowest_price_since_entry = self.entry_price

    @property
    def risk_unit_1r(self) -> float:
        return max(0.05, abs(self.entry_price - self.initial_stop_loss))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TrailingExitDecision:
    action: str  # HOLD | BOOK_PARTIAL_1R | EXIT_STOP_LOSS | EXIT_TRAILING_STOP | EXIT_TARGET | EXIT_REVERSAL | EXIT_TIME_SQUAREOFF
    new_stop_loss: float
    stop_ratcheted: bool
    exit_price_reference: float | None
    partial_fraction: float = 0.0
    current_r_multiple: float = 0.0
    mae_pct: float = 0.0
    mfe_pct: float = 0.0
    exit_efficiency_pct: float | None = None
    reasons: list[str] = field(default_factory=list)
    state: dict[str, Any] = field(default_factory=dict)

    @property
    def reason(self) -> str:
        return "; ".join(self.reasons) if self.reasons else self.action

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["reason"] = self.reason
        return d


def step_trailing_exit(
    state: TrailingExitState,
    *,
    bar_high: float,
    bar_low: float,
    bar_close: float,
    atr14: float | None = None,
    swing_low: float | None = None,
    swing_high: float | None = None,
    vwap: float | None = None,
    ema9: float | None = None,
    ema21: float | None = None,
    bar_is_complete: bool = True,
    ist_hhmm: str | None = None,
    enable_reversal_exit: bool = True,
) -> TrailingExitDecision:
    """Advance trailing exit state by one bar with strict monotonicity & zero look-ahead."""
    is_long = state.side == "LONG"
    reasons: list[str] = []

    # 1. Update MFE / MAE from valid observed price range
    state.highest_price_since_entry = max(state.highest_price_since_entry or state.entry_price, bar_high)
    state.lowest_price_since_entry = min(state.lowest_price_since_entry or state.entry_price, bar_low)

    if is_long:
        adverse = max(0.0, state.entry_price - state.lowest_price_since_entry)
        favourable = max(0.0, state.highest_price_since_entry - state.entry_price)
        current_move = bar_close - state.entry_price
    else:
        adverse = max(0.0, state.highest_price_since_entry - state.entry_price)
        favourable = max(0.0, state.entry_price - state.lowest_price_since_entry)
        current_move = state.entry_price - bar_close

    state.mae_abs = round(adverse, 4)
    state.mfe_abs = round(favourable, 4)
    state.mae_pct = round(adverse / state.entry_price * 100.0, 3) if state.entry_price > 0 else 0.0
    state.mfe_pct = round(favourable / state.entry_price * 100.0, 3) if state.entry_price > 0 else 0.0
    r_mult = round(current_move / state.risk_unit_1r, 2)

    def _eff(exit_p: float) -> float | None:
        if state.mfe_abs <= 0 or state.mfe_pct < 0.05:
            return None
        realised = (exit_p - state.entry_price) if is_long else (state.entry_price - exit_p)
        return round(max(-100.0, min(100.0, realised / state.mfe_abs * 100.0)), 2)

    # 2. Check existing protective stop FIRST (conservative same-bar stop-first rule)
    stop_hit = (bar_low <= state.current_stop_loss) if is_long else (bar_high >= state.current_stop_loss)
    target_hit = (
        ((bar_high >= state.target_price) if is_long else (bar_low <= state.target_price))
        if state.target_price is not None
        else False
    )

    if stop_hit:
        is_trailing = (
            (state.current_stop_loss > state.initial_stop_loss)
            if is_long
            else (state.current_stop_loss < state.initial_stop_loss)
        )
        act = "EXIT_TRAILING_STOP" if is_trailing else "EXIT_STOP_LOSS"
        if target_hit:
            reasons.append("Conservative same-bar rule: stop and target both in bar range — stop assumed hit first.")
        reasons.append(f"Protective stop ₹{state.current_stop_loss:.2f} breached.")
        return TrailingExitDecision(
            action=act,
            new_stop_loss=state.current_stop_loss,
            stop_ratcheted=False,
            exit_price_reference=state.current_stop_loss,
            current_r_multiple=r_mult,
            mae_pct=state.mae_pct,
            mfe_pct=state.mfe_pct,
            exit_efficiency_pct=_eff(state.current_stop_loss),
            reasons=reasons,
            state=state.to_dict(),
        )

    # 3. Target reached
    if target_hit and state.target_price is not None:
        reasons.append(f"Target ₹{state.target_price:.2f} reached.")
        t_r = round(
            ((state.target_price - state.entry_price) if is_long else (state.entry_price - state.target_price))
            / state.risk_unit_1r,
            2,
        )
        return TrailingExitDecision(
            action="EXIT_TARGET",
            new_stop_loss=state.current_stop_loss,
            stop_ratcheted=False,
            exit_price_reference=state.target_price,
            current_r_multiple=t_r,
            mae_pct=state.mae_pct,
            mfe_pct=state.mfe_pct,
            exit_efficiency_pct=_eff(state.target_price),
            reasons=reasons,
            state=state.to_dict(),
        )

    # 4. Mandatory intraday square-off time buffer (15:10 IST ahead of Groww's 15:20 IST cutoff)
    if ist_hhmm and ist_hhmm >= state.squareoff_ist_hhmm:
        reasons.append(
            f"Intraday square-off buffer ({state.squareoff_ist_hhmm} IST) reached — closing simulated intraday position before 15:20 IST cutoff."
        )
        return TrailingExitDecision(
            action="EXIT_TIME_SQUAREOFF",
            new_stop_loss=state.current_stop_loss,
            stop_ratcheted=False,
            exit_price_reference=bar_close,
            current_r_multiple=r_mult,
            mae_pct=state.mae_pct,
            mfe_pct=state.mfe_pct,
            exit_efficiency_pct=_eff(bar_close),
            reasons=reasons,
            state=state.to_dict(),
        )

    # 5. Completed-bar VWAP + EMA reversal exit (never exits on noisy single tick!)
    if bar_is_complete and enable_reversal_exit and r_mult >= 0.5:
        vwap_lost = vwap is not None and ((is_long and bar_close < vwap) or ((not is_long) and bar_close > vwap))
        ema_flipped = (
            ema9 is not None
            and ema21 is not None
            and ((is_long and ema9 < ema21 and bar_close < ema21) or ((not is_long) and ema9 > ema21 and bar_close > ema21))
        )
        if vwap_lost and ema_flipped:
            reasons.append("Completed-bar VWAP loss + EMA 9/21 reversal while in profit — protecting accrued gain.")
            return TrailingExitDecision(
                action="EXIT_REVERSAL",
                new_stop_loss=state.current_stop_loss,
                stop_ratcheted=False,
                exit_price_reference=bar_close,
                current_r_multiple=r_mult,
                mae_pct=state.mae_pct,
                mfe_pct=state.mfe_pct,
                exit_efficiency_pct=_eff(bar_close),
                reasons=reasons,
                state=state.to_dict(),
            )

    # 6. Dynamic Monotonic Trailing Stop Update (NEVER widens risk!)
    prev_sl = state.current_stop_loss
    candidates: list[tuple[float, str]] = []

    if atr14 is not None and atr14 > 0:
        if is_long:
            candidates.append((round(state.highest_price_since_entry - state.atr_multiplier * atr14, 2), f"Chandelier ATR({state.atr_multiplier}x) trail"))
        else:
            candidates.append((round(state.lowest_price_since_entry + state.atr_multiplier * atr14, 2), f"Chandelier ATR({state.atr_multiplier}x) trail"))

    if is_long and swing_low is not None and swing_low > 0:
        candidates.append((round(swing_low, 2), "Swing-low structure trail"))
    elif (not is_long) and swing_high is not None and swing_high > 0:
        candidates.append((round(swing_high, 2), "Swing-high structure trail"))

    # Partial 1R profit booking + breakeven protection
    partial_now = False
    peak_r = favourable / state.risk_unit_1r
    if peak_r >= 1.0 and not state.partial_booked_1r:
        state.partial_booked_1r = True
        partial_now = True
        candidates.append((round(state.entry_price, 2), "Breakeven stop after >=1R favourable move"))

    ratcheted = False
    chosen_label = ""
    for cand_sl, label in candidates:
        if is_long:
            # Must tighten upward AND stay strictly below current close
            if cand_sl > state.current_stop_loss and cand_sl < bar_close:
                state.current_stop_loss = cand_sl
                ratcheted = True
                chosen_label = label
        else:
            # Must tighten downward AND stay strictly above current close
            if cand_sl < state.current_stop_loss and cand_sl > bar_close:
                state.current_stop_loss = cand_sl
                ratcheted = True
                chosen_label = label

    if ratcheted:
        reasons.append(f"Trailing stop tightened ₹{prev_sl:.2f} → ₹{state.current_stop_loss:.2f} ({chosen_label}).")

    if partial_now:
        reasons.append(f"1R favourable target reached (MFE {state.mfe_pct:.2f}%): book {int(state.partial_1r_fraction*100)}% partial profit and trail remainder.")
        return TrailingExitDecision(
            action="BOOK_PARTIAL_1R",
            new_stop_loss=state.current_stop_loss,
            stop_ratcheted=ratcheted,
            exit_price_reference=bar_close,
            partial_fraction=state.partial_1r_fraction,
            current_r_multiple=r_mult,
            mae_pct=state.mae_pct,
            mfe_pct=state.mfe_pct,
            exit_efficiency_pct=_eff(bar_close),
            reasons=reasons,
            state=state.to_dict(),
        )

    if not reasons:
        reasons.append(f"Holding {state.side} position (SL ₹{state.current_stop_loss:.2f}, current {r_mult:+.2f}R).")

    return TrailingExitDecision(
        action="HOLD",
        new_stop_loss=state.current_stop_loss,
        stop_ratcheted=ratcheted,
        exit_price_reference=None,
        current_r_multiple=r_mult,
        mae_pct=state.mae_pct,
        mfe_pct=state.mfe_pct,
        exit_efficiency_pct=_eff(bar_close),
        reasons=reasons,
        state=state.to_dict(),
    )
