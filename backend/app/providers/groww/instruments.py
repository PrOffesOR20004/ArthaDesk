"""Official Groww instrument master sync & documented NSE NIFTY 50 / sector mappings."""

from __future__ import annotations

import csv
import hashlib
import io
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy.orm import Session

from app.models.tables import InstrumentMaster

UNSUITABLE_EQUITY_SERIES: set[str] = {
    "BE", "BZ", "SM", "ST", "GC", "GS", "GB", "N1", "N2", "N3", "N4", "N5", "N6", "N7", "N8", "N9", "W1", "IV", "RR",
}
ETF_NAME_HINTS: tuple[str, ...] = ("ETF", "BEES", "INDEX FUND", "LIQUID", "GOLD", "SILVER", "BHARAT BOND")


def is_cash_equity_scanner_eligible(
    *,
    exchange: str,
    segment: str,
    instrument_type: str,
    series: str,
    company_name: str,
    buy_allowed: bool = True,
    sell_allowed: bool = True,
) -> tuple[bool, str]:
    """Determine if a Groww instrument row is suitable for the NSE Cash Equity scanner (excludes derivatives, ETFs, suspended, debt)."""
    if segment.upper() != "CASH":
        return False, "NON_CASH_SEGMENT"
    if exchange.upper() != "NSE":
        return False, "NON_NSE_EXCHANGE"
    itype = instrument_type.upper()
    if itype in ("IDX", "INDEX"):
        return False, "INDEX_NOT_EQUITY"
    if itype not in ("EQ", "EQUITY"):
        return False, f"NON_EQUITY_TYPE:{itype}"
    ser = series.upper()
    if ser and ser != "EQ":
        return False, f"NON_EQ_SERIES:{ser}"
    upper_name = (company_name or "").upper()
    if any(h in upper_name for h in ETF_NAME_HINTS):
        return False, "ETF_OR_FUND_EXCLUDED"
    if not (buy_allowed and sell_allowed):
        return False, "TRADING_RESTRICTED_OR_SUSPENDED"
    return True, "ELIGIBLE_NSE_EQ"


def resolve_groww_instrument(
    db: Session,
    trading_symbol: str,
    *,
    exchange: str = "NSE",
    segment: str = "CASH",
) -> InstrumentMaster:
    """Strictly resolve a unique Groww instrument; rejects unknown or ambiguous mappings."""
    sym = trading_symbol.upper().strip()
    exch = exchange.upper().strip()
    seg = segment.upper().strip()
    matches = (
        db.query(InstrumentMaster)
        .filter_by(exchange=exch, segment=seg, trading_symbol=sym, is_active=True)
        .all()
    )
    if not matches:
        raise ValueError(f"Unknown instrument mapping for {exch}:{seg}:{sym}. Sync Groww instrument master first.")
    if len(matches) > 1:
        raise ValueError(f"Ambiguous instrument mapping ({len(matches)} rows) for {exch}:{seg}:{sym}.")
    return matches[0]

# Documented NSE NIFTY 50 & Sector Constituent Reference
# Source Date: 2026-12-16 (Update whenever NSE rebalances constituents)
CONSTITUENT_SOURCE_DATE = "2026-12-16"

