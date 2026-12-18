"""Data Quality Gate, NSE Exchange Calendar, and Session-Aligned Candle Aggregation (Spec §13, §16)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any

from app.config import IST

# Configurable NSE holiday dates (YYYY-MM-DD) & special sessions (e.g. Muhurat Trading)
NSE_HOLIDAYS_2026: set[date] = {
    date(2026, 1, 26),  # Republic Day
    date(2026, 3, 3),   # Holi
    date(2026, 3, 26),  # Shri Ram Navami
    date(2026, 3, 31),  # Mahavir Jayanti
    date(2026, 4, 3),   # Good Friday
    date(2026, 4, 14),  # Dr. Baba Saheb Ambedkar Jayanti
    date(2026, 5, 1),   # Maharashtra Day
    date(2026, 8, 15),  # Independence Day
    date(2026, 10, 2),  # Mahatma Gandhi Jayanti
    date(2026, 10, 20), # Dussehra
    date(2026, 11, 10), # Diwali Balipratipada
    date(2026, 11, 24), # Guru Nanak Jayanti
    date(2026, 12, 25), # Christmas
}

# Special sessions map: date -> (open_time_ist, close_time_ist, label)
NSE_SPECIAL_SESSIONS: dict[date, tuple[time, time, str]] = {
    date(2026, 11, 8): (time(18, 0), time(19, 0), "Diwali Muhurat Trading"),
}

REGULAR_OPEN_IST = time(9, 15)
REGULAR_CLOSE_IST = time(15, 30)
PREOPEN_START_IST = time(9, 0)
POSTCLOSE_END_IST = time(16, 0)
SUPPORTED_REGULAR_INTERVALS_MINUTES = (1, 3, 5, 10, 15, 30, 60)


def get_pre_open_subphase(ref_ist: datetime) -> dict[str, Any] | None:
    """Return authoritative NSE equity pre-open call-auction subphase (09:00–09:15 IST)."""
    t = ref_ist.astimezone(IST).time()
    if t < PREOPEN_START_IST or t >= REGULAR_OPEN_IST:
        return None
    if t < time(9, 5):
        return {
            "subphase": "PRE_OPEN_ORDER_COLLECTION",
            "label": "09:00–09:05 IST · Initial Order Collection",
            "order_entry_allowed": True,
            "random_close_risk": False,
            "note": "Initial pre-open order entry; no ordinary continuous candles permitted.",
        }
    if t < time(9, 10):
        return {
            "subphase": "PRE_OPEN_RESTRICTED_COLLECTION",
            "label": "09:05–09:10 IST · Restricted Order Collection (Random Close Window)",
            "order_entry_allowed": True,
            "random_close_risk": True,
            "note": "NSE enforces random close between 09:07 and 09:08 IST; no ordinary continuous candles permitted.",
        }
    if t < time(9, 12):
        return {
            "subphase": "PRE_OPEN_PRICE_DISCOVERY",
            "label": "09:10–09:12 IST · Equilibrium Price Discovery & Order Matching",
            "order_entry_allowed": False,
            "random_close_risk": False,
            "note": "Order matching & final IEP/IEQ discovery underway; continuous trading begins at 09:15 IST.",
        }
    return {
        "subphase": "PRE_OPEN_TRANSITION",
        "label": "09:12–09:15 IST · Transition to Continuous Trading Session",
        "order_entry_allowed": False,
        "random_close_risk": False,
        "note": "Unmatched limit orders carry into continuous session at 09:15 IST.",
    }


@dataclass
class CandleBar:
    """Pure quant candle structure decoupled from ORM & provider schemas."""

    timestamp: datetime  # Always tz-aware (UTC or IST)
    open: float
    high: float
    low: float
    close: float
    volume: int | None
    interval: str = "5m"
    is_complete: bool = True
    volume_source: str = "direct"
    source: str = "groww_historical_range"
    data_classification: str = "HISTORICAL"
    quality_status: str = "VALID"


@dataclass
class SessionWindow:
    session_date: date
    is_trading_day: bool
    is_special_session: bool
    label: str
    open_ist: datetime | None
    close_ist: datetime | None
    or_end_ist: datetime | None  # First 15 minutes from session open


@dataclass
class QualityGateReport:
    passed: bool
    quality_status: str  # VALID / STALE / INCOMPLETE / INVALID
    issues: list[str] = field(default_factory=list)
    missing_intervals: int = 0
    volume_available: bool = True
    signal_allowed: bool = True


def get_nse_session_window(
    session_date: date,
    or_minutes: int = 15,
    extra_holidays: set[date] | None = None,
    special_sessions: dict[date, tuple[time, time, str]] | None = None,
) -> SessionWindow:
    """Return authoritative NSE cash session timings for a given date."""
    specials = {**NSE_SPECIAL_SESSIONS, **(special_sessions or {})}
    if session_date in specials:
        o_t, c_t, label = specials[session_date]
        o_dt = datetime.combine(session_date, o_t, tzinfo=IST)
        c_dt = datetime.combine(session_date, c_t, tzinfo=IST)
        return SessionWindow(
            session_date=session_date,
            is_trading_day=True,
            is_special_session=True,
            label=label,
            open_ist=o_dt,
            close_ist=c_dt,
            or_end_ist=o_dt + timedelta(minutes=or_minutes),
        )

    holidays = NSE_HOLIDAYS_2026 | (extra_holidays or set())
    if session_date.weekday() >= 5:
        return SessionWindow(session_date, False, False, "Weekend (Market Closed)", None, None, None)
    if session_date in holidays:
        return SessionWindow(session_date, False, False, "NSE Exchange Holiday", None, None, None)

    o_dt = datetime.combine(session_date, REGULAR_OPEN_IST, tzinfo=IST)
    c_dt = datetime.combine(session_date, REGULAR_CLOSE_IST, tzinfo=IST)
    return SessionWindow(
        session_date=session_date,
        is_trading_day=True,
        is_special_session=False,
        label="Regular NSE Cash Session",
        open_ist=o_dt,
        close_ist=c_dt,
        or_end_ist=o_dt + timedelta(minutes=or_minutes),
    )


def get_next_session_open_ist(ref_ist: datetime) -> datetime:
    """Return the next upcoming NSE session open datetime in IST (skipping weekends & holidays)."""
    today_win = get_nse_session_window(ref_ist.date())
    if today_win.is_trading_day and today_win.open_ist and ref_ist < today_win.open_ist:
        return today_win.open_ist
    probe = ref_ist.date() + timedelta(days=1)
    for _ in range(15):
        win = get_nse_session_window(probe)
        if win.is_trading_day and win.open_ist:
            return win.open_ist
        probe += timedelta(days=1)
    return datetime.combine(ref_ist.date() + timedelta(days=1), REGULAR_OPEN_IST, tzinfo=IST)


def get_market_phase(now: datetime | None = None) -> dict[str, Any]:
    """Single authoritative Asia/Kolkata NSE equity exchange-session status service.

    Used identically by the application header, Demo Feed Monitor, DemoFeedPoller, and Market Overview.
    Rules for normal NSE equity trading days:
      - 00:00:00–08:59:59 IST -> CLOSED_OVERNIGHT ("CLOSED / OVERNIGHT")  [NEVER PRE_MARKET!]
      - 09:00:00–09:14:59 IST -> PRE_OPEN ("PRE-OPEN")
      - 09:15:00–09:29:59 IST -> OPENING_RANGE_OBSERVATION ("LIVE · ORB WINDOW", is_open=True)
      - 09:30:00–15:29:59 IST -> LIVE_SESSION ("LIVE SESSION", is_open=True)
      - 15:30:00–15:59:59 IST -> POST_CLOSE ("POST-CLOSE")
      - 16:00:00–23:59:59 IST -> CLOSED_OVERNIGHT ("CLOSED / OVERNIGHT")
    """
    ref_ist = (now or datetime.now(timezone.utc)).astimezone(IST)
    window = get_nse_session_window(ref_ist.date())
    next_open = get_next_session_open_ist(ref_ist)

    if not window.is_trading_day or not window.open_ist or not window.close_ist:
        is_weekend = ref_ist.date().weekday() >= 5
        return {
            "phase": "MARKET_CLOSED",
            "display_label": "CLOSED (WEEKEND)" if is_weekend else "CLOSED (HOLIDAY)",
            "label": window.label,
            "reason": window.label,
            "is_open": False,
            "is_opening_range": False,
            "is_special_session": False,
            "timezone": "Asia/Kolkata",
            "ist_time": ref_ist.isoformat(),
            "session_open": None,
            "session_close": None,
            "next_session_open_ist": next_open.isoformat(),
        }

    preopen = (
        window.open_ist - timedelta(minutes=15)
        if window.is_special_session
        else datetime.combine(ref_ist.date(), PREOPEN_START_IST, tzinfo=IST)
    )
    postclose_end = (
        window.close_ist + timedelta(minutes=30)
        if window.is_special_session
        else datetime.combine(ref_ist.date(), POSTCLOSE_END_IST, tzinfo=IST)
    )

    if ref_ist < preopen:
        phase = "CLOSED_OVERNIGHT"
        display_label = "CLOSED / OVERNIGHT"
        reason = f"NSE closed overnight; pre-open begins at {preopen.strftime('%H:%M')} IST, regular session at {window.open_ist.strftime('%H:%M')} IST."
    elif preopen <= ref_ist < window.open_ist:
        phase = "PRE_OPEN"
        display_label = "PRE-OPEN (09:00–09:15)" if not window.is_special_session else "PRE-OPEN (SPECIAL)"
        reason = f"NSE pre-open order collection ({preopen.strftime('%H:%M')}–{window.open_ist.strftime('%H:%M')} IST)."
    elif window.open_ist <= ref_ist < (window.or_end_ist or window.open_ist):
        phase = "OPENING_RANGE_OBSERVATION"
        display_label = "LIVE · ORB WINDOW"
        reason = "Regular NSE session open (first 15m Opening Range formation)."
    elif window.open_ist <= ref_ist <= window.close_ist:
        phase = "SPECIAL_SESSION" if window.is_special_session else "LIVE_SESSION"
        display_label = window.label.upper() if window.is_special_session else "LIVE SESSION"
        reason = f"{window.label} active ({window.open_ist.strftime('%H:%M')}–{window.close_ist.strftime('%H:%M')} IST)."
    elif window.close_ist < ref_ist < postclose_end:
        phase = "POST_CLOSE"
        display_label = "POST-CLOSE"
        reason = f"Regular NSE session closed at {window.close_ist.strftime('%H:%M')} IST (post-close window)."
    else:
        phase = "CLOSED_OVERNIGHT"
        display_label = "CLOSED / OVERNIGHT"
        reason = f"NSE closed overnight; next session opens {next_open.strftime('%d %b %H:%M')} IST."

    pre_open_sub = get_pre_open_subphase(ref_ist) if (phase == "PRE_OPEN" and not window.is_special_session) else None
    return {
        "phase": phase,
        "display_label": display_label,
        "label": window.label,
        "reason": reason,
        "is_open": phase in ("OPENING_RANGE_OBSERVATION", "LIVE_SESSION", "SPECIAL_SESSION"),
        "is_pre_open": phase == "PRE_OPEN",
        "pre_open_subphase": pre_open_sub["subphase"] if pre_open_sub else None,
        "pre_open_subphase_info": pre_open_sub,
        "is_opening_range": phase == "OPENING_RANGE_OBSERVATION",
        "is_special_session": window.is_special_session,
        "timezone": "Asia/Kolkata",
        "ist_time": ref_ist.isoformat(),
        "session_open": window.open_ist.isoformat(),
        "session_close": window.close_ist.isoformat(),
        "next_session_open_ist": next_open.isoformat(),
    }


def filter_continuous_session_bars(candles: list[CandleBar]) -> tuple[list[CandleBar], dict[str, int]]:
    """Strictly exclude pre-open (< 09:15 IST) & post-close (>= 15:30 IST) bars, reject invalid OHLC, dedup & sort."""
    dropped = {"pre_open_excluded": 0, "post_close_excluded": 0, "invalid_ohlc": 0, "duplicates": 0}
    by_ts: dict[datetime, CandleBar] = {}
    for bar in sorted(candles, key=lambda c: c.timestamp):
        if validate_candle(bar):
            dropped["invalid_ohlc"] += 1
            continue
        ts_ist = bar.timestamp.astimezone(IST)
        win = get_nse_session_window(ts_ist.date())
        if not win.is_trading_day or not win.open_ist or not win.close_ist:
            dropped["post_close_excluded"] += 1
            continue
        if ts_ist < win.open_ist:
            dropped["pre_open_excluded"] += 1
            continue
        if ts_ist >= win.close_ist:
            dropped["post_close_excluded"] += 1
            continue
        ts_u = bar.timestamp.astimezone(timezone.utc)
        if ts_u in by_ts:
            dropped["duplicates"] += 1
            continue
        by_ts[ts_u] = bar
    return [by_ts[k] for k in sorted(by_ts.keys())], dropped


def validate_candle(candle: CandleBar) -> list[str]:
    """Validate single OHLCV candle mathematical and provenance integrity."""
    issues: list[str] = []
    if candle.open <= 0 or candle.high <= 0 or candle.low <= 0 or candle.close <= 0:
        issues.append("Non-positive OHLC price detected")
    if candle.high < candle.low:
        issues.append(f"Invalid OHLC: high ({candle.high}) < low ({candle.low})")
    if candle.high < max(candle.open, candle.close):
        issues.append("Invalid OHLC: high below open/close")
    if candle.low > min(candle.open, candle.close):
        issues.append("Invalid OHLC: low above open/close")
    if candle.volume is not None and candle.volume < 0:
        issues.append("Negative volume detected")
    if candle.timestamp.tzinfo is None:
        issues.append("Timestamp missing timezone awareness")
    return issues


def run_data_quality_gate(
    candles: list[CandleBar],
    expected_interval_minutes: int = 5,
    require_volume: bool = True,
    check_freshness: bool = False,
    now: datetime | None = None,
    max_staleness_seconds: float = 360.0,
) -> QualityGateReport:
    """Enforce 'No Data, No Signal' (Spec §16). Fails closed on invalid/stale/missing data."""
    if not candles:
        return QualityGateReport(
            passed=False,
            quality_status="INCOMPLETE",
            issues=["No candles available"],
            volume_available=False,
            signal_allowed=False,
        )

    issues: list[str] = []
    missing_intervals = 0
    volume_available = True
    seen_ts: set[datetime] = set()
    prev_ts: datetime | None = None

    for idx, bar in enumerate(candles):
        bar_issues = validate_candle(bar)
        if bar_issues:
            issues.extend([f"Bar {idx} ({bar.timestamp.isoformat()}): {m}" for m in bar_issues])
        if bar.timestamp in seen_ts:
            issues.append(f"Duplicate candle timestamp: {bar.timestamp.isoformat()}")
        seen_ts.add(bar.timestamp)

        if prev_ts is not None:
            if bar.timestamp < prev_ts:
                issues.append(f"Out-of-order candle at {bar.timestamp.isoformat()}")
            elif bar.timestamp.astimezone(IST).date() == prev_ts.astimezone(IST).date():
                delta_mins = (bar.timestamp - prev_ts).total_seconds() / 60.0
                if delta_mins > expected_interval_minutes * 1.05:
                    gap = int(round(delta_mins / expected_interval_minutes)) - 1
                    missing_intervals += max(1, gap)
        prev_ts = bar.timestamp

        if bar.volume is None or bar.volume_source == "unavailable":
            volume_available = False

    if missing_intervals > 0:
        issues.append(f"Detected {missing_intervals} missing {expected_interval_minutes}m interval(s)")

    if require_volume and not volume_available:
        issues.append("Required volume data is missing or unavailable")

    if check_freshness:
        ref = now or datetime.now(timezone.utc)
        latest = candles[-1].timestamp.astimezone(timezone.utc)
        age = (ref - latest).total_seconds()
        if age > max_staleness_seconds:
            issues.append(f"Data is stale ({int(age)}s old > {int(max_staleness_seconds)}s limit)")
            return QualityGateReport(
                passed=False,
                quality_status="STALE",
                issues=issues,
                missing_intervals=missing_intervals,
                volume_available=volume_available,
                signal_allowed=False,
            )

    if any("Invalid OHLC" in i or "Non-positive" in i or "Out-of-order" in i for i in issues):
        return QualityGateReport(
            passed=False,
            quality_status="INVALID",
            issues=issues,
            missing_intervals=missing_intervals,
            volume_available=volume_available,
            signal_allowed=False,
        )

    if issues:
        return QualityGateReport(
            passed=False,
            quality_status="INCOMPLETE",
            issues=issues,
            missing_intervals=missing_intervals,
            volume_available=volume_available,
            signal_allowed=False,
        )

    return QualityGateReport(
        passed=True,
        quality_status="VALID",
        issues=[],
        missing_intervals=0,
        volume_available=volume_available,
        signal_allowed=True,
    )


def aggregate_candles(
    candles: list[CandleBar],
    source_minutes: int,
    target_minutes: int,
) -> list[CandleBar]:
    """Aggregate lower-interval candles (e.g., 1m -> 5m or 5m -> 15m) along NSE session boundaries.

    Marks a bucket `is_complete=True` ONLY when all expected constituent bars are present and complete.
    Never fabricates missing constituent bars.
    """
    if target_minutes <= source_minutes or target_minutes % source_minutes != 0:
        raise ValueError("target_minutes must be an integer multiple of source_minutes")

    expected_count = target_minutes // source_minutes
    buckets: dict[datetime, list[CandleBar]] = {}

    for bar in sorted(candles, key=lambda c: c.timestamp):
        if validate_candle(bar):
            continue
        ts_ist = bar.timestamp.astimezone(IST)
        window = get_nse_session_window(ts_ist.date())
        if not window.open_ist:
            continue
        mins_since_open = int((ts_ist - window.open_ist).total_seconds() // 60)
        if mins_since_open < 0:
            continue
        bucket_idx = mins_since_open // target_minutes
        bucket_start = window.open_ist + timedelta(minutes=bucket_idx * target_minutes)
        buckets.setdefault(bucket_start, []).append(bar)

    aggregated: list[CandleBar] = []
    for bucket_start in sorted(buckets.keys()):
        group = buckets[bucket_start]
        all_complete = len(group) == expected_count and all(b.is_complete for b in group)
        has_all_vol = all(b.volume is not None and b.volume_source != "unavailable" for b in group)
        agg_vol = sum(b.volume for b in group if b.volume is not None) if has_all_vol else None

        aggregated.append(
            CandleBar(
                timestamp=bucket_start.astimezone(timezone.utc),
                open=group[0].open,
                high=max(b.high for b in group),
                low=min(b.low for b in group),
                close=group[-1].close,
                volume=agg_vol,
                interval=f"{target_minutes}m",
                is_complete=all_complete,
                volume_source="aggregated" if has_all_vol else "unavailable",
                source=group[0].source,
                data_classification=group[0].data_classification,
                quality_status="VALID" if all_complete else "INCOMPLETE",
            )
        )
    return aggregated
