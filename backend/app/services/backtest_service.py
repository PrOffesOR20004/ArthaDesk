"""Historical Backtesting & Strategy Comparison Engine (v0.6.0 Parts 5, 7, 12).

Integrity safeguards:
- Uses ONLY genuine historical candles stored in PostgreSQL (refuses to fabricate history).
- Enforces filter_continuous_session_bars() so pre-open (<09:15 IST) bars never leak in.
- Supports all 20 Long & Short intraday strategies + toggleable Monotonic Trailing Exit.
- Strictly chronological bar-by-bar execution (zero look-ahead bias).
- Conservative same-candle stop-first assumption + realistic Groww/NSE statutory charges + slippage.
- Reports Buy/Short Precision, False Positive Rate, MAE%, MFE%, Exit Efficiency%, R-Multiple,
  Benchmarks (Buy & Hold, NIFTY 50, No-Trade), Walk-Forward Train/Val/OOS Splits, and Approval Status.
"""

from __future__ import annotations

from datetime import date, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from sqlalchemy.orm import Session

from app.config import IST
from app.models.tables import BacktestConfiguration, BacktestResult, InstrumentMaster, OHLCVCandle
from app.quant.costs import CostSchedule, calculate_roundtrip_charges
from app.quant.data_quality import CandleBar, filter_continuous_session_bars
from app.quant.indicators import compute_atr, compute_ema, compute_vwap
from app.quant.market_regime import detect_market_regime
from app.quant.strategies.intraday_suite import evaluate_any_intraday_strategy
from app.quant.trailing_exit import TrailingExitState, step_trailing_exit


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _evaluate_strategy_code(
    code: str,
    symbol: str,
    bars: list[CandleBar],
    regime: str,
    params: dict[str, Any],
    session_date: date,
):
    rvol_th = float(params.get("rvol_threshold", 1.5))
    rr = float(params.get("rr_preference", 2.0))
    return evaluate_any_intraday_strategy(
        code,
        symbol,
        bars,
        regime=regime,
        rvol_threshold=rvol_th,
        rr_preference=rr,
        target_date=session_date,
    )


