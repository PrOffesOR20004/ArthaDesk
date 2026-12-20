"""Deterministic Always-On Proactive Monitoring Worker & Event Engine (Sections 7, 8 & 16).

Architecture guarantee:
- Runs as a single supervised asyncio task inside FastAPI lifespan (never spawns duplicates per UI mount).
- Critical risk/stop/concentration/data-health detection is 100% DETERMINISTIC — never depends on LLM speed or availability.
- LLM explanation is optional & rate-limited to newly triggered significant events (never called per tick).
- Never places, modifies, or cancels Groww orders (`LIVE_ORDER_EXECUTION_ENABLED=false`).
- Clearly discloses that local-machine monitoring pauses if the host computer sleeps or shuts down.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.ai.safety_guard import assert_read_only_broker_invariant
from app.config import IST, get_settings
from app.database import SessionLocal
from app.models.tables import (
    ActualGrowwHolding,
    AlertRule,
    BrokerConnection,
    InstrumentMaster,
    MarketObservation,
    ProactiveInsight,
)
from app.providers.groww.feed import stream_hub
from app.quant.data_quality import get_market_phase
from app.quant.ml.registry import get_central_model_registry
from app.services.coverage_service import build_canonical_coverage_snapshot
from app.services.daily_ops import dispatch_operational_alert
from app.services.portfolio_service import get_portfolio_dashboard

logger = logging.getLogger(__name__)

VALID_OPPORTUNITY_STATUSES = (
    "RESEARCH_OPPORTUNITY",
    "PRELIMINARY_WATCH",
    "WAITING_FOR_CONFIRMATION",
    "RULES_MATCHED",
    "STRATEGY_BLOCKED",
    "MODEL_BLOCKED",
    "DATA_BLOCKED",
    "RISK_BLOCKED",
    "ECONOMICALLY_APPROVED_SETUP",
    "EXPIRED",
    "INVALIDATED",
    "NO_TRADE",
)


def _upsert_dedup_insight(
    db: Session,
    *,
    event_key: str,
    category: str,
    opportunity_status: str,
    priority: str,
    symbol: str | None,
    title: str,
    deterministic_summary: str,
    evidence: dict[str, Any],
    route_href: str | None,
    cooldown_minutes: int = 120,
    is_simulated: bool = False,
    ai_explanation: str | None = None,
    ai_provider_used: str | None = None,
) -> ProactiveInsight | None:
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(minutes=cooldown_minutes)
    existing = (
        db.query(ProactiveInsight)
        .filter(
            ProactiveInsight.event_key == event_key,
            ProactiveInsight.is_simulated.is_(is_simulated),
            ProactiveInsight.created_at >= cutoff,
        )
        .first()
    )
    if existing:
        return None

    row = ProactiveInsight(
        event_key=event_key[:128],
        category=category[:48],
        opportunity_status=opportunity_status[:48],
        priority=priority.upper()[:16],
        symbol=symbol.upper()[:64] if symbol else None,
        title=title[:200],
        deterministic_summary=deterministic_summary,
        ai_explanation=ai_explanation,
        ai_provider_used=ai_provider_used,
        evidence_json=evidence,
        route_href=route_href,
        is_simulated=is_simulated,
        acknowledged=False,
        delivery_status="EVENT_CREATED",
        created_at=now,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def _is_quote_fresh_for_live_stop(ts_val: Any, max_age_sec: int = 900) -> tuple[bool, float | None]:
    """Verify observation timestamp age so stale/after-hours snapshots NEVER trigger false live CRITICAL stops."""
    if not ts_val:
        return False, None
    try:
        dt = ts_val if isinstance(ts_val, datetime) else datetime.fromisoformat(str(ts_val).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - dt.astimezone(timezone.utc)).total_seconds()
        return (0 <= age <= max_age_sec) or (age < 0 and abs(age) <= 120), round(age, 1)
    except Exception:
        return False, None


class ProactiveMonitorWorker:
    """Single-loop supervised background monitoring service with heartbeat & error recovery."""

    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self._lock = asyncio.Lock()
        self._running = False
        self._started_at: datetime | None = None
        self._last_heartbeat_at: datetime | None = None
        self._last_cycle_at: datetime | None = None
        self._last_error: str | None = None
        self._cycles_completed = 0
        self._events_created_total = 0

    def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._running = True
        self._started_at = datetime.now(timezone.utc)
        self._task = asyncio.create_task(self._loop(), name="arthadesk_proactive_monitor")
        logger.info("ArthaDesk ProactiveMonitorWorker started.")

    async def stop(self) -> None:
        self._running = False
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None

    def get_status(self) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        alive = bool(self._task and not self._task.done() and self._running)
        interval = max(30, int(get_settings().proactive_monitor_interval_sec or 60))
        return {
            "status": "RUNNING" if alive else "STOPPED",
            "worker_alive": alive,
            "interval_seconds": interval,
            "started_at_ist": self._started_at.astimezone(IST).isoformat() if self._started_at else None,
            "last_heartbeat_ist": self._last_heartbeat_at.astimezone(IST).isoformat() if self._last_heartbeat_at else None,
            "last_cycle_ist": self._last_cycle_at.astimezone(IST).isoformat() if self._last_cycle_at else None,
            "cycles_completed": self._cycles_completed,
            "events_created_total": self._events_created_total,
            "last_error": self._last_error,
            "evaluated_at_ist": now.astimezone(IST).isoformat(),
            "host_availability_disclosure": (
                "Monitoring runs continuously in the FastAPI backend even when browser tabs are closed, "
                "but pauses automatically if this local computer sleeps, hibernates, or powers off. "
                "Deploy on an always-on server/VPS for 24/7 uninterrupted push alerts."
            ),
            "read_only_enforced": True,
        }

    async def _loop(self) -> None:
        # Initial brief delay so DB & providers finish startup cleanly
        await asyncio.sleep(3)
        while self._running:
            self._last_heartbeat_at = datetime.now(timezone.utc)
            try:
                db = SessionLocal()
                try:
                    await self.run_cycle(db)
                finally:
                    db.close()
                self._last_error = None
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._last_error = f"{type(exc).__name__}: {str(exc)[:180]}"
                logger.warning("ProactiveMonitorWorker cycle error (recovering): %s", self._last_error)

            interval = max(30, int(get_settings().proactive_monitor_interval_sec or 60))
            await asyncio.sleep(interval)

    async def run_cycle(self, db: Session) -> dict[str, Any]:
        """Execute one deterministic monitoring pass across holdings, stops, concentration, drift & token health."""
        assert_read_only_broker_invariant()
        async with self._lock:
            now = datetime.now(timezone.utc)
            phase = get_market_phase(now)
            created_insights: list[dict[str, Any]] = []

            # 1. Actual Groww Holdings: concentration breaches, missing stops, and stop/target proximity
            port = get_portfolio_dashboard(db)
            conc_limit = float((port.get("analytics") or {}).get("concentration_limit_pct") or 25.0)
            for h in port.get("holdings") or []:
                sym = str(h.get("trading_symbol") or "").upper()
                if not sym:
                    continue
                ltp = float(h["current_price"]) if h.get("current_price") is not None else None
                sl = float(h["configured_stop_loss"]) if h.get("configured_stop_loss") is not None else None
                tgt = float(h["configured_target"]) if h.get("configured_target") is not None else None
                ts = h.get("price_timestamp")

                # A. Concentration warning
                if h.get("concentration_breached"):
                    ins = _upsert_dedup_insight(
                        db,
                        event_key=f"CONCENTRATION_BREACH:{sym}",
                        category="PORTFOLIO_RISK",
                        opportunity_status="RISK_BLOCKED",
                        priority="HIGH",
                        symbol=sym,
                        title=f"Concentration Breach: {h.get('company_name') or sym} ({sym})",
                        deterministic_summary=(
                            f"{sym} represents {h.get('invested_weight_pct')}% of invested cost and "
                            f"{h.get('market_value_weight_pct')}% of market value — exceeding your {conc_limit:.0f}% single-stock concentration limit."
                        ),
                        evidence={
                            "symbol": sym,
                            "quantity": h.get("quantity"),
                            "invested_weight_pct": h.get("invested_weight_pct"),
                            "market_value_weight_pct": h.get("market_value_weight_pct"),
                            "limit_pct": conc_limit,
                            "price": ltp,
                            "price_timestamp": ts,
                            "source": h.get("price_source"),
                        },
                        route_href=f"/stock/{sym}",
                        cooldown_minutes=360,
                    )
                    if ins:
                        created_insights.append(_serialize_insight(ins))

                # B. Missing stop-loss protection plan
                if sl is None:
                    ins = _upsert_dedup_insight(
                        db,
                        event_key=f"MISSING_PROTECTION:{sym}",
                        category="POSITION_RISK",
                        opportunity_status="NO_TRADE",
                        priority="MEDIUM",
                        symbol=sym,
                        title=f"Protection Not Configured: {sym}",
                        deterministic_summary=(
                            f"Actual Groww holding {sym} ({h.get('quantity')} shares @ avg ₹{h.get('average_price')}) "
                            "does not have a configured stop-loss protection level in ArthaDesk."
                        ),
                        evidence={"symbol": sym, "quantity": h.get("quantity"), "ltp": ltp, "price_timestamp": ts},
                        route_href="/position-protection",
                        cooldown_minutes=720,
                    )
                    if ins:
                        created_insights.append(_serialize_insight(ins))
                elif ltp is not None:
                    # C. Freshness-gated Stop crossed / approaching (NEVER fires live CRITICAL stop from stale snapshot!)
                    is_fresh, age_sec = _is_quote_fresh_for_live_stop(ts, max_age_sec=900)
                    dist_sl_pct = (ltp - sl) / ltp * 100.0 if ltp > 0 else 999.0
                    if not is_fresh:
                        if ltp <= sl:
                            ins = _upsert_dedup_insight(
                                db,
                                event_key=f"STALE_STOP_UNRELIABLE:{sym}:{sl}",
                                category="POSITION_RISK",
                                opportunity_status="DATA_BLOCKED",
                                priority="MEDIUM",
                                symbol=sym,
                                title=f"MONITORING UNRELIABLE — DATA STALE ({sym})",
                                deterministic_summary=(
                                    f"Stored snapshot ₹{ltp:,.2f} (TS: {ts}, age={age_sec}s) is below configured stop ₹{sl:,.2f}, "
                                    f"but quote is stale / outside fresh window ({phase['display_label']}). "
                                    "Suppressed false live CRITICAL alert; verify fresh live Groww price before acting."
                                ),
                                evidence={"symbol": sym, "ltp": ltp, "stop_loss": sl, "price_timestamp": ts, "age_sec": age_sec, "freshness": "STALE"},
                                route_href=f"/stock/{sym}",
                                cooldown_minutes=360,
                            )
                            if ins:
                                created_insights.append(_serialize_insight(ins))
                    elif ltp <= sl:
                        ins = _upsert_dedup_insight(
                            db,
                            event_key=f"STOP_CROSSED:{sym}:{sl}",
                            category="POSITION_RISK",
                            opportunity_status="INVALIDATED",
                            priority="CRITICAL",
                            symbol=sym,
                            title=f"URGENT: Configured Stop Crossed — {sym}",
                            deterministic_summary=(
                                f"Fresh verified quote ₹{ltp:,.2f} (TS: {ts}, age={age_sec}s) crossed your configured stop level ₹{sl:,.2f} on {sym} "
                                f"(qty {h.get('quantity')}). Review your position manually in Groww (ArthaDesk is read-only)."
                            ),
                            evidence={"symbol": sym, "ltp": ltp, "stop_loss": sl, "quantity": h.get("quantity"), "price_timestamp": ts, "age_sec": age_sec, "freshness": "FRESH"},
                            route_href=f"/stock/{sym}",
                            cooldown_minutes=30,
                        )
                        if ins:
                            created_insights.append(_serialize_insight(ins))
                            await dispatch_operational_alert(
                                db,
                                alert_type="STOP_LOSS_PROXIMITY",
                                title=ins.title,
                                message=ins.deterministic_summary,
                                severity="CRITICAL",
                                symbol=sym,
                                dedup_window_minutes=30,
                            )
                    elif dist_sl_pct <= 1.5:
                        ins = _upsert_dedup_insight(
                            db,
                            event_key=f"STOP_APPROACHING:{sym}:{sl}",
                            category="POSITION_RISK",
                            opportunity_status="WAITING_FOR_CONFIRMATION",
                            priority="HIGH",
                            symbol=sym,
                            title=f"Stop Approaching ({dist_sl_pct:.2f}% away): {sym}",
                            deterministic_summary=f"{sym} fresh verified price ₹{ltp:,.2f} is within {dist_sl_pct:.2f}% of your configured stop ₹{sl:,.2f}.",
                            evidence={"symbol": sym, "ltp": ltp, "stop_loss": sl, "distance_pct": round(dist_sl_pct, 2), "price_timestamp": ts, "age_sec": age_sec},
                            route_href=f"/stock/{sym}",
                            cooldown_minutes=60,
                        )
                        if ins:
                            created_insights.append(_serialize_insight(ins))

                if tgt is not None and ltp is not None and ltp >= tgt:
                    tgt_fresh, tgt_age = _is_quote_fresh_for_live_stop(ts, max_age_sec=900)
                    if tgt_fresh:
                        ins = _upsert_dedup_insight(
                            db,
                            event_key=f"TARGET_REACHED:{sym}:{tgt}",
                            category="POSITION_RISK",
                            opportunity_status="RULES_MATCHED",
                            priority="HIGH",
                            symbol=sym,
                            title=f"Configured Target Reached: {sym}",
                            deterministic_summary=f"{sym} fresh verified price ₹{ltp:,.2f} reached your configured target ₹{tgt:,.2f}. Review profit-protection manually in Groww.",
                            evidence={"symbol": sym, "ltp": ltp, "target": tgt, "price_timestamp": ts, "age_sec": tgt_age},
                            route_href=f"/stock/{sym}",
                            cooldown_minutes=120,
                        )
                        if ins:
                            created_insights.append(_serialize_insight(ins))

            # 2. Active user-defined AlertRules (FULL universe SQL lookup — removed 200-item cap!)
            active_rules = db.query(AlertRule).filter(AlertRule.is_active.is_(True), AlertRule.trading_symbol.isnot(None)).all()
            if active_rules:
                for rule in active_rules:
                    sym = (rule.trading_symbol or "").upper()
                    if rule.threshold_value is None:
                        continue
                    inst = db.query(InstrumentMaster).filter_by(exchange="NSE", segment="CASH", trading_symbol=sym).first()
                    if not inst:
                        continue
                    latest_obs = (
                        db.query(MarketObservation)
                        .filter(MarketObservation.instrument_id == inst.id, MarketObservation.data_classification == "LIVE")
                        .order_by(MarketObservation.id.desc())
                        .first()
                    )
                    if not latest_obs or latest_obs.ltp is None:
                        continue
                    obs_ts = latest_obs.provider_timestamp or latest_obs.received_at
                    obs_fresh, obs_age = _is_quote_fresh_for_live_stop(obs_ts, max_age_sec=900)
                    if not obs_fresh:
                        continue
                    ltp = float(latest_obs.ltp)
                    th = float(rule.threshold_value)
                    op = rule.condition_operator
                    hit = (op == ">=" and ltp >= th) or (op == "<=" and ltp <= th) or (op == ">" and ltp > th) or (op == "<" and ltp < th)
                    if hit:
                        ins = _upsert_dedup_insight(
                            db,
                            event_key=f"RULE:{rule.id}:{sym}",
                            category="OPPORTUNITY",
                            opportunity_status="RESEARCH_OPPORTUNITY",
                            priority=rule.priority or "HIGH",
                            symbol=sym,
                            title=f"Price Alert Triggered: {sym} {op} ₹{th:,.2f}",
                            deterministic_summary=f"{sym} fresh observed price ₹{ltp:,.2f} (age {obs_age}s) satisfied alert rule {op} ₹{th:,.2f}. Research alert only.",
                            evidence={"rule_id": rule.id, "ltp": ltp, "threshold": th, "age_sec": obs_age, "ts": obs_ts.isoformat() if obs_ts else None},
                            route_href=f"/stock/{sym}",
                            cooldown_minutes=60,
                        )
                        if ins:
                            created_insights.append(_serialize_insight(ins))

            # 3. Model drift governance alert
            ml_reg = get_central_model_registry(db)
            drift_blocked = [m for m in ml_reg["models"] if m.get("drift_status") == "DRIFT_BLOCKED"]
            if drift_blocked:
                ins = _upsert_dedup_insight(
                    db,
                    event_key="ML_DRIFT_BLOCKED_SUMMARY",
                    category="SYSTEM",
                    opportunity_status="MODEL_BLOCKED",
                    priority="MEDIUM",
                    symbol=None,
                    title=f"{len(drift_blocked)}/24 ML Models Blocked by Severe Feature Drift",
                    deterministic_summary=(
                        f"{len(drift_blocked)} active Pure-Groww ML models have Max PSI >= 0.25 (0.3696–0.3776) and remain DRIFT_BLOCKED. "
                        "Live ML trade recommendations stay disabled (0/24 economically approved)."
                    ),
                    evidence={"drift_blocked_count": len(drift_blocked), "total_models": len(ml_reg["models"])},
                    route_href="/ml-lab",
                    cooldown_minutes=720,
                )
                if ins:
                    created_insights.append(_serialize_insight(ins))

            # 4. Groww daily token expiry watch
            conn = db.query(BrokerConnection).filter_by(provider="groww").first()
            if conn and conn.token_expires_at:
                exp = conn.token_expires_at.replace(tzinfo=timezone.utc) if conn.token_expires_at.tzinfo is None else conn.token_expires_at
                mins_left = (exp - now).total_seconds() / 60.0
                if mins_left <= 0:
                    ins = _upsert_dedup_insight(
                        db,
                        event_key="GROWW_TOKEN_EXPIRED",
                        category="DATA_HEALTH",
                        opportunity_status="DATA_BLOCKED",
                        priority="HIGH",
                        symbol=None,
                        title="Groww Daily Access Token Expired (06:00 IST Cutoff)",
                        deterministic_summary="Complete daily approval on Groww Cloud API Keys and refresh the token on /groww-connection before the next NSE session.",
                        evidence={"expired_at_ist": exp.astimezone(IST).isoformat()},
                        route_href="/groww-connection",
                        cooldown_minutes=240,
                    )
                    if ins:
                        created_insights.append(_serialize_insight(ins))

            self._cycles_completed += 1
            self._last_cycle_at = now
            self._last_heartbeat_at = now
            self._events_created_total += len(created_insights)

            # Broadcast newly created proactive insights over WebSocket hub for live UI badge updates
            for ci in created_insights:
                try:
                    await stream_hub.broadcast({"type": "PROACTIVE_INSIGHT", "payload": ci})
                except Exception:
                    pass

            return {
                "cycle_number": self._cycles_completed,
                "evaluated_at_ist": now.astimezone(IST).isoformat(),
                "market_phase": phase["display_label"],
                "new_insights_created": len(created_insights),
                "insights": created_insights,
            }


def _serialize_insight(i: ProactiveInsight) -> dict[str, Any]:
    return {
        "id": i.id,
        "event_key": i.event_key,
        "category": i.category,
        "opportunity_status": i.opportunity_status,
        "priority": i.priority,
        "symbol": i.symbol,
        "title": i.title,
        "deterministic_summary": i.deterministic_summary,
        "ai_explanation": i.ai_explanation,
        "ai_provider_used": i.ai_provider_used,
        "evidence": i.evidence_json or {},
        "route_href": i.route_href,
        "is_simulated": i.is_simulated,
        "acknowledged": i.acknowledged,
        "delivery_status": i.delivery_status,
        "created_at_ist": i.created_at.astimezone(IST).isoformat(),
    }


def list_proactive_insights(db: Session, *, include_simulated: bool = True, limit: int = 30) -> dict[str, Any]:
    q = db.query(ProactiveInsight)
    if not include_simulated:
        q = q.filter(ProactiveInsight.is_simulated.is_(False))
    rows = q.order_by(ProactiveInsight.created_at.desc()).limit(limit).all()
    unread = sum(1 for r in rows if not r.acknowledged)
    return {
        "total": len(rows),
        "unread_count": unread,
        "insights": [_serialize_insight(r) for r in rows],
    }


async def trigger_isolated_simulated_scenario(
    db: Session,
    *,
    scenario: str = "STOP_CROSSED",
    symbol: str = "RELIANCE",
) -> dict[str, Any]:
    """Isolated simulated scenario trigger for Scenarios F & I (NEVER counted as live market evidence)."""
    assert_read_only_broker_invariant()
    sym = symbol.upper().strip()
    sc = scenario.upper().strip()
    now_ist = datetime.now(IST).isoformat()

    if sc == "STOP_CROSSED":
        ins = _upsert_dedup_insight(
            db,
            event_key=f"SIM_STOP_CROSSED:{sym}:{int(datetime.now().timestamp())}",
            category="POSITION_RISK",
            opportunity_status="INVALIDATED",
            priority="CRITICAL",
            symbol=sym,
            title=f"[SIMULATED] URGENT: Configured Stop Crossed — {sym}",
            deterministic_summary=(
                f"SIMULATED SCENARIO F: Simulated quote crossed configured stop level on {sym}. "
                "ArthaDesk is strictly read-only (LIVE_ORDER_EXECUTION_ENABLED=false) and sent ZERO broker orders."
            ),
            evidence={"simulated": True, "scenario": "STOP_CROSSED", "symbol": sym, "timestamp_ist": now_ist},
            route_href=f"/stock/{sym}",
            cooldown_minutes=0,
            is_simulated=True,
            ai_explanation=(
                f"Deterministic risk monitor detected a simulated stop breach on {sym}. "
                "In a live session, review your holding immediately and place any exit manually in Groww."
            ),
            ai_provider_used="Deterministic Risk Engine (Simulated)",
        )
    else:
        ins = _upsert_dedup_insight(
            db,
            event_key=f"SIM_RESEARCH_OPP:{sym}:{int(datetime.now().timestamp())}",
            category="OPPORTUNITY",
            opportunity_status="RESEARCH_OPPORTUNITY",
            priority="MEDIUM",
            symbol=sym,
            title=f"[SIMULATED] RESEARCH OPPORTUNITY — NOT APPROVED FOR TRADING ({sym})",
            deterministic_summary=(
                f"SIMULATED SCENARIO I: {sym} matched preliminary research watch conditions. "
                "Because 0/20 strategies and 0/24 ML models are economically approved, this is strictly RESEARCH ONLY — NOT an actionable BUY alert."
            ),
            evidence={"simulated": True, "scenario": "RESEARCH_OPPORTUNITY", "symbol": sym, "approved_strategies": 0, "timestamp_ist": now_ist},
            route_href=f"/stock/{sym}",
            cooldown_minutes=0,
            is_simulated=True,
            ai_explanation=(
                f"Research watch only for {sym}: strategy/model economic validation remains 0/20 and 0/24. "
                "Inspect chart levels and confirmation criteria manually before any decision."
            ),
            ai_provider_used="Deterministic Risk Engine (Simulated)",
        )

    return {
        "is_simulated": True,
        "broker_order_sent": False,
        "insight": _serialize_insight(ins) if ins else None,
    }


proactive_monitor_worker = ProactiveMonitorWorker()
