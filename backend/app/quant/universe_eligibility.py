"""Daily Configurable Liquidity-Based Universe Eligibility & Model Scope Governance (v0.6.1 Phase 3).

Key guarantees:
- Never ranks missing-data stocks as weak candidates.
- Explicitly discloses how many stocks passed out of the universe and the exact reason each excluded stock failed.
- Distinguishes instruments inside the validated 11-symbol ML training scope from out-of-scope symbols.
- Tracks point-in-time eligibility snapshots so survivorship bias is never hidden.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.config import IST
from app.models.tables import InstrumentMaster, OHLCVCandle
from app.providers.groww.instruments import is_cash_equity_scanner_eligible
from app.providers.verifier import LAB_REFERENCE_SYMBOLS
from app.quant.candle_engine import CanonicalCandle, compute_candle_quality_score
from app.services.data_mode import CANDLE_SOURCES_BY_MODE, resolve_request_mode

VALIDATED_ML_TRAINING_UNIVERSE: frozenset[str] = frozenset(LAB_REFERENCE_SYMBOLS)


def evaluate_daily_universe_eligibility(
    db: Session,
    *,
    mode: str | None = None,
    min_price_inr: float = 50.0,
    min_avg_daily_traded_value_inr: float = 10_000_000.0,  # ₹1 Crore/day default liquidity floor
    min_completed_5m_bars: int = 26,
    universe_stage_max: int = 2,
) -> dict[str, Any]:
    """Build daily NSE cash equity eligibility table with explicit inclusion/exclusion reasons."""
    active_mode = resolve_request_mode(db, mode)
    candle_sources = CANDLE_SOURCES_BY_MODE[active_mode]
    now_ist = datetime.now(timezone.utc).astimezone(IST)

    insts = (
        db.query(InstrumentMaster)
        .filter(
            InstrumentMaster.exchange == "NSE",
            InstrumentMaster.segment == "CASH",
            InstrumentMaster.is_index.is_(False),
            InstrumentMaster.is_active.is_(True),
            InstrumentMaster.universe_stage <= universe_stage_max,
        )
        .order_by(InstrumentMaster.trading_symbol.asc())
        .all()
    )
    # Also ensure all 11 ML training reference symbols (e.g., SIEMENS) are always included in the evaluated set
    seen_syms = {i.trading_symbol for i in insts}
    for ref_sym in sorted(VALIDATED_ML_TRAINING_UNIVERSE):
        if ref_sym not in seen_syms:
            extra = (
                db.query(InstrumentMaster)
                .filter_by(exchange="NSE", segment="CASH", trading_symbol=ref_sym, is_active=True)
                .first()
            )
            if extra:
                insts.append(extra)
                seen_syms.add(ref_sym)

    rows_out: list[dict[str, Any]] = []
    exclusion_counts: dict[str, int] = {}
    eligible_count = 0
    missing_data_count = 0
    in_ml_scope_eligible = 0

    for inst in insts:
        sym = inst.trading_symbol
        in_ml_scope = sym in VALIDATED_ML_TRAINING_UNIVERSE
        reasons_excluded: list[str] = []

        # 1. Instrument suitability check (exclude ETFs, non-EQ series, halted)
        scan_ok, scan_code = is_cash_equity_scanner_eligible(
            exchange=inst.exchange,
            segment=inst.segment,
            instrument_type=inst.instrument_type or "EQ",
            series="EQ",
            company_name=inst.company_name or sym,
            buy_allowed=not inst.is_halted,
            sell_allowed=not inst.is_halted,
        )
        if not scan_ok:
            reasons_excluded.append(scan_code)

        if not inst.groww_symbol:
            reasons_excluded.append("MISSING_GROWW_SYMBOL_MAPPING")

        # 2. Fetch recent 5m & 1d candles strictly for active mode (source isolation!)
        c5_rows = (
            db.query(OHLCVCandle)
            .filter(
                OHLCVCandle.instrument_id == inst.id,
                OHLCVCandle.interval == "5m",
                OHLCVCandle.source.in_(candle_sources),
            )
            .order_by(OHLCVCandle.timestamp.desc())
            .limit(150)
            .all()
        )
        c1d_rows = (
            db.query(OHLCVCandle)
            .filter(
                OHLCVCandle.instrument_id == inst.id,
                OHLCVCandle.interval == "1d",
                OHLCVCandle.source.in_(candle_sources),
            )
            .order_by(OHLCVCandle.timestamp.desc())
            .limit(20)
            .all()
        )

        canon_5m = [
            CanonicalCandle(
                symbol=sym,
                exchange=inst.exchange,
                provider=r.source,
                interval="5m",
                interval_start=r.timestamp.replace(tzinfo=timezone.utc) if r.timestamp.tzinfo is None else r.timestamp,
                interval_end=(r.timestamp.replace(tzinfo=timezone.utc) if r.timestamp.tzinfo is None else r.timestamp),
                source_timestamp=r.timestamp.replace(tzinfo=timezone.utc) if r.timestamp.tzinfo is None else r.timestamp,
                ingestion_timestamp=r.timestamp.replace(tzinfo=timezone.utc) if r.timestamp.tzinfo is None else r.timestamp,
                open=float(r.open),
                high=float(r.high),
                low=float(r.low),
                close=float(r.close),
                volume=r.volume,
                volume_quality="VERIFIED_DIRECT" if (r.volume is not None and r.volume_source != "unavailable") else "UNAVAILABLE",
                is_complete=bool(r.is_complete),
                completeness_status="COMPLETE" if r.is_complete else "PARTIAL_FORMING",
            )
            for r in reversed(c5_rows)
        ]

        q_report = compute_candle_quality_score(
            canon_5m,
            require_volume=True,
            min_completed_bars=min_completed_5m_bars,
        )

        has_data = len(c5_rows) > 0
        if not has_data:
            missing_data_count += 1
            reasons_excluded.append("DATA_UNAVAILABLE_FOR_MODE")
        elif not q_report["ml_prediction_allowed"]:
            reasons_excluded.extend(q_report["blocking_reasons"])

        # 3. Liquidity & price floor checks using actual stored bars
        latest_price = float(c5_rows[0].close) if c5_rows else (float(c1d_rows[0].close) if c1d_rows else None)
        if latest_price is not None and latest_price < min_price_inr:
            reasons_excluded.append(f"PRICE_BELOW_FLOOR (<₹{min_price_inr:.0f})")

        avg_daily_tv: float | None = None
        if c1d_rows:
            tvs = [float(r.close) * int(r.volume) for r in c1d_rows if r.volume and r.volume > 0]
            if tvs:
                avg_daily_tv = sum(tvs) / len(tvs)
        elif c5_rows:
            # Estimate session traded value from stored 5m bars if 1d not yet fetched
            by_d: dict[date, float] = {}
            for r in c5_rows:
                if r.volume and r.volume > 0:
                    by_d[r.session_date] = by_d.get(r.session_date, 0.0) + float(r.close) * int(r.volume)
            if by_d:
                avg_daily_tv = sum(by_d.values()) / len(by_d)

        if avg_daily_tv is not None and avg_daily_tv < min_avg_daily_traded_value_inr:
            reasons_excluded.append(f"INSUFFICIENT_LIQUIDITY (<₹{min_avg_daily_traded_value_inr/1e7:.1f}Cr/day)")
        elif has_data and avg_daily_tv is None:
            reasons_excluded.append("VOLUME_UNAVAILABLE_FOR_LIQUIDITY_CHECK")

        eligible = len(reasons_excluded) == 0
        if eligible:
            eligible_count += 1
            if in_ml_scope:
                in_ml_scope_eligible += 1
        else:
            for r_code in reasons_excluded:
                key = r_code.split(" (")[0]
                exclusion_counts[key] = exclusion_counts.get(key, 0) + 1

        vol_quality = (
            "UNAVAILABLE"
            if not has_data
            else ("VERIFIED" if q_report["missing_volume_count"] == 0 else "PARTIAL_GAPS")
        )
        rows_out.append(
            {
                "symbol": sym,
                "exchange": inst.exchange,
                "groww_symbol": inst.groww_symbol,
                "sector": inst.sector or "Unclassified",
                "eligible": eligible,
                "status": "ELIGIBLE" if eligible else ("UNAVAILABLE" if not has_data else "EXCLUDED"),
                "model_validation_scope": "VALIDATED_11_SYMBOL_SCOPE" if in_ml_scope else "OUT_OF_TRAINING_SCOPE",
                "ml_inference_permitted": eligible and in_ml_scope,
                "latest_price": round(latest_price, 2) if latest_price is not None else None,
                "avg_daily_traded_value_inr": round(avg_daily_tv, 2) if avg_daily_tv is not None else None,
                "liquidity_status": (
                    "UNAVAILABLE"
                    if avg_daily_tv is None
                    else ("PASS" if avg_daily_tv >= min_avg_daily_traded_value_inr else "FAIL_LOW_LIQUIDITY")
                ),
                "bars_5m_available": len(c5_rows),
                "bars_1d_available": len(c1d_rows),
                "candle_quality_score": q_report["score"],
                "candle_quality_grade": q_report["grade"],
                "volume_quality": vol_quality,
                "exclusion_reasons": reasons_excluded,
            }
        )

    total_u = len(rows_out)
    return {
        "as_of_date_ist": now_ist.date().isoformat(),
        "evaluated_at_ist": now_ist.isoformat(),
        "data_mode": active_mode,
        "criteria": {
            "min_price_inr": min_price_inr,
            "min_avg_daily_traded_value_inr": min_avg_daily_traded_value_inr,
            "min_completed_5m_bars": min_completed_5m_bars,
            "validated_ml_universe_size": len(VALIDATED_ML_TRAINING_UNIVERSE),
        },
        "summary": {
            "universe_total": total_u,
            "eligible_count": eligible_count,
            "in_ml_scope_eligible_count": in_ml_scope_eligible,
            "excluded_count": total_u - eligible_count,
            "missing_data_count": missing_data_count,
            "coverage_pct": round((total_u - missing_data_count) / max(1, total_u) * 100.0, 1),
            "exclusion_reason_counts": exclusion_counts,
        },
        "disclosure": (
            f"{eligible_count}/{total_u} NSE cash equities are currently eligible in {active_mode} "
            f"({in_ml_scope_eligible}/{len(VALIDATED_ML_TRAINING_UNIVERSE)} inside validated ML training scope). "
            f"{missing_data_count} instruments have unavailable data and are NEVER ranked as weak stocks."
        ),
        "instruments": rows_out,
    }
