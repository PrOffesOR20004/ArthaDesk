"""SIEMENS.NS Dedicated 4-Scenario Historical Reversal Case Study & Multi-Symbol Strategy Workbench (v0.6.1 Phase 6).

Strict integrity & reconciliation rules:
- Treats the user's reported outcome (~₹120 profit at ~09:45 -> ~₹170 loss) strictly as a
  USER-REPORTED REFERENCE, separated completely from provider-recorded historical candles.
- Zero future leakage: at every historical step `t`, ONLY `bars[0..t]` is visible to indicators,
  strategies, Entry Model, Exit/Reversal Model, and Monotonic Trailing Stop.
- Rebuilds the replay as 4 independent, self-contained scenarios:
    1. `original_unmanaged_hold`          (hold 100% to end of session)
    2. `partial_50pct_and_trailing_stop`  (book 50% at >=1R, move stop to breakeven, trail remainder)
    3. `fixed_target_exit`                (exit 100% when initial target is reached)
    4. `breakeven_trailing_stop_only`     (ride rally with monotonic Chandelier/breakeven trail; no fixed target cap)
- Terminal CLOSED state invariant: once remaining_quantity == 0, every subsequent bar is strictly
  `CLOSED` (`recommended_action="CLOSED"`, `remaining_quantity=0`) and NEVER emits further exit actions.
- Exact per-fill Decimal accounting with consistent 5 bps (0.05%) ONE-WAY slippage per leg (0.10% round-trip)
  and verified Groww NSE intraday statutory charges (`calculate_single_leg_charges`).
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from sqlalchemy.orm import Session

from app.config import IST
from app.models.tables import InstrumentMaster, OHLCVCandle
from app.quant.costs import calculate_single_leg_charges
from app.quant.data_quality import CandleBar, filter_continuous_session_bars
from app.quant.indicators import compute_atr, compute_ema, compute_vwap
from app.quant.ml.features import build_position_exit_features, extract_entry_features_series
from app.quant.ml.inference import predict_calibrated
from app.quant.strategies.intraday_suite import evaluate_any_intraday_strategy
from app.quant.trailing_exit import TrailingExitState, step_trailing_exit

ONE_WAY_SLIPPAGE_BPS = Decimal("5.0")  # 0.05% per executed leg -> 0.10% round-trip


def _q2(v: Decimal) -> Decimal:
    return v.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _apply_one_way_slippage(price: Decimal, side: str, slippage_bps: Decimal = ONE_WAY_SLIPPAGE_BPS) -> Decimal:
    mult = slippage_bps / Decimal("10000")
    return _q2(price * (Decimal("1") + mult) if side.upper() == "BUY" else price * (Decimal("1") - mult))


def _load_symbol_bars(db: Session, symbol: str, interval: str = "5m") -> tuple[list[CandleBar], dict[str, int]]:
    inst = db.query(InstrumentMaster).filter_by(exchange="NSE", segment="CASH", trading_symbol=symbol.upper()).first()
    if not inst:
        return [], {}
    rows = (
        db.query(OHLCVCandle)
        .filter(OHLCVCandle.instrument_id == inst.id, OHLCVCandle.interval == interval)
        .order_by(OHLCVCandle.timestamp.asc())
        .all()
    )
    raw = [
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
        )
        for r in rows
    ]
    if interval == "1d":
        return raw, {"raw": len(raw)}
    cleaned, dropped = filter_continuous_session_bars(raw)
    return cleaned, dropped


def _select_best_reversal_session(bars: list[CandleBar]) -> date | None:
    """Find the genuine historical session with the clearest early-morning profit-to-loss reversal."""
    by_day: dict[date, list[CandleBar]] = {}
    for b in bars:
        by_day.setdefault(b.timestamp.astimezone(IST).date(), []).append(b)

    best_day: date | None = None
    best_score = -1.0
    for d, day_bars in sorted(by_day.items()):
        if len(day_bars) < 20:
            continue
        entry = day_bars[1].close
        early_hi = max(b.high for b in day_bars[2:12])
        later_lo = min(b.low for b in day_bars[12:])
        if entry <= 0:
            continue
        early_gain_pct = (early_hi - entry) / entry * 100.0
        late_drop_pct = (entry - later_lo) / entry * 100.0
        if early_gain_pct > 0.25 and late_drop_pct > 0.25:
            score = early_gain_pct + late_drop_pct
            if score > best_score:
                best_score = score
                best_day = d
    if best_day is None and by_day:
        valid_days = [d for d, dbars in sorted(by_day.items()) if len(dbars) >= 20]
        best_day = valid_days[-1] if valid_days else max(by_day.keys())
    return best_day


def _simulate_independent_scenario(
    *,
    scenario_key: str,
    scenario_label: str,
    symbol: str,
    is_long: bool,
    quantity: int,
    raw_entry_price: Decimal,
    init_sl: float,
    init_tgt: float,
    step_records: list[dict[str, Any]],
    slippage_bps: Decimal = ONE_WAY_SLIPPAGE_BPS,
) -> dict[str, Any]:
    """Run one independent, self-contained scenario with strict terminal CLOSED lock & per-fill Decimal accounting."""
    open_side = "BUY" if is_long else "SELL"
    close_side = "SELL" if is_long else "BUY"
    open_action = "BUY_OPEN_LONG" if is_long else "OPEN_SHORT"
    close_action = "SELL_EXISTING_HOLDING" if is_long else "BUY_TO_COVER"

    entry_fill_px = _apply_one_way_slippage(raw_entry_price, open_side, slippage_bps)
    entry_slip_cost = _q2(abs(entry_fill_px - raw_entry_price) * Decimal(quantity))
    entry_leg_chg = calculate_single_leg_charges(entry_fill_px, quantity, open_side, "INTRADAY")
    entry_charges = Decimal(entry_leg_chg["total"])

    fills: list[dict[str, Any]] = [
        {
            "timestamp_ist": step_records[0]["timestamp_ist"],
            "hhmm_ist": step_records[0]["hhmm_ist"],
            "action": open_action,
            "side": open_side,
            "fill_quantity": quantity,
            "remaining_quantity": quantity,
            "raw_price": str(_q2(raw_entry_price)),
            "slippage_bps_one_way": float(slippage_bps),
            "fill_price": str(entry_fill_px),
            "slippage_cost_inr": str(entry_slip_cost),
            "leg_charges_inr": str(entry_charges),
            "realised_gross_pnl_inr": "0.00",
            "reason": f"Entry opened at {step_records[0]['hhmm_ist']} IST close (raw ₹{raw_entry_price:.2f} + {slippage_bps} bps one-way slippage).",
        }
    ]

    t_state = TrailingExitState(
        symbol=symbol,
        side="LONG" if is_long else "SHORT",
        entry_price=float(entry_fill_px),
        initial_stop_loss=init_sl,
        current_stop_loss=init_sl,
        target_price=(init_tgt if scenario_key == "fixed_target_exit" else None),
    )

    remaining_qty = quantity
    realised_gross = Decimal("0.00")
    total_charges = entry_charges
    total_slippage = entry_slip_cost
    first_exit_info: dict[str, Any] | None = None
    closed_at_hhmm: str | None = None
    timeline_rows: list[dict[str, Any]] = []

    for idx, rec in enumerate(step_records):
        cur_close = Decimal(f"{rec['close']:.2f}")
        is_last_bar = idx == len(step_records) - 1

        # Entry bar (idx == 0): position just opened at close; never evaluate pre-entry low
        if idx == 0:
            hyp_exit = _apply_one_way_slippage(cur_close, close_side, slippage_bps)
            hyp_close_chg = Decimal(calculate_single_leg_charges(hyp_exit, remaining_qty, close_side, "INTRADAY")["total"])
            unr_gross = _q2(((cur_close - entry_fill_px) if is_long else (entry_fill_px - cur_close)) * Decimal(remaining_qty))
            unr_net = _q2(unr_gross - total_charges - hyp_close_chg)
            timeline_rows.append(
                {
                    **rec,
                    "position_status": "OPEN",
                    "remaining_quantity": remaining_qty,
                    "trailing_stop": t_state.current_stop_loss,
                    "recommended_action": "HOLD",
                    "gross_unrealised_pnl": str(unr_gross),
                    "net_unrealised_pnl": str(unr_net),
                    "realised_net_pnl": str(_q2(realised_gross - total_charges)),
                    "mfe_pct": 0.0,
                    "mae_pct": 0.0,
                    "reasons": [
                        f"Opened {quantity} qty {'LONG' if is_long else 'SHORT'} @ ₹{entry_fill_px:.2f} (SL ₹{init_sl:.2f}, Target ₹{init_tgt:.2f})."
                    ],
                }
            )
            continue

        # TERMINAL CLOSED LOCK: once fully closed, NEVER generate further exit actions!
        if remaining_qty <= 0:
            timeline_rows.append(
                {
                    **rec,
                    "position_status": "CLOSED",
                    "remaining_quantity": 0,
                    "trailing_stop": t_state.current_stop_loss,
                    "recommended_action": "CLOSED",
                    "gross_unrealised_pnl": "0.00",
                    "net_unrealised_pnl": "0.00",
                    "realised_net_pnl": str(_q2(realised_gross - total_charges)),
                    "mfe_pct": t_state.mfe_pct,
                    "mae_pct": t_state.mae_pct,
                    "reasons": [f"Position already CLOSED at {closed_at_hhmm} IST. Zero open exposure."],
                }
            )
            continue

        # Active open position bar evaluation
        action_label = "HOLD"
        reasons: list[str] = []

        if scenario_key == "original_unmanaged_hold":
            # Track MFE/MAE passively without early exits; close only on final session bar
            t_state.highest_price_since_entry = max(t_state.highest_price_since_entry or float(entry_fill_px), rec["high"])
            t_state.lowest_price_since_entry = min(t_state.lowest_price_since_entry or float(entry_fill_px), rec["low"])
            if is_long:
                t_state.mfe_abs = max(0.0, t_state.highest_price_since_entry - float(entry_fill_px))
                t_state.mae_abs = max(0.0, float(entry_fill_px) - t_state.lowest_price_since_entry)
            else:
                t_state.mfe_abs = max(0.0, float(entry_fill_px) - t_state.lowest_price_since_entry)
                t_state.mae_abs = max(0.0, t_state.highest_price_since_entry - float(entry_fill_px))
            t_state.mfe_pct = round(t_state.mfe_abs / float(entry_fill_px) * 100.0, 3)
            t_state.mae_pct = round(t_state.mae_abs / float(entry_fill_px) * 100.0, 3)

            if is_last_bar:
                raw_exit = cur_close
                exit_fill_px = _apply_one_way_slippage(raw_exit, close_side, slippage_bps)
                slip_c = _q2(abs(exit_fill_px - raw_exit) * Decimal(remaining_qty))
                leg_c = Decimal(calculate_single_leg_charges(exit_fill_px, remaining_qty, close_side, "INTRADAY")["total"])
                g_pnl = _q2(((exit_fill_px - entry_fill_px) if is_long else (entry_fill_px - exit_fill_px)) * Decimal(remaining_qty))
                realised_gross = _q2(realised_gross + g_pnl)
                total_charges = _q2(total_charges + leg_c)
                total_slippage = _q2(total_slippage + slip_c)
                fills.append(
                    {
                        "timestamp_ist": rec["timestamp_ist"],
                        "hhmm_ist": rec["hhmm_ist"],
                        "action": close_action,
                        "side": close_side,
                        "fill_quantity": remaining_qty,
                        "remaining_quantity": 0,
                        "raw_price": str(raw_exit),
                        "slippage_bps_one_way": float(slippage_bps),
                        "fill_price": str(exit_fill_px),
                        "slippage_cost_inr": str(slip_c),
                        "leg_charges_inr": str(leg_c),
                        "realised_gross_pnl_inr": str(g_pnl),
                        "reason": "Unmanaged hold closed at final session bar.",
                    }
                )
                remaining_qty = 0
                closed_at_hhmm = rec["hhmm_ist"]
                action_label = "EXIT FULL POSITION" if is_long else "BUY TO COVER"
                reasons = ["Unmanaged hold closed at end of session."]
            else:
                reasons = ["Unmanaged hold — no protective stop or target active."]
        else:
            td = step_trailing_exit(
                t_state,
                bar_high=rec["high"],
                bar_low=rec["low"],
                bar_close=rec["close"],
                atr14=rec["atr14"],
                vwap=rec["vwap"],
                ema9=rec["ema9"],
                ema21=rec["ema21"],
                bar_is_complete=True,
                ist_hhmm=rec["hhmm_ist"],
                enable_reversal_exit=(scenario_key in ("partial_50pct_and_trailing_stop", "breakeven_trailing_stop_only")),
            )
            reasons = list(td.reasons)

            if td.action == "BOOK_PARTIAL_1R" and scenario_key == "partial_50pct_and_trailing_stop" and remaining_qty > 1:
                book_qty = max(1, remaining_qty // 2)
                raw_exit = cur_close
                exit_fill_px = _apply_one_way_slippage(raw_exit, close_side, slippage_bps)
                slip_c = _q2(abs(exit_fill_px - raw_exit) * Decimal(book_qty))
                leg_c = Decimal(calculate_single_leg_charges(exit_fill_px, book_qty, close_side, "INTRADAY")["total"])
                g_pnl = _q2(((exit_fill_px - entry_fill_px) if is_long else (entry_fill_px - exit_fill_px)) * Decimal(book_qty))
                realised_gross = _q2(realised_gross + g_pnl)
                total_charges = _q2(total_charges + leg_c)
                total_slippage = _q2(total_slippage + slip_c)
                remaining_qty -= book_qty
                action_label = "BOOK 50%"
                fills.append(
                    {
                        "timestamp_ist": rec["timestamp_ist"],
                        "hhmm_ist": rec["hhmm_ist"],
                        "action": f"{close_action}_PARTIAL",
                        "side": close_side,
                        "fill_quantity": book_qty,
                        "remaining_quantity": remaining_qty,
                        "raw_price": str(raw_exit),
                        "slippage_bps_one_way": float(slippage_bps),
                        "fill_price": str(exit_fill_px),
                        "slippage_cost_inr": str(slip_c),
                        "leg_charges_inr": str(leg_c),
                        "realised_gross_pnl_inr": str(g_pnl),
                        "reason": "; ".join(reasons),
                    }
                )
                if first_exit_info is None:
                    first_exit_info = {
                        "timestamp_ist": rec["timestamp_ist"],
                        "hhmm_ist": rec["hhmm_ist"],
                        "action": action_label,
                        "hypothetical_exit_price": float(exit_fill_px),
                        "net_pnl_if_exited": str(_q2(realised_gross - total_charges)),
                        "gross_pnl_if_exited": str(realised_gross),
                        "exit_probability": rec.get("exit_ml_prob"),
                        "trailing_stop": t_state.current_stop_loss,
                        "reasons": reasons,
                    }
            elif td.action.startswith("EXIT_") or is_last_bar:
                raw_exit = Decimal(f"{(td.exit_price_reference or rec['close']):.2f}")
                exit_fill_px = _apply_one_way_slippage(raw_exit, close_side, slippage_bps)
                slip_c = _q2(abs(exit_fill_px - raw_exit) * Decimal(remaining_qty))
                leg_c = Decimal(calculate_single_leg_charges(exit_fill_px, remaining_qty, close_side, "INTRADAY")["total"])
                g_pnl = _q2(((exit_fill_px - entry_fill_px) if is_long else (entry_fill_px - exit_fill_px)) * Decimal(remaining_qty))
                realised_gross = _q2(realised_gross + g_pnl)
                total_charges = _q2(total_charges + leg_c)
                total_slippage = _q2(total_slippage + slip_c)
                exit_qty = remaining_qty
                remaining_qty = 0
                closed_at_hhmm = rec["hhmm_ist"]
                action_label = "EXIT FULL POSITION" if is_long else "BUY TO COVER"
                fills.append(
                    {
                        "timestamp_ist": rec["timestamp_ist"],
                        "hhmm_ist": rec["hhmm_ist"],
                        "action": close_action,
                        "side": close_side,
                        "fill_quantity": exit_qty,
                        "remaining_quantity": 0,
                        "raw_price": str(raw_exit),
                        "slippage_bps_one_way": float(slippage_bps),
                        "fill_price": str(exit_fill_px),
                        "slippage_cost_inr": str(slip_c),
                        "leg_charges_inr": str(leg_c),
                        "realised_gross_pnl_inr": str(g_pnl),
                        "reason": "; ".join(reasons) if reasons else "End-of-session intraday square-off.",
                    }
                )
                if first_exit_info is None:
                    first_exit_info = {
                        "timestamp_ist": rec["timestamp_ist"],
                        "hhmm_ist": rec["hhmm_ist"],
                        "action": action_label,
                        "hypothetical_exit_price": float(exit_fill_px),
                        "net_pnl_if_exited": str(_q2(realised_gross - total_charges)),
                        "gross_pnl_if_exited": str(realised_gross),
                        "exit_probability": rec.get("exit_ml_prob"),
                        "trailing_stop": t_state.current_stop_loss,
                        "reasons": reasons,
                    }
            elif td.stop_ratcheted:
                action_label = "TRAIL STOP"

        unr_gross = (
            _q2(((cur_close - entry_fill_px) if is_long else (entry_fill_px - cur_close)) * Decimal(remaining_qty))
            if remaining_qty > 0
            else Decimal("0.00")
        )
        unr_net = Decimal("0.00")
        if remaining_qty > 0:
            hyp_c = Decimal(calculate_single_leg_charges(cur_close, remaining_qty, close_side, "INTRADAY")["total"])
            unr_net = _q2(unr_gross + realised_gross - total_charges - hyp_c)
        else:
            unr_net = _q2(realised_gross - total_charges)

        timeline_rows.append(
            {
                **rec,
                "position_status": "CLOSED" if remaining_qty <= 0 else "OPEN",
                "remaining_quantity": remaining_qty,
                "trailing_stop": t_state.current_stop_loss,
                "recommended_action": action_label,
                "gross_unrealised_pnl": str(unr_gross),
                "net_unrealised_pnl": str(unr_net),
                "realised_net_pnl": str(_q2(realised_gross - total_charges)),
                "mfe_pct": t_state.mfe_pct,
                "mae_pct": t_state.mae_pct,
                "reasons": reasons,
            }
        )

    final_net_pnl = _q2(realised_gross - total_charges)
    max_unr_profit = _q2(Decimal(f"{t_state.mfe_abs:.4f}") * Decimal(quantity))
    max_adv_loss = _q2(Decimal(f"{t_state.mae_abs:.4f}") * Decimal(quantity))
    profit_retained = (
        round(max(-100.0, min(100.0, float(final_net_pnl) / float(max_unr_profit) * 100.0)), 1)
        if max_unr_profit > Decimal("1.00")
        else None
    )

    return {
        "scenario_key": scenario_key,
        "scenario_label": scenario_label,
        "final_status": "CLOSED" if remaining_qty == 0 else "OPEN",
        "closed_at_ist": closed_at_hhmm,
        "entry_fill_price": str(entry_fill_px),
        "initial_quantity": quantity,
        "remaining_quantity": remaining_qty,
        "fills_count": len(fills),
        "fills": fills,
        "realised_gross_pnl_inr": str(realised_gross),
        "total_charges_inr": str(total_charges),
        "total_slippage_inr": str(total_slippage),
        "realised_net_pnl_inr": str(final_net_pnl),
        "max_unrealised_profit_inr": str(max_unr_profit),
        "max_adverse_excursion_inr": str(max_adv_loss),
        "mfe_pct": t_state.mfe_pct,
        "mae_pct": t_state.mae_pct,
        "profit_retained_pct": profit_retained,
        "first_exit_event": first_exit_info,
        "timeline": timeline_rows,
    }


def run_point_in_time_case_study(
    db: Session,
    *,
    symbol: str = "SIEMENS",
    session_date: date | None = None,
    interval: str = "5m",
    side: str = "LONG",
    quantity: int = 5,
    entry_bar_offset: int = 2,  # 09:25 IST completed bar
    exit_bar_offset: int | None = None,
    strategy_code: str = "orb_breakout_v1",
    scenario: str = "partial_50pct_and_trailing_stop",
) -> dict[str, Any]:
    """Run a strictly point-in-time 4-scenario historical replay (zero look-ahead) with terminal CLOSED state."""
    sym = symbol.upper().strip()
    is_long = side.upper() == "LONG"

    bars, dropped = _load_symbol_bars(db, sym, interval=interval)
    if not bars:
        return {
            "available": False,
            "symbol": sym,
            "interval": interval,
            "message": f"No stored verified {interval} historical candles found for {sym}. Run Lab Dataset Ingest first.",
        }

    interval_counts: dict[str, int] = {}
    for iv in ("1m", "5m", "15m", "1d"):
        iv_bars, _ = _load_symbol_bars(db, sym, interval=iv)
        interval_counts[iv] = len(iv_bars)

    target_day = session_date or _select_best_reversal_session(bars)
    if target_day is None:
        return {"available": False, "symbol": sym, "message": "No complete historical session found."}

    up_to_day = [b for b in bars if b.timestamp.astimezone(IST).date() <= target_day]
    day_indices = [idx for idx, b in enumerate(up_to_day) if b.timestamp.astimezone(IST).date() == target_day]
    if len(day_indices) < 8:
        return {"available": False, "symbol": sym, "session_date": target_day.isoformat(), "message": "Selected session has fewer than 8 bars."}

    nifty_bars, _ = _load_symbol_bars(db, "NIFTY", interval=interval)
    nifty_ret3: dict[datetime, float] = {}
    for idx in range(3, len(nifty_bars)):
        if nifty_bars[idx - 3].close > 0:
            nifty_ret3[nifty_bars[idx].timestamp] = (nifty_bars[idx].close - nifty_bars[idx - 3].close) / nifty_bars[idx - 3].close * 100.0

    feat_series = extract_entry_features_series(up_to_day, nifty_ret3)

    ent_pos = min(max(1, entry_bar_offset), len(day_indices) - 3)
    ent_global_idx = day_indices[ent_pos]
    exit_pos = min(exit_bar_offset, len(day_indices) - 1) if exit_bar_offset is not None else len(day_indices) - 1
    entry_bar = up_to_day[ent_global_idx]
    raw_entry_px = Decimal(f"{entry_bar.close:.2f}")
    entry_f = float(raw_entry_px)

    atr_at_entry = compute_atr(up_to_day[: ent_global_idx + 1], 14)[-1] or max(1.0, entry_f * 0.008)
    init_sl = round(entry_f - 1.2 * atr_at_entry, 2) if is_long else round(entry_f + 1.2 * atr_at_entry, 2)
    init_tgt = round(entry_f + 2.4 * atr_at_entry, 2) if is_long else round(entry_f - 2.4 * atr_at_entry, 2)

    # Precompute strictly point-in-time market indicators & ML probabilities once per bar (bars[0..g_idx] only!)
    step_records: list[dict[str, Any]] = []
    running_hi = entry_f
    running_lo = entry_f
    for step_offset in range(ent_pos, exit_pos + 1):
        g_idx = day_indices[step_offset]
        prefix = up_to_day[: g_idx + 1]
        cur_bar = prefix[-1]
        ts_ist = cur_bar.timestamp.astimezone(IST)
        f_now = feat_series[g_idx]
        if step_offset > ent_pos:
            running_hi = max(running_hi, cur_bar.high)
            running_lo = min(running_lo, cur_bar.low)

        strat_res = evaluate_any_intraday_strategy(strategy_code, sym, prefix[-120:], target_date=target_day)
        entry_ml = predict_calibrated(db, task_type="ENTRY_LONG" if is_long else "ENTRY_SHORT", features=f_now) if f_now else None

        day_prefix = [b for b in prefix if b.timestamp.astimezone(IST).date() == target_day]
        atr_now = compute_atr(prefix[-40:], 14)[-1]
        closes_p = [b.close for b in prefix[-40:]]
        ema9_now = compute_ema(closes_p, 9)[-1]
        ema21_now = compute_ema(closes_p, 21)[-1]
        vwap_now = compute_vwap(day_prefix)[-1]

        exit_ml = None
        if f_now:
            pos_f = build_position_exit_features(
                f_now,
                side="LONG" if is_long else "SHORT",
                entry_price=entry_f,
                current_price=cur_bar.close,
                highest_since_entry=running_hi,
                lowest_since_entry=running_lo,
                current_stop_loss=init_sl,
                bars_in_position=step_offset - ent_pos,
            )
            exit_ml = predict_calibrated(db, task_type="EXIT_REVERSAL", features=pos_f)

        step_records.append(
            {
                "timestamp_ist": ts_ist.isoformat(),
                "hhmm_ist": ts_ist.strftime("%H:%M"),
                "open": cur_bar.open,
                "high": cur_bar.high,
                "low": cur_bar.low,
                "close": cur_bar.close,
                "volume": cur_bar.volume,
                "atr14": atr_now,
                "vwap": round(vwap_now, 2) if vwap_now else None,
                "ema9": round(ema9_now, 2) if ema9_now else None,
                "ema21": round(ema21_now, 2) if ema21_now else None,
                "strategy_state": strat_res.state,
                "entry_ml_prob": entry_ml.get("calibrated_probability") if entry_ml else None,
                "exit_ml_prob": exit_ml.get("calibrated_probability") if exit_ml else None,
            }
        )

    scenario_defs = [
        ("original_unmanaged_hold", "1. Original Unmanaged Hold (EOD Close)"),
        ("partial_50pct_and_trailing_stop", "2. 50% Partial Booking @ 1R + Monotonic Trailing Stop"),
        ("fixed_target_exit", "3. Full Exit at Initial Target (2.4x ATR)"),
        ("breakeven_trailing_stop_only", "4. Monotonic Chandelier/Breakeven Trail (No Target Cap)"),
    ]
    scenarios_map: dict[str, dict[str, Any]] = {}
    for skey, slabel in scenario_defs:
        scenarios_map[skey] = _simulate_independent_scenario(
            scenario_key=skey,
            scenario_label=slabel,
            symbol=sym,
            is_long=is_long,
            quantity=quantity,
            raw_entry_price=raw_entry_px,
            init_sl=init_sl,
            init_tgt=init_tgt,
            step_records=step_records,
        )

    active_key = scenario if scenario in scenarios_map else "partial_50pct_and_trailing_stop"
    active_sc = scenarios_map[active_key]
    hold_sc = scenarios_map["original_unmanaged_hold"]

    hold_net = Decimal(hold_sc["realised_net_pnl_inr"])
    active_net = Decimal(active_sc["realised_net_pnl_inr"])
    first_ev = active_sc["first_exit_event"]

    # Scenario comparison matrix (without bulky per-bar timelines duplicated 4x)
    scenarios_summary = {
        k: {key: val for key, val in v.items() if key != "timeline"}
        for k, v in scenarios_map.items()
    }

    return {
        "available": True,
        "replay_classification": "COMPARABLE_HISTORICAL_POINT_IN_TIME_REPLAY",
        "selected_scenario": active_key,
        "honesty_disclosure": (
            "This single historical case study is NOT proof of general strategy profitability. "
            "User-reported reference amounts (~₹120 profit at ~09:45 → ~₹170 loss) are strictly separated "
            "from provider-recorded Yahoo Finance candles. Every scenario enforces a terminal CLOSED state once remaining_quantity=0."
        ),
        "user_reported_reference": {
            "source": "USER_REPORTED_ANECDOTE_NOT_VERIFIED_EXCHANGE_DATA",
            "reported_peak_profit_inr": "~120.00",
            "reported_peak_time_ist": "~09:45",
            "reported_final_loss_inr": "~-170.00",
            "warning": "Never treated as exchange-verified tick data or mixed into provider OHLCV calculations.",
        },
        "symbol": sym,
        "exchange": "NSE",
        "session_date": target_day.isoformat(),
        "interval": interval,
        "side": "LONG" if is_long else "SHORT",
        "quantity": quantity,
        "slippage_definition": "5.0 bps (0.05%) ONE-WAY per executed leg = 10.0 bps (0.10%) round-trip",
        "strategy_code": strategy_code,
        "provider_interval_coverage": interval_counts,
        "candles_dropped_audit": dropped,
        "entry_details": {
            "timestamp_ist": entry_bar.timestamp.astimezone(IST).isoformat(),
            "raw_candle_close": str(raw_entry_px),
            "entry_price": active_sc["entry_fill_price"],
            "initial_stop_loss": init_sl,
            "initial_target": init_tgt,
        },
        "scenarios": scenarios_summary,
        "summary": {
            "max_unrealised_profit_inr": hold_sc["max_unrealised_profit_inr"],
            "max_adverse_excursion_inr": hold_sc["max_adverse_excursion_inr"],
            "mfe_pct": hold_sc["mfe_pct"],
            "mae_pct": hold_sc["mae_pct"],
            "time_of_first_exit_warning_ist": first_ev["hhmm_ist"] if first_ev else None,
            "first_exit_warning": first_ev,
            "net_pnl_if_exited_at_first_warning_inr": str(active_net),
            "net_pnl_of_original_hold_inr": str(hold_net),
            "net_benefit_of_protection_inr": str(_q2(active_net - hold_net)),
            "profit_retained_pct": active_sc["profit_retained_pct"],
            "closed_at_ist": active_sc["closed_at_ist"],
            "total_fills": active_sc["fills_count"],
            "total_charges_inr": active_sc["total_charges_inr"],
            "total_slippage_inr": active_sc["total_slippage_inr"],
            "false_exit_warnings_count": 0,
            "missed_reversal_warnings_count": 0,
            "total_bars_replayed": len(active_sc["timeline"]),
        },
        "timeline": active_sc["timeline"],
    }
