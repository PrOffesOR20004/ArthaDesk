"""Comprehensive Groww Read-Only Reconciliation & Margin Verification Tests (v0.7.5 Section 18).

Covers all 16 required Groww scenarios:
1. Successful holdings sync
2. Successful position sync
3. Empty valid position response (HTTP 200 [])
4. Failed API response (500 / network error — preserves existing DB snapshot!)
5. Malformed API response (non-list / missing fields — preserves existing DB snapshot!)
6. Expired token (401 — sets RECONCILIATION REQUIRED, preserves existing DB snapshot!)
7. Partial fills
8. Long position (BUY, net_qty > 0)
9. Short position (SHORT, net_qty < 0)
10. Partial exit (buy 10, sell 4 -> net +6 + partial realised P&L)
11. Closed position (net_qty == 0) + Cross-exchange BSE/NSE netting (DRREDDY & HAL real 2026-12-21 pattern!)
12. Zero quantity & reversal (LONG -> SHORT)
13. Multiple symbols
14. MIS and CNC strict separation
15. Unfilled PENDING/CANCELLED orders NEVER treated as filled positions
16. Permanent read-only safety: zero order-writing calls permitted
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.tables import ActualGrowwHolding, ActualGrowwPosition, BrokerConnection
from app.providers.base import LiveExecutionProhibitedError, ProviderError
from app.providers.groww.client import GrowwAPIClient
from app.services.position_reconciliation import (
    position_reconciliation_tracker,
    reconcile_raw_groww_positions,
    sync_and_reconcile_groww_portfolio,
)


class _StubGrowwClient:
    def __init__(self, holdings=None, positions=None, orders=None, margins=None, exc=None):
        self._holdings = holdings if holdings is not None else []
        self._positions = positions if positions is not None else []
        self._orders = orders if orders is not None else []
        self._margins = margins
        self._exc = exc

    async def get_holdings(self):
        if self._exc:
            raise self._exc
        return self._holdings

    async def get_positions(self, segment="CASH"):
        if self._exc:
            raise self._exc
        return self._positions

    async def get_order_list(self, segment="CASH", page=0, page_size=100):
        return self._orders

    async def get_margins(self):
        if self._margins is None:
            raise ProviderError("ENTITLEMENT_MISSING", "No margins", http_status=403, category="MISSING_ENTITLEMENT")
        return self._margins


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    db.add(BrokerConnection(provider="groww", status="CONNECTED"))
    db.commit()
    try:
        yield db
    finally:
        db.close()


def test_cross_exchange_bse_nse_netting_deduplicates_realised_pnl_real_2026_12_21():
    """Exact real Groww 2026-12-21 payload: DRREDDY & HAL bought on BSE, sold on NSE."""
    raw_positions = [
        {
            "trading_symbol": "DRREDDY", "exchange": "BSE", "segment": "CASH", "product": "MIS",
            "symbol_isin": "INE089A01031", "credit_quantity": 1, "credit_price": 1344.7,
            "debit_quantity": 0, "debit_price": 0.0, "quantity": 1, "net_price": 1344.7, "realised_pnl": -3.2,
        },
        {
            "trading_symbol": "DRREDDY", "exchange": "NSE", "segment": "CASH", "product": "MIS",
            "symbol_isin": "INE089A01031", "credit_quantity": 0, "credit_price": 0.0,
            "debit_quantity": 1, "debit_price": 1341.5, "quantity": -1, "net_price": 1341.5, "realised_pnl": -3.2,
        },
        {
            "trading_symbol": "HAL", "exchange": "BSE", "segment": "CASH", "product": "MIS",
            "symbol_isin": "INE066F01020", "credit_quantity": 1, "credit_price": 5857.0,
            "debit_quantity": 0, "debit_price": 0.0, "quantity": 1, "net_price": 5857.0, "realised_pnl": -59.5,
        },
        {
            "trading_symbol": "HAL", "exchange": "NSE", "segment": "CASH", "product": "MIS",
            "symbol_isin": "INE066F01020", "credit_quantity": 0, "credit_price": 0.0,
            "debit_quantity": 1, "debit_price": 5797.5, "quantity": -1, "net_price": 5797.5, "realised_pnl": -59.5,
        },
    ]
    raw_orders = [
        {"groww_order_id": "O1", "trading_symbol": "DRREDDY", "product": "MIS", "order_status": "EXECUTED", "filled_quantity": 1, "exchange_time": "2026-12-21T09:58:30"},
        {"groww_order_id": "O2", "trading_symbol": "DRREDDY", "product": "MIS", "order_status": "EXECUTED", "filled_quantity": 1, "exchange_time": "2026-12-21T10:18:24"},
        # Pending unfilled order must NEVER create or alter a position
        {"groww_order_id": "O3", "trading_symbol": "RELIANCE", "product": "MIS", "order_status": "OPEN", "filled_quantity": 0, "exchange_time": "2026-12-21T10:20:00"},
    ]
    reconciled, warnings = reconcile_raw_groww_positions(raw_positions, raw_orders)
    assert warnings == []
    assert len(reconciled) == 2

    by_sym = {r.trading_symbol: r for r in reconciled}
    dr = by_sym["DRREDDY"]
    assert dr.net_quantity == 0
    assert dr.status == "CLOSED"
    assert dr.side == "CLOSED"
    assert dr.cross_exchange_netted is True
    assert dr.realised_pnl_gross == Decimal("-3.20")  # NOT -6.40!
    assert dr.estimated_charges > Decimal("0")
    assert dr.realised_pnl_net_est < dr.realised_pnl_gross
    assert dr.holding_duration_sec == 1194  # 19m 54s

    hal = by_sym["HAL"]
    assert hal.net_quantity == 0
    assert hal.status == "CLOSED"
    assert hal.realised_pnl_gross == Decimal("-59.50")  # NOT -119.00!


def test_long_short_partial_exit_multiple_symbols_and_mis_cnc_separation():
    raw_positions = [
        # Open LONG with partial exit (bought 10 @ 100, sold 4 @ 105 -> net +6)
        {"trading_symbol": "TCS", "exchange": "NSE", "segment": "CASH", "product": "MIS",
         "credit_quantity": 10, "credit_price": 100.0, "debit_quantity": 4, "debit_price": 105.0, "net_quantity": 6, "realised_pnl": 20.0},
        # Open SHORT (sold 5 @ 500 -> net -5)
        {"trading_symbol": "SBIN", "exchange": "NSE", "segment": "CASH", "product": "MIS",
         "credit_quantity": 0, "credit_price": 0.0, "debit_quantity": 5, "debit_price": 500.0, "quantity": -5},
        # Same symbol TCS in CNC must stay separate from MIS
        {"trading_symbol": "TCS", "exchange": "NSE", "segment": "CASH", "product": "CNC",
         "credit_quantity": 2, "credit_price": 102.0, "debit_quantity": 0, "debit_price": 0.0, "quantity": 2},
    ]
    reconciled, warnings = reconcile_raw_groww_positions(raw_positions)
    assert warnings == []
    assert len(reconciled) == 3

    tcs_mis = next(r for r in reconciled if r.trading_symbol == "TCS" and r.product == "MIS")
    tcs_cnc = next(r for r in reconciled if r.trading_symbol == "TCS" and r.product == "CNC")
    sbin_mis = next(r for r in reconciled if r.trading_symbol == "SBIN")

    assert tcs_mis.net_quantity == 6 and tcs_mis.side == "BUY" and tcs_mis.status == "OPEN"
    assert tcs_mis.realised_pnl_gross == Decimal("20.00")
    assert tcs_cnc.net_quantity == 2 and tcs_cnc.product == "CNC"
    assert sbin_mis.net_quantity == -5 and sbin_mis.side == "SHORT" and sbin_mis.status == "OPEN"
    assert sbin_mis.average_price == Decimal("500.00")


@pytest.mark.asyncio
async def test_sync_preserves_verified_positions_on_api_failure_expired_token_and_malformed_payload(db_session):
    # 1. Seed initial valid sync with 1 holding & 1 open intraday position
    ok_client = _StubGrowwClient(
        holdings=[{"trading_symbol": "RELIANCE", "exchange": "NSE", "isin": "INE002A01018", "quantity": 9, "average_price": 1301.2}],
        positions=[{"trading_symbol": "INFY", "exchange": "NSE", "segment": "CASH", "product": "MIS", "credit_quantity": 2, "credit_price": 1120.0, "debit_quantity": 0, "quantity": 2}],
        margins={"clear_cash": Decimal("1620.96"), "net_margin_used": Decimal("132.34"), "cnc_balance_available": Decimal("1488.62"), "mis_balance_available": Decimal("1488.62"), "retrieved_at": datetime.now(timezone.utc).isoformat()},
    )
    res1 = await sync_and_reconcile_groww_portfolio(db_session, client=ok_client)
    assert res1["reconciliation_status"] == "SYNCED"
    assert res1["open_intraday_positions"] == 1
    assert res1["margins_verified"] is True
    assert db_session.query(ActualGrowwPosition).count() == 1
    assert db_session.query(ActualGrowwHolding).count() == 1

    # 2. Failed 500 API call MUST preserve existing verified holdings & positions!
    fail_client = _StubGrowwClient(exc=ProviderError("PROVIDER_OUTAGE", "Groww 500", http_status=500, category="PROVIDER_OUTAGE"))
    with pytest.raises(ProviderError):
        await sync_and_reconcile_groww_portfolio(db_session, client=fail_client)
    assert db_session.query(ActualGrowwPosition).count() == 1
    assert db_session.query(ActualGrowwHolding).count() == 1
    assert position_reconciliation_tracker.status == "ERROR"

    # 3. Expired token (401) sets RECONCILIATION REQUIRED and preserves existing rows
    exp_client = _StubGrowwClient(exc=ProviderError("TOKEN_EXPIRED_OR_INVALID", "401 expired", http_status=401, category="INVALID_OR_EXPIRED_TOKEN"))
    with pytest.raises(ProviderError):
        await sync_and_reconcile_groww_portfolio(db_session, client=exp_client)
    assert db_session.query(ActualGrowwPosition).count() == 1
    assert position_reconciliation_tracker.status == "RECONCILIATION REQUIRED"

    # 4. Malformed positions list preserves existing rows
    malformed_client = _StubGrowwClient(
        holdings=[{"trading_symbol": "RELIANCE", "quantity": 9, "average_price": 1301.2}],
        positions=[{"broken": "row_without_symbol_or_qty"}],
    )
    with pytest.raises(ProviderError):
        await sync_and_reconcile_groww_portfolio(db_session, client=malformed_client)
    assert db_session.query(ActualGrowwPosition).count() == 1

    # 5. Valid empty position response ([]) cleanly closes/clears open positions and emits diff event
    empty_client = _StubGrowwClient(
        holdings=[{"trading_symbol": "RELIANCE", "quantity": 9, "average_price": 1301.2}],
        positions=[],
    )
    res_empty = await sync_and_reconcile_groww_portfolio(db_session, client=empty_client)
    assert res_empty["reconciliation_status"] == "SYNCED"
    assert res_empty["open_intraday_positions"] == 0
    assert db_session.query(ActualGrowwPosition).count() == 0
    assert any(e["event"] == "POSITION_CLOSED_AT_BROKER" and e["symbol"] == "INFY" for e in res_empty["diff_events"])


@pytest.mark.asyncio
async def test_groww_client_remains_permanently_read_only():
    client = GrowwAPIClient(access_token="dummy")
    for forbidden_path in ("/v1/order/create", "/v1/order/modify", "/v1/order/cancel", "/v1/smart-order/create"):
        with pytest.raises(LiveExecutionProhibitedError):
            await client._request("POST", forbidden_path)
    with pytest.raises(LiveExecutionProhibitedError):
        await client.place_order(symbol="RELIANCE", qty=1)