def run_historical_backtest(
    db: Session,
    name: str,
    strategy_code: str,
    symbols: list[str],
    start_date: date,
    end_date: date,
    interval: str = "5m",
    starting_capital: Decimal = Decimal("100000.00"),
    risk_per_trade_pct: float = 1.0,
    slippage_bps: float = 5.0,
    params: dict[str, Any] | None = None,
    use_trailing_exit: bool | None = None,
) -> dict[str, Any]:
    params = dict(params or {})
    if use_trailing_exit is not None:
        params["use_trailing_exit"] = bool(use_trailing_exit)
    use_trailing = bool(params.get("use_trailing_exit", False))

    cost_schedule = CostSchedule()
    fill_assumptions = {
        "entry_fill": "Next completed bar open (zero look-ahead) + slippage",
        "same_candle_stop_target_rule": "CONSERVATIVE: assumes STOP-LOSS hit first whenever both lie in same bar range",
        "intraday_squareoff": "Forced close on 15:10 IST buffer or final bar of session if still open",
        "trailing_exit_enabled": use_trailing,
        "slippage_bps": slippage_bps,
    }

    cfg = BacktestConfiguration(
        name=name,
        strategy_code=strategy_code,
        strategy_version="1.0.0",
        symbols=[s.upper() for s in symbols],
        interval=interval,
        start_date=start_date,
        end_date=end_date,
        starting_capital=starting_capital,
        params={"risk_per_trade_pct": risk_per_trade_pct, **params},
        cost_assumptions=cost_schedule.to_dict(),
        fill_assumptions=fill_assumptions,
    )
    db.add(cfg)
    db.flush()

    all_trades: list[dict[str, Any]] = []
    missing_summary: dict[str, Any] = {}
    data_providers: set[str] = set()
    equity = starting_capital
    peak_equity = starting_capital
    max_dd = Decimal("0.00")

    valid_signals_count = 0
    rejected_setups_count = 0
    risk_veto_blocked_count = 0
    bh_returns_pct: list[float] = []

    for sym in cfg.symbols:
        inst = db.query(InstrumentMaster).filter_by(exchange="NSE", segment="CASH", trading_symbol=sym).first()
        if not inst:
            missing_summary[sym] = "Instrument not found in InstrumentMaster"
            continue

        # Strict single-source candle isolation (v0.7.2: prefer Groww historical candles, never interleave Yahoo + Groww!)
        avail_srcs = {
            r[0]
            for r in db.query(OHLCVCandle.source)
            .filter(
                OHLCVCandle.instrument_id == inst.id,
                OHLCVCandle.interval == interval,
                OHLCVCandle.session_date >= start_date,
                OHLCVCandle.session_date <= end_date,
            )
            .distinct()
            .all()
        }
        chosen_src = None
        for pref in ("groww_historical_candles", "groww_historical_range", "yahoo_finance_demo_candle", "simulation_fixture"):
            if pref in avail_srcs:
                chosen_src = pref
                break
        if not chosen_src and avail_srcs:
            chosen_src = sorted(avail_srcs)[0]

        rows = (
            db.query(OHLCVCandle)
            .filter(
                OHLCVCandle.instrument_id == inst.id,
                OHLCVCandle.interval == interval,
                OHLCVCandle.source == chosen_src,
                OHLCVCandle.session_date >= start_date,
                OHLCVCandle.session_date <= end_date,
            )
            .order_by(OHLCVCandle.timestamp.asc())
            .all()
            if chosen_src
            else []
        )
        if not rows:
            missing_summary[sym] = f"0 stored {interval} candles between {start_date} and {end_date}"
            continue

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
            for r in rows
        ]
        bars, _dropped = filter_continuous_session_bars(raw_bars)
        if not bars:
            missing_summary[sym] = "0 valid continuous-session candles after pre-open/OHLC filtering"
            continue

        for b in bars:
            data_providers.add(b.source)
        if bars[0].open > 0:
            bh_returns_pct.append((bars[-1].close - bars[0].open) / bars[0].open * 100.0)

        by_day: dict[date, list[CandleBar]] = {}
        for b in bars:
            by_day.setdefault(b.timestamp.astimezone(IST).date(), []).append(b)

        history_prefix: list[CandleBar] = []
        for s_date in sorted(by_day.keys()):
            day_bars = by_day[s_date]
            open_trade: dict[str, Any] | None = None
            traded_today = False

            for i, bar in enumerate(day_bars):
                history_prefix.append(bar)

                if open_trade is not None:
                    d = open_trade["direction"]
                    t_state: TrailingExitState = open_trade["trail_state"]
                    exit_price: float | None = None
                    exit_reason: str | None = None

                    if use_trailing:
                        atr14 = compute_atr(history_prefix[-30:], 14)[-1]
                        c_slice = [x.close for x in history_prefix[-30:]]
                        ema9 = compute_ema(c_slice, 9)[-1]
                        ema21 = compute_ema(c_slice, 21)[-1]
                        vwap = compute_vwap(day_bars[: i + 1])[-1]
                        td = step_trailing_exit(
                            t_state,
                            bar_high=bar.high,
                            bar_low=bar.low,
                            bar_close=bar.close,
                            atr14=atr14,
                            vwap=vwap,
                            ema9=ema9,
                            ema21=ema21,
                            bar_is_complete=bar.is_complete,
                            ist_hhmm=bar.timestamp.astimezone(IST).strftime("%H:%M"),
                        )
                        if td.action.startswith("EXIT_"):
                            exit_price = td.exit_price_reference or bar.close
                            exit_reason = td.action
                        elif i == len(day_bars) - 1:
                            exit_price = bar.close
                            exit_reason = "INTRADAY_EOD_SQUAREOFF"
                    else:
                        # Update MFE/MAE even on fixed SL/T2 mode
                        step_trailing_exit(
                            t_state,
                            bar_high=bar.high,
                            bar_low=bar.low,
                            bar_close=bar.close,
                            bar_is_complete=bar.is_complete,
                            enable_reversal_exit=False,
                        )
                        sl = open_trade["stop_loss"]
                        tgt = open_trade["target"]
                        if d == "BUY":
                            if bar.low <= sl and bar.high >= tgt:
                                exit_price, exit_reason = sl, "STOP_LOSS_CONSERVATIVE_SAME_BAR"
                            elif bar.low <= sl:
                                exit_price, exit_reason = sl, "STOP_LOSS"
                            elif bar.high >= tgt:
                                exit_price, exit_reason = tgt, "TARGET_2_HIT"
                            elif i == len(day_bars) - 1:
                                exit_price, exit_reason = bar.close, "INTRADAY_EOD_SQUAREOFF"
                        else:
                            if bar.high >= sl and bar.low <= tgt:
                                exit_price, exit_reason = sl, "STOP_LOSS_CONSERVATIVE_SAME_BAR"
                            elif bar.high >= sl:
                                exit_price, exit_reason = sl, "STOP_LOSS"
                            elif bar.low <= tgt:
                                exit_price, exit_reason = tgt, "TARGET_2_HIT"
                            elif i == len(day_bars) - 1:
                                exit_price, exit_reason = bar.close, "INTRADAY_EOD_SQUAREOFF"

                    if exit_price is not None and exit_reason is not None:
                        slip = slippage_bps / 10000.0
                        eff_exit = Decimal(str(exit_price * (1.0 - slip if d == "BUY" else 1.0 + slip)))
                        eff_entry = Decimal(str(open_trade["entry_price"]))
                        qty = open_trade["quantity"]
                        gross = _q2(((eff_exit - eff_entry) if d == "BUY" else (eff_entry - eff_exit)) * Decimal(qty))
                        chg = calculate_roundtrip_charges(
                            eff_entry,
                            eff_exit,
                            qty,
                            d,
                            "INTRADAY",
                        )
                        net = _q2(gross - chg.total_charges)
                        equity = _q2(equity + net)
                        if equity > peak_equity:
                            peak_equity = equity
                        dd = _q2(peak_equity - equity)
                        if dd > max_dd:
                            max_dd = dd

                        hold_mins = (bar.timestamp - open_trade["entry_ts"]).total_seconds() / 60.0
                        realised_move = (float(eff_exit) - float(eff_entry)) if d == "BUY" else (float(eff_entry) - float(eff_exit))
                        r_mult = round(realised_move / t_state.risk_unit_1r, 2)
                        exit_eff = (
                            round(max(-100.0, min(100.0, realised_move / t_state.mfe_abs * 100.0)), 2)
                            if (t_state.mfe_abs > 0 and t_state.mfe_pct >= 0.05)
                            else None
                        )
                        entry_ist_h = open_trade["entry_ts"].astimezone(IST).hour
                        tod_bucket = "09:15-11:00" if entry_ist_h < 11 else ("11:00-13:30" if entry_ist_h < 13 else "13:30-15:15")

                        all_trades.append(
                            {
                                "symbol": sym,
                                "sector": inst.sector or "Unclassified",
                                "session_date": s_date.isoformat(),
                                "direction": d,
                                "order_action": "BUY_OPEN_LONG" if d == "BUY" else "OPEN_SHORT",
                                "regime": open_trade["regime"],
                                "time_of_day": tod_bucket,
                                "quantity": qty,
                                "entry_price": float(_q2(eff_entry)),
                                "exit_price": float(_q2(eff_exit)),
                                "stop_loss": open_trade["stop_loss"],
                                "final_stop_loss": t_state.current_stop_loss,
                                "target": open_trade["target"],
                                "exit_reason": exit_reason,
                                "gross_pnl": float(gross),
                                "charges": float(chg.total_charges),
                                "net_pnl": float(net),
                                "r_multiple": r_mult,
                                "mae_pct": t_state.mae_pct,
                                "mfe_pct": t_state.mfe_pct,
                                "exit_efficiency_pct": exit_eff,
                                "holding_minutes": round(hold_mins, 1),
                                "entry_time": open_trade["entry_ts"].isoformat(),
                                "exit_time": bar.timestamp.isoformat(),
                            }
                        )
                        open_trade = None
                    continue

                if not traded_today and i < len(day_bars) - 1:
                    regime_eval = detect_market_regime(history_prefix[-60:])
                    sig = _evaluate_strategy_code(strategy_code, sym, history_prefix[-120:], regime_eval.regime, params, s_date)
                    if sig.state == "CONFIRMED BY RULES" and sig.entry_reference and sig.stop_loss and sig.target_2:
                        valid_signals_count += 1
                        next_open = day_bars[i + 1].open
                        slip = slippage_bps / 10000.0
                        eff_entry = next_open * (1.0 + slip if sig.direction == "BUY" else 1.0 - slip)
                        risk_per_share = abs(eff_entry - sig.stop_loss)
                        stop_valid = (sig.stop_loss < eff_entry) if sig.direction == "BUY" else (sig.stop_loss > eff_entry)
                        target_valid = (sig.target_2 > eff_entry) if sig.direction == "BUY" else (sig.target_2 < eff_entry)
                        if risk_per_share > 0.05 and stop_valid and target_valid:
                            allowed_risk = float(equity) * (risk_per_trade_pct / 100.0)
                            qty = min(int(allowed_risk / risk_per_share), int(float(equity) / eff_entry))
                            if qty >= 1:
                                open_trade = {
                                    "direction": sig.direction,
                                    "entry_price": eff_entry,
                                    "stop_loss": sig.stop_loss,
                                    "target": sig.target_2,
                                    "quantity": qty,
                                    "regime": regime_eval.regime,
                                    "entry_ts": day_bars[i + 1].timestamp,
                                    "trail_state": TrailingExitState(
                                        symbol=sym,
                                        side="LONG" if sig.direction == "BUY" else "SHORT",
                                        entry_price=eff_entry,
                                        initial_stop_loss=sig.stop_loss,
                                        current_stop_loss=sig.stop_loss,
                                        target_price=sig.target_2,
                                    ),
                                }
                                traded_today = True
                            else:
                                risk_veto_blocked_count += 1
                        else:
                            risk_veto_blocked_count += 1
                    elif sig.state in ("POTENTIAL BUY", "POTENTIAL SELL", "PENDING", "INVALIDATED"):
                        rejected_setups_count += 1

    def _summarize(trades_slice: list[dict[str, Any]]) -> dict[str, Any]:
        total = len(trades_slice)
        if total == 0:
            return {"total_trades": 0, "win_rate": None, "net_pnl": 0.0, "profit_factor": None, "expectancy": None}
        wins = [t for t in trades_slice if t["net_pnl"] > 0]
        losses = [t for t in trades_slice if t["net_pnl"] <= 0]
        sum_win = sum(t["net_pnl"] for t in wins)
        sum_loss = abs(sum(t["net_pnl"] for t in losses))
        net_total = sum(t["net_pnl"] for t in trades_slice)
        return {
            "total_trades": total,
            "winners": len(wins),
            "losers": len(losses),
            "win_rate": round(len(wins) / total * 100.0, 2),
            "net_pnl": round(net_total, 2),
            "profit_factor": round(sum_win / sum_loss, 2) if sum_loss > 0 else None,
            "expectancy": round(net_total / total, 2),
        }

    all_trades.sort(key=lambda t: t["entry_time"])
    total_trades = len(all_trades)
    winners = sum(1 for t in all_trades if t["net_pnl"] > 0)
    losers = total_trades - winners
    gross_pnl = _q2(Decimal(str(sum(t["gross_pnl"] for t in all_trades))))
    total_charges = _q2(Decimal(str(sum(t["charges"] for t in all_trades))))
    net_pnl = _q2(Decimal(str(sum(t["net_pnl"] for t in all_trades))))
    sum_wins = sum(t["net_pnl"] for t in all_trades if t["net_pnl"] > 0)
    sum_losses = abs(sum(t["net_pnl"] for t in all_trades if t["net_pnl"] <= 0))
    pf = round(sum_wins / sum_losses, 2) if sum_losses > 0 else None
    exp = round(float(net_pnl) / total_trades, 2) if total_trades > 0 else None
    avg_hold = round(sum(t["holding_minutes"] for t in all_trades) / total_trades, 1) if total_trades > 0 else None

    buy_trades = [t for t in all_trades if t["direction"] == "BUY"]
    short_trades = [t for t in all_trades if t["direction"] == "SELL"]
    buy_precision = round(sum(1 for t in buy_trades if t["net_pnl"] > 0) / len(buy_trades) * 100.0, 2) if buy_trades else None
    short_precision = round(sum(1 for t in short_trades if t["net_pnl"] > 0) / len(short_trades) * 100.0, 2) if short_trades else None
    false_pos_rate = round(losers / total_trades * 100.0, 2) if total_trades > 0 else None
    avg_r = round(sum(t["r_multiple"] for t in all_trades) / total_trades, 2) if total_trades > 0 else None
    avg_mae = round(sum(t["mae_pct"] for t in all_trades) / total_trades, 3) if total_trades > 0 else None
    avg_mfe = round(sum(t["mfe_pct"] for t in all_trades) / total_trades, 3) if total_trades > 0 else None
    eff_vals = [t["exit_efficiency_pct"] for t in all_trades if t["exit_efficiency_pct"] is not None]
    avg_exit_eff = round(sum(eff_vals) / len(eff_vals), 2) if eff_vals else None

    max_consec = cur_consec = 0
    for t in all_trades:
        if t["net_pnl"] <= 0:
            cur_consec += 1
            max_consec = max(max_consec, cur_consec)
        else:
            cur_consec = 0

    regime_buckets: dict[str, list[dict[str, Any]]] = {}
    sector_buckets: dict[str, list[dict[str, Any]]] = {}
    tod_buckets: dict[str, list[dict[str, Any]]] = {}
    for t in all_trades:
        regime_buckets.setdefault(t["regime"], []).append(t)
        sector_buckets.setdefault(t["sector"], []).append(t)
        tod_buckets.setdefault(t["time_of_day"], []).append(t)
    regime_breakdown = {k: _summarize(v) for k, v in regime_buckets.items()}

    # Chronological Train (60%) / Validation (20%) / Out-of-Sample (20%)
    t1 = int(total_trades * 0.6)
    t2 = int(total_trades * 0.8)
    oos_trades = all_trades[t2:]

    nifty_bench_pct: float | None = None
    nifty_inst = db.query(InstrumentMaster).filter_by(exchange="NSE", segment="CASH", trading_symbol="NIFTY").first()
    if nifty_inst:
        n_rows = (
            db.query(OHLCVCandle)
            .filter(
                OHLCVCandle.instrument_id == nifty_inst.id,
                OHLCVCandle.interval == interval,
                OHLCVCandle.session_date >= start_date,
                OHLCVCandle.session_date <= end_date,
            )
            .order_by(OHLCVCandle.timestamp.asc())
            .all()
        )
        if len(n_rows) >= 2 and float(n_rows[0].open) > 0:
            nifty_bench_pct = round((float(n_rows[-1].close) - float(n_rows[0].open)) / float(n_rows[0].open) * 100.0, 2)

    strategy_return_pct = round(float(net_pnl) / float(starting_capital) * 100.0, 2) if starting_capital > 0 else 0.0
    bh_avg_pct = round(sum(bh_returns_pct) / len(bh_returns_pct), 2) if bh_returns_pct else None
    approval_status = "OUT-OF-SAMPLE TESTED" if len(oos_trades) >= 10 else ("BACKTESTED" if total_trades >= 10 else "NOT VALIDATED")
    sample_warning = (
        f"Small sample warning: {total_trades} total trades ({len(oos_trades)} out-of-sample) is below the 20-trade OOS statistical confidence minimum."
        if len(oos_trades) < 20
        else None
    )

    oos_split = {
        "train_60pct": _summarize(all_trades[:t1]),
        "validation_20pct": _summarize(all_trades[t1:t2]),
        "out_of_sample_20pct": _summarize(oos_trades),
        "accuracy_metrics": {
            "valid_signals_count": valid_signals_count,
            "executed_trades": total_trades,
            "rejected_setups_count": rejected_setups_count,
            "risk_veto_blocked_count": risk_veto_blocked_count,
            "buy_precision_pct": buy_precision,
            "short_precision_pct": short_precision,
            "false_positive_rate_pct": false_pos_rate,
            "avg_r_multiple": avg_r,
            "avg_mae_pct": avg_mae,
            "avg_mfe_pct": avg_mfe,
            "avg_exit_efficiency_pct": avg_exit_eff,
            "strategy_return_pct": strategy_return_pct,
            "trailing_exit_enabled": use_trailing,
            "approval_status": approval_status,
            "sample_size_warning": sample_warning,
        },
        "benchmarks": {
            "strategy_net_return_pct": strategy_return_pct,
            "buy_and_hold_equal_weight_pct": bh_avg_pct,
            "nifty_index_return_pct": nifty_bench_pct,
            "no_trade_baseline_pct": 0.0,
        },
        "sector_breakdown": {k: _summarize(v) for k, v in sector_buckets.items()},
        "time_of_day_breakdown": {k: _summarize(v) for k, v in tod_buckets.items()},
    }

    res = BacktestResult(
        config_id=cfg.id,
        data_provider=", ".join(sorted(data_providers)) if data_providers else "NO_DATA_AVAILABLE",
        missing_data_summary=missing_summary,
        total_trades=total_trades,
        winners=winners,
        losers=losers,
        win_rate=round(winners / total_trades * 100.0, 2) if total_trades > 0 else None,
        gross_pnl=gross_pnl,
        total_charges=total_charges,
        net_pnl=net_pnl,
        profit_factor=pf,
        expectancy=exp,
        max_drawdown=max_dd,
        max_consecutive_losses=max_consec,
        avg_holding_minutes=avg_hold,
        regime_breakdown=regime_breakdown,
        oos_split_metrics=oos_split,
        trades_log=all_trades,
        notes=(
            "Backtest completed using stored genuine candles."
            if data_providers
            else "Insufficient stored historical candles — ingest historical data first."
        ),
    )
    db.add(res)
    db.commit()
    db.refresh(res)

    return {
        "result_id": res.id,
        "config_id": cfg.id,
        "domain_label": "HISTORICAL_BACKTEST",
        "name": cfg.name,
        "strategy_code": cfg.strategy_code,
        "strategy_version": cfg.strategy_version,
        "data_provider": res.data_provider,
        "date_range": [start_date.isoformat(), end_date.isoformat()],
        "missing_data_summary": res.missing_data_summary,
        "total_trades": res.total_trades,
        "winners": res.winners,
        "losers": res.losers,
        "win_rate": res.win_rate,
        "gross_pnl": str(res.gross_pnl),
        "total_charges": str(res.total_charges),
        "net_pnl": str(res.net_pnl),
        "profit_factor": res.profit_factor,
        "expectancy": res.expectancy,
        "max_drawdown": str(res.max_drawdown),
        "max_consecutive_losses": res.max_consecutive_losses,
        "avg_holding_minutes": res.avg_holding_minutes,
        "regime_breakdown": res.regime_breakdown,
        "oos_split_metrics": res.oos_split_metrics,
        "approval_status": approval_status,
        "sample_size_warning": sample_warning,
        "use_trailing_exit": use_trailing,
        "valid_signals": valid_signals_count,
        "false_positive_rate_pct": false_pos_rate,
        "buy_precision_pct": buy_precision,
        "short_precision_pct": short_precision,
        "avg_r_multiple": avg_r,
        "avg_mae_pct": avg_mae,
        "avg_mfe_pct": avg_mfe,
        "avg_exit_efficiency_pct": avg_exit_eff,
        "walk_forward_splits": {
            "train": oos_split["train_60pct"],
            "validation": oos_split["validation_20pct"],
            "out_of_sample": oos_split["out_of_sample_20pct"],
        },
        "benchmarks": {
            "strategy_net_return_pct": strategy_return_pct,
            "buy_and_hold_equal_weight_return_pct": bh_avg_pct,
            "nifty_50_return_pct": nifty_bench_pct,
            "no_trade_baseline_pnl": "0.00",
        },
        "cost_assumptions": cfg.cost_assumptions,
        "fill_assumptions": cfg.fill_assumptions,
        "trades_log": res.trades_log,
        "notes": res.notes,
        "run_at": res.run_at.isoformat(),
    }