NIFTY50_REFERENCE: list[tuple[str, str, str]] = [
    ("HDFCBANK", "HDFC Bank Ltd", "Banking"),
    ("ICICIBANK", "ICICI Bank Ltd", "Banking"),
    ("SBIN", "State Bank of India", "Banking"),
    ("KOTAKBANK", "Kotak Mahindra Bank Ltd", "Banking"),
    ("AXISBANK", "Axis Bank Ltd", "Banking"),
    ("INDUSINDBK", "IndusInd Bank Ltd", "Banking"),
    ("BAJFINANCE", "Bajaj Finance Ltd", "Financial Services"),
    ("BAJAJFINSV", "Bajaj Finserv Ltd", "Financial Services"),
    ("SBILIFE", "SBI Life Insurance Company Ltd", "Financial Services"),
    ("HDFCLIFE", "HDFC Life Insurance Company Ltd", "Financial Services"),
    ("SHRIRAMFIN", "Shriram Finance Ltd", "Financial Services"),
    ("TCS", "Tata Consultancy Services Ltd", "IT"),
    ("INFY", "Infosys Ltd", "IT"),
    ("HCLTECH", "HCL Technologies Ltd", "IT"),
    ("WIPRO", "Wipro Ltd", "IT"),
    ("TECHM", "Tech Mahindra Ltd", "IT"),
    ("MARUTI", "Maruti Suzuki India Ltd", "Automobile"),
    ("M&M", "Mahindra & Mahindra Ltd", "Automobile"),
    ("TATAMOTORS", "Tata Motors Ltd", "Automobile"),
    ("BAJAJ-AUTO", "Bajaj Auto Ltd", "Automobile"),
    ("EICHERMOT", "Eicher Motors Ltd", "Automobile"),
    ("HEROMOTOCO", "Hero MotoCorp Ltd", "Automobile"),
    ("SUNPHARMA", "Sun Pharmaceutical Industries Ltd", "Pharma"),
    ("DRREDDY", "Dr. Reddy's Laboratories Ltd", "Pharma"),
    ("CIPLA", "Cipla Ltd", "Pharma"),
    ("APOLLOHOSP", "Apollo Hospitals Enterprise Ltd", "Pharma"),
    ("HINDUNILVR", "Hindustan Unilever Ltd", "FMCG"),
    ("ITC", "ITC Ltd", "FMCG"),
    ("NESTLEIND", "Nestle India Ltd", "FMCG"),
    ("BRITANNIA", "Britannia Industries Ltd", "FMCG"),
    ("TATACONSUM", "Tata Consumer Products Ltd", "FMCG"),
    ("TATASTEEL", "Tata Steel Ltd", "Metals"),
    ("JSWSTEEL", "JSW Steel Ltd", "Metals"),
    ("HINDALCO", "Hindalco Industries Ltd", "Metals"),
    ("ADANIENT", "Adani Enterprises Ltd", "Metals"),
    ("RELIANCE", "Reliance Industries Ltd", "Energy"),
    ("ONGC", "Oil & Natural Gas Corporation Ltd", "Energy"),
    ("NTPC", "NTPC Ltd", "Energy"),
    ("POWERGRID", "Power Grid Corporation of India Ltd", "Energy"),
    ("COALINDIA", "Coal India Ltd", "Energy"),
    ("BPCL", "Bharat Petroleum Corporation Ltd", "Energy"),
    ("LT", "Larsen & Toubro Ltd", "Infrastructure"),
    ("ADANIPORTS", "Adani Ports and Special Economic Zone Ltd", "Infrastructure"),
    ("ULTRACEMCO", "UltraTech Cement Ltd", "Infrastructure"),
    ("GRASIM", "Grasim Industries Ltd", "Infrastructure"),
    ("BHARTIARTL", "Bharti Airtel Ltd", "Telecom"),
    ("ASIANPAINT", "Asian Paints Ltd", "Consumer Durables"),
    ("TITAN", "Titan Company Ltd", "Consumer Durables"),
    ("TRENT", "Trent Ltd", "Consumer Durables"),
    ("BEL", "Bharat Electronics Ltd", "Defence & Capital Goods"),
]

# Documented NSE Realty Sector Leaders (Stage 2 / NIFTY 100-200) so Realty sector is properly populated
REALTY_SECTOR_REFERENCE: list[tuple[str, str, str]] = [
    ("DLF", "DLF Ltd", "Realty"),
    ("GODREJPROP", "Godrej Properties Ltd", "Realty"),
    ("OBEROIRLTY", "Oberoi Realty Ltd", "Realty"),
    ("PHOENIXLTD", "The Phoenix Mills Ltd", "Realty"),
    ("PRESTIGE", "Prestige Estates Projects Ltd", "Realty"),
]

NIFTY50_SECTOR_MAP: dict[str, str] = {
    **{sym: sec for sym, _, sec in NIFTY50_REFERENCE},
    **{sym: sec for sym, _, sec in REALTY_SECTOR_REFERENCE},
}

SUPPORTED_INDICES: list[tuple[str, str, str]] = [
    ("NIFTY", "NIFTY 50", "NSE"),
    ("BANKNIFTY", "NIFTY BANK", "NSE"),
    ("FINNIFTY", "NIFTY FINANCIAL SERVICES", "NSE"),
    ("MIDCPNIFTY", "NIFTY MIDCAP SELECT", "NSE"),
    ("SENSEX", "BSE SENSEX", "BSE"),
]

SUPPORTED_SECTORS = [
    "Banking",
    "Financial Services",
    "IT",
    "Automobile",
    "Pharma",
    "FMCG",
    "Metals",
    "Energy",
    "Realty",
    "Infrastructure",
]


