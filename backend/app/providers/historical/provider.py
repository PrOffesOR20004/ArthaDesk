"""Historical Data Provider — serves persisted historical OHLCV datasets with strict provenance."""

from __future__ import annotations

from datetime import timezone
from typing import Any

from sqlalchemy.orm import Session

from app.config import IST
from app.models.tables import InstrumentMaster, OHLCVCandle
from app.quant.data_quality import CandleBar


class HistoricalDataProvider:
    """Reads genuinely stored historical OHLCV datasets (Groww or Yahoo Finance) without mixing fixtures."""

    GENUINE_HISTORICAL_SOURCES = ("groww_historical_range", "yahoo_finance_demo_candle")

    def list_available_datasets(self, db: Session, include_simulated: bool = False) -> list[dict[str, Any]]:
        q = (
            db.query(
                InstrumentMaster.trading_symbol,
                InstrumentMaster.exchange,
                OHLCVCandle.session_date,
                OHLCVCandle.interval,
                OHLCVCandle.source,
                OHLCVCandle.data_classification,
            )
            .join(InstrumentMaster, InstrumentMaster.id == OHLCVCandle.instrument_id)
        )
        if not include_simulated:
            q = q.filter(OHLCVCandle.source.in_(self.GENUINE_HISTORICAL_SOURCES))
        rows = q.distinct().order_by(OHLCVCandle.session_date.desc()).limit(200).all()
        return [
            {
                "symbol": r[0],
                "exchange": r[1],
                "session_date": r[2].isoformat(),
                "interval": r[3],
                "source": r[4],
                "data_classification": r[5],
                "dataset_type": (
                    "DETERMINISTIC_FIXTURE" if r[4] == "simulation_fixture" else "GENUINE_HISTORICAL"
                ),
            }
            for r in rows
        ]

    def load_candles(
        self,
        db: Session,
        instrument_id: int,
        interval: str = "5m",
        limit: int = 300,
    ) -> list[CandleBar]:
        rows = (
            db.query(OHLCVCandle)
            .filter(
                OHLCVCandle.instrument_id == instrument_id,
                OHLCVCandle.interval == interval,
                OHLCVCandle.source.in_(self.GENUINE_HISTORICAL_SOURCES),
            )
            .order_by(OHLCVCandle.timestamp.desc())
            .limit(limit)
            .all()
        )
        rows.reverse()
        return [
            CandleBar(
                timestamp=r.timestamp.replace(tzinfo=timezone.utc) if r.timestamp.tzinfo is None else r.timestamp,
                open=float(r.open),
                high=float(r.high),
                low=float(r.low),
                close=float(r.close),
                volume=r.volume,
                interval=r.interval,
                is_complete=r.is_complete,
                volume_source=r.volume_source,
                source=r.source,
                data_classification="HISTORICAL",
                quality_status=r.quality_status,
            )
            for r in rows
        ]
