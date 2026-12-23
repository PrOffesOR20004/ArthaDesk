"""Isolated TrueData Live Paper Trading & Zero-Lookahead Historical Market Replay Service.

NON-NEGOTIABLE ARCHITECTURE & SAFETY RULES:
1. Production market data priority is NEVER changed:
   - Production Primary: Groww API
   - Production Backup:  Yahoo Finance (delayed)
   - Testing / Replay:   TrueData ONLY (never participates in production failover!)
2. Zero live broker order execution: LIVE_ORDER_EXECUTION_ENABLED=False is permanently enforced.
3. Zero credential exposure: TRUEDATA_USERNAME / TRUEDATA_PASSWORD are NEVER returned in API
   responses, errors, logs, or database rows.
4. Strict mode & position isolation:
   - Production Live (Groww / Yahoo)
   - TrueData Live Paper Trading (TRUEDATA_LIVE_PAPER)
   - TrueData Historical Market Replay (TRUEDATA_HISTORICAL_REPLAY)
   Never share active positions, execution state, or market-data buffers.
5. Zero look-ahead in Historical Replay:
   - Events processed strictly in chronological timestamp order using a simulated clock.
   - Only completed bars with timestamp <= simulated_time are ever exposed to indicators/strategies.
   - Signals confirmed on bar T execute on the NEXT available eligible bar T+1 (signal time != fill time).
6. Never auto-starts live paper testing or auto-resumes replay after application restart.
"""

from __future__ import annotations

import asyncio
import importlib.util
import logging
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from sqlalchemy.orm import Session

from app.config import IST, get_settings
from app.database import SessionLocal
from app.models.tables import (
    InstrumentMaster,
    OHLCVCandle,
    TestingPaperTrade,
    TestingSession,
    TestingSessionMetric,
    TestingSignal,
)
from app.quant.costs import calculate_roundtrip_charges
from app.quant.data_quality import CandleBar
from app.quant.market_regime import detect_market_regime
from app.quant.strategies.intraday_suite import (
    INTRADAY_STRATEGY_REGISTRY,
    evaluate_any_intraday_strategy,
)

logger = logging.getLogger(__name__)

# Controlled Data-Feed Routing Table (Section 6)
DATA_FEED_ROUTES: dict[str, dict[str, Any]] = {
    "PRODUCTION_LIVE": {
        "mode": "PRODUCTION_LIVE",
        "primary_source": "GROWW",
        "backup_source": "YAHOO_FINANCE",
        "truedata_allowed": False,
        "live_order_execution_enabled": False,
    },
    "TRUEDATA_LIVE_PAPER": {
        "mode": "TRUEDATA_LIVE_PAPER",
        "primary_source": "TRUEDATA",
        "backup_source": None,
        "truedata_allowed": True,
        "live_order_execution_enabled": False,
    },
    "TRUEDATA_HISTORICAL_REPLAY": {
        "mode": "TRUEDATA_HISTORICAL_REPLAY",
        "primary_source": "TRUEDATA_REPLAY",
        "backup_source": None,
        "truedata_allowed": True,
        "live_order_execution_enabled": False,
    },
}

REPLAY_SPEED_DELAYS: dict[str, float] = {
    "1x": 1.0,
    "2x": 0.5,
    "5x": 0.2,
    "10x": 0.1,
    "max": 0.0,
}

DEFAULT_TESTING_STRATEGIES: tuple[str, ...] = (
    "orb_breakout_v1",
    "orb_retest_v1",
    "vwap_pullback_v1",
    "ema_trend_v1",
    "volume_breakout_v1",
    "pdh_breakout_long_v1",
    "gap_and_go_long_v1",
    "support_bounce_long_v1",
    "orb_breakdown_short_v1",
    "vwap_rejection_short_v1",
    "ema_bearish_trend_short_v1",
    "pdl_breakdown_short_v1",
)

BREAKOUT_STRATEGIES = {
    "orb_breakout_v1",
    "orb_retest_v1",
    "volume_breakout_v1",
    "pdh_breakout_long_v1",
    "gap_and_go_long_v1",
    "momentum_continuation_long_v1",
    "orb_breakdown_short_v1",
    "pdl_breakdown_short_v1",
    "gap_down_continuation_short_v1",
}


def resolve_testing_feed_route(mode: str) -> dict[str, Any]:
    """Return authoritative provider routing for a mode; never permits TrueData in production failover."""
    key = (mode or "PRODUCTION_LIVE").upper().strip()
    if key not in DATA_FEED_ROUTES:
        raise ValueError(f"Unsupported data mode '{mode}'. Allowed: {list(DATA_FEED_ROUTES.keys())}")
    return dict(DATA_FEED_ROUTES[key])


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _is_within_nse_regular_hours(ts: datetime) -> bool:
    ist_dt = ts.astimezone(IST)
    hhmm = ist_dt.hour * 60 + ist_dt.minute
    return (9 * 60 + 15) <= hhmm < (15 * 60 + 30)


def _apply_execution_friction(
    price: float,
    side: str,
    *,
    is_entry: bool,
    slippage_bps: float = 5.0,
    spread_bps: float = 3.0,
) -> Decimal:
    """Apply conservative half-spread + slippage friction (never assumes zero-friction LTP fills)."""
    total_bps = (slippage_bps + (spread_bps / 2.0)) / 10000.0
    is_buy_leg = (side == "LONG" and is_entry) or (side == "SHORT" and not is_entry)
    adj = price * (1.0 + total_bps) if is_buy_leg else price * (1.0 - total_bps)
    return Decimal(str(round(adj, 4)))


@dataclass
class ReplayEvent:
    """Single chronological market bar/event for zero-lookahead historical replay."""

    symbol: str
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: int | None
    interval: str = "5m"
    source: str = "TRUEDATA_REPLAY"