def seed_reference_instruments(db: Session) -> int:
    """Seed NSE cash NIFTY 50 & index reference rows (metadata only — ZERO fake prices)."""
    created = 0
    now = datetime.now(timezone.utc)
    for symbol, name, sector in NIFTY50_REFERENCE:
        existing = (
            db.query(InstrumentMaster)
            .filter_by(exchange="NSE", segment="CASH", trading_symbol=symbol)
            .first()
        )
        if not existing:
            db.add(
                InstrumentMaster(
                    exchange="NSE",
                    segment="CASH",
                    trading_symbol=symbol,
                    groww_symbol=f"NSE-{symbol}",
                    company_name=name,
                    instrument_type="EQ",
                    tick_size=Decimal("0.05"),
                    lot_size=1,
                    sector=sector,
                    universe_stage=1,
                    is_index=False,
                    is_active=True,
                    source="nse_nifty50_reference_metadata",
                    source_updated_at=now,
                )
            )
            created += 1
    for symbol, name, sector in REALTY_SECTOR_REFERENCE:
        existing = (
            db.query(InstrumentMaster)
            .filter_by(exchange="NSE", segment="CASH", trading_symbol=symbol)
            .first()
        )
        if not existing:
            db.add(
                InstrumentMaster(
                    exchange="NSE",
                    segment="CASH",
                    trading_symbol=symbol,
                    groww_symbol=f"NSE-{symbol}",
                    company_name=name,
                    instrument_type="EQ",
                    tick_size=Decimal("0.05"),
                    lot_size=1,
                    sector=sector,
                    universe_stage=2,
                    is_index=False,
                    is_active=True,
                    source="nse_sector_reference_metadata",
                    source_updated_at=now,
                )
            )
            created += 1
    for symbol, name, exch in SUPPORTED_INDICES:
        existing = (
            db.query(InstrumentMaster)
            .filter_by(exchange=exch, segment="CASH", trading_symbol=symbol)
            .first()
        )
        if not existing:
            db.add(
                InstrumentMaster(
                    exchange=exch,
                    segment="CASH",
                    trading_symbol=symbol,
                    groww_symbol=f"{exch}-{symbol}",
                    company_name=name,
                    instrument_type="INDEX",
                    tick_size=Decimal("0.05"),
                    lot_size=1,
                    sector="Index",
                    universe_stage=1,
                    is_index=True,
                    is_active=True,
                    source="exchange_index_reference_metadata",
                    source_updated_at=now,
                )
            )
            created += 1
    db.commit()
    return created


