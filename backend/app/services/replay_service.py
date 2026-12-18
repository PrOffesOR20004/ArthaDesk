"""Market Replay Lab Service (Spec §36 · Hardened v0.7.2 Section 5).

Replays ONLY genuinely stored historical OHLCV sessions sequentially.
Hard guarantees:
1. Selected `session_date`, loaded session candles, displayed chart bars, and cursor timestamp
   ALWAYS agree in Asia/Kolkata (IST) timezone — zero prior-session bleed into bar 0!
2. Single-source isolation per replay session (never interleaves Groww and Yahoo bars).
3. Strict ZERO look-ahead bias: at cursor index `k`, indicators, ORB, regime, and strategies
   receive ONLY prefix candles at or before `session_bars[k]` (plus strictly earlier warmup bars
   from `< session_date` for EMA continuity, never touching `session_bars[k+1:]`).
"""

from __future__ import annotations

from datetime import date, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.config import IST
from app.models.tables import InstrumentMaster, OHLCVCandle, ReplaySession
from app.quant.data_quality import CandleBar, filter_continuous_session_bars, run_data_quality_gate
from app.quant.indicators import compute_ema, compute_rsi, compute_vwap
from app.quant.market_regime import detect_market_regime
from app.quant.strategies.ema_trend import evaluate_ema_trend
from app.quant.strategies.orb import compute_opening_range_15m, evaluate_orb_breakout, evaluate_orb_retest
from app.quant.strategies.volume_breakout import evaluate_volume_breakout
from app.quant.strategies.vwap_pullback import evaluate_vwap_pullback

SOURCE_PRIORITY = (
    "groww_historical_candles",
    "groww_historical_range",
    "yahoo_finance_demo_candle",
    "simulation_fixture",
)


