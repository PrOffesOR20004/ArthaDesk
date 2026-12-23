"""Authoritative PostgreSQL 17 SQLAlchemy 2.0 schema (Spec §51).

Strictly separates:
1. Actual Groww broker holdings/positions & manual actual trade records
2. Independent paper-trading accounts, orders, positions, and trades
3. Historical backtest configurations & immutable backtest results
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UserSetting(Base):
    """Single-user settings, personal risk parameters, and Indian statutory cost assumptions."""

    __tablename__ = "user_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, default="trader")
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    theme: Mapped[str] = mapped_column(String(16), nullable=False, default="dark")

    # Personal trading capital & risk limits — UNCONFIGURED (None) until user enters (Spec §30)
    total_trading_capital: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    available_capital: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    max_risk_per_trade_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    max_risk_per_trade_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_daily_loss: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    max_trades_per_day: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_simultaneous_positions: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_capital_exposure_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_sector_exposure_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    min_net_rr_ratio: Mapped[float] = mapped_column(Float, nullable=False, default=2.0)
    max_consecutive_losses: Mapped[int | None] = mapped_column(Integer, nullable=True)
    loss_cooldown_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    min_liquidity_traded_value: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=Decimal("10000000.00")
    )
    max_spread_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.25)
    intraday_squareoff_time_ist: Mapped[str] = mapped_column(String(8), nullable=False, default="15:15")

    # Verified Groww / NSE statutory cost schedule (JSON configurable with effective date)
    cost_config: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )







class InstrumentMaster(Base):
    """Official Groww instrument master mapping (NSE cash primary, BSE where verified)."""

    __tablename__ = "instrument_master"
    __table_args__ = (
        UniqueConstraint("exchange", "segment", "trading_symbol", name="uq_instrument_symbol"),
        Index("ix_instrument_groww_symbol", "groww_symbol"),
        Index("ix_instrument_sector_universe", "sector", "universe_stage"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    exchange: Mapped[str] = mapped_column(String(16), nullable=False)  # NSE / BSE
    segment: Mapped[str] = mapped_column(String(16), nullable=False, default="CASH")
    trading_symbol: Mapped[str] = mapped_column(String(64), nullable=False)
    groww_symbol: Mapped[str] = mapped_column(String(96), nullable=False)
    exchange_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    isin: Mapped[str | None] = mapped_column(String(32), nullable=True)
    company_name: Mapped[str] = mapped_column(String(255), nullable=False)
    instrument_type: Mapped[str] = mapped_column(String(32), nullable=False, default="EQ")
    tick_size: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False, default=Decimal("0.05"))
    lot_size: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    sector: Mapped[str | None] = mapped_column(String(64), nullable=True)
    universe_stage: Mapped[int] = mapped_column(Integer, nullable=False, default=5)  # 1=NIFTY50..5=ALL
    is_index: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_halted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    upper_circuit: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    lower_circuit: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    source: Mapped[str] = mapped_column(String(64), nullable=False, default="groww_instrument_csv")
    source_updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class MarketObservation(Base):
    """Latest and logged market quote observations with mandatory provenance & quality status."""

    __tablename__ = "market_observations"
    __table_args__ = (
        Index("ix_obs_instrument_ts", "instrument_id", "provider_timestamp"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instrument_master.id"), nullable=False)
    source: Mapped[str] = mapped_column(String(64), nullable=False)  # groww_rest_quote / groww_ws_ltp
    data_classification: Mapped[str] = mapped_column(String(24), nullable=False)  # LIVE/DELAYED/HISTORICAL/SIMULATED
    quality_status: Mapped[str] = mapped_column(String(24), nullable=False)  # VALID/STALE/INCOMPLETE/INVALID
    ltp: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    open_price: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    high_price: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    low_price: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    prev_close: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    average_price: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    change_abs: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    change_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    volume: Mapped[int | None] = mapped_column(Integer, nullable=True)
    traded_value: Mapped[Decimal | None] = mapped_column(Numeric(20, 2), nullable=True)
    bid_price: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    ask_price: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    bid_qty: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ask_qty: Mapped[int | None] = mapped_column(Integer, nullable=True)
    provider_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class OHLCVCandle(Base):
    """Genuine OHLCV candles stored with session alignment, volume provenance, and completion state."""

    __tablename__ = "ohlcv_candles"
    __table_args__ = (
        UniqueConstraint("instrument_id", "interval", "timestamp", "source", name="uq_candle_key"),
        Index("ix_candle_lookup", "instrument_id", "interval", "session_date", "timestamp"),
        CheckConstraint("high >= low", name="ck_candle_high_ge_low"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instrument_master.id"), nullable=False)
    interval: Mapped[str] = mapped_column(String(16), nullable=False)  # 1m, 5m, 15m, 60m, 1d
    session_date: Mapped[date] = mapped_column(Date, nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    open: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    high: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    low: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    close: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    volume: Mapped[int | None] = mapped_column(Integer, nullable=True)
    volume_source: Mapped[str] = mapped_column(String(32), nullable=False, default="direct")  # direct/aggregated/unavailable
    is_complete: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    data_classification: Mapped[str] = mapped_column(String(24), nullable=False, default="HISTORICAL")
    quality_status: Mapped[str] = mapped_column(String(24), nullable=False, default="VALID")
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class MarketIndexSnapshot(Base):
    __tablename__ = "market_index_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    exchange: Mapped[str] = mapped_column(String(16), nullable=False, default="NSE")
    value: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    open_value: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    high_value: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    low_value: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    prev_close: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    change_abs: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    change_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    data_classification: Mapped[str] = mapped_column(String(24), nullable=False)
    provider_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class MarketBreadthSnapshot(Base):
    __tablename__ = "market_breadth_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    universe_name: Mapped[str] = mapped_column(String(64), nullable=False)
    universe_total: Mapped[int] = mapped_column(Integer, nullable=False)
    covered_count: Mapped[int] = mapped_column(Integer, nullable=False)
    advancing: Mapped[int] = mapped_column(Integer, nullable=False)
    declining: Mapped[int] = mapped_column(Integer, nullable=False)
    unchanged: Mapped[int] = mapped_column(Integer, nullable=False)
    ad_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    above_vwap_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    below_vwap_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    new_intraday_highs: Mapped[int | None] = mapped_column(Integer, nullable=True)
    new_intraday_lows: Mapped[int | None] = mapped_column(Integer, nullable=True)
    data_classification: Mapped[str] = mapped_column(String(24), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class SectorSnapshot(Base):
    __tablename__ = "sector_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sector_name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    constituents_total: Mapped[int] = mapped_column(Integer, nullable=False)
    constituents_covered: Mapped[int] = mapped_column(Integer, nullable=False)
    avg_change_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    relative_strength_vs_nifty: Mapped[float | None] = mapped_column(Float, nullable=True)
    advancing: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    declining: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    avg_relative_volume: Mapped[float | None] = mapped_column(Float, nullable=True)
    momentum_state: Mapped[str] = mapped_column(String(32), nullable=False, default="UNAVAILABLE")
    constituent_source_date: Mapped[str] = mapped_column(String(32), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class Watchlist(Base):
    __tablename__ = "watchlists"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="custom")
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_pinned: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    items: Mapped[list["WatchlistStock"]] = relationship(
        back_populates="watchlist", cascade="all, delete-orphan"
    )


class WatchlistStock(Base):
    __tablename__ = "watchlist_stocks"
    __table_args__ = (UniqueConstraint("watchlist_id", "trading_symbol", name="uq_watchlist_stock"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    watchlist_id: Mapped[int] = mapped_column(ForeignKey("watchlists.id"), nullable=False)
    trading_symbol: Mapped[str] = mapped_column(String(64), nullable=False)
    exchange: Mapped[str] = mapped_column(String(16), nullable=False, default="NSE")
    sector: Mapped[str | None] = mapped_column(String(64), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    pinned: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    watchlist: Mapped["Watchlist"] = relationship(back_populates="items")


class StrategyDefinition(Base):
    __tablename__ = "strategy_definitions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    stage: Mapped[str] = mapped_column(String(32), nullable=False, default="initial_5")
    horizon: Mapped[str] = mapped_column(String(32), nullable=False, default="intraday")
    timeframe: Mapped[str] = mapped_column(String(16), nullable=False, default="5m")
    description: Mapped[str] = mapped_column(Text, nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class StrategyVersion(Base):
    __tablename__ = "strategy_versions"
    __table_args__ = (UniqueConstraint("strategy_id", "version", name="uq_strategy_version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    strategy_id: Mapped[int] = mapped_column(ForeignKey("strategy_definitions.id"), nullable=False)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    default_params: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class StrategyConfiguration(Base):
    __tablename__ = "strategy_configurations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    strategy_version_id: Mapped[int] = mapped_column(ForeignKey("strategy_versions.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    params: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    scoring_weights: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    is_experimental: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )





class MarketRegimeSnapshot(Base):
    __tablename__ = "market_regime_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    scope: Mapped[str] = mapped_column(String(64), nullable=False, default="NIFTY50")
    regime: Mapped[str] = mapped_column(String(32), nullable=False)
    confidence_note: Mapped[str] = mapped_column(String(255), nullable=False)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    prioritised_strategies: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    data_classification: Mapped[str] = mapped_column(String(24), nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class IndividualTradingSignal(Base):
    __tablename__ = "individual_trading_signals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trading_symbol: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    exchange: Mapped[str] = mapped_column(String(16), nullable=False, default="NSE")
    strategy_code: Mapped[str] = mapped_column(String(64), nullable=False)
    strategy_version: Mapped[str] = mapped_column(String(32), nullable=False)
    direction: Mapped[str] = mapped_column(String(16), nullable=False)  # BUY / SELL / NEUTRAL
    state: Mapped[str] = mapped_column(String(32), nullable=False)  # WATCH/DEVELOPING/PENDING/POTENTIAL BUY/etc.
    timeframe: Mapped[str] = mapped_column(String(16), nullable=False)
    entry_reference: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    stop_loss: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    target_1: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    target_2: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    regime: Mapped[str] = mapped_column(String(32), nullable=False)
    confirmations: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    invalidation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    data_source: Mapped[str] = mapped_column(String(64), nullable=False)
    data_classification: Mapped[str] = mapped_column(String(24), nullable=False)
    signal_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class CombinedSignal(Base):
    __tablename__ = "combined_signals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trading_symbol: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    exchange: Mapped[str] = mapped_column(String(16), nullable=False, default="NSE")
    direction: Mapped[str] = mapped_column(String(16), nullable=False)
    net_score: Mapped[float | None] = mapped_column(Float, nullable=True)  # -100 to +100 or None if incomplete
    bullish_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    bearish_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    score_status: Mapped[str] = mapped_column(String(32), nullable=False)  # EXPERIMENTAL_COMPLETE / INCOMPLETE
    weights_version: Mapped[str] = mapped_column(String(32), nullable=False, default="v1_experimental")
    component_breakdown: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    conflicts: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    risk_approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    risk_veto_reasons: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class TradePlan(Base):
    __tablename__ = "trade_plans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trading_symbol: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    exchange: Mapped[str] = mapped_column(String(16), nullable=False, default="NSE")
    horizon: Mapped[str] = mapped_column(String(32), nullable=False, default="intraday")
    strategy_code: Mapped[str] = mapped_column(String(64), nullable=False)
    direction: Mapped[str] = mapped_column(String(16), nullable=False)
    entry_price: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    stop_loss: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    stop_method: Mapped[str] = mapped_column(String(64), nullable=False)
    target_1: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    target_2: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    capital_allocation: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("0"))
    max_planned_loss: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("0"))
    estimated_charges: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0"))
    estimated_slippage: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0"))
    gross_rr: Mapped[float | None] = mapped_column(Float, nullable=True)
    net_rr: Mapped[float | None] = mapped_column(Float, nullable=True)
    approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    rejection_reasons: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    invalidation_condition: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class RiskEvaluation(Base):
    __tablename__ = "risk_evaluations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trade_plan_id: Mapped[int | None] = mapped_column(ForeignKey("trade_plans.id"), nullable=True)
    trading_symbol: Mapped[str] = mapped_column(String(64), nullable=False)
    approved: Mapped[bool] = mapped_column(Boolean, nullable=False)
    checks: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    veto_reasons: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# ---------------------------------------------------------------------------
# DOMAIN 1: ACTUAL GROWW PORTFOLIO (READ-ONLY) & MANUAL ACTUAL RECORDS
# ---------------------------------------------------------------------------

class ActualGrowwHolding(Base):
    __tablename__ = "actual_groww_holdings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trading_symbol: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    exchange: Mapped[str] = mapped_column(String(16), nullable=False, default="NSE")
    isin: Mapped[str | None] = mapped_column(String(32), nullable=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    t1_quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    average_price: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    current_price: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    configured_stop_loss: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    configured_target: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    original_strategy: Mapped[str | None] = mapped_column(String(128), nullable=True)
    original_thesis: Mapped[str | None] = mapped_column(Text, nullable=True)
    exit_status: Mapped[str] = mapped_column(String(48), nullable=False, default="UNCONFIGURED")
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="groww_readonly_sync")
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ActualGrowwPosition(Base):
    __tablename__ = "actual_groww_positions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trading_symbol: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    exchange: Mapped[str] = mapped_column(String(16), nullable=False, default="NSE")
    segment: Mapped[str] = mapped_column(String(16), nullable=False, default="CASH")
    product: Mapped[str] = mapped_column(String(16), nullable=False, default="MIS")
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    average_price: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    current_price: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    realised_pnl: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    configured_stop_loss: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    configured_target: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    original_strategy: Mapped[str | None] = mapped_column(String(128), nullable=True)
    original_thesis: Mapped[str | None] = mapped_column(Text, nullable=True)
    exit_status: Mapped[str] = mapped_column(String(48), nullable=False, default="UNCONFIGURED")
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="groww_readonly_sync")
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ManualActualTradeRecord(Base):
    """User-recorded manual trades — strictly tagged as MANUAL_UNVERIFIED vs Groww synced."""

    __tablename__ = "manual_actual_trade_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trading_symbol: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    exchange: Mapped[str] = mapped_column(String(16), nullable=False, default="NSE")
    position_type: Mapped[str] = mapped_column(String(16), nullable=False, default="INTRADAY")  # INTRADAY / DELIVERY
    direction: Mapped[str] = mapped_column(String(8), nullable=False)  # BUY / SELL
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    entry_price: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    exit_price: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    stop_loss: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    target_price: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    charges: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0"))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="OPEN")  # OPEN / CLOSED
    strategy_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    thesis: Mapped[str | None] = mapped_column(Text, nullable=True)
    provenance: Mapped[str] = mapped_column(String(32), nullable=False, default="MANUAL_USER_ENTRY")
    reconciliation_status: Mapped[str] = mapped_column(String(32), nullable=False, default="UNRECONCILED")
    entered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    exited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# ---------------------------------------------------------------------------
# DOMAIN 2: INDEPENDENT PAPER TRADING SIMULATOR (PAPER/SIMULATED ONLY)
# ---------------------------------------------------------------------------

class PaperAccount(Base):
    __tablename__ = "paper_accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, default="Default Paper Account")
    domain_label: Mapped[str] = mapped_column(String(32), nullable=False, default="PAPER_SIMULATED")
    starting_capital: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("100000.00"))
    available_cash: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("100000.00"))
    realised_pnl: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("0.00"))
    total_charges_paid: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("0.00"))
    allow_position_averaging: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    slippage_bps: Mapped[float] = mapped_column(Float, nullable=False, default=5.0)
    max_daily_loss: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("5000.00"))
    max_trades_per_day: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    reset_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )





class PaperOrder(Base):
    __tablename__ = "paper_orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("paper_accounts.id"), nullable=False)
    trading_symbol: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    exchange: Mapped[str] = mapped_column(String(16), nullable=False, default="NSE")
    segment: Mapped[str] = mapped_column(String(16), nullable=False, default="CASH")
    product: Mapped[str] = mapped_column(String(16), nullable=False, default="INTRADAY")  # INTRADAY / DELIVERY
    side: Mapped[str] = mapped_column(String(8), nullable=False)  # BUY / SELL
    order_type: Mapped[str] = mapped_column(String(16), nullable=False)  # MARKET / LIMIT / STOP
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    filled_quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    limit_price: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    stop_price: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    avg_fill_price: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="PENDING")  # PENDING/PARTIAL/FILLED/CANCELLED/REJECTED
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    strategy_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    stop_loss: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    target_price: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    fill_assumptions: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    is_replay: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    replay_session_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )





class PaperPosition(Base):
    __tablename__ = "paper_positions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("paper_accounts.id"), nullable=False)
    trading_symbol: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    exchange: Mapped[str] = mapped_column(String(16), nullable=False, default="NSE")
    product: Mapped[str] = mapped_column(String(16), nullable=False, default="INTRADAY")
    side: Mapped[str] = mapped_column(String(8), nullable=False)  # LONG / SHORT
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    average_entry_price: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    last_observed_price: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    stop_loss: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    target_price: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    strategy_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    original_thesis: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_open: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PaperTrade(Base):
    __tablename__ = "paper_trades"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("paper_accounts.id"), nullable=False)
    order_id: Mapped[int] = mapped_column(ForeignKey("paper_orders.id"), nullable=False)
    trading_symbol: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    exchange: Mapped[str] = mapped_column(String(16), nullable=False, default="NSE")
    product: Mapped[str] = mapped_column(String(16), nullable=False, default="INTRADAY")
    side: Mapped[str] = mapped_column(String(8), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    execution_price: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    gross_pnl: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("0.00"))
    charges: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    slippage_cost: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    net_pnl: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("0.00"))
    charge_breakdown: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    strategy_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    executed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# ---------------------------------------------------------------------------
# DOMAIN 3: JOURNAL, ALERTS, BACKTESTING (IMMUTABLE), REPLAY & TELEMETRY
# ---------------------------------------------------------------------------

class TradeJournalEntry(Base):
    """Domain-tagged journal strictly separating ACTUAL_GROWW, MANUAL_ACTUAL, PAPER_SIMULATED."""

    __tablename__ = "trade_journal"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    domain: Mapped[str] = mapped_column(String(32), nullable=False, index=True)  # ACTUAL_GROWW/MANUAL_ACTUAL/PAPER_SIMULATED
    trading_symbol: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    exchange: Mapped[str] = mapped_column(String(16), nullable=False, default="NSE")
    horizon: Mapped[str] = mapped_column(String(32), nullable=False, default="intraday")
    strategy_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    strategy_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    direction: Mapped[str] = mapped_column(String(8), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    entry_price: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    exit_price: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    stop_loss: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    target_price: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    charges: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    gross_pnl: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    net_pnl: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    market_regime: Mapped[str | None] = mapped_column(String(32), nullable=True)
    sector: Mapped[str | None] = mapped_column(String(64), nullable=True)
    rule_followed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    entry_rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    exit_rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    entered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    exited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AlertRule(Base):
    __tablename__ = "alert_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trading_symbol: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    condition_operator: Mapped[str] = mapped_column(String(16), nullable=False, default=">=")
    threshold_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="MEDIUM")  # CRITICAL/HIGH/MEDIUM/LOW
    dedup_window_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=300)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    snoozed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AlertHistory(Base):
    __tablename__ = "alert_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    rule_id: Mapped[int | None] = mapped_column(ForeignKey("alert_rules.id"), nullable=True)
    dedup_key: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    trading_symbol: Mapped[str | None] = mapped_column(String(64), nullable=True)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="MEDIUM")
    observed_value: Mapped[str | None] = mapped_column(String(64), nullable=True)
    trigger_condition: Mapped[str] = mapped_column(Text, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    data_freshness: Mapped[str] = mapped_column(String(32), nullable=False)
    setup_still_valid: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    acknowledged: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    triggered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class BacktestConfiguration(Base):
    __tablename__ = "backtest_configurations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    strategy_code: Mapped[str] = mapped_column(String(64), nullable=False)
    strategy_version: Mapped[str] = mapped_column(String(32), nullable=False)
    symbols: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    interval: Mapped[str] = mapped_column(String(16), nullable=False, default="5m")
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    starting_capital: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("100000.00"))
    params: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    cost_assumptions: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    fill_assumptions: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class BacktestResult(Base):
    """Immutable historical backtest record (Spec §42)."""

    __tablename__ = "backtest_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    config_id: Mapped[int] = mapped_column(ForeignKey("backtest_configurations.id"), nullable=False)
    data_provider: Mapped[str] = mapped_column(String(64), nullable=False)
    missing_data_summary: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    total_trades: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    winners: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    losers: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    win_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    gross_pnl: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("0.00"))
    total_charges: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("0.00"))
    net_pnl: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("0.00"))
    profit_factor: Mapped[float | None] = mapped_column(Float, nullable=True)
    expectancy: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_drawdown: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("0.00"))
    max_consecutive_losses: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    avg_holding_minutes: Mapped[float | None] = mapped_column(Float, nullable=True)
    regime_breakdown: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    oos_split_metrics: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    trades_log: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ReplaySession(Base):
    __tablename__ = "replay_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trading_symbol: Mapped[str] = mapped_column(String(64), nullable=False)
    exchange: Mapped[str] = mapped_column(String(16), nullable=False, default="NSE")
    session_date: Mapped[date] = mapped_column(Date, nullable=False)
    interval: Mapped[str] = mapped_column(String(16), nullable=False, default="5m")
    strategy_code: Mapped[str] = mapped_column(String(64), nullable=False, default="orb_breakout_v1")
    cursor_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_bars: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    speed: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="READY")  # READY/PLAYING/PAUSED/COMPLETED
    data_provider: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ModelEvaluation(Base):
    __tablename__ = "model_evaluations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_name: Mapped[str] = mapped_column(String(64), nullable=False)
    model_version: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="EXPERIMENTAL")
    dataset_period: Mapped[str] = mapped_column(String(128), nullable=False)
    sample_size: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    limitations: Mapped[str] = mapped_column(Text, nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ProviderHealthLog(Base):
    __tablename__ = "provider_health_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    component: Mapped[str] = mapped_column(String(32), nullable=False)  # rest / websocket / historical / portfolio
    status: Mapped[str] = mapped_column(String(24), nullable=False)  # HEALTHY / DEGRADED / DOWN / DISCONNECTED
    latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class DataQualityLog(Base):
    __tablename__ = "data_quality_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trading_symbol: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    issue_type: Mapped[str] = mapped_column(String(48), nullable=False)  # STALE/MISSING_VOLUME/INVALID_OHLC/GAP/OUT_OF_ORDER
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="WARNING")
    details: Mapped[str] = mapped_column(Text, nullable=False)
    signal_disabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class DailyMarketReport(Base):
    __tablename__ = "daily_market_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_date: Mapped[date] = mapped_column(Date, unique=True, nullable=False)
    premarket_summary: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    market_and_sector_summary: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    stocks_scanned_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    setups_identified: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    domain_pnl_summary: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    lessons_recorded: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )




class BrokerConnection(Base):
    """Groww API connection metadata & encrypted backend-only credentials."""

    __tablename__ = "broker_connections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, default="groww")
    auth_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="access_token")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="DISCONNECTED")
    plan_name: Mapped[str | None] = mapped_column(String(128), nullable=True)

    # Encrypted at rest using Fernet derived from APP_SECRET_KEY — NEVER exposed to frontend
    encrypted_access_token: Mapped[str] = mapped_column(Text, nullable=False, default="")
    encrypted_api_key: Mapped[str] = mapped_column(Text, nullable=False, default="")
    encrypted_api_secret: Mapped[str] = mapped_column(Text, nullable=False, default="")
    encrypted_totp_secret: Mapped[str] = mapped_column(Text, nullable=False, default="")

    token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    entitlement_live_data: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    entitlement_websocket: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    entitlement_historical: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    entitlement_portfolio: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_quote_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_candle_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_portfolio_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    diagnostics: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class MLModelArtifact(Base):
    """Immutable trained ML model metadata, OOS validation metrics, calibration & drift audit (v0.6.0)."""

    __tablename__ = "ml_model_artifacts"
    __table_args__ = (
        Index("ix_ml_artifact_task_family", "task_type", "model_family", "trained_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_version: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    model_family: Mapped[str] = mapped_column(String(32), nullable=False)  # logistic_regression|xgboost|lightgbm|random_forest
    task_type: Mapped[str] = mapped_column(String(32), nullable=False)  # ENTRY_LONG|ENTRY_SHORT|EXIT_REVERSAL
    horizon_bars: Mapped[int] = mapped_column(Integer, nullable=False, default=6)
    interval: Mapped[str] = mapped_column(String(16), nullable=False, default="5m")
    calibration_method: Mapped[str] = mapped_column(String(24), nullable=False, default="platt")
    artifact_path: Mapped[str] = mapped_column(Text, nullable=False)
    feature_names: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    dataset_summary: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    oos_metrics: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    calibration_report: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    backtest_comparison: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    drift_report: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    approval_status: Mapped[str] = mapped_column(String(32), nullable=False, default="MODEL NOT VALIDATED")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    trained_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class MLForwardPrediction(Base):
    """Immutable point-in-time live paper-trading forward prediction log (Part 13).

    Prediction fields are NEVER modified after insertion; outcome fields are evaluated
    only after subsequent bars close past the horizon.
    """

    __tablename__ = "ml_forward_predictions"
    __table_args__ = (
        Index("ix_ml_fwd_symbol_ts", "trading_symbol", "prediction_timestamp"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_version: Mapped[str] = mapped_column(String(64), nullable=False)
    task_type: Mapped[str] = mapped_column(String(32), nullable=False)  # ENTRY_LONG|ENTRY_SHORT|EXIT_REVERSAL
    trading_symbol: Mapped[str] = mapped_column(String(64), nullable=False)
    exchange: Mapped[str] = mapped_column(String(16), nullable=False, default="NSE")
    data_mode: Mapped[str] = mapped_column(String(24), nullable=False, default="DEMO_FEED")
    prediction_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    observation_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    features_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    strategy_code: Mapped[str] = mapped_column(String(64), nullable=False, default="ml_calibrated")
    raw_probability: Mapped[float] = mapped_column(Float, nullable=False)
    calibrated_probability: Mapped[float] = mapped_column(Float, nullable=False)
    uncertainty_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    proposed_action: Mapped[str] = mapped_column(String(32), nullable=False)
    entry_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    stop_loss: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    target_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    horizon_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=30)

    # Filled strictly AFTER horizon elapses (original prediction fields immutable)
    outcome_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING")
    outcome_evaluated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    subsequent_exit_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    estimated_charges: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    realised_net_pnl: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    prediction_correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)


# ============================================================================
# DOMAIN 5: ARTHADESK v0.7.4 AI-FIRST ASSISTANT, PROACTIVE MONITOR & PUSH
# Strictly additive; zero broker order-write state or credentials in plaintext.
# ============================================================================


class AIConversation(Base):
    __tablename__ = "ai_conversations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="New ArthaDesk AI Session")
    current_route: Mapped[str | None] = mapped_column(String(128), nullable=True)
    is_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AIMessage(Base):
    __tablename__ = "ai_messages"
    __table_args__ = (Index("ix_ai_messages_conv_created", "conversation_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("ai_conversations.id", ondelete="CASCADE"), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)  # user | assistant | system
    content: Mapped[str] = mapped_column(Text, nullable=False)
    provider: Mapped[str | None] = mapped_column(String(48), nullable=True)
    model: Mapped[str | None] = mapped_column(String(96), nullable=True)
    intent: Mapped[str | None] = mapped_column(String(48), nullable=True)
    tool_calls_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    citations_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    ui_actions_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    pending_confirmation_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    usage_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AIMemoryItem(Base):
    """Explicit non-sensitive user preferences & saved memory (never stores credentials)."""

    __tablename__ = "ai_memory_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="preference")  # preference | instruction | workflow | watchlist
    key: Mapped[str] = mapped_column(String(96), nullable=False, unique=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AIProviderConfig(Base):
    """Backend-only AI provider settings with Fernet-encrypted optional API keys."""

    __tablename__ = "ai_provider_configs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    preferred_provider: Mapped[str] = mapped_column(String(32), nullable=False, default="auto")  # auto|anthropic|fcc|ollama|deterministic
    preferred_model: Mapped[str | None] = mapped_column(String(96), nullable=True)
    fallback_provider: Mapped[str] = mapped_column(String(32), nullable=False, default="ollama")
    fallback_model: Mapped[str | None] = mapped_column(String(96), nullable=True)
    anthropic_base_url: Mapped[str] = mapped_column(String(255), nullable=False, default="https://api.anthropic.com")
    anthropic_api_key_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    fcc_base_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    fcc_api_key_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    fcc_model: Mapped[str | None] = mapped_column(String(96), nullable=True)
    ollama_base_url: Mapped[str] = mapped_column(String(255), nullable=False, default="http://127.0.0.1:11434")
    ollama_model: Mapped[str] = mapped_column(String(96), nullable=False, default="qwen2.5:3b")
    web_search_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    voice_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    voice_auto_speak: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    memory_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    response_style: Mapped[str] = mapped_column(String(32), nullable=False, default="balanced")  # concise|balanced|detailed
    preferred_language: Mapped[str] = mapped_column(String(32), nullable=False, default="en-IN")
    max_output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=900)
    daily_token_budget: Mapped[int] = mapped_column(Integer, nullable=False, default=200000)
    tokens_used_today: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AIToolAuditLog(Base):
    """Immutable audit log of every agent tool invocation (Class A / B / C)."""

    __tablename__ = "ai_tool_audit_logs"
    __table_args__ = (Index("ix_ai_tool_audit_created", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tool_name: Mapped[str] = mapped_column(String(64), nullable=False)
    action_class: Mapped[str] = mapped_column(String(8), nullable=False, default="A")  # A | B | C
    arguments_redacted: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(32), nullable=False)  # EXECUTED | BLOCKED | PENDING_CONFIRMATION | ERROR
    confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    duration_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ProactiveInsight(Base):
    """Autonomous deterministic monitor detections + optional LLM explanation."""

    __tablename__ = "proactive_insights"
    __table_args__ = (Index("ix_proactive_insights_created", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_key: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(48), nullable=False)  # POSITION_RISK | OPPORTUNITY | DATA_HEALTH | PORTFOLIO_RISK | SYSTEM
    opportunity_status: Mapped[str] = mapped_column(String(48), nullable=False, default="RESEARCH_OPPORTUNITY")
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="MEDIUM")  # CRITICAL|HIGH|MEDIUM|LOW|INFORMATIONAL
    symbol: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    deterministic_summary: Mapped[str] = mapped_column(Text, nullable=False)
    ai_explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_provider_used: Mapped[str | None] = mapped_column(String(64), nullable=True)
    evidence_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    route_href: Mapped[str | None] = mapped_column(String(128), nullable=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    acknowledged: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    delivery_status: Mapped[str] = mapped_column(String(32), nullable=False, default="EVENT_CREATED")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class WebPushSubscription(Base):
    """User-opted-in browser Web Push subscriptions."""

    __tablename__ = "web_push_subscriptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    endpoint: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    p256dh: Mapped[str] = mapped_column(Text, nullable=False)
    auth_key: Mapped[str] = mapped_column(Text, nullable=False)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# ==============================================================================
# Isolated Testing & Historical Replay Tables (Strictly Separate from Production)
# ==============================================================================


class TestingSession(Base):
    """Isolated Live Paper Testing or Historical Replay session metadata."""

    __tablename__ = "testing_sessions"
    __table_args__ = (
        Index("ix_testing_sessions_mode_status", "data_mode", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    data_provider: Mapped[str] = mapped_column(String(48), nullable=False)  # TRUEDATA | TRUEDATA_REPLAY
    data_mode: Mapped[str] = mapped_column(String(48), nullable=False)  # TRUEDATA_LIVE_PAPER | TRUEDATA_HISTORICAL_REPLAY
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="CREATED")
    trading_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    symbols_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    replay_speed: Mapped[str | None] = mapped_column(String(16), nullable=True)  # 1x | 2x | 5x | 10x | max
    initial_capital: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("10000.00"))
    current_capital: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("10000.00"))
    simulated_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    events_processed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_events: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class TestingSignal(Base):
    """Signals detected and risk-evaluated inside an isolated testing/replay session."""

    __tablename__ = "testing_signals"
    __table_args__ = (
        Index("ix_testing_signals_session_ts", "session_id", "signal_timestamp"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("testing_sessions.id"), nullable=False, index=True)
    run_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    data_provider: Mapped[str] = mapped_column(String(48), nullable=False)
    data_mode: Mapped[str] = mapped_column(String(48), nullable=False)
    trading_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    symbol: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    strategy_code: Mapped[str] = mapped_column(String(64), nullable=False)
    direction: Mapped[str] = mapped_column(String(8), nullable=False)  # LONG | SHORT
    signal_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    entry_price: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    stop_loss: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    target_price: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    strategy_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    risk_reward_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    market_regime: Mapped[str] = mapped_column(String(32), nullable=False, default="UNCERTAIN")
    risk_approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    executed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    execution_assumptions_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class TestingPaperTrade(Base):
    """Isolated paper trades executed strictly inside a TrueData Live Paper or Historical Replay session."""

    __tablename__ = "testing_paper_trades"
    __table_args__ = (
        Index("ix_testing_trades_session_open", "session_id", "is_open"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("testing_sessions.id"), nullable=False, index=True)
    run_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    data_provider: Mapped[str] = mapped_column(String(48), nullable=False)
    data_mode: Mapped[str] = mapped_column(String(48), nullable=False)
    trading_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    symbol: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    strategy_code: Mapped[str] = mapped_column(String(64), nullable=False)
    side: Mapped[str] = mapped_column(String(8), nullable=False)  # LONG | SHORT
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    signal_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    entry_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    entry_price: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    stop_loss: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    target_price: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    exit_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    exit_price: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    exit_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    gross_pnl: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    total_charges: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("0.00"))
    net_pnl: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    slippage_bps: Mapped[float] = mapped_column(Float, nullable=False, default=5.0)
    spread_bps: Mapped[float] = mapped_column(Float, nullable=False, default=3.0)
    market_regime: Mapped[str] = mapped_column(String(32), nullable=False, default="UNCERTAIN")
    strategy_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    risk_reward_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_open: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    execution_assumptions_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class TestingSessionMetric(Base):
    """Persisted performance & signal quality summary for a testing or replay session."""

    __tablename__ = "testing_session_metrics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("testing_sessions.id"), nullable=False, unique=True)
    run_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    data_provider: Mapped[str] = mapped_column(String(48), nullable=False)
    data_mode: Mapped[str] = mapped_column(String(48), nullable=False)
    is_provisional: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    metrics_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


# ==============================================================================
# Part 23: 15-Year Historical Market-Data Warehouse Metadata Tables (Additive)
# ==============================================================================


class HistoricalDataManifest(Base):
    """Provenance, checksum, and coverage manifest for Parquet & PostgreSQL historical datasets."""

    __tablename__ = "historical_data_manifests"
    __table_args__ = (
        UniqueConstraint("provider", "exchange", "symbol", "interval", name="uq_hist_manifest_key"),
        Index("ix_hist_manifest_provider_interval", "provider", "interval"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    exchange: Mapped[str] = mapped_column(String(16), nullable=False, default="NSE")
    symbol: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    interval: Mapped[str] = mapped_column(String(16), nullable=False)  # 1d|1wk|1mo|60m|15m|5m|1m|depth
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    parquet_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    sha256_checksum: Mapped[str | None] = mapped_column(String(64), nullable=True)
    license_status: Mapped[str] = mapped_column(String(64), nullable=False, default="PRIVATE_RESEARCH_ONLY")
    data_version: Mapped[str] = mapped_column(String(32), nullable=False, default="part23_v1")
    quality_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING")  # VALID|WARN|FAIL|PENDING
    quality_summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class CorporateAction(Base):
    """Historical corporate actions (splits, dividends, bonuses) stored separately from raw OHLCV."""

    __tablename__ = "corporate_actions"
    __table_args__ = (
        UniqueConstraint("provider", "exchange", "symbol", "action_type", "ex_date", name="uq_corp_action_key"),
        Index("ix_corp_action_symbol_date", "symbol", "ex_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    exchange: Mapped[str] = mapped_column(String(16), nullable=False, default="NSE")
    symbol: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    action_type: Mapped[str] = mapped_column(String(24), nullable=False)  # SPLIT|DIVIDEND|BONUS
    ex_date: Mapped[date] = mapped_column(Date, nullable=False)
    value: Mapped[float] = mapped_column(Float, nullable=False)  # split ratio (e.g. 2.0 for 2:1) or dividend INR
    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class HistoricalUniverseSnapshot(Base):
    """Point-in-time historical universe & index membership records with explicit survivorship notes."""

    __tablename__ = "historical_universe_snapshots"
    __table_args__ = (
        UniqueConstraint("snapshot_date", "universe_name", "provider", name="uq_hist_universe_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    universe_name: Mapped[str] = mapped_column(String(64), nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    symbol_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    symbols_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    includes_delisted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    survivorship_note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
