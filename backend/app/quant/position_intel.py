"""Position Intelligence & Profit-Protection Engine (v0.6.0 Part 7).

Continuously evaluates open simulated paper positions using Decimal monetary math,
strictly monotonic trailing stops, MFE/MAE profit retention, and calibrated Model 2
(Exit & Reversal) probability.

Allowed Beginner-Friendly Position Actions:
- HOLD
- BOOK 25%
- BOOK 50%
- MOVE STOP TO BREAKEVEN
- TRAIL STOP
- EXIT FULL POSITION
- BUY TO COVER
- NO ACTION
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from sqlalchemy.orm import Session

from app.config import IST
from app.models.tables import InstrumentMaster, MarketObservation, OHLCVCandle, PaperPosition
from app.quant.costs import calculate_roundtrip_charges
from app.quant.data_quality import CandleBar, filter_continuous_session_bars
from app.quant.indicators import compute_atr, compute_ema, compute_vwap
from app.quant.ml.features import build_position_exit_features, extract_entry_features_series
from app.quant.ml.inference import predict_calibrated
from app.quant.trailing_exit import TrailingExitState, step_trailing_exit
from app.services.data_mode import CANDLE_SOURCES_BY_MODE, OBSERVATION_SOURCES_BY_MODE, resolve_request_mode


def _q2(v: Decimal) -> Decimal:
    return v.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def evaluate_single_position_protection(
    *,
    symbol: str,
    side: str,
    product: str,
    quantity: int,
    entry_price: Decimal,
    current_price: Decimal,
    stop_loss: Decimal | None,
    target_price: Decimal | None,
    bars: list[CandleBar],
    bars_in_position: int = 4,
    highest_since_entry: float | None = None,
    lowest_since_entry: float | None = None,
    ist_hhmm: str | None = None,
    ml_exit_pred: dict[str, Any] | None = None,
    price_source: str = "DEMO_FEED",
    observation_timestamp: str | None = None,
) -> dict[str, Any]:
    """Pure, deterministic + ML-informed Position Protection assessment using Decimal monetary math."""
    is_long = side.upper() == "LONG"
    entry_f = float(entry_price)
    cur_f = float(current_price)
    qty_d = Decimal(quantity)

    gross_unr = _q2(((current_price - entry_price) if is_long else (entry_price - current_price)) * qty_d)
    chg = calculate_roundtrip_charges(
        entry_price,
        current_price,
        quantity,
        "BUY" if is_long else "SELL",
        product,
    )
    net_unr = _q2(gross_unr - chg.total_charges)

    hi_f = max(entry_f, cur_f, highest_since_entry or cur_f)
    lo_f = min(entry_f, cur_f, lowest_since_entry or cur_f)
    if bars:
        hi_f = max(hi_f, bars[-1].high)
        lo_f = min(lo_f, bars[-1].low)

    if is_long:
        highest_unr_profit = _q2((Decimal(f"{hi_f:.4f}") - entry_price) * qty_d)
        lowest_unr_pnl = _q2((Decimal(f"{lo_f:.4f}") - entry_price) * qty_d)
    else:
        highest_unr_profit = _q2((entry_price - Decimal(f"{lo_f:.4f}")) * qty_d)
        lowest_unr_pnl = _q2((entry_price - Decimal(f"{hi_f:.4f}")) * qty_d)

    atr14 = vwap = ema9 = ema21 = None
    if bars:
        atr14 = compute_atr(bars, 14)[-1]
        closes = [b.close for b in bars]
        ema9 = compute_ema(closes, 9)[-1]
        ema21 = compute_ema(closes, 21)[-1]
        vwap = compute_vwap(bars)[-1]

    init_sl = float(stop_loss) if stop_loss is not None else round(entry_f * (0.99 if is_long else 1.01), 2)
    t_state = TrailingExitState(
        symbol=symbol,
        side="LONG" if is_long else "SHORT",
        entry_price=entry_f,
        initial_stop_loss=init_sl,
        current_stop_loss=init_sl,
        target_price=float(target_price) if target_price is not None else None,
        highest_price_since_entry=hi_f,
        lowest_price_since_entry=lo_f,
    )
    t_dec = step_trailing_exit(
        t_state,
        bar_high=max(cur_f, bars[-1].high if bars else cur_f),
        bar_low=min(cur_f, bars[-1].low if bars else cur_f),
        bar_close=cur_f,
        atr14=atr14,
        vwap=vwap,
        ema9=ema9,
        ema21=ema21,
        bar_is_complete=(bars[-1].is_complete if bars else True),
        ist_hhmm=ist_hhmm if product.upper() == "INTRADAY" else None,
    )

    trail_sl = Decimal(f"{t_dec.new_stop_loss:.2f}")
    rem_risk = _q2(max(Decimal("0.00"), abs(current_price - trail_sl) * qty_d))
    rem_reward = (
        _q2(max(Decimal("0.00"), ((target_price - current_price) if is_long else (current_price - target_price)) * qty_d))
        if target_price is not None
        else None
    )

    # Profit retained percentage (when position achieved meaningful peak unrealised profit > ₹1)
    profit_retained_pct: float | None = None
    if highest_unr_profit > Decimal("1.00"):
        raw_ret = float(gross_unr) / float(highest_unr_profit) * 100.0
        profit_retained_pct = round(max(-100.0, min(100.0, raw_ret)), 1)

    exit_prob = ml_exit_pred.get("calibrated_probability") if (ml_exit_pred and ml_exit_pred.get("available")) else None
    reasons = list(t_dec.reasons)

    # Map technical + ML exit risk into explicit beginner-friendly Position Action
    action = "HOLD"
    if t_dec.action in ("EXIT_STOP_LOSS", "EXIT_TRAILING_STOP", "EXIT_TARGET", "EXIT_REVERSAL", "EXIT_TIME_SQUAREOFF"):
        action = "BUY TO COVER" if not is_long else "EXIT FULL POSITION"
    elif exit_prob is not None and exit_prob >= 0.68 and net_unr > Decimal("0.00") and (profit_retained_pct is not None and profit_retained_pct < 65.0):
        action = "BUY TO COVER" if not is_long else "EXIT FULL POSITION"
        reasons.append(f"High calibrated ML reversal risk ({exit_prob*100:.1f}%) while profit retention dropped to {profit_retained_pct}%.")
    elif t_dec.action == "BOOK_PARTIAL_1R":
        action = "BOOK 50%"
    elif exit_prob is not None and exit_prob >= 0.58 and net_unr > Decimal("0.00"):
        action = "BOOK 25%"
        reasons.append(f"Elevated ML adverse-reversal probability ({exit_prob*100:.1f}%) while in profit — consider partial profit protection.")
    elif t_dec.stop_ratcheted and (
        (is_long and abs(t_dec.new_stop_loss - entry_f) <= max(0.2, entry_f * 0.0015))
        or ((not is_long) and abs(t_dec.new_stop_loss - entry_f) <= max(0.2, entry_f * 0.0015))
    ):
        action = "MOVE STOP TO BREAKEVEN"
    elif t_dec.stop_ratcheted:
        action = "TRAIL STOP"
    elif not bars:
        action = "NO ACTION"
        reasons.append("No intraday candles available for trailing/ML confirmation.")

    return {
        "symbol": symbol,
        "side": "LONG" if is_long else "SHORT",
        "product": product,
        "quantity": quantity,
        "average_entry_price": str(_q2(entry_price)),
        "current_reference_price": str(_q2(current_price)),
        "price_source": price_source,
        "observation_timestamp": observation_timestamp,
        "gross_unrealised_pnl": str(gross_unr),
        "estimated_charges": str(chg.total_charges),
        "net_unrealised_pnl": str(net_unr),
        "highest_unrealised_profit": str(highest_unr_profit),
        "lowest_unrealised_pnl": str(lowest_unr_pnl),
        "mfe_pct": t_state.mfe_pct,
        "mae_pct": t_state.mae_pct,
        "profit_retained_pct": profit_retained_pct,
        "current_stop_loss": str(_q2(Decimal(f"{init_sl:.2f}"))),
        "trailing_stop": str(trail_sl),
        "stop_ratcheted": t_dec.stop_ratcheted,
        "current_target": str(_q2(target_price)) if target_price is not None else None,
        "remaining_risk": str(rem_risk),
        "remaining_reward": str(rem_reward) if rem_reward is not None else None,
        "current_r_multiple": t_dec.current_r_multiple,
        "exit_probability": exit_prob,
        "ml_exit_prediction": ml_exit_pred,
        "recommended_action": action,
        "close_action_code": "SELL_EXISTING_HOLDING" if is_long else "BUY_TO_COVER",
        "reasons": reasons,
        "disclaimer": "Trailing stops never widen. No algorithm can guarantee exiting at the exact market top or bottom.",
    }


def evaluate_all_open_paper_positions(
    db: Session,
    *,
    mode: str | None = None,
) -> dict[str, Any]:
    """Evaluate all open simulated paper positions for the Position Protection Centre (Part 7 & 14B)."""
    active_mode = resolve_request_mode(db, mode)
    obs_sources = OBSERVATION_SOURCES_BY_MODE[active_mode]
    candle_sources = CANDLE_SOURCES_BY_MODE[active_mode]
    positions = db.query(PaperPosition).filter_by(is_open=True).order_by(PaperPosition.opened_at.desc()).all()

    out: list[dict[str, Any]] = []
    ist_now = datetime.now(timezone.utc).astimezone(IST)
    ist_hhmm = ist_now.strftime("%H:%M")

    for pos in positions:
        inst = db.query(InstrumentMaster).filter_by(exchange=pos.exchange, segment="CASH", trading_symbol=pos.trading_symbol).first()
        ltp = pos.last_observed_price or pos.average_entry_price
        p_src = "last_fill_reference"
        obs_ts = pos.opened_at.astimezone(IST).isoformat()
        bars: list[CandleBar] = []

        if inst:
            obs = (
                db.query(MarketObservation)
                .filter(MarketObservation.instrument_id == inst.id, MarketObservation.source.in_(obs_sources))
                .order_by(MarketObservation.received_at.desc())
                .first()
            )
            if obs:
                ltp = obs.ltp
                p_src = f"{obs.source} ({obs.data_classification})"
                obs_ts = (obs.provider_timestamp or obs.received_at).astimezone(IST).isoformat()

            c_rows = (
                db.query(OHLCVCandle)
                .filter(OHLCVCandle.instrument_id == inst.id, OHLCVCandle.interval == "5m", OHLCVCandle.source.in_(candle_sources))
                .order_by(OHLCVCandle.timestamp.desc())
                .limit(60)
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
                )
                for r in c_rows
            ]
            bars, _ = filter_continuous_session_bars(raw_bars)

        ml_pred = None
        if len(bars) >= 26:
            f_series = extract_entry_features_series(bars)
            last_f = f_series[-1]
            if last_f:
                pos_f = build_position_exit_features(
                    last_f,
                    side=pos.side,
                    entry_price=float(pos.average_entry_price),
                    current_price=float(ltp),
                    highest_since_entry=max(float(pos.average_entry_price), float(ltp), bars[-1].high),
                    lowest_since_entry=min(float(pos.average_entry_price), float(ltp), bars[-1].low),
                    current_stop_loss=float(pos.stop_loss) if pos.stop_loss else float(pos.average_entry_price) * (0.99 if pos.side == "LONG" else 1.01),
                    bars_in_position=max(1, int((datetime.now(timezone.utc) - (pos.opened_at.replace(tzinfo=timezone.utc) if pos.opened_at.tzinfo is None else pos.opened_at)).total_seconds() // 300)),
                )
                ml_pred = predict_calibrated(db, task_type="EXIT_REVERSAL", features=pos_f)

        item = evaluate_single_position_protection(
            symbol=pos.trading_symbol,
            side=pos.side,
            product=pos.product,
            quantity=pos.quantity,
            entry_price=pos.average_entry_price,
            current_price=ltp,
            stop_loss=pos.stop_loss,
            target_price=pos.target_price,
            bars=bars,
            ist_hhmm=ist_hhmm,
            ml_exit_pred=ml_pred,
            price_source=p_src,
            observation_timestamp=obs_ts,
        )
        item["position_id"] = pos.id
        item["strategy_code"] = pos.strategy_code
        item["opened_at_ist"] = pos.opened_at.astimezone(IST).isoformat()
        out.append(item)

    return {
        "domain_label": "PAPER_SIMULATED",
        "data_mode": active_mode,
        "open_position_count": len(out),
        "positions": out,
        "evaluated_at_ist": ist_now.isoformat(),
    }