def _row_to_bar(r: OHLCVCandle) -> CandleBar:
    ts = r.timestamp.replace(tzinfo=timezone.utc) if r.timestamp.tzinfo is None else r.timestamp
    return CandleBar(
        timestamp=ts,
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


def _select_replay_source(
    db: Session,
    instrument_id: int,
    session_date: date,
    interval: str,
    preferred_source: str | None = None,
) -> str | None:
    """Pick one single consistent provider source that actually has bars on `session_date`."""
    avail_sources = {
        row[0]
        for row in db.query(OHLCVCandle.source)
        .filter(
            OHLCVCandle.instrument_id == instrument_id,
            OHLCVCandle.interval == interval,
            OHLCVCandle.session_date == session_date,
        )
        .distinct()
        .all()
    }
    if not avail_sources:
        return None
    if preferred_source and preferred_source in avail_sources:
        return preferred_source
    for src in SOURCE_PRIORITY:
        if src in avail_sources:
            return src
    return sorted(avail_sources)[0]


def load_session_candles(
    db: Session,
    trading_symbol: str,
    session_date: date,
    interval: str = "5m",
    exchange: str = "NSE",
    preferred_source: str | None = None,
) -> list[CandleBar]:
    """Load strictly single-source, deduplicated continuous-session candles for the exact `session_date` (IST)."""
    inst = (
        db.query(InstrumentMaster)
        .filter_by(exchange=exchange.upper(), segment="CASH", trading_symbol=trading_symbol.upper())
        .first()
    )
    if not inst:
        return []

    chosen_source = _select_replay_source(db, inst.id, session_date, interval, preferred_source=preferred_source)
    if not chosen_source:
        return []

    rows = (
        db.query(OHLCVCandle)
        .filter(
            OHLCVCandle.instrument_id == inst.id,
            OHLCVCandle.interval == interval,
            OHLCVCandle.source == chosen_source,
            OHLCVCandle.session_date == session_date,
        )
        .order_by(OHLCVCandle.timestamp.asc())
        .all()
    )
    raw = [_row_to_bar(r) for r in rows]
    filtered, _ = filter_continuous_session_bars(raw)
    # Deduplicate by exact timestamp and guarantee IST date == session_date
    seen: set[int] = set()
    session_bars: list[CandleBar] = []
    for b in filtered:
        if b.timestamp.astimezone(IST).date() != session_date:
            continue
        k = int(b.timestamp.timestamp())
        if k not in seen:
            seen.add(k)
            session_bars.append(b)
    return session_bars


def _load_prior_warmup_bars(
    db: Session,
    instrument_id: int,
    session_date: date,
    interval: str,
    source: str,
    limit: int = 40,
) -> list[CandleBar]:
    """Load strictly prior-session bars (`session_date < target`) solely for causal EMA warmup."""
    rows = (
        db.query(OHLCVCandle)
        .filter(
            OHLCVCandle.instrument_id == instrument_id,
            OHLCVCandle.interval == interval,
            OHLCVCandle.source == source,
            OHLCVCandle.session_date < session_date,
        )
        .order_by(OHLCVCandle.timestamp.desc())
        .limit(limit)
        .all()
    )
    rows.reverse()
    filtered, _ = filter_continuous_session_bars([_row_to_bar(r) for r in rows])
    return [b for b in filtered if b.timestamp.astimezone(IST).date() < session_date]


def create_replay_session(
    db: Session,
    trading_symbol: str,
    session_date: date,
    interval: str = "5m",
    strategy_code: str = "orb_breakout_v1",
    exchange: str = "NSE",
    preferred_source: str | None = None,
) -> dict[str, Any]:
    day_bars = load_session_candles(
        db,
        trading_symbol,
        session_date,
        interval,
        exchange,
        preferred_source=preferred_source,
    )
    if not day_bars:
        return {
            "error": "MISSING_HISTORICAL_DATA",
            "message": (
                f"No stored genuine {interval} historical candles found for {exchange}:{trading_symbol} on {session_date}. "
                "Select an available stored session date (never silently substituting a different date)."
            ),
        }

    gate = run_data_quality_gate(
        day_bars,
        expected_interval_minutes=int(interval.replace("m", "")) if interval.endswith("m") else 5,
    )
    session = ReplaySession(
        trading_symbol=trading_symbol.upper(),
        exchange=exchange.upper(),
        session_date=session_date,
        interval=interval,
        strategy_code=strategy_code,
        cursor_index=0,
        total_bars=len(day_bars),
        speed=1.0,
        status="READY",
        data_provider=day_bars[0].source,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return {
        "session_id": session.id,
        "trading_symbol": session.trading_symbol,
        "session_date": session.session_date.isoformat(),
        "interval": session.interval,
        "total_bars": session.total_bars,
        "first_bar_ist": day_bars[0].timestamp.astimezone(IST).isoformat(),
        "last_bar_ist": day_bars[-1].timestamp.astimezone(IST).isoformat(),
        "data_provider": session.data_provider,
        "dataset_classification": "SIMULATED" if session.data_provider == "simulation_fixture" else "HISTORICAL",
        "quality_gate": {
            "passed": gate.passed,
            "quality_status": gate.quality_status,
            "issues": gate.issues,
        },
    }


def evaluate_replay_frame(
    db: Session,
    session_id: int,
    cursor_index: int | None = None,
) -> dict[str, Any]:
    """Return replay state strictly slice-capped to `session_bars[:cursor+1]` (zero future data leakage)."""
    session = db.query(ReplaySession).filter_by(id=session_id).first()
    if not session:
        raise ValueError(f"Replay session {session_id} not found")

    session_bars = load_session_candles(
        db,
        session.trading_symbol,
        session.session_date,
        session.interval,
        session.exchange,
        preferred_source=session.data_provider,
    )
    if not session_bars:
        raise ValueError(f"Stored historical candles for {session.trading_symbol} on {session.session_date} are no longer available.")

    idx = session.cursor_index if cursor_index is None else max(0, min(cursor_index, len(session_bars) - 1))
    session.cursor_index = idx
    session.total_bars = len(session_bars)
    if idx >= len(session_bars) - 1:
        session.status = "COMPLETED"
    else:
        session.status = "IN_PROGRESS"
    db.commit()

    # STRICT ZERO LOOK-AHEAD SLICE — only selected session bars up to cursor idx
    visible_session = session_bars[: idx + 1]

    # Causal prior-session warmup (strictly < session_date) for EMA continuity only
    inst = (
        db.query(InstrumentMaster)
        .filter_by(exchange=session.exchange, segment="CASH", trading_symbol=session.trading_symbol)
        .first()
    )
    warmup = (
        _load_prior_warmup_bars(db, inst.id, session.session_date, session.interval, session_bars[0].source)
        if inst
        else []
    )
    causal_prefix = warmup + visible_session
    w_len = len(warmup)

    prefix_closes = [b.close for b in causal_prefix]
    ema9_all = compute_ema(prefix_closes, 9)[w_len:]
    ema21_all = compute_ema(prefix_closes, 21)[w_len:]
    rsi14_all = compute_rsi(prefix_closes, 14)[w_len:]
    # Session VWAP strictly resets at session open (09:15 IST) on visible_session only
    vwaps_session = compute_vwap(visible_session)

    regime = detect_market_regime(causal_prefix)
    orb_box = compute_opening_range_15m(visible_session, target_date=session.session_date)

    strategy_map = {
        "orb_breakout_v1": evaluate_orb_breakout(session.trading_symbol, causal_prefix, session.exchange, regime.regime, target_date=session.session_date),
        "orb_retest_v1": evaluate_orb_retest(session.trading_symbol, causal_prefix, session.exchange, regime.regime, target_date=session.session_date),
        "vwap_pullback_v1": evaluate_vwap_pullback(session.trading_symbol, causal_prefix, session.exchange, regime.regime),
        "ema_trend_v1": evaluate_ema_trend(session.trading_symbol, causal_prefix, session.exchange, regime.regime),
        "volume_breakout_v1": evaluate_volume_breakout(session.trading_symbol, causal_prefix, session.exchange, regime.regime),
    }
    selected = strategy_map.get(session.strategy_code, strategy_map["orb_breakout_v1"])

    cursor_ist = visible_session[-1].timestamp.astimezone(IST)
    dataset_cls = "SIMULATED" if session.data_provider == "simulation_fixture" else "HISTORICAL"

    return {
        "session_id": session.id,
        "domain_label": "HISTORICAL_REPLAY" if dataset_cls == "HISTORICAL" else "SIMULATION_REPLAY",
        "dataset_classification": dataset_cls,
        "trading_symbol": session.trading_symbol,
        "exchange": session.exchange,
        "session_date": session.session_date.isoformat(),
        "cursor_date_ist": cursor_ist.date().isoformat(),
        "session_date_verified": cursor_ist.date() == session.session_date,
        "timezone": "Asia/Kolkata",
        "interval": session.interval,
        "strategy_code": session.strategy_code,
        "cursor_index": idx,
        "total_bars": len(session_bars),
        "progress_pct": round((idx + 1) / len(session_bars) * 100.0, 1),
        "current_timestamp": cursor_ist.isoformat(),
        "data_provider": session.data_provider,
        "warmup_bars_used": w_len,
        "leakage_guard": f"Strict IST session {session.session_date.isoformat()} prefix [: {idx + 1}/{len(session_bars)}] — future bars inaccessible",
        "opening_range": orb_box.to_dict(),
        "regime": regime.to_dict(),
        "selected_strategy": selected.to_dict(),
        "all_strategies": {k: v.to_dict() for k, v in strategy_map.items()},
        "visible_candles": [
            {
                "timestamp": b.timestamp.astimezone(IST).isoformat(),
                "open": b.open,
                "high": b.high,
                "low": b.low,
                "close": b.close,
                "volume": b.volume,
                "vwap": round(vwaps_session[i], 2) if vwaps_session[i] is not None else None,
                "ema9": round(ema9_all[i], 2) if ema9_all[i] is not None else None,
                "ema21": round(ema21_all[i], 2) if ema21_all[i] is not None else None,
                "rsi14": round(rsi14_all[i], 2) if rsi14_all[i] is not None else None,
            }
            for i, b in enumerate(visible_session)
        ],
    }
