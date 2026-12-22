"""v0.8.0 Plain-English Decision Engine & Market Regime Tests."""

from __future__ import annotations

from app.services.decision_engine_v080 import (
    POSITION_PRIORITY_ORDER,
    build_position_plain_english,
    classify_market_regime,
    map_surveillance_to_primary_action,
)


def test_position_priority_and_plain_english_mapping():
    assert map_surveillance_to_primary_action("BROKER RECONCILIATION REQUIRED") == "BROKER RECONCILIATION FAILURE"
    assert map_surveillance_to_primary_action("DATA STALE", "STALE_DATA") == "DATA STALE"
    assert map_surveillance_to_primary_action("URGENT EXIT REVIEW", "STOP_BREACHED") == "URGENT SELL / EXIT REVIEW"
    assert map_surveillance_to_primary_action("EXIT REVIEW") == "SELL / EXIT REVIEW"
    assert map_surveillance_to_primary_action("REDUCE EXPOSURE REVIEW") == "REDUCE POSITION"
    assert map_surveillance_to_primary_action("HOLD WITH CAUTION") == "HOLD WITH CAUTION"
    assert map_surveillance_to_primary_action("HOLD") == "HOLD"
    assert map_surveillance_to_primary_action("TARGET REACHED") == "TARGET REACHED — PROTECT PROFIT"
    assert len(POSITION_PRIORITY_ORDER) == 8

    txt = build_position_plain_english(
        {
            "trading_symbol": "TONBO",
            "current_ltp": 1850.0,
            "average_entry_price": 1868.5,
            "estimated_net_pnl": -50.14,
            "stop_loss": 1855.0,
        },
        "URGENT SELL / EXIT REVIEW",
    )
    assert "TONBO" in txt and "stop-loss" in txt and "Groww" in txt


def test_market_regime_classifier():
    assert classify_market_regime(advances=0, declines=0, nifty_change_pct=None, banknifty_change_pct=None)["regime"] == "INSUFFICIENT DATA"
    assert classify_market_regime(advances=40, declines=10, nifty_change_pct=0.8, banknifty_change_pct=0.9)["regime"] == "BULLISH"
    assert classify_market_regime(advances=10, declines=40, nifty_change_pct=-0.8, banknifty_change_pct=-1.0)["regime"] == "BEARISH"
    assert classify_market_regime(advances=20, declines=30, nifty_change_pct=-1.8, banknifty_change_pct=-2.2)["regime"] == "HIGHLY VOLATILE"
    assert classify_market_regime(advances=25, declines=25, nifty_change_pct=0.05, banknifty_change_pct=-0.1)["regime"] == "SIDEWAYS"
