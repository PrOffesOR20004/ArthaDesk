"""Economic Validation Lab, Block-Bootstrap CI, Strategy Governance & Live-Session Canary Recorder (v0.7.1 Sections 5-6 & 13).

Core scientific guarantees:
- Statistical skill (ROC-AUC / Brier) NEVER implies economic profitability.
- Block-bootstrap resampling preserves within-session correlation across trades on the same trading day.
- Pre-registered economic acceptance gates:
  1. Net expectancy > ₹0 after full Groww/NSE statutory fees + IPFT + realistic slippage.
  2. Profit Factor >= 1.20.
  3. Block-bootstrap 95% CI lower bound > ₹0 (a CI crossing zero is INSUFFICIENT EVIDENCE).
  4. Positive leave-best-day-out AND leave-best-symbol-out net P&L (no single-day/single-symbol luck).
  5. >= 30 genuine live NSE forward sessions AND >= 100 independent completed forward paper trades.
- Persistent Live-Session Canary Recorder strictly rejects off-hours/synthetic ticks when `require_market_open=True`
  so simulated tests can NEVER masquerade as genuine NSE market-hours verification.
"""

from __future__ import annotations

import json
import math
import random
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.config import IST, ROOT_DIR
from app.models.tables import MLForwardPrediction, PaperTrade
from app.quant.data_quality import get_market_phase
from app.quant.ml.registry import MIN_LIVE_FORWARD_SESSIONS, MIN_LIVE_FORWARD_TRADES, get_central_model_registry
from app.quant.strategies.intraday_suite import INTRADAY_STRATEGY_REGISTRY

CANARY_LEDGER_PATH = ROOT_DIR / "artifacts" / "live_session_canary.jsonl"
ECON_EVIDENCE_PATH = ROOT_DIR / "artifacts" / "v071_strategy_economic_summary.json"

MIN_PROFIT_FACTOR_GATE = 1.20


def block_bootstrap_expectancy_ci(
    trades: list[dict[str, Any]],
    *,
    n_boot: int = 1000,
    seed: int = 2026071,
) -> dict[str, Any]:
    """Day-block bootstrap 95% confidence interval for mean net P&L per trade (preserves same-day dependence)."""
    if not trades:
        return {
            "n_trades": 0,
            "n_sessions": 0,
            "mean_net_pnl": 0.0,
            "ci_95_low": None,
            "ci_95_high": None,
            "crosses_zero": True,
            "method": "day_block_bootstrap_1000",
        }

    by_day: dict[str, list[float]] = defaultdict(list)
    for t in trades:
        day_key = str(t.get("date") or t.get("session_date") or "unknown")[:10]
        by_day[day_key].append(float(t.get("net") if t.get("net") is not None else t.get("net_pnl") or 0.0))

    day_keys = sorted(by_day.keys())
    n_days = len(day_keys)
    all_nets = [v for vals in by_day.values() for v in vals]
    point_mean = sum(all_nets) / len(all_nets)

    if n_days < 2:
        return {
            "n_trades": len(all_nets),
            "n_sessions": n_days,
            "mean_net_pnl": round(point_mean, 2),
            "ci_95_low": None,
            "ci_95_high": None,
            "crosses_zero": True,
            "method": "day_block_bootstrap_1000",
            "note": "Need >= 2 distinct trading sessions for block bootstrap CI.",
        }

    rng = random.Random(seed)
    boot_means: list[float] = []
    for _ in range(n_boot):
        sample_sum = 0.0
        sample_n = 0
        for _ in range(n_days):
            d = day_keys[rng.randrange(n_days)]
            vals = by_day[d]
            sample_sum += sum(vals)
            sample_n += len(vals)
        if sample_n > 0:
            boot_means.append(sample_sum / sample_n)

    boot_means.sort()
    lo = boot_means[int(0.025 * len(boot_means))]
    hi = boot_means[min(len(boot_means) - 1, int(0.975 * len(boot_means)))]

    return {
        "n_trades": len(all_nets),
        "n_sessions": n_days,
        "mean_net_pnl": round(point_mean, 2),
        "ci_95_low": round(lo, 2),
        "ci_95_high": round(hi, 2),
        "crosses_zero": lo <= 0.0,
        "method": "day_block_bootstrap_1000",
    }