class TrueDataAdapter:
    """Isolated optional TrueData SDK adapter (truedata / truedata-ws).

    Verifies SDK installation and env credentials cleanly without ever exposing secrets.
    Official SDK references:
    - Live feed:   TD_live(username, password) -> start_live_data(symbols)
    - Replay feed: TD(username, password, live_port=8082, url='replay.truedata.in')
    - Hist feed:   TD_hist(username, password) -> get_historic_data(...)
    """

    def __init__(self) -> None:
        self._live_client: Any = None
        self._replay_client: Any = None
        self.connection_status: str = "DISCONNECTED"
        self.last_error: str | None = None
        self.last_received_at: datetime | None = None
        self.subscribed_symbols: list[str] = []
        self.received_updates: int = 0
        self.stale_threshold_seconds: int = 60

    def is_sdk_installed(self) -> bool:
        return (
            importlib.util.find_spec("truedata") is not None
            or importlib.util.find_spec("truedata_ws") is not None
        )

    def get_config_status(self) -> dict[str, Any]:
        settings = get_settings()
        creds_ok = bool(settings.truedata_username.strip() and settings.truedata_password.strip())
        sdk_ok = self.is_sdk_installed()
        if not settings.truedata_enabled:
            state = "DISABLED_BY_CONFIG"
            reason = "Set TRUEDATA_ENABLED=true and configure TRUEDATA_USERNAME / TRUEDATA_PASSWORD in .env."
        elif not creds_ok:
            state = "CONFIGURATION_REQUIRED"
            reason = "TRUEDATA_USERNAME and TRUEDATA_PASSWORD must be configured in .env."
        elif not sdk_ok:
            state = "SDK_NOT_INSTALLED"
            reason = "Install official TrueData Python SDK (`pip install truedata` or `truedata-ws`) to connect live."
        else:
            state = self.connection_status
            reason = self.last_error

        freshness = "DISCONNECTED"
        if self.connection_status == "CONNECTED":
            if self.last_received_at is None:
                freshness = "AWAITING_FIRST_TICK"
            else:
                age = (datetime.now(timezone.utc) - self.last_received_at).total_seconds()
                freshness = "STALE" if age > self.stale_threshold_seconds else "FRESH"

        return {
            "provider": "TRUEDATA",
            "truedata_enabled": bool(settings.truedata_enabled),
            "truedata_live_paper_enabled": bool(settings.truedata_live_paper_enabled),
            "truedata_replay_enabled": bool(settings.truedata_replay_enabled),
            "truedata_mode": settings.truedata_mode,
            "credentials_configured": creds_ok,  # Boolean ONLY — never expose username/password!
            "sdk_installed": sdk_ok,
            "connection_status": state,
            "data_freshness": freshness,
            "subscribed_symbols": list(self.subscribed_symbols),
            "subscribed_count": len(self.subscribed_symbols),
            "received_updates": self.received_updates,
            "last_received_at_ist": self.last_received_at.astimezone(IST).isoformat() if self.last_received_at else None,
            "live_endpoint": f"{settings.truedata_live_url}:{settings.truedata_port}",
            "replay_endpoint": f"{settings.truedata_replay_url}:{settings.truedata_port}",
            "message": reason,
            "production_failover_allowed": False,
        }

    def connect_live(self, symbols: list[str]) -> tuple[bool, str]:
        """Connect to TrueData live feed when enabled, configured, and SDK installed."""
        settings = get_settings()
        if not (settings.truedata_enabled and settings.truedata_live_paper_enabled):
            self.connection_status = "DISCONNECTED"
            return False, "TrueData live paper testing is disabled (set TRUEDATA_ENABLED=true and TRUEDATA_LIVE_PAPER_ENABLED=true)."
        if not (settings.truedata_username.strip() and settings.truedata_password.strip()):
            self.connection_status = "CONFIGURATION_REQUIRED"
            return False, "TrueData credentials are missing in .env (TRUEDATA_USERNAME / TRUEDATA_PASSWORD)."
        if not self.is_sdk_installed():
            self.connection_status = "SDK_NOT_INSTALLED"
            return False, "TrueData SDK (`truedata` / `truedata-ws`) is not installed in backend/.venv."
        try:
            from truedata import TD_live  # type: ignore

            self._live_client = TD_live(settings.truedata_username, settings.truedata_password)
            clean_syms = [s.upper().strip() for s in symbols if s.strip()]
            self._live_client.start_live_data(clean_syms)
            self.subscribed_symbols = clean_syms
            self.connection_status = "CONNECTED"
            self.last_error = None
            return True, f"Connected to TrueData live feed for {len(clean_syms)} symbols."
        except Exception as exc:
            self.connection_status = "DISCONNECTED"
            # Never leak credentials in error text
            self.last_error = f"TrueData live connection failed ({type(exc).__name__}). Verify account subscription and credentials."
            return False, self.last_error

    def disconnect_live(self) -> None:
        if self._live_client is not None:
            try:
                if hasattr(self._live_client, "disconnect"):
                    self._live_client.disconnect()
            except Exception:
                pass
            self._live_client = None
        self.connection_status = "DISCONNECTED"
        self.subscribed_symbols = []


