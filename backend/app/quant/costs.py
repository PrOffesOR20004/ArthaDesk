"""Verified Indian NSE Equity Brokerage & Statutory Cost Model (Groww — Spec §41).

Rates verified against Groww official fee schedule (DATA_SOURCE_REGISTER.md).
Configurable via CostSchedule so regulatory updates never require code changes.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Any


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass
class CostSchedule:
    schedule_version: str = "groww_nse_cash_2026_v1"
    effective_date: str = "2026-01-01"
    brokerage_rate: Decimal = Decimal("0.001")        # 0.1%
    brokerage_min_per_order: Decimal = Decimal("5.00")
    brokerage_max_per_order: Decimal = Decimal("20.00")
    stt_intraday_sell: Decimal = Decimal("0.00025")   # 0.025% sell-side only
    stt_delivery_both: Decimal = Decimal("0.001")     # 0.1% both buy & sell
    nse_txn_rate: Decimal = Decimal("0.0000297")      # 0.00297% both sides
    ipft_rate: Decimal = Decimal("0.000001")          # 0.0001% (₹10 / Cr NSE IPFT)
    sebi_turnover_rate: Decimal = Decimal("0.000001") # 0.0001% (₹10 / Cr)
    stamp_duty_intraday_buy: Decimal = Decimal("0.00003")   # 0.003% buy-only
    stamp_duty_delivery_buy: Decimal = Decimal("0.00015")   # 0.015% buy-only
    gst_rate: Decimal = Decimal("0.18")               # 18% on brokerage + txn + ipft + sebi + dp
    dp_charge_delivery_sell_base: Decimal = Decimal("23.50") # ₹20 Groww + ₹3.50 CDSL base (+18% GST)
    dp_waiver_threshold: Decimal = Decimal("100.00")
    auto_squareoff_charge: Decimal = Decimal("50.00") # ₹50 + GST if broker auto-squares off (avoided by 15:10 IST buffer)

    def to_dict(self) -> dict[str, Any]:
        return {k: str(v) if isinstance(v, Decimal) else v for k, v in asdict(self).items()}


@dataclass
class ChargeBreakdown:
    product: str
    buy_value: Decimal
    sell_value: Decimal
    brokerage: Decimal
    stt: Decimal
    exchange_txn_charge: Decimal
    ipft_charge: Decimal
    sebi_charge: Decimal
    stamp_duty: Decimal
    dp_charge: Decimal
    gst: Decimal
    total_charges: Decimal
    breakeven_per_share: Decimal
    effective_date: str
    schedule_version: str = "groww_nse_cash_2026_v1"

    def to_dict(self) -> dict[str, Any]:
        return {k: str(v) if isinstance(v, Decimal) else v for k, v in asdict(self).items()}


def _order_brokerage(order_value: Decimal, schedule: CostSchedule) -> Decimal:
    if order_value <= 0:
        return Decimal("0.00")
    raw = order_value * schedule.brokerage_rate
    return _q2(min(schedule.brokerage_max_per_order, max(schedule.brokerage_min_per_order, raw)))


def calculate_roundtrip_charges(
    entry_price: Decimal,
    exit_price: Decimal,
    quantity: int,
    direction: str = "BUY",
    product: str = "INTRADAY",
    schedule: CostSchedule | None = None,
) -> ChargeBreakdown:
    """Compute realistic Groww NSE round-trip statutory & brokerage charges."""
    sch = schedule or CostSchedule()
    qty = Decimal(max(0, quantity))
    prod = product.upper()
    side = direction.upper()

    buy_val = (entry_price * qty) if side == "BUY" else (exit_price * qty)
    sell_val = (exit_price * qty) if side == "BUY" else (entry_price * qty)
    total_turnover = buy_val + sell_val

    brokerage = _order_brokerage(buy_val, sch) + _order_brokerage(sell_val, sch)
    if prod == "DELIVERY":
        stt = _q2(total_turnover * sch.stt_delivery_both)
        stamp_duty = _q2(buy_val * sch.stamp_duty_delivery_buy)
        dp_base = sch.dp_charge_delivery_sell_base if sell_val >= sch.dp_waiver_threshold else Decimal("0.00")
    else:
        stt = _q2(sell_val * sch.stt_intraday_sell)
        stamp_duty = _q2(buy_val * sch.stamp_duty_intraday_buy)
        dp_base = Decimal("0.00")

    exchange_txn = _q2(total_turnover * sch.nse_txn_rate)
    ipft = _q2(total_turnover * sch.ipft_rate)
    sebi = _q2(total_turnover * sch.sebi_turnover_rate)
    gst = _q2((brokerage + exchange_txn + ipft + sebi + dp_base) * sch.gst_rate)
    total = _q2(brokerage + stt + exchange_txn + ipft + sebi + stamp_duty + dp_base + gst)
    breakeven = _q2(total / qty) if qty > 0 else Decimal("0.00")

    return ChargeBreakdown(
        product=prod,
        buy_value=_q2(buy_val),
        sell_value=_q2(sell_val),
        brokerage=_q2(brokerage),
        stt=stt,
        exchange_txn_charge=exchange_txn,
        ipft_charge=ipft,
        sebi_charge=sebi,
        stamp_duty=stamp_duty,
        dp_charge=_q2(dp_base),
        gst=gst,
        total_charges=total,
        breakeven_per_share=breakeven,
        effective_date=sch.effective_date,
        schedule_version=sch.schedule_version,
    )


def calculate_single_leg_charges(
    price: Decimal,
    quantity: int,
    side: str,
    product: str = "INTRADAY",
    schedule: CostSchedule | None = None,
) -> dict[str, Any]:
    """Compute charges for a single simulated execution leg (used in paper trading)."""
    sch = schedule or CostSchedule()
    val = _q2(price * Decimal(max(0, quantity)))
    s = side.upper()
    prod = product.upper()

    brokerage = _order_brokerage(val, sch)
    exchange_txn = _q2(val * sch.nse_txn_rate)
    ipft = _q2(val * sch.ipft_rate)
    sebi = _q2(val * sch.sebi_turnover_rate)

    if prod == "DELIVERY":
        stt = _q2(val * sch.stt_delivery_both)
        stamp = _q2(val * sch.stamp_duty_delivery_buy) if s == "BUY" else Decimal("0.00")
        dp = sch.dp_charge_delivery_sell_base if (s == "SELL" and val >= sch.dp_waiver_threshold) else Decimal("0.00")
    else:
        stt = _q2(val * sch.stt_intraday_sell) if s == "SELL" else Decimal("0.00")
        stamp = _q2(val * sch.stamp_duty_intraday_buy) if s == "BUY" else Decimal("0.00")
        dp = Decimal("0.00")

    gst = _q2((brokerage + exchange_txn + ipft + sebi + dp) * sch.gst_rate)
    total = _q2(brokerage + stt + exchange_txn + ipft + sebi + stamp + dp + gst)
    return {
        "order_value": str(val),
        "brokerage": str(brokerage),
        "stt": str(stt),
        "exchange_txn": str(exchange_txn),
        "ipft": str(ipft),
        "sebi": str(sebi),
        "stamp_duty": str(stamp),
        "dp_charge": str(dp),
        "gst": str(gst),
        "total": str(total),
        "schedule_version": sch.schedule_version,
    }
