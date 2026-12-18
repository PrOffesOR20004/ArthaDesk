"""Simulation Data Provider — clearly labelled deterministic fixtures & manually supplied test prices.

Strictly isolated (`source="simulation_fixture"`, `data_classification="SIMULATED"`):
- Never presented as genuine Groww or external market observations.
- Allows deterministic testing of 15m ORB breakout, ORB retest, VWAP pullback, EMA 9/21,
  Volume Breakout, Regime Detection, Replay, Backtesting, and Paper Trading offline.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.config import IST
from app.models.tables import InstrumentMaster, MarketIndexSnapshot, MarketObservation, OHLCVCandle


class SimulationDataProvider:
    SOURCE = "simulation_fixture"
    CLASSIFICATION = "SIMULATED"

    def seed_deterministic_fixtures(self, db: Session, target_date: date | None = None) -> dict[str, Any]:
        """Insert/refresh clearly labelled SIMULATED 5m + 1d fixtures for RELIANCE, TCS, HDFCBANK, NIFTY."""
        sim_date = target_date or date(2026, 12, 14)
        prior_dates = [sim_date - timedelta(days=5), sim_date - timedelta(days=4), sim_date - timedelta(days=3)]
        now = datetime.now(timezone.utc)

        specs = [
            # (symbol, base_price, trend_direction)
            ("RELIANCE", 1250.0, "BULL_ORB_BREAKOUT"),
            ("TCS", 2600.0, "BEAR_ORB_BREAKDOWN"),
            ("HDFCBANK", 880.0, "BULL_RETEST"),
            ("NIFTY", 25600.0, "BULL_TREND"),
        ]

        candles_inserted = 0
        observations_inserted = 0

        for sym, base, pattern in specs:
            inst = db.query(InstrumentMaster).filter_by(exchange="NSE", segment="CASH", trading_symbol=sym).first()
            if not inst:
                continue

            # Clear only prior simulation_fixture rows for this instrument (NEVER touch groww or demo rows!)
            db.query(OHLCVCandle).filter_by(instrument_id=inst.id, source=self.SOURCE).delete()
            db.query(MarketObservation).filter_by(instrument_id=inst.id, source=self.SOURCE).delete()

            # 1. Seed 3 prior sessions of 5m candles for time-of-day RVOL baseline
            for d in prior_dates:
                s = datetime(d.year, d.month, d.day, 9, 15, tzinfo=IST)
                for j in range(15):
                    ts = (s + timedelta(minutes=5 * j)).astimezone(timezone.utc)
                    px = base + (j % 3 - 1) * 2.0
                    db.add(
                        OHLCVCandle(
                            instrument_id=inst.id,
                            interval="5m",
                            session_date=d,
                            timestamp=ts,
                            open=Decimal(f"{px:.2f}"),
                            high=Decimal(f"{px + 4.0:.2f}"),
                            low=Decimal(f"{px - 3.0:.2f}"),
                            close=Decimal(f"{px + 1.0:.2f}"),
                            volume=12000,
                            volume_source="direct",
                            is_complete=True,
                            source=self.SOURCE,
                            data_classification=self.CLASSIFICATION,
                            quality_status="VALID",
                        )
                    )
                    candles_inserted += 1

            # 2. Target session 5m candles (OR 09:15-09:30 + deterministic post-OR confirmation)
            s0 = datetime(sim_date.year, sim_date.month, sim_date.day, 9, 15, tzinfo=IST)
            if pattern == "BULL_ORB_BREAKOUT":
                # OR: high=base+10, low=base-2, mid=base+4
                bars_5m = [
                    (base + 0, base + 8, base - 2, base + 6, 13000),
                    (base + 6, base + 10, base + 3, base + 9, 14000),
                    (base + 9, base + 9.5, base + 5, base + 8, 12500),
                    # 09:30 confirmed ORB breakout with 2.4x RVOL
                    (base + 8, base + 17, base + 8, base + 15.5, 29000),
                    (base + 15.5, base + 21, base + 14.5, base + 19.5, 22000),
                    (base + 19.5, base + 24, base + 18, base + 22.5, 19500),
                ]
            elif pattern == "BEAR_ORB_BREAKDOWN":
                bars_5m = [
                    (base + 0, base + 4, base - 8, base - 5, 13000),
                    (base - 5, base - 1, base - 10, base - 8, 13500),
                    (base - 8, base - 4, base - 9.5, base - 7, 12000),
                    # 09:30 confirmed ORB breakdown with 2.3x RVOL
                    (base - 7, base - 6.5, base - 18, base - 16, 28000),
                    (base - 16, base - 14, base - 22, base - 20.5, 21000),
                    (base - 20.5, base - 18, base - 25, base - 23.5, 18500),
                ]
            else:
                bars_5m = [
                    (base + 0, base + 6, base - 2, base + 5, 12500),
                    (base + 5, base + 8, base + 2, base + 7, 13000),
                    (base + 7, base + 7.5, base + 4, base + 6.5, 12000),
                    (base + 6.5, base + 12, base + 6.5, base + 11, 24000),
                    (base + 11, base + 11.5, base + 7.6, base + 8.4, 15000),  # Pullback to ORH zone
                    (base + 8.4, base + 13.5, base + 8.2, base + 13.0, 26000),  # Confirmed retest bounce
                ]

            last_c = base
            last_ts = s0.astimezone(timezone.utc)
            for j, (o, h, l, c, v) in enumerate(bars_5m):
                ts = (s0 + timedelta(minutes=5 * j)).astimezone(timezone.utc)
                last_c = c
                last_ts = ts
                db.add(
                    OHLCVCandle(
                        instrument_id=inst.id,
                        interval="5m",
                        session_date=sim_date,
                        timestamp=ts,
                        open=Decimal(f"{o:.2f}"),
                        high=Decimal(f"{h:.2f}"),
                        low=Decimal(f"{l:.2f}"),
                        close=Decimal(f"{c:.2f}"),
                        volume=v,
                        volume_source="direct",
                        is_complete=True,
                        source=self.SOURCE,
                        data_classification=self.CLASSIFICATION,
                        quality_status="VALID",
                    )
                )
                candles_inserted += 1

            # 3. Also seed 25 daily candles for Short-Term 1-2 Day Delivery testing
            for k in range(25):
                d_day = sim_date - timedelta(days=25 - k)
                ts_d = datetime(d_day.year, d_day.month, d_day.day, 9, 15, tzinfo=IST).astimezone(timezone.utc)
                drift = (k - 12) * (1.2 if "BULL" in pattern else -0.8)
                o_d = base + drift
                c_d = o_d + (3.5 if "BULL" in pattern else -2.5)
                db.add(
                    OHLCVCandle(
                        instrument_id=inst.id,
                        interval="1d",
                        session_date=d_day,
                        timestamp=ts_d,
                        open=Decimal(f"{o_d:.2f}"),
                        high=Decimal(f"{max(o_d, c_d) + 4.0:.2f}"),
                        low=Decimal(f"{min(o_d, c_d) - 3.0:.2f}"),
                        close=Decimal(f"{c_d:.2f}"),
                        volume=450000 + k * 12000,
                        volume_source="direct",
                        is_complete=True,
                        source=self.SOURCE,
                        data_classification=self.CLASSIFICATION,
                        quality_status="VALID",
                    )
                )
                candles_inserted += 1

            chg_abs = Decimal(f"{last_c - base:.2f}")
            chg_pct = round((last_c - base) / base * 100.0, 2)
            db.add(
                MarketObservation(
                    instrument_id=inst.id,
                    source=self.SOURCE,
                    data_classification=self.CLASSIFICATION,
                    quality_status="VALID",
                    ltp=Decimal(f"{last_c:.2f}"),
                    open_price=Decimal(f"{base:.2f}"),
                    high_price=Decimal(f"{max(b[1] for b in bars_5m):.2f}"),
                    low_price=Decimal(f"{min(b[2] for b in bars_5m):.2f}"),
                    prev_close=Decimal(f"{base:.2f}"),
                    average_price=Decimal(f"{last_c:.2f}"),
                    change_abs=chg_abs,
                    change_pct=chg_pct,
                    volume=sum(b[4] for b in bars_5m),
                    traded_value=Decimal(f"{last_c * sum(b[4] for b in bars_5m):.2f}"),
                    provider_timestamp=last_ts,
                    received_at=now,
                    raw_metadata={
                        "data_mode": "SIMULATION",
                        "provider_name": "Deterministic Simulation Fixtures",
                        "pattern": pattern,
                        "is_live_actionable": False,
                        "note": "Synthetic fixture data for offline testing only — NOT real market data.",
                    },
                )
            )
            observations_inserted += 1

            if inst.is_index:
                db.query(MarketIndexSnapshot).filter_by(symbol=sym, source=self.SOURCE).delete()
                db.add(
                    MarketIndexSnapshot(
                        symbol=sym,
                        exchange="NSE",
                        value=Decimal(f"{last_c:.2f}"),
                        open_value=Decimal(f"{base:.2f}"),
                        high_value=Decimal(f"{max(b[1] for b in bars_5m):.2f}"),
                        low_value=Decimal(f"{min(b[2] for b in bars_5m):.2f}"),
                        prev_close=Decimal(f"{base:.2f}"),
                        change_abs=chg_abs,
                        change_pct=chg_pct,
                        source=self.SOURCE,
                        data_classification=self.CLASSIFICATION,
                        provider_timestamp=last_ts,
                    )
                )

        db.commit()
        return {
            "source": self.SOURCE,
            "data_classification": self.CLASSIFICATION,
            "session_date": sim_date.isoformat(),
            "symbols": [s[0] for s in specs],
            "candles_inserted": candles_inserted,
            "observations_inserted": observations_inserted,
            "note": "Deterministic SIMULATED fixtures seeded without touching Groww or Demo rows.",
        }
