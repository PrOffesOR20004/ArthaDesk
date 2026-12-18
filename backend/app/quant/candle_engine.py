"""Canonical Multi-Timeframe Candle Construction, Volume Validation & Reconciliation Engine (v0.6.1 Phase 2).

Key invariants:
- Intraday timeframes (1m, 3m, 5m, 10m, 15m, 30m, 60m) are strictly anchored to NSE 09:15:00 IST
  (never arbitrary UTC or midnight boundaries).
- All timestamps are stored internally in UTC with explicit IST presentation.
- Never fabricates OHLC values, never converts tick counts into traded volume, and never coerces
  NULL/unavailable volume into zero.
- Never generates candles across closed market hours, weekends, or NSE holidays.
- Preserves full audit trail when reconciling provisional live candles against official historical candles.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from app.config import IST
from app.quant.data_quality import CandleBar, get_nse_session_window

SUPPORTED_TIMEFRAMES_MINUTES: dict[str, int] = {
    "1m": 1,
    "3m": 3,
    "5m": 5,
    "10m": 10,
    "15m": 15,
    "30m": 30,
    "60m": 60,
    "1h": 60,
    "1d": 1440,
}


def normalize_timeframe(tf: str) -> str:
    clean = (tf or "5m").strip().lower()
    if clean in ("1h", "60m", "1hour"):
        return "60m"
    if clean in ("1day", "day", "d"):
        return "1d"
    if clean.endswith("minute"):
        clean = clean.replace("minute", "m")
    if clean not in SUPPORTED_TIMEFRAMES_MINUTES:
        raise ValueError(f"Unsupported timeframe '{tf}'. Supported: 1m, 3m, 5m, 10m, 15m, 30m, 60m, 1d.")
    return clean


def align_nse_bucket_bounds(
    ts_utc: datetime,
    timeframe: str,
) -> tuple[datetime, datetime, date] | None:
    """Anchor an observation timestamp to the exact NSE 09:15 IST session bucket.

    Returns (interval_start_utc, interval_end_utc, session_date_ist) or None if outside NSE trading session.
    """
    tf = normalize_timeframe(timeframe)
    if ts_utc.tzinfo is None:
        ts_utc = ts_utc.replace(tzinfo=timezone.utc)
    ts_ist = ts_utc.astimezone(IST)
    s_date = ts_ist.date()

    win = get_nse_session_window(s_date)
    if not win.is_trading_day or win.open_ist is None or win.close_ist is None:
        return None
    sess_open_ist, sess_close_ist = win.open_ist, win.close_ist

    if tf == "1d":
        return (
            sess_open_ist.astimezone(timezone.utc),
            sess_close_ist.astimezone(timezone.utc),
            s_date,
        )

    if ts_ist < sess_open_ist or ts_ist >= sess_close_ist:
        return None

    iv_mins = SUPPORTED_TIMEFRAMES_MINUTES[tf]
    elapsed_secs = (ts_ist - sess_open_ist).total_seconds()
    bucket_idx = int(elapsed_secs // (iv_mins * 60))
    b_start_ist = sess_open_ist + timedelta(minutes=bucket_idx * iv_mins)
    b_end_ist = min(sess_close_ist, b_start_ist + timedelta(minutes=iv_mins))
    return (
        b_start_ist.astimezone(timezone.utc),
        b_end_ist.astimezone(timezone.utc),
        s_date,
    )


@dataclass
class CanonicalCandle:
    symbol: str
    exchange: str
    provider: str
    interval: str
    interval_start: datetime  # UTC
    interval_end: datetime  # UTC
    source_timestamp: datetime  # UTC
    ingestion_timestamp: datetime  # UTC
    open: float
    high: float
    low: float
    close: float
    volume: int | None  # Actual volume or None (never coerced from None to 0)
    volume_quality: str  # VERIFIED_DIRECT | DERIVED_CUMULATIVE | INCOMPLETE_SNAPSHOTS | UNAVAILABLE
    is_complete: bool
    completeness_status: str  # COMPLETE | PARTIAL_FORMING | INCOMPLETE_GAP | RECONCILED | CORRECTED | UNRELIABLE
    source_event_count: int = 1
    missing_data_flag: bool = False
    correction_version: int = 1
    provider_latency_ms: float | None = None
    previous_version_snapshot: dict[str, Any] | None = None
    audit_notes: list[str] = field(default_factory=list)

    @property
    def is_valid_ohlc(self) -> bool:
        return (
            self.open > 0
            and self.high > 0
            and self.low > 0
            and self.close > 0
            and self.high >= max(self.open, self.close)
            and self.low <= min(self.open, self.close)
            and self.high >= self.low
            and (self.volume is None or self.volume >= 0)
        )

    def to_candle_bar(self) -> CandleBar:
        vol_src = "direct" if self.volume_quality in ("VERIFIED_DIRECT", "DERIVED_CUMULATIVE") and self.volume is not None else "unavailable"
        return CandleBar(
            timestamp=self.interval_start,
            open=self.open,
            high=self.high,
            low=self.low,
            close=self.close,
            volume=self.volume,
            interval=self.interval,
            is_complete=self.is_complete,
            volume_source=vol_src,
            source=self.provider,
            data_classification="LIVE" if "live" in self.provider else "HISTORICAL",
            quality_status="VALID" if (self.is_valid_ohlc and self.completeness_status != "UNRELIABLE") else "INVALID",
        )

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["interval_start"] = self.interval_start.isoformat()
        d["interval_end"] = self.interval_end.isoformat()
        d["interval_start_ist"] = self.interval_start.astimezone(IST).isoformat()
        d["interval_end_ist"] = self.interval_end.astimezone(IST).isoformat()
        d["source_timestamp"] = self.source_timestamp.isoformat()
        d["ingestion_timestamp"] = self.ingestion_timestamp.isoformat()
        d["status_label"] = "COMPLETED" if self.is_complete else "FORMING"
        d["is_valid_ohlc"] = self.is_valid_ohlc
        return d


@dataclass
class QuoteVolumeSnapshot:
    timestamp: datetime  # UTC
    cumulative_volume: int | None


def derive_volume_deltas_from_cumulative_quotes(
    snapshots: list[QuoteVolumeSnapshot],
    expected_interval_seconds: int = 60,
) -> list[dict[str, Any]]:
    """Safely derive per-interval volume deltas from cumulative day-volume snapshots.

    Rules:
    - Resets cleanly on a new IST session date.
    - Rejects negative increments (marks UNAVAILABLE + logs unexpected reset).
    - Flags missing snapshots when elapsed time > 1.5 * expected_interval_seconds (marks INCOMPLETE_SNAPSHOTS).
    - Never converts None into 0.
    """
    ordered = sorted(
        snapshots,
        key=lambda s: s.timestamp.replace(tzinfo=timezone.utc) if s.timestamp.tzinfo is None else s.timestamp,
    )
    results: list[dict[str, Any]] = []
    prev_date: date | None = None
    prev_cum: int | None = None
    prev_ts: datetime | None = None

    for snap in ordered:
        ts = snap.timestamp.replace(tzinfo=timezone.utc) if snap.timestamp.tzinfo is None else snap.timestamp
        s_date = ts.astimezone(IST).date()

        if s_date != prev_date:
            # New trading session reset
            prev_date = s_date
            prev_cum = snap.cumulative_volume
            prev_ts = ts
            results.append(
                {
                    "timestamp": ts.isoformat(),
                    "volume_delta": snap.cumulative_volume if (snap.cumulative_volume is not None and snap.cumulative_volume >= 0) else None,
                    "volume_quality": "DERIVED_CUMULATIVE" if (snap.cumulative_volume is not None and snap.cumulative_volume >= 0) else "UNAVAILABLE",
                    "note": "Session start cumulative volume snapshot." if snap.cumulative_volume is not None else "Missing opening volume snapshot.",
                }
            )
            continue

        if snap.cumulative_volume is None or prev_cum is None:
            prev_cum = snap.cumulative_volume if snap.cumulative_volume is not None else prev_cum
            prev_ts = ts
            results.append(
                {
                    "timestamp": ts.isoformat(),
                    "volume_delta": None,
                    "volume_quality": "UNAVAILABLE",
                    "note": "Missing cumulative volume snapshot — volume left NULL (not coerced to zero).",
                }
            )
            continue

        delta = snap.cumulative_volume - prev_cum
        gap_s = (ts - prev_ts).total_seconds() if prev_ts else 0.0

        if delta < 0:
            results.append(
                {
                    "timestamp": ts.isoformat(),
                    "volume_delta": None,
                    "volume_quality": "UNAVAILABLE",
                    "note": f"Negative cumulative volume delta ({prev_cum} -> {snap.cumulative_volume}) detected — rejected.",
                }
            )
            prev_cum = snap.cumulative_volume
            prev_ts = ts
            continue

        incomplete = gap_s > expected_interval_seconds * 1.5
        results.append(
            {
                "timestamp": ts.isoformat(),
                "volume_delta": int(delta),
                "volume_quality": "INCOMPLETE_SNAPSHOTS" if incomplete else "DERIVED_CUMULATIVE",
                "note": (
                    f"Gap of {int(gap_s)}s between volume snapshots (> {expected_interval_seconds}s) — volume delta spans missing observations."
                    if incomplete
                    else "Verified monotonic cumulative volume increment."
                ),
            }
        )
        prev_cum = snap.cumulative_volume
        prev_ts = ts

    return results


def build_provisional_candles_from_ticks(
    symbol: str,
    exchange: str,
    ticks: list[dict[str, Any]],
    timeframe: str = "5m",
    *,
    provider: str = "groww_live_canonical",
    reference_now_utc: datetime | None = None,
) -> tuple[list[CanonicalCandle], dict[str, int]]:
    """Construct provisional NSE 09:15 IST-anchored candles from timestamped live LTP events.

    Strictly:
    - Never infers volume from tick counts (`volume=None`, `volume_quality="UNAVAILABLE"` unless verified volume delta supplied).
    - Drops out-of-order / holiday / off-hours / non-positive-price events with explicit audit counts.
    """
    tf = normalize_timeframe(timeframe)
    now = reference_now_utc or datetime.now(timezone.utc)
    buckets: dict[datetime, dict[str, Any]] = {}
    audit = {
        "dropped_invalid_price": 0,
        "dropped_outside_session_or_holiday": 0,
        "dropped_out_of_order": 0,
        "dropped_duplicate": 0,
    }

    last_ts_seen: datetime | None = None
    last_price_seen: float | None = None

    for ev in ticks:
        px = float(ev.get("ltp") or ev.get("price") or 0.0)
        if px <= 0:
            audit["dropped_invalid_price"] += 1
            continue
        ts: datetime = ev["provider_timestamp"]
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        ing: datetime = ev.get("ingestion_timestamp") or now
        if ing.tzinfo is None:
            ing = ing.replace(tzinfo=timezone.utc)

        if last_ts_seen is not None:
            if ts < last_ts_seen:
                audit["dropped_out_of_order"] += 1
                continue
            if ts == last_ts_seen and px == last_price_seen:
                audit["dropped_duplicate"] += 1
                continue
        last_ts_seen = ts
        last_price_seen = px

        aligned = align_nse_bucket_bounds(ts, tf)
        if aligned is None:
            audit["dropped_outside_session_or_holiday"] += 1
            continue
        b_start, b_end, _s_date = aligned

        vol_val = ev.get("verified_volume_delta")
        if b_start not in buckets:
            buckets[b_start] = {
                "start": b_start,
                "end": b_end,
                "open": px,
                "high": px,
                "low": px,
                "close": px,
                "source_ts": ts,
                "ing_ts": ing,
                "count": 1,
                "vol": int(vol_val) if (vol_val is not None and int(vol_val) >= 0) else None,
                "vol_valid": vol_val is not None and int(vol_val) >= 0,
            }
        else:
            b = buckets[b_start]
            b["high"] = max(b["high"], px)
            b["low"] = min(b["low"], px)
            b["close"] = px
            b["source_ts"] = max(b["source_ts"], ts)
            b["ing_ts"] = max(b["ing_ts"], ing)
            b["count"] += 1
            if vol_val is not None and int(vol_val) >= 0 and b["vol_valid"]:
                b["vol"] = (b["vol"] or 0) + int(vol_val)
            elif vol_val is None:
                b["vol_valid"] = False
                b["vol"] = None

    candles: list[CanonicalCandle] = []
    for b_start in sorted(buckets.keys()):
        b = buckets[b_start]
        complete = now >= b["end"]
        lat_ms = max(0.0, (b["ing_ts"] - b["source_ts"]).total_seconds() * 1000.0)
        candles.append(
            CanonicalCandle(
                symbol=symbol.upper(),
                exchange=exchange.upper(),
                provider=provider,
                interval=tf,
                interval_start=b["start"],
                interval_end=b["end"],
                source_timestamp=b["source_ts"],
                ingestion_timestamp=b["ing_ts"],
                open=round(b["open"], 4),
                high=round(b["high"], 4),
                low=round(b["low"], 4),
                close=round(b["close"], 4),
                volume=b["vol"] if b["vol_valid"] else None,
                volume_quality="DERIVED_CUMULATIVE" if b["vol_valid"] else "UNAVAILABLE",
                is_complete=complete,
                completeness_status="COMPLETE" if complete else "PARTIAL_FORMING",
                source_event_count=b["count"],
                missing_data_flag=not b["vol_valid"],
                provider_latency_ms=round(lat_ms, 2),
                audit_notes=[] if b["vol_valid"] else ["LTP tick stream lacks verified volume; volume kept NULL."],
            )
        )
    return candles, audit


def resample_canonical_candles(
    bars: list[CandleBar],
    *,
    symbol: str,
    exchange: str = "NSE",
    source_interval: str = "5m",
    target_timeframe: str = "15m",
    provider: str = "canonical_resampled",
    reference_now_utc: datetime | None = None,
) -> list[CanonicalCandle]:
    """Resample verified lower-timeframe candles into NSE 09:15 IST-anchored higher timeframes.

    Never mixes across sessions, never creates holiday candles, marks incomplete buckets FORMING,
    and preserves NULL volume if any constituent bar lacks verified volume.
    """
    src_tf = normalize_timeframe(source_interval)
    tgt_tf = normalize_timeframe(target_timeframe)
    src_mins = SUPPORTED_TIMEFRAMES_MINUTES[src_tf]
    tgt_mins = SUPPORTED_TIMEFRAMES_MINUTES[tgt_tf]
    if tgt_mins < src_mins:
        raise ValueError(f"Cannot downsample {src_tf} into finer timeframe {tgt_tf}.")

    now = reference_now_utc or datetime.now(timezone.utc)
    dedup_src: dict[datetime, CandleBar] = {}
    for b in bars:
        ts = b.timestamp.replace(tzinfo=timezone.utc) if b.timestamp.tzinfo is None else b.timestamp
        if b.open <= 0 or b.high <= 0 or b.low <= 0 or b.close <= 0 or b.high < b.low:
            continue
        dedup_src[ts] = b

    buckets: dict[datetime, list[tuple[datetime, datetime, CandleBar]]] = {}
    for ts in sorted(dedup_src.keys()):
        b = dedup_src[ts]
        aligned = align_nse_bucket_bounds(ts, tgt_tf)
        if aligned is None:
            continue
        b_start, b_end, _s_date = aligned
        buckets.setdefault(b_start, []).append((b_start, b_end, b))

    out: list[CanonicalCandle] = []
    for b_start in sorted(buckets.keys()):
        items = buckets[b_start]
        b_end = items[0][1]
        sub_bars = [x[2] for x in items]
        expected_sub = max(1, int((b_end - b_start).total_seconds() // (src_mins * 60))) if tgt_tf != "1d" else len(sub_bars)

        o = sub_bars[0].open
        h = max(x.high for x in sub_bars)
        l = min(x.low for x in sub_bars)
        c = sub_bars[-1].close

        has_missing_vol = any(x.volume is None or x.volume_source == "unavailable" or x.volume < 0 for x in sub_bars)
        vol = None if has_missing_vol else int(sum(x.volume or 0 for x in sub_bars))
        all_sub_complete = all(x.is_complete for x in sub_bars)
        has_gap = (tgt_tf != "1d") and (len(sub_bars) < expected_sub) and (now >= b_end)
        is_complete = all_sub_complete and (now >= b_end) and (not has_gap)

        if has_gap:
            comp_status = "INCOMPLETE_GAP"
        elif not is_complete:
            comp_status = "PARTIAL_FORMING"
        else:
            comp_status = "COMPLETE"

        notes: list[str] = []
        if has_gap:
            notes.append(f"Expected {expected_sub} {src_tf} bars in {tgt_tf} bucket, received {len(sub_bars)}.")
        if has_missing_vol:
            notes.append("At least one constituent bar had missing volume; aggregated volume left NULL.")

        out.append(
            CanonicalCandle(
                symbol=symbol.upper(),
                exchange=exchange.upper(),
                provider=sub_bars[-1].source or provider,
                interval=tgt_tf,
                interval_start=b_start,
                interval_end=b_end,
                source_timestamp=sub_bars[-1].timestamp.replace(tzinfo=timezone.utc) if sub_bars[-1].timestamp.tzinfo is None else sub_bars[-1].timestamp,
                ingestion_timestamp=now,
                open=round(o, 4),
                high=round(h, 4),
                low=round(l, 4),
                close=round(c, 4),
                volume=vol,
                volume_quality="UNAVAILABLE" if has_missing_vol else "VERIFIED_DIRECT",
                is_complete=is_complete,
                completeness_status=comp_status,
                source_event_count=len(sub_bars),
                missing_data_flag=has_gap or has_missing_vol,
                audit_notes=notes,
            )
        )
    return out


def reconcile_live_vs_historical_candles(
    provisional_live: list[CanonicalCandle],
    official_historical: list[CanonicalCandle],
    *,
    price_tolerance_bps: float = 10.0,
    severe_price_bps: float = 50.0,
    volume_tolerance_pct: float = 5.0,
) -> dict[str, Any]:
    """Reconcile provisional live candles against official historical candles without overwriting audit history."""
    hist_map: dict[datetime, CanonicalCandle] = {c.interval_start: c for c in official_historical}
    reconciled: list[CanonicalCandle] = []
    discrepancies: list[dict[str, Any]] = []
    matched = 0
    corrected = 0
    unreliable = 0

    for live_c in provisional_live:
        hist_c = hist_map.get(live_c.interval_start)
        if hist_c is None:
            reconciled.append(live_c)
            continue

        ref_p = max(1e-6, hist_c.close)
        max_diff_bps = max(
            abs(live_c.open - hist_c.open) / ref_p * 10000.0,
            abs(live_c.high - hist_c.high) / ref_p * 10000.0,
            abs(live_c.low - hist_c.low) / ref_p * 10000.0,
            abs(live_c.close - hist_c.close) / ref_p * 10000.0,
        )
        vol_diff_pct: float | None = None
        if live_c.volume is not None and hist_c.volume is not None and hist_c.volume > 0:
            vol_diff_pct = abs(live_c.volume - hist_c.volume) / hist_c.volume * 100.0

        price_mismatch = max_diff_bps > price_tolerance_bps
        vol_mismatch = (vol_diff_pct is not None and vol_diff_pct > volume_tolerance_pct) or (
            live_c.volume is None and hist_c.volume is not None
        )

        if not price_mismatch and not vol_mismatch:
            matched += 1
            reconciled.append(
                CanonicalCandle(
                    **{
                        **asdict(hist_c),
                        "completeness_status": "RECONCILED",
                        "correction_version": live_c.correction_version,
                        "audit_notes": ["Provisional live candle matched official historical candle within tolerance."],
                    }
                )
            )
            continue

        severe = max_diff_bps >= severe_price_bps
        prev_snapshot = {
            "provider": live_c.provider,
            "open": live_c.open,
            "high": live_c.high,
            "low": live_c.low,
            "close": live_c.close,
            "volume": live_c.volume,
            "volume_quality": live_c.volume_quality,
            "correction_version": live_c.correction_version,
        }
        new_status = "UNRELIABLE" if severe else "CORRECTED"
        if severe:
            unreliable += 1
        else:
            corrected += 1

        disc = {
            "symbol": live_c.symbol,
            "interval": live_c.interval,
            "interval_start_ist": live_c.interval_start.astimezone(IST).isoformat(),
            "max_ohlc_diff_bps": round(max_diff_bps, 2),
            "volume_diff_pct": round(vol_diff_pct, 2) if vol_diff_pct is not None else None,
            "severity": "SEVERE_UNRELIABLE" if severe else "MATERIAL_CORRECTED",
            "provisional_live": prev_snapshot,
            "official_historical": {
                "provider": hist_c.provider,
                "open": hist_c.open,
                "high": hist_c.high,
                "low": hist_c.low,
                "close": hist_c.close,
                "volume": hist_c.volume,
                "volume_quality": hist_c.volume_quality,
            },
        }
        discrepancies.append(disc)
        reconciled.append(
            CanonicalCandle(
                **{
                    **asdict(hist_c),
                    "completeness_status": new_status,
                    "correction_version": live_c.correction_version + 1,
                    "missing_data_flag": severe,
                    "previous_version_snapshot": prev_snapshot,
                    "audit_notes": [
                        f"Reconciliation discrepancy ({round(max_diff_bps, 2)} bps OHLC diff): marked {new_status}; original live version preserved in previous_version_snapshot."
                    ],
                }
            )
        )

    return {
        "total_live_evaluated": len(provisional_live),
        "matched_count": matched,
        "corrected_count": corrected,
        "unreliable_count": unreliable,
        "discrepancies": discrepancies,
        "reconciled_candles": reconciled,
    }


def compute_candle_quality_score(
    candles: list[CanonicalCandle],
    *,
    require_volume: bool = True,
    min_completed_bars: int = 26,
) -> dict[str, Any]:
    """Compute a per-instrument/interval 0..100 candle quality score and gate ML predictions."""
    if not candles:
        return {
            "score": 0.0,
            "grade": "UNAVAILABLE",
            "ml_prediction_allowed": False,
            "blocking_reasons": ["NO_CANDLES_AVAILABLE"],
            "completed_bars": 0,
            "total_bars": 0,
        }

    total = len(candles)
    completed = [c for c in candles if c.is_complete]
    invalid_ohlc = sum(1 for c in candles if not c.is_valid_ohlc)
    unreliable = sum(1 for c in candles if c.completeness_status == "UNRELIABLE")
    gaps = sum(1 for c in candles if c.completeness_status == "INCOMPLETE_GAP")
    missing_vol = sum(1 for c in completed if c.volume is None or c.volume_quality == "UNAVAILABLE")

    score = 100.0
    blocking: list[str] = []

    if invalid_ohlc > 0:
        score -= min(60.0, invalid_ohlc * 25.0)
        blocking.append(f"INVALID_OHLC_BARS ({invalid_ohlc})")
    if unreliable > 0:
        score -= min(50.0, unreliable * 20.0)
        blocking.append(f"UNRELIABLE_RECONCILIATION ({unreliable})")
    if len(completed) < min_completed_bars:
        score -= 30.0
        blocking.append(f"INSUFFICIENT_COMPLETED_BARS ({len(completed)} < {min_completed_bars})")
    gap_ratio = gaps / max(1, total)
    if gap_ratio > 0.05:
        score -= min(25.0, gap_ratio * 100.0)
        blocking.append(f"EXCESSIVE_INTERVAL_GAPS ({gaps}/{total})")
    elif gaps > 0:
        score -= min(10.0, gaps * 2.0)

    vol_missing_ratio = missing_vol / max(1, len(completed))
    if require_volume and vol_missing_ratio > 0.20:
        score -= 25.0
        blocking.append(f"MISSING_REQUIRED_VOLUME ({missing_vol}/{len(completed)} bars)")
    elif missing_vol > 0:
        score -= min(10.0, vol_missing_ratio * 20.0)

    score = round(max(0.0, min(100.0, score)), 1)
    grade = "HIGH" if score >= 85 and not blocking else ("DEGRADED" if score >= 60 and not blocking else "BLOCKED")
    return {
        "score": score,
        "grade": grade,
        "ml_prediction_allowed": len(blocking) == 0 and score >= 60.0,
        "blocking_reasons": blocking,
        "completed_bars": len(completed),
        "total_bars": total,
        "invalid_ohlc_count": invalid_ohlc,
        "unreliable_count": unreliable,
        "gap_count": gaps,
        "missing_volume_count": missing_vol,
    }