def parse_and_sync_groww_instruments_csv(
    db: Session, csv_text: str, exchanges: set[str] | None = None
) -> dict[str, Any]:
    """Parse official Groww instrument.csv and upsert active NSE/BSE CASH instruments.

    Performs single-query preload + in-batch deduplication on (exchange, segment, trading_symbol)
    to prevent IntegrityError crashes when Groww's CSV contains multiple bond/debt series sharing
    the same trading_symbol (e.g., NSE CASH IMC1 series N1/N2/N3). Returns full transparent counts
    of scanned rows, imported universe breakdown, and all excluded records.
    """
    allowed_exchanges = {e.upper() for e in (exchanges or {"NSE", "BSE"})}
    reader = csv.DictReader(io.StringIO(csv_text))
    now = datetime.now(timezone.utc)

    # Preload existing instruments in one query (eliminates N+1 query bottleneck)
    existing_map: dict[tuple[str, str, str], InstrumentMaster] = {
        (inst.exchange, inst.segment, inst.trading_symbol): inst
        for inst in db.query(InstrumentMaster).all()
    }

    total_rows_scanned = 0
    excluded_by_segment: dict[str, int] = {}
    excluded_by_reason: dict[str, int] = {
        "non_cash_segment": 0,
        "unsupported_exchange": 0,
        "missing_trading_symbol": 0,
        "duplicate_symbol_key": 0,
    }
    excluded_cash_records: list[dict[str, Any]] = []
    deduped_rows: dict[tuple[str, str, str], dict[str, Any]] = {}

    for row_idx, row in enumerate(reader, start=2):
        total_rows_scanned += 1
        exch = (row.get("exchange") or "").strip().upper()
        seg = (row.get("segment") or "").strip().upper()
        sym = (row.get("trading_symbol") or "").strip().upper()
        series = (row.get("series") or "").strip().upper()
        inst_type = (row.get("instrument_type") or "EQ").strip().upper()

        if seg != "CASH":
            excluded_by_reason["non_cash_segment"] += 1
            seg_key = f"{exch or 'UNKNOWN'}:{seg or 'UNKNOWN'}"
            excluded_by_segment[seg_key] = excluded_by_segment.get(seg_key, 0) + 1
            continue

        if exch not in allowed_exchanges:
            excluded_by_reason["unsupported_exchange"] += 1
            seg_key = f"{exch or 'UNKNOWN'}:{seg}"
            excluded_by_segment[seg_key] = excluded_by_segment.get(seg_key, 0) + 1
            continue

        if not sym:
            excluded_by_reason["missing_trading_symbol"] += 1
            excluded_cash_records.append(
                {
                    "csv_line": row_idx,
                    "reason": "MISSING_TRADING_SYMBOL",
                    "exchange": exch,
                    "segment": seg,
                    "trading_symbol": "",
                    "internal_trading_symbol": (row.get("internal_trading_symbol") or "").strip(),
                    "exchange_token": (row.get("exchange_token") or "").strip(),
                    "instrument_type": inst_type,
                    "series": series,
                    "name": (row.get("name") or "").strip(),
                }
            )
            continue

        key = (exch, seg, sym)
        if key in deduped_rows:
            prev = deduped_rows[key]
            prev_series = (prev.get("series") or "").strip().upper()
            # Prefer mainboard EQ series if a duplicate key occurs with both EQ and a secondary series
            if series == "EQ" and prev_series != "EQ":
                dropped = prev
                deduped_rows[key] = {**row, "_csv_line": row_idx}
            else:
                dropped = {**row, "_csv_line": row_idx}
            excluded_by_reason["duplicate_symbol_key"] += 1
            excluded_cash_records.append(
                {
                    "csv_line": dropped.get("_csv_line"),
                    "reason": "DUPLICATE_SYMBOL_KEY",
                    "exchange": exch,
                    "segment": seg,
                    "trading_symbol": sym,
                    "internal_trading_symbol": (dropped.get("internal_trading_symbol") or "").strip(),
                    "exchange_token": (dropped.get("exchange_token") or "").strip(),
                    "instrument_type": (dropped.get("instrument_type") or "").strip().upper(),
                    "series": (dropped.get("series") or "").strip().upper(),
                    "name": (dropped.get("name") or "").strip(),
                }
            )
            continue

        deduped_rows[key] = {**row, "_csv_line": row_idx}

    inserted = 0
    updated = 0
    by_exchange_imported: dict[str, int] = {}
    by_exchange_and_type: dict[str, int] = {}
    nse_cash_series_breakdown: dict[str, int] = {}
    new_objects: list[InstrumentMaster] = []

    csv_sha256 = hashlib.sha256(csv_text.encode("utf-8", errors="ignore")).hexdigest()[:16]
    version_date = now.date().isoformat()
    eligible_nse_cash_equities = 0
    scanner_excluded_breakdown: dict[str, int] = {}

    for (exch, seg, sym), row in deduped_rows.items():
        groww_sym = (row.get("groww_symbol") or f"{exch}-{sym}").strip()
        exch_token = (row.get("exchange_token") or "").strip() or None
        name = ((row.get("name") or sym).strip())[:255]
        isin = ((row.get("isin") or "").strip() or None)
        if isin:
            isin = isin[:32]
        inst_type = ((row.get("instrument_type") or "EQ").strip().upper())[:32]
        series = (row.get("series") or "").strip().upper()
        buy_allowed = str(row.get("buy_allowed", "1")).strip().lower() not in ("0", "false", "n", "no")
        sell_allowed = str(row.get("sell_allowed", "1")).strip().lower() not in ("0", "false", "n", "no")
        is_index = inst_type in ("IDX", "INDEX")

        scan_ok, scan_reason = is_cash_equity_scanner_eligible(
            exchange=exch,
            segment=seg,
            instrument_type=inst_type,
            series=series,
            company_name=name,
            buy_allowed=buy_allowed,
            sell_allowed=sell_allowed,
        )
        if scan_ok:
            eligible_nse_cash_equities += 1
        elif exch == "NSE":
            scanner_excluded_breakdown[scan_reason] = scanner_excluded_breakdown.get(scan_reason, 0) + 1

        try:
            raw_tick = (row.get("tick_size") or "").strip()
            tick_size = Decimal(raw_tick) if raw_tick else Decimal("0.05")
        except InvalidOperation:
            tick_size = Decimal("0.05")
        try:
            raw_lot = (row.get("lot_size") or "").strip()
            lot_size = int(float(raw_lot)) if raw_lot else 1
        except ValueError:
            lot_size = 1

        sector = NIFTY50_SECTOR_MAP.get(sym)
        if is_index:
            sector = sector or "Index"
        stage = 1 if (exch == "NSE" and (sym in NIFTY50_SECTOR_MAP or is_index)) else 5

        by_exchange_imported[exch] = by_exchange_imported.get(exch, 0) + 1
        type_key = f"{exch}:{inst_type}"
        by_exchange_and_type[type_key] = by_exchange_and_type.get(type_key, 0) + 1
        if exch == "NSE":
            ser_key = series or ("IDX" if is_index else "UNSPECIFIED")
            nse_cash_series_breakdown[ser_key] = nse_cash_series_breakdown.get(ser_key, 0) + 1

        existing = existing_map.get((exch, seg, sym))
        if existing:
            existing.groww_symbol = groww_sym[:96]
            existing.exchange_token = exch_token[:64] if exch_token else None
            existing.isin = isin
            existing.company_name = name
            existing.instrument_type = inst_type
            existing.tick_size = tick_size
            existing.lot_size = lot_size
            existing.is_index = is_index
            existing.is_active = True
            if sector:
                existing.sector = sector
                existing.universe_stage = min(existing.universe_stage, stage)
            existing.source = "groww_instrument_csv"
            existing.source_updated_at = now
            updated += 1
        else:
            obj = InstrumentMaster(
                exchange=exch,
                segment=seg,
                trading_symbol=sym[:64],
                groww_symbol=groww_sym[:96],
                exchange_token=exch_token[:64] if exch_token else None,
                isin=isin,
                company_name=name,
                instrument_type=inst_type,
                tick_size=tick_size,
                lot_size=lot_size,
                sector=sector,
                universe_stage=stage,
                is_index=is_index,
                is_active=True,
                source="groww_instrument_csv",
                source_updated_at=now,
            )
            new_objects.append(obj)
            existing_map[(exch, seg, sym)] = obj
            inserted += 1

    if new_objects:
        db.add_all(new_objects)
    db.commit()

    excluded_total = sum(excluded_by_reason.values())
    imported_total = inserted + updated
    nse_imported = by_exchange_imported.get("NSE", 0)
    bse_imported = by_exchange_imported.get("BSE", 0)
    nse_eq_series = nse_cash_series_breakdown.get("EQ", 0)

    return {
        "version_date": version_date,
        "csv_sha256": csv_sha256,
        "total_csv_rows_scanned": total_rows_scanned,
        "imported_cash_total": imported_total,
        "eligible_nse_cash_equities": eligible_nse_cash_equities,
        "scanner_excluded_breakdown": scanner_excluded_breakdown,
        "inserted": inserted,
        "updated": updated,
        "skipped": excluded_total,
        "excluded_total": excluded_total,
        "by_exchange_imported": by_exchange_imported,
        "by_exchange_and_type": by_exchange_and_type,
        "nse_cash_series_breakdown": dict(
            sorted(nse_cash_series_breakdown.items(), key=lambda kv: kv[1], reverse=True)
        ),
        "excluded_by_segment": dict(
            sorted(excluded_by_segment.items(), key=lambda kv: kv[1], reverse=True)
        ),
        "excluded_by_reason": excluded_by_reason,
        "excluded_cash_records_total": len(excluded_cash_records),
        "excluded_cash_records": excluded_cash_records[:100],
        "coverage_note": (
            f"Scanned {total_rows_scanned:,} official Groww CSV rows. Imported {imported_total:,} unique "
            f"NSE/BSE CASH instruments (NSE: {nse_imported:,} total including {nse_eq_series:,} EQ series; "
            f"BSE: {bse_imported:,}). Excluded {excluded_total:,} rows "
            f"({excluded_by_reason['non_cash_segment']:,} non-CASH FNO/COMMODITY, "
            f"{excluded_by_reason['missing_trading_symbol']} missing symbol, "
            f"{excluded_by_reason['duplicate_symbol_key']} duplicate symbol keys). "
            "Coverage reflects Groww's published instrument.csv CASH segment only, not an independent NSE exchange master."
        ),
        "synced_at": now.isoformat(),
    }