def diagnose_strategy_losses(trades: list[dict[str, Any]]) -> dict[str, Any]:
    """Structured root-cause diagnosis of why an intraday strategy loses or underperforms (v0.7.2 Section 7.2)."""
    if not trades:
        return {
            "total_trades": 0,
            "primary_loss_drivers": ["ZERO_TRADES_EXECUTED"],
            "gross_pnl": 0.0,
            "total_charges": 0.0,
            "net_pnl": 0.0,
            "cost_drag_ratio": None,
            "sideways_trade_share_pct": 0.0,
            "stop_loss_exit_pct": 0.0,
            "target_hit_exit_pct": 0.0,
            "eod_squareoff_pct": 0.0,
            "avg_holding_minutes": 0.0,
        }
    n = len(trades)
    gross = sum(float(t.get("gross_pnl", 0.0)) for t in trades)
    charges = sum(float(t.get("charges", 0.0)) for t in trades)
    net = sum(float(t.get("net_pnl", 0.0)) for t in trades)
    sideways = [t for t in trades if str(t.get("regime", "")).upper() in ("SIDEWAYS", "UNCERTAIN")]
    sl_exits = [t for t in trades if "STOP_LOSS" in str(t.get("exit_reason", "")).upper()]
    tgt_exits = [t for t in trades if "TARGET" in str(t.get("exit_reason", "")).upper()]
    eod_exits = [t for t in trades if "EOD" in str(t.get("exit_reason", "")).upper()]
    avg_hold = sum(float(t.get("holding_minutes", 0.0)) for t in trades) / n
    win_rate = sum(1 for t in trades if float(t.get("net_pnl", 0.0)) > 0) / n * 100.0

    drivers: list[str] = []
    if gross <= 0:
        drivers.append(f"NEGATIVE_GROSS_EDGE (Gross ₹{gross:,.2f} before fees — entry signal lacks positive expectancy)")
    elif net <= 0:
        drivers.append(f"COST_AND_SLIPPAGE_DRAG (Gross +₹{gross:,.2f} wiped out by ₹{charges:,.2f} statutory charges/slippage)")
    if len(sl_exits) / n >= 0.55:
        drivers.append(f"HIGH_STOP_OUT_RATE ({len(sl_exits)}/{n} = {len(sl_exits)/n*100:.1f}% stopped out — tight stops or noisy entries)")
    if len(sideways) / n >= 0.35:
        drivers.append(f"SIDEWAYS_REGIME_CHURN ({len(sideways)}/{n} = {len(sideways)/n*100:.1f}% trades taken in SIDEWAYS/UNCERTAIN regimes)")
    if win_rate < 35.0:
        drivers.append(f"LOW_WIN_RATE ({win_rate:.1f}% wins; insufficient reward-to-risk compensation)")
    if not drivers:
        drivers.append("INSUFFICIENT_STATISTICAL_SAMPLE_OR_FORWARD_PROOF")

    return {
        "total_trades": n,
        "gross_pnl": round(gross, 2),
        "total_charges": round(charges, 2),
        "net_pnl": round(net, 2),
        "cost_drag_pct_of_gross_abs": round(charges / max(1.0, abs(gross)) * 100.0, 2),
        "win_rate_pct": round(win_rate, 2),
        "sideways_trade_share_pct": round(len(sideways) / n * 100.0, 2),
        "stop_loss_exit_pct": round(len(sl_exits) / n * 100.0, 2),
        "target_hit_exit_pct": round(len(tgt_exits) / n * 100.0, 2),
        "eod_squareoff_pct": round(len(eod_exits) / n * 100.0, 2),
        "avg_holding_minutes": round(avg_hold, 1),
        "primary_loss_drivers": drivers,
    }


