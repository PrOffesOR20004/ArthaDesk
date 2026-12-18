"""Exit Intelligence Engine for Actual Groww & Separate Paper Positions (Spec §34).

Analytical alerts ONLY — NEVER autonomously alters stops/targets and NEVER places broker orders.
Explicitly distinguishes an observed price touch from an executed broker fill.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class ExitIntelligenceResult:
    symbol: str
    domain: str  # ACTUAL_GROWW / PAPER_SIMULATED
    status: str  # HOLD / MONITOR / CONSIDER PARTIAL PROFIT BOOKING / EXIT CONDITION REACHED / STOP-LOSS PRICE OBSERVED / TARGET PRICE OBSERVED / ORIGINAL SETUP INVALIDATED
    observed_price: float | None
    source: str
    timestamp: str | None
    distance_to_stop_pct: float | None
    distance_to_target_pct: float | None
    reasons: list[str] = field(default_factory=list)
    limitations_note: str = (
        "Analytical alert only — not an executed broker fill or order. Gaps, spread, and slippage can cause execution differences."
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def evaluate_exit_intelligence(
    symbol: str,
    domain: str,
    side: str,  # LONG / SHORT
    entry_price: float,
    observed_price: float | None,
    stop_loss: float | None,
    target_price: float | None,
    source: str,
    timestamp: datetime | None,
    vwap: float | None = None,
    orh: float | None = None,
    orl: float | None = None,
    is_intraday: bool = True,
    ist_hhmm: str | None = None,
    squareoff_hhmm: str = "15:15",
    data_is_fresh: bool = True,
) -> ExitIntelligenceResult:
    ts_str = timestamp.isoformat() if timestamp else None
    if observed_price is None or not data_is_fresh:
        return ExitIntelligenceResult(
            symbol=symbol,
            domain=domain,
            status="MONITOR",
            observed_price=observed_price,
            source=source,
            timestamp=ts_str,
            distance_to_stop_pct=None,
            distance_to_target_pct=None,
            reasons=["Fresh market price unavailable — verify position directly on Groww terminal."],
        )

    is_long = side.upper() in ("LONG", "BUY")
    dist_stop = round(((observed_price - stop_loss) / observed_price * 100.0) if is_long else ((stop_loss - observed_price) / observed_price * 100.0), 2) if stop_loss else None
    dist_tgt = round(((target_price - observed_price) / observed_price * 100.0) if is_long else ((observed_price - target_price) / observed_price * 100.0), 2) if target_price else None

    reasons: list[str] = []

    # 1. Stop-loss observed
    if stop_loss is not None:
        if (is_long and observed_price <= stop_loss) or ((not is_long) and observed_price >= stop_loss):
            return ExitIntelligenceResult(
                symbol=symbol,
                domain=domain,
                status="STOP-LOSS PRICE OBSERVED",
                observed_price=observed_price,
                source=source,
                timestamp=ts_str,
                distance_to_stop_pct=dist_stop,
                distance_to_target_pct=dist_tgt,
                reasons=[f"Observed price ₹{observed_price:.2f} breached configured stop-loss ₹{stop_loss:.2f}."],
            )

    # 2. Target observed
    if target_price is not None:
        if (is_long and observed_price >= target_price) or ((not is_long) and observed_price <= target_price):
            return ExitIntelligenceResult(
                symbol=symbol,
                domain=domain,
                status="TARGET PRICE OBSERVED",
                observed_price=observed_price,
                source=source,
                timestamp=ts_str,
                distance_to_stop_pct=dist_stop,
                distance_to_target_pct=dist_tgt,
                reasons=[f"Observed price ₹{observed_price:.2f} reached configured target ₹{target_price:.2f}."],
            )

    # 3. Intraday square-off time approaching/reached
    if is_intraday and ist_hhmm and ist_hhmm >= squareoff_hhmm:
        return ExitIntelligenceResult(
            symbol=symbol,
            domain=domain,
            status="EXIT CONDITION REACHED",
            observed_price=observed_price,
            source=source,
            timestamp=ts_str,
            distance_to_stop_pct=dist_stop,
            distance_to_target_pct=dist_tgt,
            reasons=[f"Configured intraday square-off time ({squareoff_hhmm} IST) reached (current {ist_hhmm} IST)."],
        )

    # 4. Original ORB setup invalidated (price returned inside OR)
    if is_long and orh is not None and entry_price > orh and observed_price < orh:
        return ExitIntelligenceResult(
            symbol=symbol,
            domain=domain,
            status="ORIGINAL SETUP INVALIDATED",
            observed_price=observed_price,
            source=source,
            timestamp=ts_str,
            distance_to_stop_pct=dist_stop,
            distance_to_target_pct=dist_tgt,
            reasons=[f"Failed breakout: observed price ₹{observed_price:.2f} returned inside ORH ₹{orh:.2f}."],
        )
    if (not is_long) and orl is not None and entry_price < orl and observed_price > orl:
        return ExitIntelligenceResult(
            symbol=symbol,
            domain=domain,
            status="ORIGINAL SETUP INVALIDATED",
            observed_price=observed_price,
            source=source,
            timestamp=ts_str,
            distance_to_stop_pct=dist_stop,
            distance_to_target_pct=dist_tgt,
            reasons=[f"Failed breakdown: observed price ₹{observed_price:.2f} returned inside ORL ₹{orl:.2f}."],
        )

    # 5. Partial profit booking zone (>= 70% of target distance achieved)
    if target_price is not None and abs(target_price - entry_price) > 0:
        progress = ((observed_price - entry_price) / (target_price - entry_price)) if is_long else ((entry_price - observed_price) / (entry_price - target_price))
        if progress >= 0.70:
            return ExitIntelligenceResult(
                symbol=symbol,
                domain=domain,
                status="CONSIDER PARTIAL PROFIT BOOKING",
                observed_price=observed_price,
                source=source,
                timestamp=ts_str,
                distance_to_stop_pct=dist_stop,
                distance_to_target_pct=dist_tgt,
                reasons=[f"Position reached {progress * 100:.0f}% of distance to target ₹{target_price:.2f}."],
            )

    # 6. VWAP weakening warning
    if vwap is not None:
        if (is_long and observed_price < vwap) or ((not is_long) and observed_price > vwap):
            reasons.append(f"Momentum weakening: price ₹{observed_price:.2f} crossed against VWAP ₹{vwap:.2f}.")
            return ExitIntelligenceResult(
                symbol=symbol,
                domain=domain,
                status="MONITOR",
                observed_price=observed_price,
                source=source,
                timestamp=ts_str,
                distance_to_stop_pct=dist_stop,
                distance_to_target_pct=dist_tgt,
                reasons=reasons,
            )

    return ExitIntelligenceResult(
        symbol=symbol,
        domain=domain,
        status="HOLD",
        observed_price=observed_price,
        source=source,
        timestamp=ts_str,
        distance_to_stop_pct=dist_stop,
        distance_to_target_pct=dist_tgt,
        reasons=["Configured thesis conditions remain valid."],
    )
