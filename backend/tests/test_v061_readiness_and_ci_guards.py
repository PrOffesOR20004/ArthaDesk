"""Comprehensive v0.6.1 Readiness, CI Read-Only Broker Guard, Candle Engine, Feature Manifest & Governance Tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import IST, Settings
from app.database import Base
from app.models.tables import InstrumentMaster, OHLCVCandle
from app.providers.base import LiveExecutionProhibitedError
from app.providers.groww.client import (
    GrowwAPIClient,
    GrowwCategoryRateLimiter,
    build_groww_historical_chunks,
    resolve_groww_interval,
)
from app.providers.groww.feed import GrowwFeedManager, MarketStreamHub
from app.providers.groww.instruments import is_cash_equity_scanner_eligible, resolve_groww_instrument
from app.quant.candle_engine import (
    CanonicalCandle,
    QuoteVolumeSnapshot,
    align_nse_bucket_bounds,
    build_provisional_candles_from_ticks,
    compute_candle_quality_score,
    derive_volume_deltas_from_cumulative_quotes,
    reconcile_live_vs_historical_candles,
    resample_canonical_candles,
)
from app.quant.costs import CostSchedule, calculate_roundtrip_charges
from app.quant.data_quality import CandleBar
from app.quant.ml.features import (
    ENTRY_FEATURE_NAMES,
    EXIT_FEATURE_NAMES,
    POSITION_EXTRA_FEATURE_NAMES,
    compute_feature_manifest_hash,
    dict_to_vector_strict,
)
from app.quant.ml.inference import predict_calibrated
from app.quant.risk_engine import RiskProfile, TradeCandidateInput, evaluate_risk_and_trade_plan
from app.quant.siemens_case_study import ONE_WAY_SLIPPAGE_BPS, _apply_one_way_slippage, _simulate_independent_scenario
from app.services.daily_ops import (
    dispatch_operational_alert,
    get_complete_strategy_registry,
    get_daily_startup_checklist,
    get_governance_readiness_status,
)


def _make_sqlite_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine)()


@pytest.mark.asyncio
async def test_ci_read_only_broker_enforcement_and_no_order_write_paths():
    """CI guardrail: MUST fail if any live order-writing capability is introduced."""
    with pytest.raises(ValueError):
        Settings(live_order_execution_enabled=True)

    client = GrowwAPIClient(access_token="dummy_token")
    for forbidden_method, forbidden_path in [
        ("POST", "/v1/order/create"),
        ("POST", "/v1/order/modify"),
        ("POST", "/v1/order/cancel"),
        ("POST", "/v1/smart-order/create"),
        ("POST", "/v1/gtt/create"),
        ("DELETE", "/v1/order/123"),
        ("PUT", "/v1/holdings/user"),
        ("GET", "/v1/unknown/write-endpoint"),
    ]:
        with pytest.raises(LiveExecutionProhibitedError):
            await client._request(forbidden_method, forbidden_path)

    # Static source check: no forbidden order-write URL literals outside the denylist/docstring
    groww_dir = Path(__file__).resolve().parents[1] / "app" / "providers" / "groww"
    for py_file in groww_dir.glob("*.py"):
        src = py_file.read_text(encoding="utf-8")
        assert 'client.post(f"{self.base_url}/v1/order' not in src
        assert '"/v1/order/place"' not in src


@pytest.mark.asyncio
async def test_groww_current_historical_endpoint_chunking_and_rate_limiter():
    """Verify current GET /v1/historical/candles, 30d/90d/180d chunking, dedup & category rate limiter."""
    iv_5m, max_5m, lbl_5m = resolve_groww_interval(candle_interval="5m")
    assert (iv_5m, max_5m, lbl_5m) == ("5minute", 30, "5m")

    iv_15m, max_15m, lbl_15m = resolve_groww_interval(candle_interval="15minute")
    assert (iv_15m, max_15m, lbl_15m) == ("15minute", 90, "15m")

    iv_1d, max_1d, lbl_1d = resolve_groww_interval(candle_interval="1d")
    assert (iv_1d, max_1d, lbl_1d) == ("1day", 180, "1d")

    start = datetime(2026, 1, 1, 3, 45, tzinfo=timezone.utc)
    end = datetime(2026, 3, 15, 10, 0, tzinfo=timezone.utc)
    chunks_5m = build_groww_historical_chunks(start, end, max_days=30)
    assert len(chunks_5m) == 3
    for cs, ce in chunks_5m:
        assert (ce - cs) <= timedelta(days=30)

    limiter = GrowwCategoryRateLimiter()
    assert limiter.classify_path("/v1/token/api/access") == "auth"
    assert limiter.classify_path("/v1/historical/candles") == "live_data"
    assert limiter.classify_path("/v1/order/list") == "non_trading"

    # Mock GET /v1/historical/candles response and verify exact documented params & deduplication
    client = GrowwAPIClient(access_token="tok_valid")
    captured_calls: list[tuple[str, str, dict]] = []

    async def fake_request(method, path, params=None, **kwargs):
        captured_calls.append((method, path, dict(params or {})))
        return {
            "status": "SUCCESS",
            "payload": {
                "candles": [
                    [1765943100, 1250.0, 1255.0, 1249.0, 1254.0, 10000],
                    [1765943100, 1250.0, 1255.0, 1249.0, 1254.0, 10000],  # duplicate
                    [1765943400, 1254.0, 1260.0, 1253.0, 1258.0, 12000],
                ]
            },
        }

    with patch.object(client, "_request", side_effect=fake_request):
        candles = await client.get_historical_candles(
            "RELIANCE",
            start_time=datetime(2026, 12, 1, 3, 45, tzinfo=timezone.utc),
            end_time=datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc),
            candle_interval="5m",
            groww_symbol="NSE-RELIANCE",
        )
    assert len(captured_calls) == 1
    assert captured_calls[0][1] == "/v1/historical/candles"
    assert captured_calls[0][2]["groww_symbol"] == "NSE-RELIANCE"
    assert captured_calls[0][2]["candle_interval"] == "5minute"
    assert len(candles) == 2
    assert candles[0].source == "groww_historical_candles"


def test_groww_instrument_cash_equity_filter_and_strict_resolution():
    ok, reason = is_cash_equity_scanner_eligible(
        exchange="NSE", segment="CASH", instrument_type="EQ", series="EQ", company_name="Reliance Industries Ltd"
    )
    assert ok is True and reason == "ELIGIBLE_NSE_EQ"

    for kw, expected_substr in [
        ({"exchange": "NSE", "segment": "FNO", "instrument_type": "FUT", "series": "", "company_name": "NIFTY FUT"}, "NON_CASH"),
        ({"exchange": "NSE", "segment": "CASH", "instrument_type": "EQ", "series": "EQ", "company_name": "Nippon India ETF Nifty BeES"}, "ETF"),
        ({"exchange": "NSE", "segment": "CASH", "instrument_type": "EQ", "series": "BE", "company_name": "XYZ Ltd"}, "NON_EQ_SERIES"),
        ({"exchange": "NSE", "segment": "CASH", "instrument_type": "EQ", "series": "EQ", "company_name": "Halted Corp", "buy_allowed": False}, "TRADING_RESTRICTED"),
    ]:
        ok2, r2 = is_cash_equity_scanner_eligible(**kw)
        assert ok2 is False and expected_substr in r2

    db = _make_sqlite_session()
    with pytest.raises(ValueError, match="Unknown instrument mapping"):
        resolve_groww_instrument(db, "DOESNOTEXIST")
    db.close()


def test_groww_feed_distinguishes_illiquid_symbol_from_disconnected():
    mgr = GrowwFeedManager(MarketStreamHub())
    mgr.status = "CONNECTED"
    mgr.subscribe([{"exchange_token": "2885", "trading_symbol": "RELIANCE"}, {"exchange_token": "9999", "trading_symbol": "ILLIQUID"}])
    t0 = datetime(2026, 12, 18, 5, 0, tzinfo=timezone.utc)
    mgr.ingest_tick("9999", "ILLIQUID", "NSE", Decimal("100.00"), t0, received_at=t0)
    # 40s later, RELIANCE ticks so feed heartbeat is alive, while ILLIQUID had no trade
    t1 = t0 + timedelta(seconds=40)
    mgr.ingest_tick("2885", "RELIANCE", "NSE", Decimal("1250.00"), t1, received_at=t1)

    st_rel = mgr.get_instrument_feed_status("2885", now=t1 + timedelta(seconds=2))
    st_ill = mgr.get_instrument_feed_status("9999", now=t1 + timedelta(seconds=2))
    assert st_rel["feed_status"] == "ACTIVE" and st_rel["continuity_reliable"] is True
    assert st_ill["feed_status"] == "IDLE_NO_TRADE" and st_ill["continuity_reliable"] is True

    mgr.mark_disconnected("Socket dropped")
    st_disc = mgr.get_instrument_feed_status("2885", now=t1 + timedelta(seconds=5))
    assert st_disc["feed_status"] == "DISCONNECTED" and st_disc["continuity_reliable"] is False


def test_canonical_candle_engine_nse_anchoring_volume_deltas_and_reconciliation():
    # 1. NSE 09:15 IST anchoring across 1m, 3m, 5m, 10m, 15m, 30m, 60m, 1d
    ts_0917_ist = datetime(2026, 12, 18, 9, 17, 12, tzinfo=IST).astimezone(timezone.utc)
    b3 = align_nse_bucket_bounds(ts_0917_ist, "3m")
    assert b3 is not None and b3[0].astimezone(IST).strftime("%H:%M") == "09:15" and b3[1].astimezone(IST).strftime("%H:%M") == "09:18"

    ts_1020_ist = datetime(2026, 12, 18, 10, 20, 0, tzinfo=IST).astimezone(timezone.utc)
    b60 = align_nse_bucket_bounds(ts_1020_ist, "60m")
    assert b60 is not None and b60[0].astimezone(IST).strftime("%H:%M") == "10:15" and b60[1].astimezone(IST).strftime("%H:%M") == "11:15"

    # Weekend / holiday / pre-open rejected
    assert align_nse_bucket_bounds(datetime(2026, 12, 18, 9, 10, tzinfo=IST).astimezone(timezone.utc), "5m") is None
    assert align_nse_bucket_bounds(datetime(2026, 12, 20, 10, 0, tzinfo=IST).astimezone(timezone.utc), "5m") is None  # Sunday

    # 2. Cumulative quote volume delta validation (resets, negatives, missing snapshots, NULL != 0)
    t_base = datetime(2026, 12, 18, 9, 15, tzinfo=IST).astimezone(timezone.utc)
    snaps = [
        QuoteVolumeSnapshot(t_base, 1000),
        QuoteVolumeSnapshot(t_base + timedelta(minutes=1), 1500),  # +500 valid
        QuoteVolumeSnapshot(t_base + timedelta(minutes=2), 1200),  # negative -> rejected NULL
        QuoteVolumeSnapshot(t_base + timedelta(minutes=5), 2500),  # gap > 1.5x -> INCOMPLETE_SNAPSHOTS
        QuoteVolumeSnapshot(t_base + timedelta(minutes=6), None),  # missing -> NULL
    ]
    deltas = derive_volume_deltas_from_cumulative_quotes(snaps, expected_interval_seconds=60)
    assert deltas[1]["volume_delta"] == 500 and deltas[1]["volume_quality"] == "DERIVED_CUMULATIVE"
    assert deltas[2]["volume_delta"] is None and deltas[2]["volume_quality"] == "UNAVAILABLE"
    assert deltas[3]["volume_quality"] == "INCOMPLETE_SNAPSHOTS"
    assert deltas[4]["volume_delta"] is None and deltas[4]["volume_quality"] == "UNAVAILABLE"

    # 3. Provisional ticks never convert tick count into volume + out-of-order dropped
    ticks = [
        {"ltp": 100.0, "provider_timestamp": t_base + timedelta(seconds=10)},
        {"ltp": 101.0, "provider_timestamp": t_base + timedelta(seconds=5)},  # out of order
        {"ltp": 102.0, "provider_timestamp": t_base + timedelta(seconds=30)},
    ]
    prov, audit = build_provisional_candles_from_ticks("RELIANCE", "NSE", ticks, timeframe="5m", reference_now_utc=t_base + timedelta(minutes=6))
    assert len(prov) == 1 and prov[0].volume is None and prov[0].volume_quality == "UNAVAILABLE"
    assert audit["dropped_out_of_order"] == 1

    # 4. Reconciliation stores both versions without overwriting audit history & marks severe mismatch UNRELIABLE
    hist_ok = CanonicalCandle(
        symbol="RELIANCE", exchange="NSE", provider="groww_historical_candles", interval="5m",
        interval_start=prov[0].interval_start, interval_end=prov[0].interval_end,
        source_timestamp=prov[0].source_timestamp, ingestion_timestamp=prov[0].ingestion_timestamp,
        open=100.0, high=110.0, low=99.0, close=108.0, volume=50000, volume_quality="VERIFIED_DIRECT",
        is_complete=True, completeness_status="COMPLETE",
    )
    rec = reconcile_live_vs_historical_candles(prov, [hist_ok], price_tolerance_bps=10.0, severe_price_bps=50.0)
    assert rec["unreliable_count"] == 1
    assert rec["reconciled_candles"][0].previous_version_snapshot is not None
    assert rec["reconciled_candles"][0].correction_version == 2
    q = compute_candle_quality_score(rec["reconciled_candles"], min_completed_bars=1)
    assert q["ml_prediction_allowed"] is False

    # 5. Multi-TF resampling (5m -> 15m, partial marked FORMING)
    bars_5m = [
        CandleBar(timestamp=t_base + timedelta(minutes=5 * k), open=100 + k, high=102 + k, low=99 + k, close=101 + k, volume=1000, interval="5m", is_complete=True, volume_source="direct", source="groww_historical_candles")
        for k in range(4)  # 3 bars for 09:15-09:30 (complete) + 1 bar for 09:30-09:45 (forming)
    ]
    res_15 = resample_canonical_candles(bars_5m, symbol="RELIANCE", source_interval="5m", target_timeframe="15m", reference_now_utc=t_base + timedelta(minutes=21))
    assert len(res_15) == 2
    assert res_15[0].is_complete is True and res_15[0].volume == 3000
    assert res_15[1].is_complete is False and res_15[1].completeness_status == "PARTIAL_FORMING"


def test_strict_feature_manifest_rejection_and_one_way_slippage_consistency():
    """Reconciliation A & E: exact 33/42 feature counts, strict missing-feature rejection & exact 5 bps one-way slippage."""
    assert len(ENTRY_FEATURE_NAMES) == 33
    assert len(POSITION_EXTRA_FEATURE_NAMES) == 9
    assert len(EXIT_FEATURE_NAMES) == 42
    assert len(compute_feature_manifest_hash(ENTRY_FEATURE_NAMES)) == 16

    full_feat = {k: 0.1 for k in ENTRY_FEATURE_NAMES}
    vec = dict_to_vector_strict(full_feat, ENTRY_FEATURE_NAMES)
    assert len(vec) == 33

    broken = dict(full_feat)
    del broken["adx_14"]
    with pytest.raises(ValueError, match="missing 1 required feature"):
        dict_to_vector_strict(broken, ENTRY_FEATURE_NAMES)

    nan_feat = dict(full_feat)
    nan_feat["rsi_14"] = float("nan")
    with pytest.raises(ValueError, match="NaN/Inf"):
        dict_to_vector_strict(nan_feat, ENTRY_FEATURE_NAMES)

    # Exact one-way 5 bps (0.05%) slippage on BUY entry and SELL exit -> 0.10% round-trip (no double-counting!)
    raw = Decimal("1000.00")
    buy_fill = _apply_one_way_slippage(raw, "BUY", ONE_WAY_SLIPPAGE_BPS)
    sell_fill = _apply_one_way_slippage(raw, "SELL", ONE_WAY_SLIPPAGE_BPS)
    assert buy_fill == Decimal("1000.50")
    assert sell_fill == Decimal("999.50")
    assert (buy_fill - sell_fill) == Decimal("1.00")  # Exactly 10 bps = 0.10% round-trip


@pytest.mark.asyncio
async def test_risk_veto_final_decisions_ipft_and_alert_dedup():
    # 1. IPFT included in versioned Groww fee schedule
    chg = calculate_roundtrip_charges(Decimal("1000.00"), Decimal("1010.00"), 100, "BUY", "INTRADAY")
    assert chg.schedule_version == "groww_nse_cash_2026_v1"
    assert chg.ipft_charge > Decimal("0.00")

    # 2. Missing capital -> QUANTITY NOT AVAILABLE + REJECTED BY RISK
    unconf = RiskProfile(total_trading_capital=None, available_capital=None, max_risk_per_trade_amount=None)
    cand = TradeCandidateInput(
        symbol="RELIANCE", exchange="NSE", direction="BUY", strategy_code="orb_breakout_v1",
        entry_price=Decimal("1000.00"), stop_loss=Decimal("990.00"), stop_method="ORL",
        target_1=Decimal("1015.00"), target_2=Decimal("1030.00"),
    )
    res_unconf = evaluate_risk_and_trade_plan(cand, unconf)
    assert res_unconf.quantity_status == "QUANTITY NOT AVAILABLE"
    assert res_unconf.final_decision == "REJECTED BY RISK"

    # 3. OOD observation rejected even with valid capital
    valid_prof = RiskProfile(
        total_trading_capital=Decimal("100000"), available_capital=Decimal("100000"),
        max_risk_per_trade_amount=Decimal("1000"), min_net_rr_ratio=1.5,
    )
    cand_ood = TradeCandidateInput(
        symbol="RELIANCE", exchange="NSE", direction="BUY", strategy_code="orb_breakout_v1",
        entry_price=Decimal("1000.00"), stop_loss=Decimal("990.00"), stop_method="ORL",
        target_1=Decimal("1015.00"), target_2=Decimal("1035.00"), is_out_of_distribution=True,
    )
    res_ood = evaluate_risk_and_trade_plan(cand_ood, valid_prof)
    assert res_ood.approved is False and res_ood.final_decision == "REJECTED BY RISK"

    # 4. Valid candidate approved -> BUY CANDIDATE
    cand_ok = TradeCandidateInput(
        symbol="RELIANCE", exchange="NSE", direction="BUY", strategy_code="orb_breakout_v1",
        entry_price=Decimal("1000.00"), stop_loss=Decimal("990.00"), stop_method="ORL",
        target_1=Decimal("1015.00"), target_2=Decimal("1035.00"),
    )
    res_ok = evaluate_risk_and_trade_plan(cand_ok, valid_prof)
    assert res_ok.approved is True and res_ok.final_decision == "BUY CANDIDATE" and res_ok.quantity_status == "CALCULATED"

    # 5. Deduplicated alert dispatch with latency
    db = _make_sqlite_session()
    a1 = await dispatch_operational_alert(
        db, alert_type="STOP_BREACH", title="SIEMENS SL Touched", message="SL breached", symbol="SIEMENS",
        provider_timestamp=datetime.now(timezone.utc) - timedelta(seconds=2),
    )
    a2 = await dispatch_operational_alert(
        db, alert_type="STOP_BREACH", title="SIEMENS SL Touched", message="Duplicate", symbol="SIEMENS",
    )
    assert a1["dispatched"] is True and a1["delivery_latency_ms"] >= 1500
    assert a2["dispatched"] is False and a2["deduplicated"] is True
    db.close()


def test_siemens_4_scenarios_terminal_closed_state_no_post_close_exits():
    """Reconciliation C: once closed, subsequent rows MUST stay CLOSED with zero further exit actions."""
    recs = [
        {"timestamp_ist": "2026-12-17T09:25:00+05:30", "hhmm_ist": "09:25", "open": 3900, "high": 3922, "low": 3890, "close": 3917.6, "volume": 80000, "atr14": 17.2, "vwap": 3905.0, "ema9": 3910.0, "ema21": 3900.0, "strategy_state": "WATCH", "entry_ml_prob": 0.25, "exit_ml_prob": 0.45},
        {"timestamp_ist": "2026-12-17T09:30:00+05:30", "hhmm_ist": "09:30", "open": 3917, "high": 3948, "low": 3914, "close": 3940.1, "volume": 110000, "atr14": 18.0, "vwap": 3918.0, "ema9": 3920.0, "ema21": 3905.0, "strategy_state": "CONFIRMED BY RULES", "entry_ml_prob": 0.24, "exit_ml_prob": 0.55},
        {"timestamp_ist": "2026-12-17T09:35:00+05:30", "hhmm_ist": "09:35", "open": 3942, "high": 3988, "low": 3940, "close": 3984.6, "volume": 150000, "atr14": 20.0, "vwap": 3940.0, "ema9": 3940.0, "ema21": 3915.0, "strategy_state": "INVALIDATED", "entry_ml_prob": 0.22, "exit_ml_prob": 0.49},
        {"timestamp_ist": "2026-12-17T10:15:00+05:30", "hhmm_ist": "10:15", "open": 3933, "high": 3934, "low": 3882, "close": 3888.1, "volume": 180000, "atr14": 25.0, "vwap": 3930.0, "ema9": 3910.0, "ema21": 3912.0, "strategy_state": "INVALIDATED", "entry_ml_prob": 0.20, "exit_ml_prob": 0.52},
        {"timestamp_ist": "2026-12-17T11:00:00+05:30", "hhmm_ist": "11:00", "open": 3880, "high": 3885, "low": 3820, "close": 3824.0, "volume": 90000, "atr14": 24.0, "vwap": 3910.0, "ema9": 3870.0, "ema21": 3895.0, "strategy_state": "WATCH", "entry_ml_prob": 0.15, "exit_ml_prob": 0.40},
    ]
    sc_tgt = _simulate_independent_scenario(
        scenario_key="fixed_target_exit", scenario_label="Target Exit", symbol="SIEMENS",
        is_long=True, quantity=5, raw_entry_price=Decimal("3917.60"), init_sl=3896.91, init_tgt=3958.98, step_records=recs,
    )
    assert sc_tgt["final_status"] == "CLOSED"
    assert sc_tgt["closed_at_ist"] == "09:35"
    # Rows AFTER 09:35 (10:15 and 11:00) MUST be CLOSED, never EXIT FULL POSITION!
    assert sc_tgt["timeline"][3]["position_status"] == "CLOSED"
    assert sc_tgt["timeline"][3]["recommended_action"] == "CLOSED"
    assert sc_tgt["timeline"][3]["remaining_quantity"] == 0
    assert sc_tgt["timeline"][4]["recommended_action"] == "CLOSED"


def test_governance_readiness_and_daily_checklist_honesty():
    db = _make_sqlite_session()
    gov = get_governance_readiness_status(db, mode="DEMO_FEED")
    assert gov["live_order_execution_enabled"] is False
    assert gov["trading_system_status"] == "RESEARCH"
    assert gov["model_status"] != "ECONOMICALLY VALIDATED"

    ck = get_daily_startup_checklist(db)
    assert len(ck["steps"]) == 12
    assert ck["steps"][1]["banner"] == "TOKEN EXPIRED / INVALID"

    reg = get_complete_strategy_registry()
    assert reg["total_strategies"] == 20 and reg["long_count"] == 10 and reg["short_count"] == 10
    db.close()
