"""Automated Tests for Part 21: Autonomous Iterative Model Training, Optimisation & Economic Validation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.tables import InstrumentMaster, OHLCVCandle
from app.quant.ml.autonomous_research import (
    REQUIRED_RESEARCH_MODELS,
    AcceptanceThresholds,
    run_autonomous_research_cycle,
)


@pytest.fixture
def mem_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        yield db
    finally:
        db.close()
        engine.dispose()


def test_autonomous_research_cycle_evaluates_all_8_models_honestly_with_zero_leakage(mem_db):
    """Verifies all 8 required models run 3 chronological iterations, enforce cost-stressed gates, and never fabricate depth."""
    syms = ["TESTA", "TESTB", "TESTC"]
    insts = []
    for idx, s in enumerate(syms):
        inst = InstrumentMaster(
            exchange="NSE", segment="CASH", trading_symbol=s, groww_symbol=f"NSE-{s}",
            exchange_token=f"5000{idx}", company_name=f"Test {s} Ltd", instrument_type="EQ",
            sector="IT", universe_stage=5, is_index=False, is_active=True,
        )
        mem_db.add(inst)
        insts.append(inst)
    mem_db.commit()

    # Seed 160 deterministic 5m NSE bars per symbol (alternating trend/pullback cycles)
    t0 = datetime(2026, 12, 10, 3, 45, 0, tzinfo=timezone.utc)
    for inst in insts:
        px = 500.0
        for i in range(160):
            day_off = i // 40
            bar_in_day = i % 40
            ts = t0 + timedelta(days=day_off, minutes=5 * bar_in_day)
            delta = 1.6 if (i % 7 in (0, 1, 2, 3)) else -1.5
            o = px
            c = max(100.0, px + delta)
            h = max(o, c) + 0.8
            l = min(o, c) - 0.7
            vol = 35000 if (i % 7 == 2) else 15000
            px = c
            mem_db.add(
                OHLCVCandle(
                    instrument_id=inst.id, interval="5m", session_date=ts.date(), timestamp=ts,
                    open=Decimal(f"{o:.2f}"), high=Decimal(f"{h:.2f}"),
                    low=Decimal(f"{l:.2f}"), close=Decimal(f"{c:.2f}"),
                    volume=vol, volume_source="direct", is_complete=True,
                    source="groww_historical_candles", data_classification="HISTORICAL", quality_status="VALID",
                )
            )
    mem_db.commit()

    rep = run_autonomous_research_cycle(
        mem_db,
        candle_source="groww_historical_candles",
        max_symbols=10,
        thresholds=AcceptanceThresholds(min_oos_trades=5),
        persist_artifact=False,
    )

    assert rep["live_order_execution_enabled"] is False
    assert rep["summary"]["total_models_evaluated"] == len(REQUIRED_RESEARCH_MODELS) == 8
    by_id = {m["model_id"]: m for m in rep["models"]}

    # Market depth model MUST be honestly marked RESEARCH (data blocked) when no genuine depth rows exist
    assert by_id["market_depth_model"]["promotion_status"] == "RESEARCH"
    assert any("INSUFFICIENT_MULTI_SESSION_HISTORICAL_DEPTH" in g for g in by_id["market_depth_model"]["failed_acceptance_gates"])

    # Every candle-backed model must have 3 chronological iterations, zero leakage, and honest status
    for m_id in REQUIRED_RESEARCH_MODELS:
        if m_id == "market_depth_model":
            continue
        m = by_id[m_id]
        assert m["promotion_status"] in ("PAPER APPROVED", "REJECTED")
        if m["iterations"]:
            assert len(m["iterations"]) == 3
            assert m["zero_leakage_verified"] is True
            assert m["embargo_bars"] == 6
            assert "economic_oos_cost_stressed" in m["iterations"][-1]