def compute_economic_robustness(trades: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute complete Section 6.4 & 6.5 economic metrics, sensitivity to best day/symbol, and acceptance verdict."""
    if not trades:
        return {
            "trades": 0,
            "distinct_sessions": 0,
            "distinct_symbols": 0,
            "net_pnl": 0.0,
            "gross_pnl": 0.0,
            "total_charges": 0.0,
            "win_rate_pct": 0.0,
            "profit_factor": 0.0,
            "net_expectancy_inr": 0.0,
            "median_trade_net": 0.0,
            "avg_win": 0.0,
            "avg_loss": 0.0,
            "max_drawdown_inr": 0.0,
            "recovery_factor": 0.0,
            "max_consecutive_losses": 0,
            "best_day_pnl": 0.0,
            "worst_day_pnl": 0.0,
            "leave_best_day_out_net": 0.0,
            "leave_best_symbol_out_net": 0.0,
            "bootstrap_ci": block_bootstrap_expectancy_ci([]),
            "economic_verdict": "INSUFFICIENT EVIDENCE",
            "unmet_gates": ["Zero completed trades."],
        }

    nets = [float(t.get("net") if t.get("net") is not None else t.get("net_pnl") or 0.0) for t in trades]
    grosses = [float(t.get("gross") if t.get("gross") is not None else t.get("gross_pnl") or 0.0) for t in trades]
    charges = [float(t.get("charges") or 0.0) for t in trades]

    wins = [x for x in nets if x > 0]
    losses = [x for x in nets if x <= 0]
    sum_wins = sum(wins)
    sum_losses_abs = abs(sum(losses))
    pf = round(sum_wins / sum_losses_abs, 2) if sum_losses_abs > 0 else (99.9 if sum_wins > 0 else 0.0)

    # Equity curve drawdown & consecutive losses
    eq = 0.0
    peak = 0.0
    max_dd = 0.0
    consec = 0
    max_consec = 0
    for x in nets:
        eq += x
        if eq > peak:
            peak = eq
        dd = peak - eq
        if dd > max_dd:
            max_dd = dd
        if x <= 0:
            consec += 1
            max_consec = max(max_consec, consec)
        else:
            consec = 0

    by_day: dict[str, float] = defaultdict(float)
    by_sym: dict[str, float] = defaultdict(float)
    for t, x in zip(trades, nets):
        by_day[str(t.get("date") or t.get("session_date") or "unknown")[:10]] += x
        by_sym[str(t.get("symbol") or "UNKNOWN").upper()] += x

    best_day_val = max(by_day.values()) if by_day else 0.0
    worst_day_val = min(by_day.values()) if by_day else 0.0
    best_sym_val = max(by_sym.values()) if by_sym else 0.0
    total_net = sum(nets)
    lbdo = total_net - best_day_val
    lbso = total_net - best_sym_val
    sorted_nets = sorted(nets)
    med = sorted_nets[len(sorted_nets) // 2]
    ci = block_bootstrap_expectancy_ci(trades)

    unmet: list[str] = []
    if len(trades) < 30:
        unmet.append(f"Sample size {len(trades)} < 30 minimum trades.")
    if total_net <= 0:
        unmet.append(f"Negative net P&L (₹{total_net:,.2f}).")
    if pf < MIN_PROFIT_FACTOR_GATE:
        unmet.append(f"Profit factor {pf:.2f} < {MIN_PROFIT_FACTOR_GATE:.2f} gate.")
    if ci["crosses_zero"]:
        unmet.append(f"95% block-bootstrap CI [{ci['ci_95_low']}, {ci['ci_95_high']}] crosses zero.")
    if lbdo <= 0:
        unmet.append(f"Not robust to removing best trading day (leave-best-day-out net ₹{lbdo:,.2f} <= 0).")
    if lbso <= 0 and len(by_sym) > 1:
        unmet.append(f"Not robust to removing best symbol (leave-best-symbol-out net ₹{lbso:,.2f} <= 0).")

    if total_net < 0 and len(trades) >= 30:
        verdict = "REJECTED"
    elif not unmet:
        verdict = "BACKTEST CANDIDATE (PENDING 30-SESSION FORWARD)"
    else:
        verdict = "INSUFFICIENT EVIDENCE"

    return {
        "trades": len(trades),
        "distinct_sessions": len(by_day),
        "distinct_symbols": len(by_sym),
        "gross_pnl": round(sum(grosses), 2),
        "total_charges": round(sum(charges), 2),
        "net_pnl": round(total_net, 2),
        "win_rate_pct": round(len(wins) / len(trades) * 100.0, 2),
        "profit_factor": pf,
        "net_expectancy_inr": round(total_net / len(trades), 2),
        "median_trade_net": round(med, 2),
        "avg_win": round(sum_wins / len(wins), 2) if wins else 0.0,
        "avg_loss": round(sum(losses) / len(losses), 2) if losses else 0.0,
        "max_drawdown_inr": round(max_dd, 2),
        "recovery_factor": round(total_net / max_dd, 2) if max_dd > 0 else 0.0,
        "max_consecutive_losses": max_consec,
        "best_day_pnl": round(best_day_val, 2),
        "worst_day_pnl": round(worst_day_val, 2),
        "leave_best_day_out_net": round(lbdo, 2),
        "leave_best_symbol_out_net": round(lbso, 2),
        "bootstrap_ci": ci,
        "economic_verdict": verdict,
        "unmet_gates": unmet,
    }


class LiveSessionCanaryRecorder:
    """Persistent, immutable live NSE regular-session canary recorder (Section 13).

    Guarantees:
    - Never accepts off-hours or synthetic ticks when `require_market_open=True`.
    - Appends immutable JSONL records so genuine market-hours ticks build auditable live-session proof.
    - Reports `PENDING LIVE SESSION` honestly until genuine regular-session NSE records exist.
    """

    def __init__(self, ledger_path: Path | None = None) -> None:
        self.ledger_path = ledger_path or CANARY_LEDGER_PATH

    def record_event(
        self,
        *,
        symbol: str,
        ltp: float,
        provider: str,
        provider_timestamp_iso: str,
        event_kind: str = "LIVE_TICK_PROPAGATION",
        volume: int | None = None,
        portfolio_pnl_inr: float | None = None,
        candle_finalized: bool = False,
        alert_triggered: bool = False,
        require_market_open: bool = True,
        now_ist_override: datetime | None = None,
    ) -> dict[str, Any]:
        phase = get_market_phase(now_ist_override)
        if require_market_open and not phase.get("is_open"):
            return {
                "recorded": False,
                "status": "PENDING LIVE SESSION",
                "reason": (
                    f"NSE regular market session is currently {phase.get('display_label', phase.get('phase'))}. "
                    "Canary recorder strictly refuses off-hours/synthetic production ticks."
                ),
                "market_phase": phase,
            }
        if provider.lower().startswith("sim") or provider.lower().startswith("mock"):
            return {
                "recorded": False,
                "status": "REJECTED_NON_GENUINE_PROVIDER",
                "reason": "Synthetic or mocked providers cannot populate the live NSE session canary ledger.",
            }

        now_ist = (now_ist_override or datetime.now(IST)).astimezone(IST)
        rec = {
            "recorded_at_ist": now_ist.isoformat(),
            "session_date_ist": now_ist.date().isoformat(),
            "market_phase": phase.get("phase"),
            "event_kind": event_kind,
            "symbol": symbol.upper(),
            "ltp": float(ltp),
            "volume": volume,
            "provider": provider,
            "provider_timestamp": provider_timestamp_iso,
            "portfolio_pnl_inr": portfolio_pnl_inr,
            "candle_finalized": bool(candle_finalized),
            "alert_triggered": bool(alert_triggered),
            "live_order_execution_enabled": False,
        }
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        with self.ledger_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")
        return {"recorded": True, "status": "LIVE_SESSION_RECORDED", "record": rec}

    def get_status(self) -> dict[str, Any]:
        records: list[dict[str, Any]] = []
        if self.ledger_path.exists():
            for line in self.ledger_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    records.append(json.loads(line))
                except Exception:
                    continue
        sessions = sorted({r.get("session_date_ist") for r in records if r.get("session_date_ist")})
        symbols = sorted({r.get("symbol") for r in records if r.get("symbol")})
        phase = get_market_phase()
        return {
            "canary_status": "LIVE_SESSION_VERIFIED" if len(records) >= 5 and len(symbols) >= 3 else "PENDING LIVE SESSION",
            "market_phase": phase,
            "total_genuine_events": len(records),
            "distinct_live_sessions": len(sessions),
            "session_dates": sessions,
            "distinct_symbols_observed": symbols,
            "recent_events": records[-10:],
            "ledger_path": str(self.ledger_path),
            "honest_disclosure": (
                "Genuine NSE regular-session canary events recorded."
                if records
                else "NSE cash market is closed; live-session UI canary remains honestly PENDING LIVE SESSION until the next 09:15-15:30 IST trading session."
            ),
        }


live_session_canary = LiveSessionCanaryRecorder()


def get_economic_validation_dashboard(db: Session) -> dict[str, Any]:
    """Unified Economic Validation Lab & Paper Forward Programme Dashboard (Section 6.8)."""
    fwd_rows = db.query(MLForwardPrediction).order_by(MLForwardPrediction.prediction_timestamp.desc()).all()
    groww_fwd = [r for r in fwd_rows if (r.data_mode or "").upper() == "GROWW_LIVE"]
    non_groww_fwd = [r for r in fwd_rows if (r.data_mode or "").upper() != "GROWW_LIVE"]
    groww_completed = [
        r for r in groww_fwd
        if r.outcome_status and r.outcome_status not in ("PENDING", "CANCELLED", "INVALID")
    ]
    groww_pending = [r for r in groww_fwd if not r.outcome_status or r.outcome_status == "PENDING"]
    groww_invalid = [r for r in groww_fwd if r.outcome_status in ("CANCELLED", "INVALID")]
    groww_rejected_candidates = [
        r for r in groww_fwd if (r.proposed_action or "").upper() in ("WAIT / NO TRADE", "NO TRADE", "REJECTED")
    ]

    distinct_live_sessions = sorted(
        {
            (r.prediction_timestamp.replace(tzinfo=timezone.utc) if r.prediction_timestamp.tzinfo is None else r.prediction_timestamp)
            .astimezone(IST)
            .date()
            .isoformat()
            for r in groww_completed
            if r.prediction_timestamp
        }
    )

    paper_trades = db.query(PaperTrade).order_by(PaperTrade.executed_at.desc()).all()
    paper_trade_dicts = [
        {
            "symbol": t.trading_symbol,
            "date": (t.executed_at.astimezone(IST).date().isoformat() if t.executed_at else "unknown"),
            "gross": float(t.gross_pnl or 0),
            "charges": float(t.charges or 0),
            "net": float(t.net_pnl or 0),
        }
        for t in paper_trades
    ]
    paper_econ = compute_economic_robustness(paper_trade_dicts)

    # Separated counters (v0.7.2 Section 8): NEVER count simulator trades or fixtures as genuine forward outcomes!
    separated_counters = {
        "genuine_sessions_completed": len(distinct_live_sessions),
        "genuine_forward_outcomes_completed": len(groww_completed),
        "pending_outcomes": len(groww_pending),
        "rejected_candidates": len(groww_rejected_candidates),
        "invalid_records": len(groww_invalid),
        "simulator_trades": len(paper_trades),
        "demo_or_test_fixture_predictions": len(non_groww_fwd),
        "note": (
            f"{len(paper_trades)} closed simulator trades are strictly isolated from genuine Groww "
            "forward-validation outcomes and are NEVER counted toward the 30-session / 100-outcome gate."
        ),
    }

    # Load saved v0.7.1 20-strategy economic & slippage stress summary if generated
    strategy_gov: list[dict[str, Any]] = []
    if ECON_EVIDENCE_PATH.exists():
        try:
            saved = json.loads(ECON_EVIDENCE_PATH.read_text(encoding="utf-8"))
            strategy_gov = saved.get("strategies", [])
        except Exception:
            strategy_gov = []
    if not strategy_gov:
        for code, meta in INTRADAY_STRATEGY_REGISTRY.items():
            strategy_gov.append(
                {
                    "strategy_code": code,
                    "name": meta.get("name", code),
                    "direction": meta.get("side", "LONG"),
                    "governance_status": "RESEARCH ONLY",
                    "economic_status": "INSUFFICIENT EVIDENCE",
                }
            )

    registry = get_central_model_registry(db)
    canary = live_session_canary.get_status()

    return {
        "generated_at_ist": datetime.now(IST).isoformat(),
        "live_order_execution_enabled": False,
        "forward_programme": {
            "target_min_live_sessions": MIN_LIVE_FORWARD_SESSIONS,
            "completed_live_sessions": len(distinct_live_sessions),
            "pending_live_sessions": max(0, MIN_LIVE_FORWARD_SESSIONS - len(distinct_live_sessions)),
            "session_dates": distinct_live_sessions,
            "target_min_forward_trades": MIN_LIVE_FORWARD_TRADES,
            "recorded_groww_predictions": len(groww_fwd),
            "completed_groww_predictions": len(groww_completed),
            "pending_groww_predictions": len(groww_fwd) - len(groww_completed),
            "paper_completed_trades": len(paper_trades),
            "separated_counters": separated_counters,
            "paper_economic_metrics": paper_econ,
            "programme_status": (
                "ECONOMICALLY VALIDATED"
                if (
                    len(distinct_live_sessions) >= MIN_LIVE_FORWARD_SESSIONS
                    and len(groww_completed) >= MIN_LIVE_FORWARD_TRADES
                    and not paper_econ["unmet_gates"]
                )
                else "INSUFFICIENT EVIDENCE"
            ),
            "next_approval_gate": (
                f"Accumulate {max(0, MIN_LIVE_FORWARD_SESSIONS - len(distinct_live_sessions))} more genuine NSE live sessions "
                f"and {max(0, MIN_LIVE_FORWARD_TRADES - len(groww_completed))} more immutable Groww forward outcomes."
            ),
        },
        "pre_registered_gates": {
            "min_net_expectancy_inr": "> 0.00 after brokerage, STT, stamp, txn, SEBI, IPFT, GST & slippage",
            "min_profit_factor": MIN_PROFIT_FACTOR_GATE,
            "bootstrap_ci_95_lower_bound": "> 0.00 (day-block bootstrap preserving intra-day dependence)",
            "robustness": "Positive after leave-best-day-out AND leave-best-symbol-out",
            "min_live_sessions": MIN_LIVE_FORWARD_SESSIONS,
            "min_independent_forward_trades": MIN_LIVE_FORWARD_TRADES,
        },
        "model_registry_summary": registry["summary"],
        "strategy_governance_summary": {
            "total_strategies": len(strategy_gov),
            "economically_validated": sum(1 for s in strategy_gov if s.get("governance_status") == "ECONOMICALLY VALIDATED"),
            "paper_forward_candidates": sum(1 for s in strategy_gov if s.get("governance_status") == "PAPER FORWARD TESTING"),
            "research_only": sum(1 for s in strategy_gov if s.get("governance_status") == "RESEARCH ONLY"),
            "rejected_or_disabled": sum(1 for s in strategy_gov if s.get("governance_status") in ("REJECTED", "DISABLED")),
        },
        "strategies": strategy_gov,
        "live_session_canary": canary,
    }
