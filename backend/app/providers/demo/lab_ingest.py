"""Verified Multi-Month Historical Dataset Ingestion for ML & Strategy Laboratory (v0.6.0 Parts 3, 10, 11).

Fetches genuine Yahoo Finance Chart API v8 historical candles for SIEMENS.NS + 10 NSE leaders + NIFTY 50:
- 5m (range='60d'): ~40 trading sessions (~2,800-3,000 bars/symbol) for walk-forward ML training & OOS testing
- 15m (range='60d'): multi-month swing/intraday confirmation
- 1m (range='5d'): fine-grained resolution for SIEMENS reversal & ORB micro-verification
- 1d (range='1y'): daily trend, PDH/PDL, and EMA 200 context

Every symbol/interval passes through verify_provider_candles() before persisting into PostgreSQL.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.config import IST
from app.models.tables import InstrumentMaster, OHLCVCandle
from app.providers.demo.yahoo_client import DemoMarketDataProvider, map_to_yahoo_ticker
from app.providers.verifier import LAB_REFERENCE_SYMBOLS, verify_provider_candles

EXTRA_LAB_INSTRUMENTS: dict[str, dict[str, Any]] = {
    "SIEMENS": {
        "company_name": "Siemens Limited",
        "sector": "Infrastructure",
        "groww_symbol": "NSE-SIEMENS",
        "isin": "INE003A01024",
    },
}


def ensure_lab_instruments(db: Session, symbols: list[str] | None = None) -> dict[str, InstrumentMaster]:
    """Ensure SIEMENS + all 10 NSE leaders + NIFTY exist in InstrumentMaster (idempotent)."""
    syms = list(dict.fromkeys([*(symbols or LAB_REFERENCE_SYMBOLS), "NIFTY"]))
    out: dict[str, InstrumentMaster] = {}
    for sym in syms:
        is_idx = sym == "NIFTY"
        inst = (
            db.query(InstrumentMaster)
            .filter_by(exchange="NSE", segment="CASH", trading_symbol=sym)
            .first()
        )
        if not inst:
            meta = EXTRA_LAB_INSTRUMENTS.get(sym, {})
            inst = InstrumentMaster(
                exchange="NSE",
                segment="CASH",
                trading_symbol=sym,
                groww_symbol=meta.get("groww_symbol", f"NSE-{sym}"),
                company_name=meta.get("company_name", sym),
                isin=meta.get("isin"),
                sector=meta.get("sector", "Index" if is_idx else "Large Cap"),
                universe_stage=1,
                is_index=is_idx,
                is_active=True,
                source="seed_reference",
            )
            db.add(inst)
            db.flush()
        out[sym] = inst
    db.commit()
    return out


async def ingest_verified_lab_datasets(
    db: Session,
    *,
    symbols: list[str] | None = None,
    intervals: list[tuple[str, str]] | None = None,
) -> dict[str, Any]:
    """Fetch, verify, and upsert genuine Yahoo Finance historical datasets into PostgreSQL."""
    target_syms = list(dict.fromkeys([*(symbols or LAB_REFERENCE_SYMBOLS), "NIFTY"]))
    target_intervals = intervals or [("5m", "60d"), ("15m", "60d"), ("1m", "5d"), ("1d", "1y")]

    inst_map = ensure_lab_instruments(db, target_syms)
    provider = DemoMarketDataProvider()
    audit_reports: list[dict[str, Any]] = []
    total_inserted = 0
    total_raw = 0
    errors: list[str] = []

    for sym in target_syms:
        inst = inst_map[sym]
        for interval, rng in target_intervals:
            try:
                y_ticker = map_to_yahoo_ticker(sym, "NSE", is_index=bool(inst.is_index))
                raw_result = await provider._fetch_chart_json(y_ticker, interval, rng)
                _quote, norm_candles, _demo_rep = provider.parse_chart_payload(
                    raw_result,
                    trading_symbol=sym,
                    exchange="NSE",
                    interval=interval,
                    is_index=bool(inst.is_index),
                )
                meta = raw_result.get("meta") or {}
                rep = verify_provider_candles(
                    norm_candles,
                    provider="yahoo_finance_demo_candle",
                    symbol=sym,
                    exchange="NSE",
                    interval=interval,
                    redacted_meta={
                        "yahoo_ticker": meta.get("symbol"),
                        "currency": meta.get("currency"),
                        "exchange_name": meta.get("exchangeName"),
                        "range_requested": rng,
                    },
                    db=db,
                )
                audit_reports.append(rep.to_dict())
                total_raw += len(norm_candles)

                inserted_here = _upsert_candles(db, inst.id, interval, norm_candles)
                total_inserted += inserted_here
            except Exception as exc:
                errors.append(f"{sym} {interval} ({rng}): {exc}")
            await asyncio.sleep(0.18)  # Polite pacing

    db.commit()
    return {
        "symbols_processed": target_syms,
        "intervals_requested": [f"{i} ({r})" for i, r in target_intervals],
        "total_raw_candles_fetched": total_raw,
        "total_candles_upserted": total_inserted,
        "verification_summary": {
            "verified": sum(1 for r in audit_reports if r["status"] == "VERIFIED"),
            "warning": sum(1 for r in audit_reports if r["status"] == "WARNING"),
            "invalid": sum(1 for r in audit_reports if r["status"] == "INVALID"),
            "unavailable": sum(1 for r in audit_reports if r["status"] == "UNAVAILABLE"),
        },
        "errors": errors,
        "reports": audit_reports,
        "completed_at_ist": datetime.now(timezone.utc).astimezone(IST).isoformat(),
    }


def _upsert_candles(db: Session, instrument_id: int, interval: str, candles: list) -> int:
    if not candles:
        return 0
    dialect = db.bind.dialect.name if db.bind else "sqlite"
    rows = []
    seen: set[datetime] = set()
    for c in candles:
        ts = c.timestamp.replace(tzinfo=timezone.utc) if c.timestamp.tzinfo is None else c.timestamp.astimezone(timezone.utc)
        if ts in seen:
            continue
        seen.add(ts)
        # Skip mathematically broken OHLC bars (never silently fix them)
        if c.open <= 0 or c.high <= 0 or c.low <= 0 or c.close <= 0 or c.high < c.low:
            continue
        rows.append(
            {
                "instrument_id": instrument_id,
                "interval": interval,
                "timestamp": ts,
                "session_date": ts.astimezone(IST).date(),
                "open": Decimal(str(c.open)),
                "high": Decimal(str(c.high)),
                "low": Decimal(str(c.low)),
                "close": Decimal(str(c.close)),
                "volume": c.volume,
                "volume_source": c.volume_source,
                "source": "yahoo_finance_demo_candle",
                "data_classification": "HISTORICAL" if interval == "1d" else "DEMO",
                "quality_status": c.quality_status or "VALID",
                "is_complete": bool(c.is_complete),
            }
        )
    if not rows:
        return 0

    if dialect == "postgresql":
        # Chunk in batches of 500 rows to stay well below PostgreSQL's 65,535 bind-parameter ceiling
        inserted_total = 0
        for start in range(0, len(rows), 500):
            chunk = rows[start : start + 500]
            stmt = pg_insert(OHLCVCandle).values(chunk)
            stmt = stmt.on_conflict_do_nothing(
                index_elements=["instrument_id", "interval", "timestamp", "source"]
            )
            res = db.execute(stmt)
            if res.rowcount and res.rowcount > 0:
                inserted_total += int(res.rowcount)
        return inserted_total

    count = 0
    for r in rows:
        exists = (
            db.query(OHLCVCandle.id)
            .filter_by(
                instrument_id=instrument_id,
                interval=interval,
                timestamp=r["timestamp"],
                source=r["source"],
            )
            .first()
        )
        if not exists:
            db.add(OHLCVCandle(**r))
            count += 1
    db.flush()
    return count
