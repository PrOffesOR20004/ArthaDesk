"""Independent Paper-Trading Simulator (Spec §35).

Strictly isolated from Groww live broker endpoints (PAPER_SIMULATED domain only).
Implements conservative fills, partial fills, realistic Groww + statutory charges,
slippage, eligible intraday shorts, optional position averaging, and explicit reset.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from sqlalchemy.orm import Session

from app.config import IST
from app.models.tables import InstrumentMaster, MarketObservation, OHLCVCandle, PaperAccount, PaperOrder, PaperPosition, PaperTrade
from app.quant.costs import calculate_single_leg_charges
from app.quant.data_quality import CandleBar
from app.quant.indicators import compute_atr, compute_ema, compute_vwap
from app.quant.strategies.intraday_suite import check_indian_short_eligibility
from app.quant.trailing_exit import TrailingExitState, step_trailing_exit
from app.services.data_mode import CANDLE_SOURCES_BY_MODE, OBSERVATION_SOURCES_BY_MODE


def classify_order_action(side: str, existing_pos: PaperPosition | None) -> str:
    """Explicitly distinguish BUY_OPEN_LONG, SELL_EXISTING_HOLDING, OPEN_SHORT, and BUY_TO_COVER."""
    s = side.upper().strip()
    if s == "BUY":
        return "BUY_TO_COVER" if (existing_pos and existing_pos.side == "SHORT") else "BUY_OPEN_LONG"
    return "SELL_EXISTING_HOLDING" if (existing_pos and existing_pos.side == "LONG") else "OPEN_SHORT"


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def get_or_create_default_paper_account(db: Session) -> PaperAccount:
    acc = db.query(PaperAccount).first()
    if not acc:
        acc = PaperAccount(
            name="Default Paper Account",
            domain_label="PAPER_SIMULATED",
            starting_capital=Decimal("100000.00"),
            available_cash=Decimal("100000.00"),
            realised_pnl=Decimal("0.00"),
            total_charges_paid=Decimal("0.00"),
            allow_position_averaging=False,
            slippage_bps=5.0,
            max_daily_loss=Decimal("5000.00"),
            max_trades_per_day=5,
        )
        db.add(acc)
        db.commit()
        db.refresh(acc)
    return acc


def place_paper_order(
    db: Session,
    trading_symbol: str,
    side: str,
    order_type: str,
    quantity: int,
    observed_price: Decimal | None,
    limit_price: Decimal | None = None,
    stop_price: Decimal | None = None,
    product: str = "INTRADAY",
    exchange: str = "NSE",
    strategy_code: str | None = None,
    stop_loss: Decimal | None = None,
    target_price: Decimal | None = None,
    observed_volume: int | None = None,
    bid_price: Decimal | None = None,
    ask_price: Decimal | None = None,
    is_replay: bool = False,
    replay_session_id: int | None = None,
) -> dict[str, Any]:
    """Place and conservatively evaluate a simulated paper order."""
    acc = get_or_create_default_paper_account(db)
    sym = trading_symbol.upper().strip()
    side_u = side.upper().strip()
    otype = order_type.upper().strip()
    prod = product.upper().strip()

    if side_u not in ("BUY", "SELL"):
        raise ValueError("side must be BUY or SELL")
    if otype not in ("MARKET", "LIMIT", "STOP"):
        raise ValueError("order_type must be MARKET, LIMIT, or STOP")
    if quantity <= 0:
        raise ValueError("quantity must be > 0")

    existing_pos = (
        db.query(PaperPosition)
        .filter_by(account_id=acc.id, trading_symbol=sym, is_open=True)
        .first()
    )
    order_action = classify_order_action(side_u, existing_pos)

    if order_action == "OPEN_SHORT":
        inst = db.query(InstrumentMaster).filter_by(exchange=exchange.upper(), segment="CASH", trading_symbol=sym).first()
        elig = check_indian_short_eligibility(
            symbol=sym,
            exchange=exchange,
            product=prod,
            is_halted=bool(inst.is_halted) if inst else False,
            is_active=bool(inst.is_active) if inst else True,
            ltp=float(observed_price) if observed_price is not None else None,
            upper_circuit=float(inst.upper_circuit) if (inst and inst.upper_circuit) else None,
        )
        if not elig["eligible_for_paper_short"]:
            order = PaperOrder(
                account_id=acc.id,
                trading_symbol=sym,
                exchange=exchange,
                product=prod,
                side=side_u,
                order_type=otype,
                quantity=quantity,
                limit_price=limit_price,
                stop_price=stop_price,
                status="REJECTED",
                rejection_reason="; ".join(elig["reasons"]),
                strategy_code=strategy_code,
                is_replay=is_replay,
                replay_session_id=replay_session_id,
                fill_assumptions={"domain": "PAPER_SIMULATED", "order_action": order_action},
            )
            db.add(order)
            db.commit()
            db.refresh(order)
            return {
                "order_id": order.id,
                "order_action": order_action,
                "status": order.status,
                "rejection_reason": order.rejection_reason,
                "short_eligibility": elig,
            }

    # Position averaging check
    if existing_pos and not acc.allow_position_averaging:
        same_dir = (existing_pos.side == "LONG" and side_u == "BUY") or (
            existing_pos.side == "SHORT" and side_u == "SELL"
        )
        if same_dir:
            order = PaperOrder(
                account_id=acc.id,
                trading_symbol=sym,
                exchange=exchange,
                product=prod,
                side=side_u,
                order_type=otype,
                quantity=quantity,
                limit_price=limit_price,
                stop_price=stop_price,
                status="REJECTED",
                rejection_reason="Position averaging is disabled in paper account settings.",
                strategy_code=strategy_code,
                is_replay=is_replay,
                replay_session_id=replay_session_id,
            )
            db.add(order)
            db.commit()
            db.refresh(order)
            return {"order_id": order.id, "status": order.status, "rejection_reason": order.rejection_reason}

    order = PaperOrder(
        account_id=acc.id,
        trading_symbol=sym,
        exchange=exchange,
        product=prod,
        side=side_u,
        order_type=otype,
        quantity=quantity,
        limit_price=limit_price,
        stop_price=stop_price,
        status="PENDING",
        strategy_code=strategy_code,
        stop_loss=stop_loss,
        target_price=target_price,
        is_replay=is_replay,
        replay_session_id=replay_session_id,
        fill_assumptions={
            "domain": "PAPER_SIMULATED",
            "order_action": order_action,
            "slippage_bps": acc.slippage_bps,
            "conservative_limit_rule": "Limit fills require price strictly crossing limit price (not mere touch).",
            "same_candle_rule": "Conservative stop-first assumption when OHLC cannot disambiguate sequence.",
        },
    )
    db.add(order)
    db.flush()

    if observed_price is not None and observed_price > 0:
        try_fill_paper_order(
            db,
            acc,
            order,
            observed_price=observed_price,
            observed_volume=observed_volume,
            bid_price=bid_price,
            ask_price=ask_price,
        )

    db.commit()
    db.refresh(order)
    return {
        "order_id": order.id,
        "order_action": order_action,
        "status": order.status,
        "filled_quantity": order.filled_quantity,
        "avg_fill_price": str(order.avg_fill_price) if order.avg_fill_price else None,
        "rejection_reason": order.rejection_reason,
        "domain_label": "PAPER_SIMULATED",
    }


def try_fill_paper_order(
    db: Session,
    acc: PaperAccount,
    order: PaperOrder,
    observed_price: Decimal,
    observed_volume: int | None = None,
    bid_price: Decimal | None = None,
    ask_price: Decimal | None = None,
) -> bool:
    """Apply conservative execution rules to a pending/partial paper order."""
    if order.status not in ("PENDING", "PARTIAL"):
        return False

    rem_qty = order.quantity - order.filled_quantity
    if rem_qty <= 0:
        return False

    slip_mult = Decimal(str(acc.slippage_bps)) / Decimal("10000")
    exec_price: Decimal | None = None

    if order.order_type == "MARKET":
        base = (ask_price if order.side == "BUY" and ask_price else (bid_price if order.side == "SELL" and bid_price else observed_price))
        exec_price = _q2(base * (Decimal("1") + slip_mult) if order.side == "BUY" else base * (Decimal("1") - slip_mult))
    elif order.order_type == "LIMIT":
        if order.limit_price is None:
            order.status = "REJECTED"
            order.rejection_reason = "LIMIT order missing limit_price"
            return False
        # Conservative rule (Spec §35): strictly cross limit price, do NOT fill on mere touch!
        if order.side == "BUY" and observed_price < order.limit_price:
            exec_price = _q2(order.limit_price)
        elif order.side == "SELL" and observed_price > order.limit_price:
            exec_price = _q2(order.limit_price)
        else:
            return False  # Remains PENDING
    elif order.order_type == "STOP":
        if order.stop_price is None:
            order.status = "REJECTED"
            order.rejection_reason = "STOP order missing stop_price"
            return False
        triggered = (order.side == "BUY" and observed_price >= order.stop_price) or (
            order.side == "SELL" and observed_price <= order.stop_price
        )
        if not triggered:
            return False
        exec_price = _q2(observed_price * (Decimal("1") + slip_mult) if order.side == "BUY" else observed_price * (Decimal("1") - slip_mult))

    assert exec_price is not None

    # Liquidity-aware partial fill cap (max 10% of bar volume when volume is provided)
    fill_qty = rem_qty
    if observed_volume is not None and observed_volume > 0:
        max_liq_qty = max(1, int(observed_volume * 0.10))
        fill_qty = min(rem_qty, max_liq_qty)

    # Check if opening/increasing vs closing an existing position
    existing_pos = (
        db.query(PaperPosition)
        .filter_by(account_id=acc.id, trading_symbol=order.trading_symbol, is_open=True)
        .first()
    )
    closing = existing_pos is not None and (
        (existing_pos.side == "LONG" and order.side == "SELL")
        or (existing_pos.side == "SHORT" and order.side == "BUY")
    )

    leg_charges = calculate_single_leg_charges(exec_price, fill_qty, order.side, order.product)
    charges_dec = Decimal(leg_charges["total"])
    trade_val = _q2(exec_price * Decimal(fill_qty))
    slip_cost = _q2(abs(exec_price - observed_price) * Decimal(fill_qty))

    if not closing:
        required_cash = trade_val + charges_dec
        if required_cash > acc.available_cash:
            order.status = "REJECTED"
            order.rejection_reason = f"Insufficient paper cash: need ₹{required_cash:,.2f}, available ₹{acc.available_cash:,.2f}"
            return False

    gross_pnl = Decimal("0.00")
    if closing and existing_pos is not None:
        close_qty = min(fill_qty, existing_pos.quantity)
        if existing_pos.side == "LONG":
            gross_pnl = _q2((exec_price - existing_pos.average_entry_price) * Decimal(close_qty))
            acc.available_cash = _q2(acc.available_cash + (exec_price * Decimal(close_qty)) - charges_dec)
        else:
            gross_pnl = _q2((existing_pos.average_entry_price - exec_price) * Decimal(close_qty))
            # Return reserved short margin + gross pnl - charges
            acc.available_cash = _q2(
                acc.available_cash + (existing_pos.average_entry_price * Decimal(close_qty)) + gross_pnl - charges_dec
            )

        existing_pos.quantity -= close_qty
        existing_pos.last_observed_price = observed_price
        if existing_pos.quantity <= 0:
            existing_pos.is_open = False
            existing_pos.closed_at = datetime.now(timezone.utc)
        net_pnl = _q2(gross_pnl - charges_dec)
        acc.realised_pnl = _q2(acc.realised_pnl + net_pnl)
    else:
        acc.available_cash = _q2(acc.available_cash - trade_val - charges_dec)
        net_pnl = _q2(-charges_dec)
        if existing_pos is not None:
            total_qty = existing_pos.quantity + fill_qty
            existing_pos.average_entry_price = _q2(
                (existing_pos.average_entry_price * Decimal(existing_pos.quantity) + trade_val) / Decimal(total_qty)
            )
            existing_pos.quantity = total_qty
            existing_pos.last_observed_price = observed_price
        else:
            db.add(
                PaperPosition(
                    account_id=acc.id,
                    trading_symbol=order.trading_symbol,
                    exchange=order.exchange,
                    product=order.product,
                    side="LONG" if order.side == "BUY" else "SHORT",
                    quantity=fill_qty,
                    average_entry_price=exec_price,
                    last_observed_price=observed_price,
                    stop_loss=order.stop_loss,
                    target_price=order.target_price,
                    strategy_code=order.strategy_code,
                    is_open=True,
                )
            )

    acc.total_charges_paid = _q2(acc.total_charges_paid + charges_dec)
    prev_filled = order.filled_quantity
    order.filled_quantity += fill_qty
    if order.avg_fill_price is None or prev_filled == 0:
        order.avg_fill_price = exec_price
    else:
        order.avg_fill_price = _q2(
            (order.avg_fill_price * Decimal(prev_filled) + exec_price * Decimal(fill_qty))
            / Decimal(order.filled_quantity)
        )
    order.status = "FILLED" if order.filled_quantity >= order.quantity else "PARTIAL"

    db.add(
        PaperTrade(
            account_id=acc.id,
            order_id=order.id,
            trading_symbol=order.trading_symbol,
            exchange=order.exchange,
            product=order.product,
            side=order.side,
            quantity=fill_qty,
            execution_price=exec_price,
            gross_pnl=gross_pnl,
            charges=charges_dec,
            slippage_cost=slip_cost,
            net_pnl=net_pnl,
            charge_breakdown=leg_charges,
            strategy_code=order.strategy_code,
        )
    )
    return True


def reset_paper_account(
    db: Session,
    starting_capital: Decimal,
    confirm_reset: bool,
) -> dict[str, Any]:
    if not confirm_reset:
        raise ValueError("Explicit confirmation (confirm_reset=True) is required to reset paper account.")
    if starting_capital <= 0:
        raise ValueError("starting_capital must be positive.")

    acc = get_or_create_default_paper_account(db)
    db.query(PaperTrade).filter_by(account_id=acc.id).delete()
    db.query(PaperPosition).filter_by(account_id=acc.id).delete()
    db.query(PaperOrder).filter_by(account_id=acc.id).delete()

    acc.starting_capital = _q2(starting_capital)
    acc.available_cash = _q2(starting_capital)
    acc.realised_pnl = Decimal("0.00")
    acc.total_charges_paid = Decimal("0.00")
    acc.reset_count += 1
    db.commit()
    db.refresh(acc)
    return {
        "status": "RESET_COMPLETE",
        "domain_label": "PAPER_SIMULATED",
        "starting_capital": str(acc.starting_capital),
        "available_cash": str(acc.available_cash),
        "reset_count": acc.reset_count,
    }


def evaluate_paper_position_trailing_exit(
    db: Session,
    position_id: int,
    *,
    mode: str = "DEMO_FEED",
    observed_price: Decimal | None = None,
    auto_execute_exit: bool = False,
    ist_hhmm_override: str | None = None,
) -> dict[str, Any]:
    """Run intelligent monotonic trailing exit & profit protection on an open paper position."""
    pos = db.query(PaperPosition).filter_by(id=position_id, is_open=True).first()
    if not pos:
        raise ValueError(f"Open paper position {position_id} not found.")

    obs_sources = OBSERVATION_SOURCES_BY_MODE[mode]
    candle_sources = CANDLE_SOURCES_BY_MODE[mode]
    inst = db.query(InstrumentMaster).filter_by(exchange=pos.exchange, trading_symbol=pos.trading_symbol).first()

    ltp = observed_price
    if ltp is None and inst is not None:
        obs = (
            db.query(MarketObservation)
            .filter(MarketObservation.instrument_id == inst.id, MarketObservation.source.in_(obs_sources))
            .order_by(MarketObservation.received_at.desc())
            .first()
        )
        if obs:
            ltp = obs.ltp
    if ltp is None:
        ltp = pos.last_observed_price or pos.average_entry_price

    atr14 = vwap = ema9 = ema21 = None
    bar_high = bar_low = float(ltp)
    if inst is not None:
        c_rows = (
            db.query(OHLCVCandle)
            .filter(
                OHLCVCandle.instrument_id == inst.id,
                OHLCVCandle.interval == "5m",
                OHLCVCandle.source.in_(candle_sources),
            )
            .order_by(OHLCVCandle.timestamp.desc())
            .limit(40)
            .all()
        )
        c_rows.reverse()
        if c_rows:
            bars = [
                CandleBar(
                    timestamp=r.timestamp.replace(tzinfo=timezone.utc) if r.timestamp.tzinfo is None else r.timestamp,
                    open=float(r.open),
                    high=float(r.high),
                    low=float(r.low),
                    close=float(r.close),
                    volume=r.volume,
                    volume_source=r.volume_source,
                )
                for r in c_rows
            ]
            atr14 = compute_atr(bars, 14)[-1]
            closes = [b.close for b in bars]
            ema9 = compute_ema(closes, 9)[-1]
            ema21 = compute_ema(closes, 21)[-1]
            vwap = compute_vwap(bars)[-1]
            bar_high = max(float(ltp), bars[-1].high)
            bar_low = min(float(ltp), bars[-1].low)

    entry_f = float(pos.average_entry_price)
    default_sl = round(entry_f * (0.99 if pos.side == "LONG" else 1.01), 2)
    cur_sl = float(pos.stop_loss) if pos.stop_loss is not None else default_sl
    state = TrailingExitState(
        symbol=pos.trading_symbol,
        side=pos.side,
        entry_price=entry_f,
        initial_stop_loss=cur_sl,
        current_stop_loss=cur_sl,
        target_price=float(pos.target_price) if pos.target_price is not None else None,
        highest_price_since_entry=max(entry_f, bar_high),
        lowest_price_since_entry=min(entry_f, bar_low),
    )
    ist_hhmm = ist_hhmm_override or datetime.now(IST).strftime("%H:%M")
    dec = step_trailing_exit(
        state,
        bar_high=bar_high,
        bar_low=bar_low,
        bar_close=float(ltp),
        atr14=atr14,
        vwap=vwap,
        ema9=ema9,
        ema21=ema21,
        bar_is_complete=True,
        ist_hhmm=ist_hhmm if pos.product == "INTRADAY" else None,
    )

    pos.last_observed_price = _q2(ltp)
    if dec.stop_ratcheted:
        pos.stop_loss = _q2(Decimal(str(dec.new_stop_loss)))
    db.commit()

    auto_order = None
    if auto_execute_exit and dec.action.startswith("EXIT_"):
        close_side = "SELL" if pos.side == "LONG" else "BUY"
        auto_order = place_paper_order(
            db,
            trading_symbol=pos.trading_symbol,
            side=close_side,
            order_type="MARKET",
            quantity=pos.quantity,
            observed_price=_q2(Decimal(str(dec.exit_price_reference or float(ltp)))),
            product=pos.product,
            exchange=pos.exchange,
            strategy_code=f"{pos.strategy_code or 'paper'}:{dec.action}",
        )

    return {
        "position_id": pos.id,
        "symbol": pos.trading_symbol,
        "side": pos.side,
        "close_action": "SELL_EXISTING_HOLDING" if pos.side == "LONG" else "BUY_TO_COVER",
        "trailing_decision": dec.to_dict(),
        "auto_exit_order": auto_order,
    }


def square_off_intraday_paper_positions(
    db: Session, *, mode: str = "DEMO_FEED", only_shorts: bool = False
) -> dict[str, Any]:
    """Enforce mandatory same-day square-off for simulated intraday positions (ahead of 15:20 IST cutoff)."""
    acc = get_or_create_default_paper_account(db)
    q = db.query(PaperPosition).filter_by(account_id=acc.id, product="INTRADAY", is_open=True)
    if only_shorts:
        q = q.filter_by(side="SHORT")
    open_positions = q.all()
    obs_sources = OBSERVATION_SOURCES_BY_MODE[mode]

    closed: list[dict[str, Any]] = []
    for pos in open_positions:
        inst = db.query(InstrumentMaster).filter_by(exchange=pos.exchange, trading_symbol=pos.trading_symbol).first()
        ltp = pos.last_observed_price or pos.average_entry_price
        if inst:
            obs = (
                db.query(MarketObservation)
                .filter(MarketObservation.instrument_id == inst.id, MarketObservation.source.in_(obs_sources))
                .order_by(MarketObservation.received_at.desc())
                .first()
            )
            if obs:
                ltp = obs.ltp
        close_side = "SELL" if pos.side == "LONG" else "BUY"
        action_lbl = "SELL_EXISTING_HOLDING" if pos.side == "LONG" else "BUY_TO_COVER"
        qty_orig = pos.quantity
        res = place_paper_order(
            db,
            trading_symbol=pos.trading_symbol,
            side=close_side,
            order_type="MARKET",
            quantity=qty_orig,
            observed_price=ltp,
            product="INTRADAY",
            exchange=pos.exchange,
            strategy_code="intraday_squareoff_buffer",
        )
        closed.append({"symbol": pos.trading_symbol, "action": action_lbl, "quantity": qty_orig, "price": str(ltp), "order": res})

    return {
        "squared_off_count": len(closed),
        "only_shorts": only_shorts,
        "squareoff_note": "Mandatory same-day cover applied ahead of 15:20 IST broker intraday cutoff; zero overnight naked short exposure.",
        "closed": closed,
    }
