"""Unit & edge-case tests for Data Quality Gate, Indicators, Calendar, ORB & Initial 5+1 Strategies."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from app.config import IST
from app.quant.data_quality import (
    CandleBar,
    aggregate_candles,
    get_nse_session_window,
    run_data_quality_gate,
)
from app.quant.indicators import (
    compute_adx,
    compute_atr,
    compute_bollinger_bands,
    compute_ema,
    compute_operators_vs_retailers_research_proxy,
    compute_relative_volume,
    compute_rsi,
    compute_vwap,
)
from app.quant.strategies.ema_trend import evaluate_ema_trend
from app.quant.strategies.orb import (
    compute_opening_range_15m,
    evaluate_orb_breakout,
    evaluate_orb_retest,
)
from app.quant.strategies.short_term import evaluate_short_term_delivery
from app.quant.strategies.volume_breakout import evaluate_volume_breakout
from app.quant.strategies.vwap_pullback import evaluate_vwap_pullback


def _bar(dt_ist: datetime, o: float, h: float, l: float, c: float, v: int | None = 10000, complete: bool = True) -> CandleBar:
    return CandleBar(
        timestamp=dt_ist.astimezone(timezone.utc),
        open=o,
        high=h,
        low=l,
        close=c,
        volume=v,
        interval="5m",
        is_complete=complete,
        volume_source="direct" if v is not None else "unavailable",
        source="test_verified_fixture",
    )


def _session_start(d: date = date(2026, 12, 14)) -> datetime:
    return datetime(d.year, d.month, d.day, 9, 15, tzinfo=IST)


def test_nse_calendar_regular_holiday_weekend_and_special():
    reg = get_nse_session_window(date(2026, 12, 14))  # Monday
    assert reg.is_trading_day and not reg.is_special_session
    assert reg.open_ist.hour == 9 and reg.open_ist.minute == 15
    assert reg.or_end_ist.hour == 9 and reg.or_end_ist.minute == 30

    wknd = get_nse_session_window(date(2026, 12, 13))  # Sunday
    assert not wknd.is_trading_day

    hol = get_nse_session_window(date(2026, 12, 25))  # Christmas
    assert not hol.is_trading_day

    muhurat = get_nse_session_window(date(2026, 11, 8))
    assert muhurat.is_trading_day and muhurat.is_special_session
    assert muhurat.open_ist.hour == 18 and muhurat.or_end_ist.minute == 15


def test_data_quality_gate_edge_cases():
    t0 = _session_start()
    # Invalid OHLC (high < low)
    bad = [_bar(t0, 100, 95, 98, 99, 5000)]
    g_bad = run_data_quality_gate(bad)
    assert not g_bad.passed and g_bad.quality_status == "INVALID" and not g_bad.signal_allowed

    # Missing volume fails closed
    no_vol = [_bar(t0, 100, 102, 99, 101, None)]
    g_nv = run_data_quality_gate(no_vol, require_volume=True)
    assert not g_nv.passed and not g_nv.volume_available and not g_nv.signal_allowed

    # Duplicate timestamp & missing gap
    gap_bars = [
        _bar(t0, 100, 101, 99, 100.5, 1000),
        _bar(t0 + timedelta(minutes=15), 100.5, 102, 100, 101.5, 1200),
    ]
    g_gap = run_data_quality_gate(gap_bars, expected_interval_minutes=5)
    assert not g_gap.passed and g_gap.missing_intervals == 2

    # Stale data check
    stale_bars = [_bar(t0, 100, 101, 99, 100.5, 1000)]
    g_stale = run_data_quality_gate(stale_bars, check_freshness=True, now=t0 + timedelta(hours=2))
    assert not g_stale.passed and g_stale.quality_status == "STALE"


def test_aligned_candle_aggregation_marks_incomplete_buckets():
    t0 = _session_start()
    # 7 one-minute bars: first 5 complete one 5m bar, last 2 form an INCOMPLETE 5m bar
    bars_1m = [
        CandleBar(
            timestamp=(t0 + timedelta(minutes=i)).astimezone(timezone.utc),
            open=100 + i,
            high=101 + i,
            low=99 + i,
            close=100.5 + i,
            volume=1000,
            interval="1m",
            is_complete=True,
        )
        for i in range(7)
    ]
    agg = aggregate_candles(bars_1m, source_minutes=1, target_minutes=5)
    assert len(agg) == 2
    assert agg[0].is_complete is True and agg[0].volume == 5000 and agg[0].open == 100 and agg[0].close == 104.5
    assert agg[1].is_complete is False and agg[1].quality_status == "INCOMPLETE"


def test_indicators_known_values_and_missing_volume_vwap():
    t0 = _session_start()
    bars = [_bar(t0 + timedelta(minutes=5 * i), 100 + i, 102 + i, 99 + i, 101 + i, 1000 + i * 100) for i in range(35)]
    closes = [b.close for b in bars]
    ema9 = compute_ema(closes, 9)
    rsi = compute_rsi(closes, 14)
    atr = compute_atr(bars, 14)
    adx = compute_adx(bars, 14)
    bb = compute_bollinger_bands(closes, 20)
    vwap = compute_vwap(bars)

    assert ema9[-1] is not None and ema9[-1] > 120
    assert rsi[-1] is not None and rsi[-1] > 90  # Monotonically rising closes
    assert atr[-1] is not None and abs(atr[-1] - 3.0) < 0.05
    assert adx["adx"][-1] is not None and adx["adx"][-1] > 50
    assert bb["upper"][-1] > bb["middle"][-1] > bb["lower"][-1]
    assert vwap[-1] is not None

    # Missing volume -> VWAP must return None
    bars_no_vol = [_bar(t0, 100, 102, 99, 101, None)]
    assert compute_vwap(bars_no_vol)[0] is None


def test_orb_15m_breakout_incomplete_wick_missing_volume_and_confirmed():
    # Build 3 prior days of baseline volume at 09:30 IST (10,000 vol) so time-of-day RVOL works
    history: list[CandleBar] = []
    for day in (date(2026, 12, 9), date(2026, 12, 10), date(2026, 12, 11)):
        s = _session_start(day)
        for j in range(6):
            history.append(_bar(s + timedelta(minutes=5 * j), 100, 102, 99, 101, 10000))

    today = date(2026, 12, 14)
    s0 = _session_start(today)

    # 1. Incomplete OR (only 2 of 3 bars) -> WATCH, never confirmed
    inc_or = history + [
        _bar(s0, 100, 103, 99, 102, 12000),
        _bar(s0 + timedelta(minutes=5), 102, 104, 101, 103, 11000),
    ]
    assert not compute_opening_range_15m(inc_or, target_date=today).is_complete
    r_inc = evaluate_orb_breakout("RELIANCE", inc_or, target_date=today)
    assert r_inc.state == "WATCH"

    # Complete OR: ORH = 105.0, ORL = 99.0, Mid = 102.0
    or_bars = [
        _bar(s0, 100, 103, 99, 102, 12000),
        _bar(s0 + timedelta(minutes=5), 102, 105, 101, 104, 11000),
        _bar(s0 + timedelta(minutes=10), 104, 104.5, 100, 103, 10500),
    ]
    orb_box = compute_opening_range_15m(history + or_bars, target_date=today)
    assert orb_box.is_complete and orb_box.orh == 105.0 and orb_box.orl == 99.0 and orb_box.midpoint == 102.0

    # 2. Incomplete 5m breakout bar -> DEVELOPING
    r_dev = evaluate_orb_breakout(
        "RELIANCE",
        history + or_bars + [_bar(s0 + timedelta(minutes=15), 103, 106, 103, 105.5, 25000, complete=False)],
        target_date=today,
    )
    assert r_dev.state == "DEVELOPING"

    # 3. Wick-only breakout -> INVALIDATED
    r_wick = evaluate_orb_breakout(
        "RELIANCE",
        history + or_bars + [_bar(s0 + timedelta(minutes=15), 103, 106.5, 103, 104.8, 25000, complete=True)],
        target_date=today,
    )
    assert r_wick.state == "INVALIDATED"

    # 4. Breakout with MISSING volume -> NEVER CONFIRMED BY RULES
    r_novol = evaluate_orb_breakout(
        "RELIANCE",
        history + or_bars + [_bar(s0 + timedelta(minutes=15), 103, 106.0, 103, 105.8, None, complete=True)],
        target_date=today,
    )
    assert r_novol.state == "PENDING" and "VALIDATION REQUIRED" in (r_novol.status_banner or "")

    # 5. Valid completed 5m breakout with 2.2x time-of-day RVOL -> CONFIRMED BY RULES
    r_ok = evaluate_orb_breakout(
        "RELIANCE",
        history + or_bars + [_bar(s0 + timedelta(minutes=15), 103.5, 106.2, 103.5, 105.8, 22000, complete=True)],
        target_date=today,
    )
    assert r_ok.state == "CONFIRMED BY RULES" and r_ok.direction == "BUY"
    assert r_ok.stop_loss == 102.0 and r_ok.target_2 > r_ok.target_1 > r_ok.entry_reference


def test_orb_retest_confirmed_and_failed():
    today = date(2026, 12, 14)
    s0 = _session_start(today)
    history = [_bar(_session_start(date(2026, 12, 11)) + timedelta(minutes=5 * i), 100, 102, 99, 101, 10000) for i in range(15)]
    or_bars = [
        _bar(s0, 100, 103, 99, 102, 12000),
        _bar(s0 + timedelta(minutes=5), 102, 105, 101, 104, 11000),
        _bar(s0 + timedelta(minutes=10), 104, 104.5, 100, 103, 10500),
    ]
    # Breakout -> pullback touching ORH (105) -> green confirmation close above ORH with 1.8x volume
    retest_ok = [
        _bar(s0 + timedelta(minutes=15), 103.5, 106.5, 103.5, 106.0, 18000),
        _bar(s0 + timedelta(minutes=20), 106.0, 106.1, 105.05, 105.3, 9000),
        _bar(s0 + timedelta(minutes=25), 105.3, 106.8, 105.2, 106.5, 18500),
    ]
    res_ok = evaluate_orb_retest("RELIANCE", history + or_bars + retest_ok, target_date=today)
    assert res_ok.state == "CONFIRMED BY RULES" and res_ok.direction == "BUY"

    # Failed retest closing deep below ORH
    retest_fail = [
        _bar(s0 + timedelta(minutes=15), 103.5, 106.5, 103.5, 106.0, 18000),
        _bar(s0 + timedelta(minutes=20), 106.0, 106.0, 103.0, 103.5, 16000),
        _bar(s0 + timedelta(minutes=25), 103.5, 104.0, 102.8, 103.0, 14000),
    ]
    res_fail = evaluate_orb_retest("RELIANCE", history + or_bars + retest_fail, target_date=today)
    assert res_fail.state == "INVALIDATED"


def test_vwap_ema_volume_short_term_and_unverified_proxy():
    s0 = _session_start()
    trend_bars = [
        _bar(s0 + timedelta(minutes=5 * i), 100 + i * 0.4, 101 + i * 0.4, 99.5 + i * 0.4, 100.6 + i * 0.4, 10000)
        for i in range(28)
    ]
    ema_res = evaluate_ema_trend("TCS", trend_bars)
    assert ema_res.direction == "BUY"

    # Volume breakout bar
    vb_bars = trend_bars[:-1] + [_bar(s0 + timedelta(minutes=5 * 27), 111.0, 114.0, 110.8, 113.5, 30000)]
    vb_res = evaluate_volume_breakout("TCS", vb_bars)
    assert vb_res.state == "CONFIRMED BY RULES" and vb_res.direction == "BUY"

    vwap_res = evaluate_vwap_pullback("TCS", trend_bars)
    assert vwap_res.strategy_code == "vwap_pullback_v1"

    # Short-term delivery module: daily bars, earnings flag blocks confirmation
    daily = [
        _bar(datetime(2026, 11, 1, 9, 15, tzinfo=IST) + timedelta(days=i), 100 + i, 102 + i, 99 + i, 101 + i, 100000)
        for i in range(28)
    ]
    daily[-1] = _bar(datetime(2026, 11, 1, 9, 15, tzinfo=IST) + timedelta(days=27), 127, 132, 126.5, 131, 200000)
    st_ok = evaluate_short_term_delivery("INFY", daily, has_upcoming_earnings_event=False)
    assert st_ok.state == "CONFIRMED BY RULES" and st_ok.metadata["product"] == "DELIVERY_LONG_ONLY"
    st_earn = evaluate_short_term_delivery("INFY", daily, has_upcoming_earnings_event=True)
    assert st_earn.state != "CONFIRMED BY RULES"

    # Operators vs Retailers strictly unverified & excluded
    proxy = compute_operators_vs_retailers_research_proxy(trend_bars)
    assert proxy["label"] == "CUSTOM MARKET-PARTICIPATION PROXY — METHODOLOGY UNVERIFIED"
    assert proxy["excluded_from_live_signals"] is True