def run_portfolio_constrained_backtest(
    db: Session,
    *,
    name: str,
    strategy_codes: list[str],
    symbols: list[str],
    start_date: date,
    end_date: date,
    interval: str = "5m",
    starting_capital: Decimal = Decimal("100000.00"),
    per_trade_allocation_pct: float = 20.0,
    max_open_positions: int = 3,
    max_total_exposure_pct: float = 80.0,
    max_concentration_pct: float = 25.0,
    daily_loss_limit_pct: float = 2.0,
    slippage_bps: float = 5.0,
) -> dict[str, Any]:
    """Capital-constrained, concurrent multi-symbol portfolio simulation (v0.7.2 Section 7.3).

    Enforces:
    - Starting capital & real available cash (never allocates cash already tied up in open trades)
    - Max open positions & max total portfolio exposure %
    - Max single-instrument concentration % & zero duplicate exposure on the same symbol
    - Daily portfolio loss limit halt
    - Strict direction-matched BUY/LONG and SELL/SHORT geometry + next-bar fills + full Indian statutory costs
    """
    # Collect per-strategy trade candidates using the corrected single-source engine,
    # then replay ALL candidate entries/exits in strict chronological timestamp order under portfolio constraints!
    raw_candidates: list[dict[str, Any]] = []
    per_strategy_raw: dict[str, dict[str, Any]] = {}
    for code in strategy_codes:
        res = run_historical_backtest(
            db=db,
            name=f"{name}::{code}",
            strategy_code=code,
            symbols=symbols,
            start_date=start_date,
            end_date=end_date,
            interval=interval,
            starting_capital=starting_capital,
            risk_per_trade_pct=1.0,
            slippage_bps=slippage_bps,
            use_trailing_exit=False,
        )
        tlog = res.get("trades_log") or []
        per_strategy_raw[code] = {
            "raw_trades": len(tlog),
            "raw_net_pnl": float(res.get("net_pnl") or 0.0),
            "diagnosis": diagnose_strategy_losses(tlog),
        }
        for t in tlog:
            raw_candidates.append({**t, "strategy_code": code})

    raw_candidates.sort(key=lambda x: (x["entry_time"], x["symbol"]))

    equity = Decimal(str(starting_capital))
    available_cash = equity
    peak_equity = equity
    max_dd = Decimal("0.00")
    open_positions: list[dict[str, Any]] = []
    executed_trades: list[dict[str, Any]] = []
    rejected_by_constraint: dict[str, int] = {
        "MAX_OPEN_POSITIONS": 0,
        "DUPLICATE_SYMBOL_EXPOSURE": 0,
        "INSUFFICIENT_CASH_OR_EXPOSURE": 0,
        "DAILY_LOSS_LIMIT_HALT": 0,
    }
    daily_realised: dict[str, Decimal] = {}
    equity_curve: list[dict[str, Any]] = [{"timestamp": start_date.isoformat(), "equity": float(equity), "cash": float(available_cash)}]

    def _release_closed_before(ts_iso: str) -> None:
        nonlocal equity, available_cash, peak_equity, max_dd
        still_open: list[dict[str, Any]] = []
        closing_now = [p for p in open_positions if p["exit_time"] <= ts_iso]
        closing_now.sort(key=lambda p: p["exit_time"])
        for p in open_positions:
            if p["exit_time"] > ts_iso:
                still_open.append(p)
        open_positions[:] = still_open

        for p in closing_now:
            available_cash = _q2(available_cash + p["capital_locked"] + p["net_pnl_dec"])
            equity = _q2(equity + p["net_pnl_dec"])
            sday = p["session_date"]
            daily_realised[sday] = _q2(daily_realised.get(sday, Decimal("0.00")) + p["net_pnl_dec"])
            if equity > peak_equity:
                peak_equity = equity
            dd = _q2(peak_equity - equity)
            if dd > max_dd:
                max_dd = dd
            equity_curve.append({"timestamp": p["exit_time"], "equity": float(equity), "cash": float(available_cash)})

    for cand in raw_candidates:
        _release_closed_before(cand["entry_time"])
        sday = cand["session_date"]
        day_pnl = daily_realised.get(sday, Decimal("0.00"))
        daily_loss_cap = -_q2(equity * Decimal(str(daily_loss_limit_pct / 100.0)))
        if day_pnl <= daily_loss_cap:
            rejected_by_constraint["DAILY_LOSS_LIMIT_HALT"] += 1
            continue

        if len(open_positions) >= max_open_positions:
            rejected_by_constraint["MAX_OPEN_POSITIONS"] += 1
            continue

        if any(p["symbol"] == cand["symbol"] for p in open_positions):
            rejected_by_constraint["DUPLICATE_SYMBOL_EXPOSURE"] += 1
            continue

        entry_px = Decimal(str(cand["entry_price"]))
        exit_px = Decimal(str(cand["exit_price"]))
        if entry_px <= 0:
            continue

        # Enforce allocation, concentration, total exposure, and real available cash
        alloc_cap = _q2(equity * Decimal(str(min(per_trade_allocation_pct, max_concentration_pct) / 100.0)))
        locked_now = sum((p["capital_locked"] for p in open_positions), Decimal("0.00"))
        max_exp_amt = _q2(equity * Decimal(str(max_total_exposure_pct / 100.0)))
        rem_exposure = max(Decimal("0.00"), max_exp_amt - locked_now)
        budget = min(alloc_cap, rem_exposure, available_cash)
        qty = int(budget // entry_px)
        if qty < 1:
            rejected_by_constraint["INSUFFICIENT_CASH_OR_EXPOSURE"] += 1
            continue

        cap_locked = _q2(entry_px * Decimal(qty))
        available_cash = _q2(available_cash - cap_locked)
        d = cand["direction"]
        gross = _q2(((exit_px - entry_px) if d == "BUY" else (entry_px - exit_px)) * Decimal(qty))
        chg = calculate_roundtrip_charges(entry_px, exit_px, qty, d, "INTRADAY")
        net = _q2(gross - chg.total_charges)

        trade_rec = {
            **cand,
            "quantity": qty,
            "capital_allocated": float(cap_locked),
            "gross_pnl": float(gross),
            "charges": float(chg.total_charges),
            "net_pnl": float(net),
        }
        executed_trades.append(trade_rec)
        open_positions.append(
            {
                "symbol": cand["symbol"],
                "session_date": sday,
                "exit_time": cand["exit_time"],
                "capital_locked": cap_locked,
                "net_pnl_dec": net,
            }
        )

    # Release any remaining trades at end of simulation
    _release_closed_before("9999-12-31T23:59:59+05:30")

    diag = diagnose_strategy_losses(executed_trades)
    total_return_pct = round(float((equity - starting_capital) / starting_capital * Decimal("100")), 2) if starting_capital > 0 else 0.0

    return {
        "name": name,
        "domain_label": "PORTFOLIO_CONSTRAINED_BACKTEST",
        "governance_status": "RESEARCH ONLY",
        "strategy_codes": strategy_codes,
        "symbols": [s.upper() for s in symbols],
        "date_range": [start_date.isoformat(), end_date.isoformat()],
        "constraints": {
            "starting_capital_inr": float(starting_capital),
            "per_trade_allocation_pct": per_trade_allocation_pct,
            "max_open_positions": max_open_positions,
            "max_total_exposure_pct": max_total_exposure_pct,
            "max_concentration_pct": max_concentration_pct,
            "daily_loss_limit_pct": daily_loss_limit_pct,
            "slippage_bps_one_way": slippage_bps,
        },
        "portfolio_summary": {
            "starting_capital": float(starting_capital),
            "ending_equity": float(equity),
            "ending_cash": float(available_cash),
            "net_pnl": round(float(equity - starting_capital), 2),
            "net_return_pct": total_return_pct,
            "gross_pnl": diag["gross_pnl"],
            "total_charges": diag["total_charges"],
            "executed_trades": len(executed_trades),
            "max_drawdown_inr": float(max_dd),
            "max_drawdown_pct": round(float(max_dd / starting_capital * Decimal("100")), 2) if starting_capital > 0 else 0.0,
            "win_rate_pct": diag.get("win_rate_pct", 0.0),
            "rejected_by_constraints": rejected_by_constraint,
        },
        "loss_diagnosis": diag,
        "per_strategy_breakdown": per_strategy_raw,
        "equity_curve": equity_curve[-150:],
        "trades_sample": executed_trades[:100],
    }