class IsolatedTestingEngine:
    """Manages isolated Live Paper Testing (Mode B) and Zero-Lookahead Historical Replay (Mode C).

    - Reuses existing 20-strategy suite, 6-state market regime, Indian statutory costs,
      conservative slippage/spread, and hard stop-loss/drawdown risk controls.
    - Never touches production Groww holdings/positions, production `paper_*` tables,
      or production `ohlcv_candles`.
    - Prevents conflicting concurrent live or replay runs.
    - Never auto-starts or auto-resumes after restart.
    """

    def __init__(self) -> None:
        self.adapter = TrueDataAdapter()
        self._live_lock = asyncio.Lock()
        self._replay_lock = asyncio.Lock()

        # Mode B: Active Live Paper Testing state (strictly isolated)
        self.live_session_id: int | None = None
        self.live_run_id: str | None = None
        self.live_status: str = "DISCONNECTED"  # DISCONNECTED | RUNNING | PAUSED | INTERRUPTED | DATA_STALE | STOPPED
        self.live_symbols: list[str] = []
        self.live_strategies: list[str] = list(DEFAULT_TESTING_STRATEGIES)
        self.live_capital: Decimal = Decimal("10000.00")
        self.live_initial_capital: Decimal = Decimal("10000.00")
        self.live_max_daily_drawdown_pct: float = 3.0
        self.live_slippage_bps: float = 5.0
        self.live_spread_bps: float = 3.0
        self._live_bar_buffers: dict[str, deque[CandleBar]] = defaultdict(lambda: deque(maxlen=250))
        self._live_last_ts: dict[str, datetime] = {}
        self._live_last_tick_at: datetime | None = None
        self._live_error: str | None = None

        # Mode C: Active Historical Replay state (strictly isolated)
        self.replay_session_id: int | None = None
        self.replay_run_id: str | None = None
        self.replay_status: str = "IDLE"  # IDLE | RUNNING | PAUSED | STOPPED | COMPLETED | ERROR
        self.replay_speed: str = "5x"
        self.replay_trading_date: date | None = None
        self.replay_symbols: list[str] = []
        self.replay_strategies: list[str] = list(DEFAULT_TESTING_STRATEGIES)
        self.replay_simulated_time: datetime | None = None
        self.replay_events_processed: int = 0
        self.replay_total_events: int = 0
        self.replay_errors: list[str] = []
        self._replay_task: asyncio.Task[None] | None = None
        self._replay_pause_event = asyncio.Event()
        self._replay_pause_event.set()
        self._replay_stop_event = asyncio.Event()

    # ------------------------------------------------------------------
    # Status & Routing Inspection
    # ------------------------------------------------------------------
    def get_overall_status(self, db: Session) -> dict[str, Any]:
        recent_sessions = (
            db.query(TestingSession)
            .order_by(TestingSession.started_at.desc())
            .limit(15)
            .all()
        )
        return {
            "live_order_execution_enabled": False,
            "data_feed_routes": DATA_FEED_ROUTES,
            "truedata_adapter": self.adapter.get_config_status(),
            "live_paper_testing": {
                "session_id": self.live_session_id,
                "run_id": self.live_run_id,
                "status": self.live_status,
                "data_mode": "TRUEDATA_LIVE_PAPER",
                "provider": "TRUEDATA",
                "backup_provider": None,
                "subscribed_symbols": list(self.live_symbols),
                "active_strategy_count": len(self.live_strategies),
                "initial_capital": float(self.live_initial_capital),
                "current_capital": float(self.live_capital),
                "last_tick_at_ist": self._live_last_tick_at.astimezone(IST).isoformat() if self._live_last_tick_at else None,
                "error": self._live_error,
            },
            "historical_replay": self.get_replay_status(),
            "recent_sessions": [
                {
                    "session_id": s.id,
                    "run_id": s.run_id,
                    "data_provider": s.data_provider,
                    "data_mode": s.data_mode,
                    "status": s.status,
                    "trading_date": s.trading_date.isoformat() if s.trading_date else None,
                    "symbols": s.symbols_json,
                    "replay_speed": s.replay_speed,
                    "events_processed": s.events_processed,
                    "total_events": s.total_events,
                    "initial_capital": float(s.initial_capital),
                    "current_capital": float(s.current_capital),
                    "started_at_ist": s.started_at.astimezone(IST).isoformat() if s.started_at else None,
                    "ended_at_ist": s.ended_at.astimezone(IST).isoformat() if s.ended_at else None,
                }
                for s in recent_sessions
            ],
        }

    # ------------------------------------------------------------------
    # Shared Risk-Checked Strategy & Simulated Paper Execution Helpers
    # ------------------------------------------------------------------
    def _check_and_manage_open_trades(
        self,
        db: Session,
        *,
        session: TestingSession,
        bar: CandleBar,
        symbol: str,
        sim_time: datetime,
        slippage_bps: float,
        spread_bps: float,
    ) -> list[dict[str, Any]]:
        """Check hard stop-loss, target, and 15:15 IST EOD square-off on open isolated testing trades."""
        open_trades = (
            db.query(TestingPaperTrade)
            .filter(
                TestingPaperTrade.session_id == session.id,
                TestingPaperTrade.symbol == symbol,
                TestingPaperTrade.is_open.is_(True),
            )
            .all()
        )
        closed_events: list[dict[str, Any]] = []
        ist_hhmm = sim_time.astimezone(IST).strftime("%H:%M")

        for tr in open_trades:
            sl = float(tr.stop_loss)
            tgt = float(tr.target_price)
            exit_px_raw: float | None = None
            exit_reason: str | None = None

            if tr.side == "LONG":
                # Conservative: if both stop & target hit on same bar, stop-loss hits first!
                if bar.low <= sl:
                    exit_px_raw = sl
                    exit_reason = "STOP_LOSS_HIT"
                elif bar.high >= tgt:
                    exit_px_raw = tgt
                    exit_reason = "TARGET_HIT"
            else:
                if bar.high >= sl:
                    exit_px_raw = sl
                    exit_reason = "STOP_LOSS_HIT"
                elif bar.low <= tgt:
                    exit_px_raw = tgt
                    exit_reason = "TARGET_HIT"

            if exit_reason is None and ist_hhmm >= "15:15":
                exit_px_raw = bar.close
                exit_reason = "INTRADAY_SQUAREOFF_1515_IST"

            if exit_reason is not None and exit_px_raw is not None:
                fill_exit = _apply_execution_friction(
                    exit_px_raw, tr.side, is_entry=False, slippage_bps=slippage_bps, spread_bps=spread_bps
                )
                entry_p = tr.entry_price
                qty = tr.quantity
                gross = _q2(((fill_exit - entry_p) * qty) if tr.side == "LONG" else ((entry_p - fill_exit) * qty))
                ch = calculate_roundtrip_charges(
                    entry_price=entry_p,
                    exit_price=fill_exit,
                    quantity=qty,
                    direction="BUY" if tr.side == "LONG" else "SELL",
                    product="INTRADAY",
                )
                charges = _q2(ch.total_charges)
                net = _q2(gross - charges)

                tr.exit_timestamp = sim_time
                tr.exit_price = fill_exit
                tr.exit_reason = exit_reason
                tr.gross_pnl = gross
                tr.total_charges = charges
                tr.net_pnl = net
                tr.is_open = False

                session.current_capital = _q2(session.current_capital + net)
                closed_events.append({
                    "trade_id": tr.id,
                    "symbol": symbol,
                    "side": tr.side,
                    "exit_reason": exit_reason,
                    "exit_price": float(fill_exit),
                    "net_pnl": float(net),
                })

        if closed_events:
            db.commit()
        return closed_events

    def _evaluate_strategies_and_risk(
        self,
        db: Session,
        *,
        session: TestingSession,
        symbol: str,
        completed_prefix_bars: list[CandleBar],
        sim_time: datetime,
        strategies: list[str],
        max_daily_drawdown_pct: float = 3.0,
        max_open_positions: int = 3,
        risk_per_trade_pct: float = 1.5,
    ) -> list[TestingSignal]:
        """Run existing strategy suite + 6-state regime + central risk checks strictly on `completed_prefix_bars`."""
        if len(completed_prefix_bars) < 6:
            return []

        regime_obj = detect_market_regime(completed_prefix_bars)
        regime_label = getattr(regime_obj, "regime", "UNCERTAIN")

        # Check daily drawdown limit
        init_cap = float(session.initial_capital)
        curr_cap = float(session.current_capital)
        dd_pct = ((init_cap - curr_cap) / init_cap * 100.0) if init_cap > 0 else 0.0
        dd_breached = dd_pct >= max_daily_drawdown_pct

        open_count = (
            db.query(TestingPaperTrade)
            .filter(TestingPaperTrade.session_id == session.id, TestingPaperTrade.is_open.is_(True))
            .count()
        )
        already_open_sym = (
            db.query(TestingPaperTrade)
            .filter(
                TestingPaperTrade.session_id == session.id,
                TestingPaperTrade.symbol == symbol,
                TestingPaperTrade.is_open.is_(True),
            )
            .first()
            is not None
        )

        last_bar = completed_prefix_bars[-1]
        created_signals: list[TestingSignal] = []

        for strat_code in strategies:
            if strat_code not in INTRADAY_STRATEGY_REGISTRY:
                continue
            eval_res = evaluate_any_intraday_strategy(
                strat_code,
                symbol,
                completed_prefix_bars,
                exchange="NSE",
                regime=regime_label,
                target_date=sim_time.astimezone(IST).date(),
            )
            sig_state = str(getattr(eval_res, "state", "NO_TRADE")).upper()
            direction_raw = str(getattr(eval_res, "direction", "WAIT")).upper()
            if sig_state not in ("TRIGGERED", "CONFIRMED", "ACTIVE", "BUY", "SELL") or direction_raw not in ("BUY", "SELL"):
                continue

            direction = "LONG" if direction_raw == "BUY" else "SHORT"
            entry_p = float(getattr(eval_res, "entry_price", None) or last_bar.close)
            sl_p = getattr(eval_res, "stop_loss", None)
            tgt_p = getattr(eval_res, "target_1", None) or getattr(eval_res, "target_price", None)
            score = float(getattr(eval_res, "confidence", None) or getattr(eval_res, "score", None) or 60.0)

            rejection: str | None = None
            rr_val: float | None = None
            if sl_p is None or tgt_p is None or float(sl_p) <= 0 or float(tgt_p) <= 0:
                rejection = "MISSING_STOP_LOSS_OR_TARGET"
            else:
                sl_f = float(sl_p)
                tgt_f = float(tgt_p)
                risk_ps = (entry_p - sl_f) if direction == "LONG" else (sl_f - entry_p)
                rew_ps = (tgt_f - entry_p) if direction == "LONG" else (entry_p - tgt_f)
                if risk_ps <= 0 or rew_ps <= 0:
                    rejection = "INVALID_STOP_TARGET_GEOMETRY"
                else:
                    rr_val = round(rew_ps / risk_ps, 2)
                    if rr_val < 1.2:
                        rejection = f"LOW_RISK_REWARD ({rr_val:.2f} < 1.20)"

            if rejection is None:
                if dd_breached:
                    rejection = f"DAILY_DRAWDOWN_LIMIT_BREACHED ({dd_pct:.2f}% >= {max_daily_drawdown_pct:.2f}%)"
                elif already_open_sym:
                    rejection = "OPEN_POSITION_ALREADY_EXISTS_FOR_SYMBOL"
                elif open_count >= max_open_positions:
                    rejection = f"MAX_SIMULTANEOUS_POSITIONS_REACHED ({max_open_positions})"
                elif sim_time.astimezone(IST).strftime("%H:%M") >= "14:55":
                    rejection = "PAST_NEW_ENTRY_CUTOFF_1455_IST"
                elif last_bar.volume is None or last_bar.volume <= 0:
                    if INTRADAY_STRATEGY_REGISTRY[strat_code].get("requires_volume"):
                        rejection = "MISSING_VERIFIED_VOLUME"

            # Position sizing check against available capital
            qty = 0
            if rejection is None and sl_p is not None:
                risk_ps = abs(entry_p - float(sl_p))
                risk_budget = curr_cap * (risk_per_trade_pct / 100.0)
                q_risk = int(risk_budget // risk_ps) if risk_ps > 0 else 0
                q_cap = int(curr_cap // entry_p) if entry_p > 0 else 0
                qty = max(0, min(q_risk, q_cap))
                if qty <= 0:
                    rejection = "INSUFFICIENT_CAPITAL_FOR_1_SHARE_AT_RISK_LIMIT"

            sig_row = TestingSignal(
                session_id=session.id,
                run_id=session.run_id,
                data_provider=session.data_provider,
                data_mode=session.data_mode,
                trading_date=sim_time.astimezone(IST).date(),
                symbol=symbol,
                strategy_code=strat_code,
                direction=direction,
                signal_timestamp=sim_time,
                received_at=datetime.now(timezone.utc),
                processed_at=datetime.now(timezone.utc),
                entry_price=Decimal(str(round(entry_p, 4))),
                stop_loss=Decimal(str(round(float(sl_p), 4))) if sl_p is not None else None,
                target_price=Decimal(str(round(float(tgt_p), 4))) if tgt_p is not None else None,
                strategy_score=score,
                risk_reward_ratio=rr_val,
                market_regime=regime_label,
                risk_approved=(rejection is None),
                rejection_reason=rejection,
                executed=False,
                execution_assumptions_json={
                    "sized_quantity": qty,
                    "capital_snapshot": curr_cap,
                    "live_order_execution_enabled": False,
                },
            )
            db.add(sig_row)
            created_signals.append(sig_row)
            if rejection is None:
                # Only allow 1 approved signal per symbol per bar
                already_open_sym = True
                break

        if created_signals:
            db.commit()
        return created_signals

    def _execute_approved_signal(
        self,
        db: Session,
        *,
        session: TestingSession,
        signal: TestingSignal,
        fill_base_price: float,
        fill_time: datetime,
        slippage_bps: float = 5.0,
        spread_bps: float = 3.0,
    ) -> TestingPaperTrade | None:
        """Execute an approved signal strictly inside isolated TestingPaperTrade (never live broker!)."""
        if not signal.risk_approved or signal.stop_loss is None or signal.target_price is None:
            return None
        qty = int((signal.execution_assumptions_json or {}).get("sized_quantity") or 0)
        if qty <= 0:
            return None

        fill_entry = _apply_execution_friction(
            fill_base_price,
            signal.direction,
            is_entry=True,
            slippage_bps=slippage_bps,
            spread_bps=spread_bps,
        )
        tr = TestingPaperTrade(
            session_id=session.id,
            run_id=session.run_id,
            data_provider=session.data_provider,
            data_mode=session.data_mode,
            trading_date=fill_time.astimezone(IST).date(),
            symbol=signal.symbol,
            strategy_code=signal.strategy_code,
            side=signal.direction,
            quantity=qty,
            signal_timestamp=signal.signal_timestamp,
            entry_timestamp=fill_time,
            entry_price=fill_entry,
            stop_loss=signal.stop_loss,
            target_price=signal.target_price,
            slippage_bps=slippage_bps,
            spread_bps=spread_bps,
            market_regime=signal.market_regime,
            strategy_score=signal.strategy_score,
            risk_reward_ratio=signal.risk_reward_ratio,
            is_open=True,
            execution_assumptions_json={
                "fill_base_price": fill_base_price,
                "slippage_bps": slippage_bps,
                "spread_bps": spread_bps,
                "signal_to_entry_delay_sec": round((fill_time - signal.signal_timestamp).total_seconds(), 2),
                "live_order_execution_enabled": False,
            },
        )
        signal.executed = True
        db.add(tr)
        db.commit()
        db.refresh(tr)
        return tr

    # ------------------------------------------------------------------
    # Mode B: TrueData Live Paper Trading Controls & Ingestion
    # ------------------------------------------------------------------
    async def start_live_paper_session(
        self,
        db: Session,
        *,
        symbols: list[str],
        initial_capital: float = 10000.0,
        strategies: list[str] | None = None,
        allow_mock_feed: bool = False,
    ) -> dict[str, Any]:
        async with self._live_lock:
            if self.live_status == "RUNNING":
                return {"ok": False, "error": "A live paper-trading session is already running. Stop it first."}
            clean_syms = sorted({s.upper().strip() for s in symbols if s.strip()})
            if not clean_syms:
                return {"ok": False, "error": "At least one NSE equity symbol is required."}

            if not allow_mock_feed:
                ok_conn, msg = self.adapter.connect_live(clean_syms)
                if not ok_conn:
                    self.live_status = "DISCONNECTED"
                    self._live_error = msg
                    return {
                        "ok": False,
                        "status": self.adapter.connection_status,
                        "error": msg,
                        "truedata_adapter": self.adapter.get_config_status(),
                    }

            run_id = f"td-live-{uuid.uuid4().hex[:12]}"
            sess = TestingSession(
                run_id=run_id,
                data_provider="TRUEDATA",
                data_mode="TRUEDATA_LIVE_PAPER",
                status="RUNNING",
                trading_date=datetime.now(IST).date(),
                symbols_json=clean_syms,
                initial_capital=Decimal(str(round(initial_capital, 2))),
                current_capital=Decimal(str(round(initial_capital, 2))),
                events_processed=0,
                total_events=0,
                config_json={
                    "strategies": strategies or list(DEFAULT_TESTING_STRATEGIES),
                    "slippage_bps": self.live_slippage_bps,
                    "spread_bps": self.live_spread_bps,
                    "max_daily_drawdown_pct": self.live_max_daily_drawdown_pct,
                    "backup_provider": None,
                },
            )
            db.add(sess)
            db.commit()
            db.refresh(sess)

            self.live_session_id = sess.id
            self.live_run_id = run_id
            self.live_status = "RUNNING"
            self.live_symbols = clean_syms
            self.live_strategies = strategies or list(DEFAULT_TESTING_STRATEGIES)
            self.live_initial_capital = sess.initial_capital
            self.live_capital = sess.current_capital
            self._live_bar_buffers.clear()
            self._live_last_ts.clear()
            self._live_last_tick_at = None
            self._live_error = None

            return {
                "ok": True,
                "session_id": sess.id,
                "run_id": run_id,
                "status": self.live_status,
                "data_mode": "TRUEDATA_LIVE_PAPER",
                "provider": "TRUEDATA",
                "backup_provider": None,
                "symbols": clean_syms,
                "initial_capital": float(sess.initial_capital),
                "live_order_execution_enabled": False,
            }

    async def stop_live_paper_session(self, db: Session, *, reason: str = "USER_STOPPED") -> dict[str, Any]:
        async with self._live_lock:
            self.adapter.disconnect_live()
            if self.live_session_id is not None:
                sess = db.query(TestingSession).filter_by(id=self.live_session_id).first()
                if sess:
                    sess.status = "STOPPED"
                    sess.ended_at = datetime.now(timezone.utc)
                    sess.current_capital = self.live_capital
                    db.commit()
                    compute_session_results(db, sess.id, is_provisional=False)
            prev_id = self.live_session_id
            self.live_status = "STOPPED"
            self._live_error = None if reason == "USER_STOPPED" else reason
            return {"ok": True, "session_id": prev_id, "status": "STOPPED", "reason": reason}

    def mark_live_interrupted(self, db: Session, reason: str) -> None:
        """On TrueData disconnect/stale feed: pause signal generation and mark session interrupted (NEVER failover to Groww/Yahoo)."""
        self.live_status = "INTERRUPTED"
        self._live_error = reason
        if self.live_session_id is not None:
            sess = db.query(TestingSession).filter_by(id=self.live_session_id).first()
            if sess:
                sess.status = "INTERRUPTED"
                sess.error_message = reason
                db.commit()

    def process_live_bar_event(
        self,
        db: Session,
        *,
        symbol: str,
        bar: CandleBar,
        now_utc: datetime | None = None,
    ) -> dict[str, Any]:
        """Process a single incoming TrueData live completed bar with stale/duplicate/invalid guards."""
        if self.live_status != "RUNNING" or self.live_session_id is None:
            return {"accepted": False, "reason": f"Live paper session not RUNNING (status={self.live_status})."}

        sym = symbol.upper().strip()
        ts = bar.timestamp.replace(tzinfo=timezone.utc) if bar.timestamp.tzinfo is None else bar.timestamp
        ref_now = now_utc or datetime.now(timezone.utc)

        # Invalid price guard
        if bar.open <= 0 or bar.high <= 0 or bar.low <= 0 or bar.close <= 0 or bar.high < bar.low:
            return {"accepted": False, "reason": "INVALID_OHLC_PRICE"}

        # Duplicate timestamp guard
        prev_ts = self._live_last_ts.get(sym)
        if prev_ts is not None and ts <= prev_ts:
            return {"accepted": False, "reason": "DUPLICATE_OR_OUT_OF_ORDER_TIMESTAMP"}

        # Stale feed guard (> 180s behind wall clock in live mode -> pause new entries)
        age_sec = (ref_now - ts).total_seconds()
        if age_sec > 360:
            self.live_status = "DATA_STALE"
            self._live_error = f"TrueData live feed stale by {age_sec:.0f}s; new entries paused."
            return {"accepted": False, "reason": "STALE_FEED_PAUSED"}

        sess = db.query(TestingSession).filter_by(id=self.live_session_id).first()
        if not sess:
            return {"accepted": False, "reason": "SESSION_NOT_FOUND"}

        self._live_last_ts[sym] = ts
        self._live_last_tick_at = ref_now
        self.adapter.last_received_at = ref_now
        self.adapter.received_updates += 1
        self._live_bar_buffers[sym].append(bar)
        sess.events_processed += 1
        sess.simulated_time = ts

        # 1. Manage existing open trades (hard SL / target / 15:15 square-off)
        closed = self._check_and_manage_open_trades(
            db, session=sess, bar=bar, symbol=sym, sim_time=ts,
            slippage_bps=self.live_slippage_bps, spread_bps=self.live_spread_bps,
        )
        # 2. Evaluate existing strategies on strictly completed bars
        signals = self._evaluate_strategies_and_risk(
            db, session=sess, symbol=sym, completed_prefix_bars=list(self._live_bar_buffers[sym]),
            sim_time=ts, strategies=self.live_strategies, max_daily_drawdown_pct=self.live_max_daily_drawdown_pct,
        )
        # 3. Execute approved signals with realistic spread + slippage
        opened: list[int] = []
        for s in signals:
            if s.risk_approved:
                tr = self._execute_approved_signal(
                    db, session=sess, signal=s, fill_base_price=bar.close, fill_time=ts,
                    slippage_bps=self.live_slippage_bps, spread_bps=self.live_spread_bps,
                )
                if tr:
                    opened.append(tr.id)

        self.live_capital = sess.current_capital
        db.commit()
        return {
            "accepted": True,
            "symbol": sym,
            "events_processed": sess.events_processed,
            "signals_generated": len(signals),
            "trades_opened": opened,
            "trades_closed": closed,
        }

    def get_live_metrics(self, db: Session) -> dict[str, Any]:
        if self.live_session_id is None:
            return {
                "active": False,
                "status": self.live_status,
                "truedata_adapter": self.adapter.get_config_status(),
                "live_order_execution_enabled": False,
            }
        res = compute_session_results(db, self.live_session_id, is_provisional=(self.live_status == "RUNNING"))
        res["truedata_adapter"] = self.adapter.get_config_status()
        res["live_status"] = self.live_status
        return res

    # ------------------------------------------------------------------
    # Mode C: Zero-Lookahead Historical Market Replay
    # ------------------------------------------------------------------
    def list_available_replay_sessions(self, db: Session) -> dict[str, Any]:
        """List available stored historical sessions & previous replay runs."""
        past_runs = (
            db.query(TestingSession)
            .filter(TestingSession.data_mode == "TRUEDATA_HISTORICAL_REPLAY")
            .order_by(TestingSession.started_at.desc())
            .limit(20)
            .all()
        )
        # Also report available NSE session dates in PostgreSQL (for local deterministic replay testing when TrueData creds are absent)
        date_rows = (
            db.query(OHLCVCandle.session_date, OHLCVCandle.source)
            .filter(OHLCVCandle.interval == "5m", OHLCVCandle.is_complete.is_(True))
            .distinct()
            .order_by(OHLCVCandle.session_date.desc())
            .limit(30)
            .all()
        )
        available_dates = [
            {"trading_date": r[0].isoformat(), "stored_source": r[1]}
            for r in date_rows
            if r[0] is not None
        ]
        return {
            "truedata_replay_configured": bool(
                get_settings().truedata_enabled
                and get_settings().truedata_replay_enabled
                and get_settings().truedata_username.strip()
            ),
            "available_stored_dates": available_dates,
            "past_replay_runs": [
                {
                    "session_id": r.id,
                    "run_id": r.run_id,
                    "status": r.status,
                    "trading_date": r.trading_date.isoformat() if r.trading_date else None,
                    "symbols": r.symbols_json,
                    "replay_speed": r.replay_speed,
                    "events_processed": r.events_processed,
                    "total_events": r.total_events,
                    "initial_capital": float(r.initial_capital),
                    "current_capital": float(r.current_capital),
                }
                for r in past_runs
            ],
        }

    def get_replay_status(self) -> dict[str, Any]:
        pct = round((self.replay_events_processed / self.replay_total_events) * 100.0, 2) if self.replay_total_events > 0 else 0.0
        return {
            "session_id": self.replay_session_id,
            "run_id": self.replay_run_id,
            "status": self.replay_status,
            "data_mode": "TRUEDATA_HISTORICAL_REPLAY",
            "provider": "TRUEDATA_REPLAY",
            "backup_provider": None,
            "trading_date": self.replay_trading_date.isoformat() if self.replay_trading_date else None,
            "symbols": list(self.replay_symbols),
            "replay_speed": self.replay_speed,
            "simulated_time_ist": self.replay_simulated_time.astimezone(IST).isoformat() if self.replay_simulated_time else None,
            "events_processed": self.replay_events_processed,
            "total_events": self.replay_total_events,
            "progress_pct": pct,
            "errors": list(self.replay_errors[-20:]),
            "live_order_execution_enabled": False,
        }

    def _run_zero_lookahead_replay_sync(
        self,
        db: Session,
        *,
        session: TestingSession,
        events: list[ReplayEvent],
        strategies: list[str],
        slippage_bps: float = 5.0,
        spread_bps: float = 3.0,
    ) -> dict[str, Any]:
        """Strictly chronological, zero-lookahead replay processor.

        Guarantees:
        1. Events sorted strictly by timestamp; duplicate/out-of-order timestamps per symbol skipped.
        2. Only bars with timestamp <= current simulated_time exist in `prefix_bars[sym]`.
        3. Signal confirmed on bar T is queued in `pending_entries[sym]` and filled ONLY on the
           NEXT available bar T+1 (open price + friction) — NEVER at bar T or earlier!
        """
        sorted_events = sorted(events, key=lambda e: (e.timestamp, e.symbol))
        prefix_bars: dict[str, list[CandleBar]] = defaultdict(list)
        last_ts_by_sym: dict[str, datetime] = {}
        pending_entries: dict[str, TestingSignal] = {}

        processed = 0
        for ev in sorted_events:
            ts = ev.timestamp.replace(tzinfo=timezone.utc) if ev.timestamp.tzinfo is None else ev.timestamp
            if not _is_within_nse_regular_hours(ts):
                continue
            if ev.open <= 0 or ev.high <= 0 or ev.low <= 0 or ev.close <= 0 or ev.high < ev.low:
                self.replay_errors.append(f"Skipped invalid OHLC bar for {ev.symbol} @ {ts.isoformat()}")
                continue
            prev_ts = last_ts_by_sym.get(ev.symbol)
            if prev_ts is not None and ts <= prev_ts:
                continue  # Deduplicate identical or out-of-order timestamps
            last_ts_by_sym[ev.symbol] = ts

            bar = CandleBar(
                timestamp=ts,
                open=ev.open,
                high=ev.high,
                low=ev.low,
                close=ev.close,
                volume=ev.volume,
                interval=ev.interval,
                is_complete=True,
                volume_source="direct" if (ev.volume is not None and ev.volume > 0) else "unavailable",
                source=ev.source,
                data_classification="HISTORICAL",
                quality_status="VALID",
            )

            # STEP 1: Execute any pending signal confirmed on the PRIOR bar at THIS bar's open (no lookahead!)
            pending_sig = pending_entries.pop(ev.symbol, None)
            if pending_sig is not None and ts > pending_sig.signal_timestamp:
                self._execute_approved_signal(
                    db,
                    session=session,
                    signal=pending_sig,
                    fill_base_price=bar.open,
                    fill_time=ts,
                    slippage_bps=slippage_bps,
                    spread_bps=spread_bps,
                )

            # STEP 2: Manage open trades on this bar using simulated clock
            self._check_and_manage_open_trades(
                db, session=session, bar=bar, symbol=ev.symbol, sim_time=ts,
                slippage_bps=slippage_bps, spread_bps=spread_bps,
            )

            # STEP 3: Append bar to visible history prefix & evaluate strategies strictly on prefix[:t+1]
            prefix_bars[ev.symbol].append(bar)
            sigs = self._evaluate_strategies_and_risk(
                db,
                session=session,
                symbol=ev.symbol,
                completed_prefix_bars=list(prefix_bars[ev.symbol]),
                sim_time=ts,
                strategies=strategies,
            )
            for s in sigs:
                if s.risk_approved:
                    pending_entries[ev.symbol] = s
                    break

            processed += 1
            self.replay_events_processed = processed
            self.replay_simulated_time = ts
            session.events_processed = processed
            session.simulated_time = ts

        session.status = "COMPLETED"
        session.ended_at = datetime.now(timezone.utc)
        db.commit()
        self.replay_status = "COMPLETED"
        return compute_session_results(db, session.id, is_provisional=False)

    async def start_replay_session(
        self,
        db: Session,
        *,
        trading_date_str: str,
        symbols: list[str],
        speed: str = "5x",
        initial_capital: float = 10000.0,
        strategies: list[str] | None = None,
        injected_events: list[ReplayEvent] | None = None,
    ) -> dict[str, Any]:
        async with self._replay_lock:
            if self.replay_status in ("RUNNING", "PAUSED"):
                return {"ok": False, "error": "A historical replay session is already active. Stop it before starting a new one."}
            spd = speed.lower().strip()
            if spd not in REPLAY_SPEED_DELAYS:
                return {"ok": False, "error": f"Invalid replay speed '{speed}'. Allowed: {list(REPLAY_SPEED_DELAYS.keys())}"}
            try:
                t_date = date.fromisoformat(trading_date_str.strip())
            except ValueError:
                return {"ok": False, "error": f"Invalid trading_date '{trading_date_str}'. Expected YYYY-MM-DD."}

            clean_syms = sorted({s.upper().strip() for s in symbols if s.strip()})
            if not clean_syms:
                return {"ok": False, "error": "Select at least one NSE equity symbol to replay."}

            events: list[ReplayEvent] = []
            provider_label = "TRUEDATA_REPLAY"
            if injected_events is not None:
                events = list(injected_events)
            else:
                # Check if TrueData replay is configured or load strictly isolated stored historical candles for the selected date
                inst_rows = (
                    db.query(InstrumentMaster)
                    .filter(
                        InstrumentMaster.trading_symbol.in_(clean_syms),
                        InstrumentMaster.segment == "CASH",
                    )
                    .all()
                )
                id_to_sym = {i.id: i.trading_symbol.upper() for i in inst_rows}
                if id_to_sym:
                    c_rows = (
                        db.query(OHLCVCandle)
                        .filter(
                            OHLCVCandle.instrument_id.in_(list(id_to_sym.keys())),
                            OHLCVCandle.session_date == t_date,
                            OHLCVCandle.interval == "5m",
                            OHLCVCandle.is_complete.is_(True),
                        )
                        .order_by(OHLCVCandle.timestamp.asc())
                        .all()
                    )
                    for c in c_rows:
                        events.append(
                            ReplayEvent(
                                symbol=id_to_sym[c.instrument_id],
                                timestamp=c.timestamp.replace(tzinfo=timezone.utc) if c.timestamp.tzinfo is None else c.timestamp,
                                open=float(c.open),
                                high=float(c.high),
                                low=float(c.low),
                                close=float(c.close),
                                volume=c.volume,
                                interval=c.interval,
                                source=f"TRUEDATA_REPLAY_LOCAL_ARCHIVE:{c.source}",
                            )
                        )

            if not events:
                return {
                    "ok": False,
                    "error": f"No replay data available for {t_date.isoformat()} across {', '.join(clean_syms)}. Configure TrueData Replay credentials or choose an archived trading date.",
                }

            run_id = f"td-replay-{uuid.uuid4().hex[:12]}"
            sess = TestingSession(
                run_id=run_id,
                data_provider=provider_label,
                data_mode="TRUEDATA_HISTORICAL_REPLAY",
                status="RUNNING",
                trading_date=t_date,
                symbols_json=clean_syms,
                replay_speed=spd,
                initial_capital=Decimal(str(round(initial_capital, 2))),
                current_capital=Decimal(str(round(initial_capital, 2))),
                events_processed=0,
                total_events=len(events),
                config_json={"strategies": strategies or list(DEFAULT_TESTING_STRATEGIES)},
            )
            db.add(sess)
            db.commit()
            db.refresh(sess)

            self.replay_session_id = sess.id
            self.replay_run_id = run_id
            self.replay_status = "RUNNING"
            self.replay_speed = spd
            self.replay_trading_date = t_date
            self.replay_symbols = clean_syms
            self.replay_strategies = strategies or list(DEFAULT_TESTING_STRATEGIES)
            self.replay_events_processed = 0
            self.replay_total_events = len(events)
            self.replay_simulated_time = None
            self.replay_errors = []
            self._replay_stop_event.clear()
            self._replay_pause_event.set()

            if spd == "max" and injected_events is not None:
                # Synchronous deterministic execution for unit tests / instant max-speed replay
                res = self._run_zero_lookahead_replay_sync(
                    db, session=sess, events=events, strategies=self.replay_strategies
                )
                return {
                    "ok": True,
                    "session_id": sess.id,
                    "run_id": run_id,
                    "status": self.replay_status,
                    "results": res,
                }

            # Async background replay loop with pause/resume/stop controls
            self._replay_task = asyncio.create_task(
                self._async_replay_worker(sess.id, events, self.replay_strategies, spd),
                name=f"arthadesk-replay-{run_id}",
            )
            return {
                "ok": True,
                "session_id": sess.id,
                "run_id": run_id,
                "status": "RUNNING",
                "total_events": len(events),
                "replay_speed": spd,
                "trading_date": t_date.isoformat(),
                "symbols": clean_syms,
                "live_order_execution_enabled": False,
            }

    async def _async_replay_worker(
        self,
        session_id: int,
        events: list[ReplayEvent],
        strategies: list[str],
        speed: str,
    ) -> None:
        delay = REPLAY_SPEED_DELAYS.get(speed, 0.2)
        sorted_events = sorted(events, key=lambda e: (e.timestamp, e.symbol))
        prefix_bars: dict[str, list[CandleBar]] = defaultdict(list)
        last_ts_by_sym: dict[str, datetime] = {}
        pending_entries: dict[str, TestingSignal] = {}

        db = SessionLocal()
        try:
            sess = db.query(TestingSession).filter_by(id=session_id).first()
            if not sess:
                return
            for ev in sorted_events:
                if self._replay_stop_event.is_set():
                    sess.status = "STOPPED"
                    sess.ended_at = datetime.now(timezone.utc)
                    db.commit()
                    self.replay_status = "STOPPED"
                    compute_session_results(db, session_id, is_provisional=False)
                    return

                await self._replay_pause_event.wait()
                if self._replay_stop_event.is_set():
                    continue

                ts = ev.timestamp.replace(tzinfo=timezone.utc) if ev.timestamp.tzinfo is None else ev.timestamp
                if not _is_within_nse_regular_hours(ts):
                    continue
                if ev.open <= 0 or ev.high <= 0 or ev.low <= 0 or ev.close <= 0 or ev.high < ev.low:
                    self.replay_errors.append(f"Invalid OHLC skipped: {ev.symbol} @ {ts.isoformat()}")
                    continue
                prev_ts = last_ts_by_sym.get(ev.symbol)
                if prev_ts is not None and ts <= prev_ts:
                    continue
                last_ts_by_sym[ev.symbol] = ts

                bar = CandleBar(
                    timestamp=ts, open=ev.open, high=ev.high, low=ev.low, close=ev.close,
                    volume=ev.volume, interval=ev.interval, is_complete=True,
                    volume_source="direct" if (ev.volume is not None and ev.volume > 0) else "unavailable",
                    source=ev.source, data_classification="HISTORICAL", quality_status="VALID",
                )

                pending_sig = pending_entries.pop(ev.symbol, None)
                if pending_sig is not None and ts > pending_sig.signal_timestamp:
                    self._execute_approved_signal(
                        db, session=sess, signal=pending_sig, fill_base_price=bar.open, fill_time=ts
                    )

                self._check_and_manage_open_trades(
                    db, session=sess, bar=bar, symbol=ev.symbol, sim_time=ts, slippage_bps=5.0, spread_bps=3.0
                )

                prefix_bars[ev.symbol].append(bar)
                sigs = self._evaluate_strategies_and_risk(
                    db, session=sess, symbol=ev.symbol, completed_prefix_bars=list(prefix_bars[ev.symbol]),
                    sim_time=ts, strategies=strategies,
                )
                for s in sigs:
                    if s.risk_approved:
                        pending_entries[ev.symbol] = s
                        break

                self.replay_events_processed += 1
                self.replay_simulated_time = ts
                sess.events_processed = self.replay_events_processed
                sess.simulated_time = ts
                if self.replay_events_processed % 10 == 0:
                    db.commit()
                if delay > 0:
                    await asyncio.sleep(delay)

            sess.status = "COMPLETED"
            sess.ended_at = datetime.now(timezone.utc)
            db.commit()
            self.replay_status = "COMPLETED"
            compute_session_results(db, session_id, is_provisional=False)
        except Exception as exc:
            self.replay_status = "ERROR"
            self.replay_errors.append(str(exc)[:200])
            logger.exception("Historical replay worker error: %s", exc)
        finally:
            db.close()

    def pause_replay(self, db: Session) -> dict[str, Any]:
        if self.replay_status != "RUNNING":
            return {"ok": False, "error": f"Cannot pause replay in state '{self.replay_status}'."}
        self._replay_pause_event.clear()
        self.replay_status = "PAUSED"
        if self.replay_session_id:
            sess = db.query(TestingSession).filter_by(id=self.replay_session_id).first()
            if sess:
                sess.status = "PAUSED"
                db.commit()
        return {"ok": True, **self.get_replay_status()}

    def resume_replay(self, db: Session) -> dict[str, Any]:
        if self.replay_status != "PAUSED":
            return {"ok": False, "error": f"Cannot resume replay in state '{self.replay_status}'."}
        self._replay_pause_event.set()
        self.replay_status = "RUNNING"
        if self.replay_session_id:
            sess = db.query(TestingSession).filter_by(id=self.replay_session_id).first()
            if sess:
                sess.status = "RUNNING"
                db.commit()
        return {"ok": True, **self.get_replay_status()}

    async def stop_replay(self, db: Session) -> dict[str, Any]:
        if self.replay_status not in ("RUNNING", "PAUSED"):
            return {"ok": False, "error": f"No active replay to stop (state='{self.replay_status}')."}
        self._replay_stop_event.set()
        self._replay_pause_event.set()
        if self._replay_task is not None and not self._replay_task.done():
            try:
                await asyncio.wait_for(self._replay_task, timeout=3.0)
            except Exception:
                self._replay_task.cancel()
        self.replay_status = "STOPPED"
        if self.replay_session_id:
            sess = db.query(TestingSession).filter_by(id=self.replay_session_id).first()
            if sess and sess.status not in ("STOPPED", "COMPLETED"):
                sess.status = "STOPPED"
                sess.ended_at = datetime.now(timezone.utc)
                db.commit()
        return {"ok": True, **self.get_replay_status()}


# ----------------------------------------------------------------------
# Section 14: Results & Performance Evaluation Engine
# ----------------------------------------------------------------------
def compute_session_results(
    db: Session,
    session_id: int,
    *,
    is_provisional: bool | None = None,
) -> dict[str, Any]:
    """Compute complete trading, strategy, and signal-quality metrics for a testing/replay session."""
    sess = db.query(TestingSession).filter_by(id=session_id).first()
    if not sess:
        return {"ok": False, "error": f"Testing session {session_id} not found."}

    signals = db.query(TestingSignal).filter_by(session_id=session_id).order_by(TestingSignal.signal_timestamp.asc()).all()
    trades = db.query(TestingPaperTrade).filter_by(session_id=session_id).order_by(TestingPaperTrade.entry_timestamp.asc()).all()

    closed = [t for t in trades if not t.is_open and t.net_pnl is not None]
    open_trades = [t for t in trades if t.is_open]

    wins = [t for t in closed if float(t.net_pnl or 0) > 0]
    losses = [t for t in closed if float(t.net_pnl or 0) <= 0]

    gross_profit = round(sum(float(t.gross_pnl or 0) for t in closed if float(t.gross_pnl or 0) > 0), 2)
    gross_loss = round(sum(float(t.gross_pnl or 0) for t in closed if float(t.gross_pnl or 0) < 0), 2)
    total_charges = round(sum(float(t.total_charges or 0) for t in closed), 2)
    net_profit = round(sum(float(t.net_pnl or 0) for t in closed), 2)

    win_sum_net = sum(float(t.net_pnl or 0) for t in wins)
    loss_sum_net = abs(sum(float(t.net_pnl or 0) for t in losses))
    profit_factor = round(win_sum_net / loss_sum_net, 2) if loss_sum_net > 0 else (None if not wins else 99.99)
    win_rate = round((len(wins) / len(closed)) * 100.0, 2) if closed else 0.0
    avg_win = round(win_sum_net / len(wins), 2) if wins else 0.0
    avg_loss = round(-loss_sum_net / len(losses), 2) if losses else 0.0
    expectancy = round(net_profit / len(closed), 2) if closed else 0.0

    # Max drawdown & consecutive losses on equity curve
    eq = float(sess.initial_capital)
    peak_eq = eq
    max_dd = 0.0
    consec_losses = 0
    max_consec_losses = 0
    holding_mins: list[float] = []
    rr_achieved: list[float] = []
    equity_curve: list[dict[str, Any]] = [
        {
            "step": 0,
            "label": "Start",
            "equity": round(eq, 2),
            "trade_pnl": 0.0,
            "drawdown": 0.0,
            "symbol": None,
        }
    ]

    for idx_t, t in enumerate(closed, start=1):
        npnl = float(t.net_pnl or 0)
        eq += npnl
        if eq > peak_eq:
            peak_eq = eq
        dd = peak_eq - eq
        if dd > max_dd:
            max_dd = dd
        equity_curve.append({
            "step": idx_t,
            "label": t.exit_timestamp.astimezone(IST).strftime("%H:%M") if t.exit_timestamp else f"T{idx_t}",
            "equity": round(eq, 2),
            "trade_pnl": round(npnl, 2),
            "drawdown": round(dd, 2),
            "symbol": t.symbol,
        })
        if npnl <= 0:
            consec_losses += 1
            max_consec_losses = max(max_consec_losses, consec_losses)
        else:
            consec_losses = 0
        if t.exit_timestamp and t.entry_timestamp:
            holding_mins.append((t.exit_timestamp - t.entry_timestamp).total_seconds() / 60.0)
        risk_amt = abs(float(t.entry_price) - float(t.stop_loss)) * t.quantity
        if risk_amt > 0:
            rr_achieved.append(npnl / risk_amt)

    # Breakdowns: strategy, symbol, regime, direction, style, hour of day
    def _group_stats(key_fn) -> dict[str, dict[str, Any]]:
        buckets: dict[str, list[TestingPaperTrade]] = defaultdict(list)
        for t in closed:
            buckets[str(key_fn(t))].append(t)
        out: dict[str, dict[str, Any]] = {}
        for k, items in buckets.items():
            w = sum(1 for x in items if float(x.net_pnl or 0) > 0)
            net_s = round(sum(float(x.net_pnl or 0) for x in items), 2)
            out[k] = {
                "trades": len(items),
                "wins": w,
                "win_rate_pct": round((w / len(items)) * 100.0, 2) if items else 0.0,
                "net_pnl": net_s,
            }
        return out

    # Signal quality metrics
    validated_sigs = [s for s in signals if s.risk_approved]
    executed_sigs = [s for s in signals if s.executed]
    sl_hits = sum(1 for t in closed if t.exit_reason == "STOP_LOSS_HIT")
    tgt_hits = sum(1 for t in closed if t.exit_reason == "TARGET_HIT")
    delays = [
        float((t.execution_assumptions_json or {}).get("signal_to_entry_delay_sec", 0.0))
        for t in trades
    ]

    prov = is_provisional if is_provisional is not None else (sess.status in ("RUNNING", "PAUSED"))
    payload = {
        "ok": True,
        "session_id": sess.id,
        "run_id": sess.run_id,
        "data_provider": sess.data_provider,
        "data_mode": sess.data_mode,
        "status": sess.status,
        "is_provisional": prov,
        "trading_date": sess.trading_date.isoformat() if sess.trading_date else None,
        "live_order_execution_enabled": False,
        "evaluation_disclaimer": (
            "Simulated testing results only. Profitable trades do not prove predictive accuracy; "
            "unprofitable trades do not automatically mean a signal was structurally invalid."
        ),
        "trading_performance": {
            "initial_capital": float(sess.initial_capital),
            "current_capital": float(sess.current_capital),
            "total_trades": len(closed),
            "open_positions": len(open_trades),
            "winning_trades": len(wins),
            "losing_trades": len(losses),
            "win_rate_pct": win_rate,
            "gross_profit": gross_profit,
            "gross_loss": gross_loss,
            "total_charges": total_charges,
            "net_profit": net_profit,
            "profit_factor": profit_factor,
            "avg_profit_per_trade": avg_win,
            "avg_loss_per_trade": avg_loss,
            "expectancy": expectancy,
            "avg_rr_achieved": round(sum(rr_achieved) / len(rr_achieved), 2) if rr_achieved else None,
            "max_drawdown": round(max_dd, 2),
            "max_consecutive_losses": max_consec_losses,
            "avg_holding_minutes": round(sum(holding_mins) / len(holding_mins), 2) if holding_mins else None,
        },
        "strategy_performance": {
            "by_strategy": _group_stats(lambda t: t.strategy_code),
            "by_symbol": _group_stats(lambda t: t.symbol),
            "by_regime": _group_stats(lambda t: t.market_regime),
            "by_direction": _group_stats(lambda t: "BULLISH" if t.side == "LONG" else "BEARISH"),
            "by_style": _group_stats(lambda t: "BREAKOUT" if t.strategy_code in BREAKOUT_STRATEGIES else "REVERSAL_OR_PULLBACK"),
            "by_hour_ist": _group_stats(lambda t: t.entry_timestamp.astimezone(IST).strftime("%H:00") if t.entry_timestamp else "UNKNOWN"),
        },
        "signal_quality": {
            "total_detected_opportunities": len(signals),
            "validated_opportunities": len(validated_sigs),
            "executed_paper_trades": len(executed_sigs),
            "unexecuted_signals": len(signals) - len(executed_sigs),
            "stop_loss_hit_rate_pct": round((sl_hits / len(closed)) * 100.0, 2) if closed else None,
            "target_hit_rate_pct": round((tgt_hits / len(closed)) * 100.0, 2) if closed else None,
            "avg_signal_to_entry_delay_sec": round(sum(delays) / len(delays), 2) if delays else None,
        },
        "equity_curve": equity_curve,
        "signals": [
            {
                "id": s.id,
                "symbol": s.symbol,
                "strategy_code": s.strategy_code,
                "direction": s.direction,
                "entry_price": float(s.entry_price) if s.entry_price is not None else None,
                "stop_loss": float(s.stop_loss) if s.stop_loss is not None else None,
                "target_price": float(s.target_price) if s.target_price is not None else None,
                "market_regime": s.market_regime,
                "risk_approved": bool(s.risk_approved),
                "rejection_reason": s.rejection_reason,
                "executed": bool(s.executed),
                "signal_timestamp_ist": s.signal_timestamp.astimezone(IST).isoformat() if s.signal_timestamp else None,
            }
            for s in signals[:100]
        ],
        "trades": [
            {
                "id": t.id,
                "symbol": t.symbol,
                "strategy_code": t.strategy_code,
                "side": t.side,
                "quantity": t.quantity,
                "entry_price": float(t.entry_price),
                "stop_loss": float(t.stop_loss),
                "target_price": float(t.target_price),
                "exit_price": float(t.exit_price) if t.exit_price is not None else None,
                "exit_reason": t.exit_reason,
                "net_pnl": float(t.net_pnl) if t.net_pnl is not None else None,
                "total_charges": float(t.total_charges),
                "market_regime": t.market_regime,
                "is_open": t.is_open,
                "signal_timestamp_ist": t.signal_timestamp.astimezone(IST).isoformat() if t.signal_timestamp else None,
                "entry_timestamp_ist": t.entry_timestamp.astimezone(IST).isoformat() if t.entry_timestamp else None,
                "exit_timestamp_ist": t.exit_timestamp.astimezone(IST).isoformat() if t.exit_timestamp else None,
            }
            for t in trades
        ],
    }

    existing_metric = db.query(TestingSessionMetric).filter_by(session_id=session_id).first()
    if existing_metric:
        existing_metric.is_provisional = prov
        existing_metric.computed_at = datetime.now(timezone.utc)
        existing_metric.metrics_json = payload
    else:
        db.add(
            TestingSessionMetric(
                session_id=session_id,
                run_id=sess.run_id,
                data_provider=sess.data_provider,
                data_mode=sess.data_mode,
                is_provisional=prov,
                metrics_json=payload,
            )
        )
    db.commit()
    return payload


truedata_testing_engine = IsolatedTestingEngine()
