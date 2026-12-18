"""Central Provider Verification & Historical Candle Audit Service (v0.6.0 Part 3).

Verifies every provider response BEFORE candles enter indicators, strategies, ML training,
or replays. Never invents or silently repairs questionable provider observations.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.config import IST
from app.models.tables import DataQualityLog, ProviderHealthLog
from app.providers.base import NormalizedCandle
from app.quant.data_quality import get_nse_session_window

LAB_REFERENCE_SYMBOLS = [
    "SIEMENS",
    "RELIANCE",
    "TCS",
    "HDFCBANK",
    "INFY",
    "SBIN",
    "ICICIBANK",
    "BHARTIARTL",
    "LT",
    "AXISBANK",
    "ITC",
]


@dataclass
class ProviderVerificationReport:
    provider: str
    symbol: str
    exchange: str
    interval: str
    retrieval_timestamp_ist: str
    latest_observation_ist: str | None
    timezone_verified: str
    total_raw_candles: int
    valid_candles: int
    duplicate_candles: int
    missing_interval_gaps: int
    out_of_order_candles: int
    invalid_ohlc_candles: int
    abnormal_price_jumps: int
    missing_or_zero_volume_candles: int
    pre_open_or_post_close_candles: int
    is_stale: bool
    provider_available: bool
    status: str  # VERIFIED | WARNING | INVALID | STALE | UNAVAILABLE
    issues: list[str] = field(default_factory=list)
    redacted_audit_meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def verify_provider_candles(
    candles: list[NormalizedCandle],
    *,
    provider: str,
    symbol: str,
    exchange: str = "NSE",
    interval: str = "5m",
    expected_interval_minutes: int | None = None,
    max_single_bar_jump_pct: float = 10.0,
    check_staleness: bool = False,
    max_staleness_seconds: float = 600.0,
    now: datetime | None = None,
    redacted_meta: dict[str, Any] | None = None,
    db: Session | None = None,
) -> ProviderVerificationReport:
    """Audit raw normalized candles without mutating or fabricating any OHLCV field."""
    ref_now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    ret_ist = ref_now.astimezone(IST).isoformat()
    interval_min_map = {"1m": 1, "3m": 3, "5m": 5, "10m": 10, "15m": 15, "30m": 30, "60m": 60, "1d": 1440}
    exp_min = expected_interval_minutes or interval_min_map.get(interval, 5)
    issues: list[str] = []

    if not candles:
        rep = ProviderVerificationReport(
            provider=provider,
            symbol=symbol,
            exchange=exchange,
            interval=interval,
            retrieval_timestamp_ist=ret_ist,
            latest_observation_ist=None,
            timezone_verified="Asia/Kolkata",
            total_raw_candles=0,
            valid_candles=0,
            duplicate_candles=0,
            missing_interval_gaps=0,
            out_of_order_candles=0,
            invalid_ohlc_candles=0,
            abnormal_price_jumps=0,
            missing_or_zero_volume_candles=0,
            pre_open_or_post_close_candles=0,
            is_stale=True,
            provider_available=False,
            status="UNAVAILABLE",
            issues=["Provider returned 0 candles for requested symbol/interval."],
            redacted_audit_meta=redacted_meta or {},
        )
        _persist_audit(db, rep)
        return rep

    seen_ts: set[datetime] = set()
    prev_ts: datetime | None = None
    prev_close: float | None = None

    dup_cnt = 0
    gap_cnt = 0
    ooo_cnt = 0
    invalid_ohlc = 0
    jump_cnt = 0
    zero_vol_cnt = 0
    off_session_cnt = 0
    valid_cnt = 0

    for c in candles:
        ts_utc = c.timestamp.replace(tzinfo=timezone.utc) if c.timestamp.tzinfo is None else c.timestamp.astimezone(timezone.utc)
        ts_ist = ts_utc.astimezone(IST)
        o, h, l, cl = float(c.open), float(c.high), float(c.low), float(c.close)

        bar_invalid = False
        if o <= 0 or h <= 0 or l <= 0 or cl <= 0 or h < l or h < max(o, cl) or l > min(o, cl):
            invalid_ohlc += 1
            bar_invalid = True

        if ts_utc in seen_ts:
            dup_cnt += 1
            bar_invalid = True
        else:
            seen_ts.add(ts_utc)

        if prev_ts is not None:
            if ts_utc < prev_ts:
                ooo_cnt += 1
            elif interval != "1d" and ts_ist.date() == prev_ts.astimezone(IST).date():
                delta_min = (ts_utc - prev_ts).total_seconds() / 60.0
                if delta_min > exp_min * 1.15:
                    gap_cnt += max(1, int(round(delta_min / exp_min)) - 1)

        if prev_close is not None and prev_close > 0 and interval != "1d" and prev_ts is not None:
            if ts_ist.date() == prev_ts.astimezone(IST).date():
                jump_pct = abs(cl - prev_close) / prev_close * 100.0
                if jump_pct > max_single_bar_jump_pct:
                    jump_cnt += 1
                    issues.append(
                        f"Abnormal intraday jump ({jump_pct:.2f}% > {max_single_bar_jump_pct}%) at {ts_ist.strftime('%Y-%m-%d %H:%M IST')}"
                    )

        if c.volume is None or c.volume <= 0:
            zero_vol_cnt += 1

        if interval != "1d":
            win = get_nse_session_window(ts_ist.date())
            if not win.is_trading_day or not win.open_ist or not win.close_ist or ts_ist < win.open_ist or ts_ist >= win.close_ist:
                off_session_cnt += 1

        if not bar_invalid:
            valid_cnt += 1
        prev_ts = ts_utc
        prev_close = cl if cl > 0 else prev_close

    latest_ts = max(
        (c.timestamp.replace(tzinfo=timezone.utc) if c.timestamp.tzinfo is None else c.timestamp.astimezone(timezone.utc))
        for c in candles
    )
    is_stale = False
    if check_staleness:
        age_sec = (ref_now - latest_ts).total_seconds()
        if age_sec > max_staleness_seconds:
            is_stale = True
            issues.append(f"Latest observation is stale ({int(age_sec)}s old > {int(max_staleness_seconds)}s).")

    if dup_cnt:
        issues.append(f"{dup_cnt} duplicate candle timestamp(s) detected.")
    if ooo_cnt:
        issues.append(f"{ooo_cnt} out-of-order candle(s) detected.")
    if invalid_ohlc:
        issues.append(f"{invalid_ohlc} candle(s) failed OHLC mathematical integrity.")
    if gap_cnt:
        issues.append(f"{gap_cnt} missing {interval} interval gap(s) detected within trading sessions.")
    if zero_vol_cnt:
        issues.append(f"{zero_vol_cnt} candle(s) had missing or zero volume (retained honestly without fabrication).")
    if off_session_cnt:
        issues.append(f"{off_session_cnt} pre-open (<09:15 IST) or post-close (>=15:30 IST) bar(s) flagged for continuous-candle exclusion.")

    if invalid_ohlc > 0 or ooo_cnt > 0:
        status = "INVALID"
    elif is_stale:
        status = "STALE"
    elif dup_cnt > 0 or gap_cnt > 0 or jump_cnt > 0 or zero_vol_cnt > 0 or off_session_cnt > 0:
        status = "WARNING"
    else:
        status = "VERIFIED"

    rep = ProviderVerificationReport(
        provider=provider,
        symbol=symbol,
        exchange=exchange,
        interval=interval,
        retrieval_timestamp_ist=ret_ist,
        latest_observation_ist=latest_ts.astimezone(IST).isoformat(),
        timezone_verified="Asia/Kolkata",
        total_raw_candles=len(candles),
        valid_candles=valid_cnt,
        duplicate_candles=dup_cnt,
        missing_interval_gaps=gap_cnt,
        out_of_order_candles=ooo_cnt,
        invalid_ohlc_candles=invalid_ohlc,
        abnormal_price_jumps=jump_cnt,
        missing_or_zero_volume_candles=zero_vol_cnt,
        pre_open_or_post_close_candles=off_session_cnt,
        is_stale=is_stale,
        provider_available=True,
        status=status,
        issues=issues,
        redacted_audit_meta=redacted_meta or {},
    )
    _persist_audit(db, rep)
    return rep


def _persist_audit(db: Session | None, rep: ProviderVerificationReport) -> None:
    if db is None:
        return
    db.add(
        ProviderHealthLog(
            provider=rep.provider[:32],
            component=f"verify_{rep.interval}"[:32],
            status="HEALTHY" if rep.status in ("VERIFIED", "WARNING") else ("DEGRADED" if rep.status == "STALE" else "DOWN"),
            message=f"{rep.exchange}:{rep.symbol} {rep.interval} -> {rep.status} ({rep.valid_candles}/{rep.total_raw_candles} valid)",
        )
    )
    if rep.issues:
        db.add(
            DataQualityLog(
                trading_symbol=rep.symbol,
                source=rep.provider[:64],
                issue_type=rep.status[:48],
                severity="ERROR" if rep.status in ("INVALID", "UNAVAILABLE") else "WARNING",
                details="; ".join(rep.issues)[:1000],
                signal_disabled=(rep.status in ("INVALID", "STALE", "UNAVAILABLE")),
            )
        )
    try:
        db.flush()
    except Exception:
        db.rollback()
