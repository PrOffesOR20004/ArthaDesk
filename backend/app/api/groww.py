"""Groww Official API Connection, Entitlements, Instrument Sync, Quote & Historical Ingestion Routes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import IST, get_settings, reload_settings
from app.services.data_mode import get_active_data_mode, set_active_data_mode
from app.database import check_db_health, get_db
from app.models.tables import (
    BrokerConnection,
    DataQualityLog,
    InstrumentMaster,
    MLForwardPrediction,
    MLModelArtifact,
    MarketIndexSnapshot,
    MarketObservation,
    OHLCVCandle,
    ProviderHealthLog,
)
from app.providers.base import ProviderError
from app.providers.groww.client import GrowwAPIClient, compute_next_6am_ist, groww_rate_limiter
from app.providers.groww.feed import groww_feed_manager
from app.providers.groww.instruments import parse_and_sync_groww_instruments_csv
from app.providers.groww.live_service import groww_live_service
from app.security import decrypt_secret, encrypt_secret, mask_secret
from app.services.analytics_service import emit_alert

router = APIRouter(prefix="/api/v1/groww", tags=["Groww API & Data Health"])


class GrowwCredentialsRequest(BaseModel):
    auth_mode: str = "access_token"  # access_token / totp / api_secret
    access_token: str | None = None
    api_key: str | None = None
    api_secret: str | None = None
    totp_secret: str | None = None
    plan_name: str | None = "Groww Trading API Monthly (₹499/mo + 18% GST)"


class QuoteFetchRequest(BaseModel):
    trading_symbol: str
    exchange: str = "NSE"
    segment: str = "CASH"


class HistoricalSyncRequest(BaseModel):
    trading_symbol: str
    exchange: str = "NSE"
    interval_in_minutes: int = 5
    candle_interval: str | None = None
    days_back: int = 5


class SubscribeRequest(BaseModel):
    instruments: list[dict[str, str]]


def _get_or_create_conn(db: Session) -> BrokerConnection:
    conn = db.query(BrokerConnection).filter_by(provider="groww").first()
    if not conn:
        conn = BrokerConnection(provider="groww", status="DISCONNECTED")
        db.add(conn)
        db.commit()
        db.refresh(conn)
    return conn


def resolve_groww_credentials(conn: BrokerConnection) -> dict[str, Any]:
    """Resolve backend-only Groww credentials from encrypted DB first, then .env fallback.

    Plaintext values returned here must NEVER be logged or returned in API responses.
    """
    settings = reload_settings()

    db_token = decrypt_secret(conn.encrypted_access_token)
    db_api_key = decrypt_secret(conn.encrypted_api_key)
    db_api_secret = decrypt_secret(conn.encrypted_api_secret)
    db_totp_secret = decrypt_secret(conn.encrypted_totp_secret)

    env_token = (settings.groww_access_token or "").strip()
    env_api_key = (settings.groww_api_key or "").strip()
    env_api_secret = (settings.groww_api_secret or "").strip()
    env_totp_secret = (settings.groww_totp_secret or "").strip()

    def _pick(db_val: str, env_val: str) -> tuple[str, str]:
        if db_val:
            return db_val, "encrypted_db"
        if env_val:
            return env_val, "env_fallback"
        return "", "unset"

    token, token_src = _pick(db_token, env_token)
    api_key, key_src = _pick(db_api_key, env_api_key)
    api_secret, secret_src = _pick(db_api_secret, env_api_secret)
    totp_secret, totp_src = _pick(db_totp_secret, env_totp_secret)

    sources = {
        "GROWW_ACCESS_TOKEN": token_src,
        "GROWW_API_KEY": key_src,
        "GROWW_API_SECRET": secret_src,
        "GROWW_TOTP_SECRET": totp_src,
    }
    if any(s == "encrypted_db" for s in sources.values()):
        overall_source = "encrypted_db"
    elif any(s == "env_fallback" for s in sources.values()):
        overall_source = "env_fallback"
    else:
        overall_source = "none"

    return {
        "access_token": token,
        "api_key": api_key,
        "api_secret": api_secret,
        "totp_secret": totp_secret,
        # Boolean aliases are kept for compatibility with callers that need
        # credential-presence information without ever receiving raw secrets.
        "has_access_token": bool(token),
        "has_api_key": bool(api_key),
        "has_api_secret": bool(api_secret),
        "has_totp_secret": bool(totp_secret),
        "sources": sources,
        "overall_source": overall_source,
    }


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _update_diagnostics(conn: BrokerConnection, updates: dict[str, Any]) -> None:
    """Copy-on-write JSON update so SQLAlchemy always detects changes on BrokerConnection.diagnostics."""
    current = dict(conn.diagnostics or {})
    current.update(updates)
    conn.diagnostics = current


def _build_instrument_audit(db: Session, diag: dict[str, Any]) -> dict[str, Any]:
    total_active = db.query(InstrumentMaster).filter_by(is_active=True).count()
    source_rows = (
        db.query(InstrumentMaster.source, func.count(InstrumentMaster.id))
        .filter(InstrumentMaster.is_active.is_(True))
        .group_by(InstrumentMaster.source)
        .all()
    )
    by_source = {str(src): int(cnt) for src, cnt in source_rows}
    exch_rows = (
        db.query(InstrumentMaster.exchange, func.count(InstrumentMaster.id))
        .filter(InstrumentMaster.is_active.is_(True))
        .group_by(InstrumentMaster.exchange)
        .all()
    )
    by_exchange = {str(ex): int(cnt) for ex, cnt in exch_rows}
    index_count = db.query(InstrumentMaster).filter_by(is_active=True, is_index=True).count()
    csv_count = by_source.get("groww_instrument_csv", 0)
    seed_only_count = sum(
        cnt for src, cnt in by_source.items() if src.endswith("_reference_metadata")
    )

    last_sync_summary = diag.get("instrument_sync_summary")
    return {
        "total_active": total_active,
        "from_groww_csv": csv_count,
        "from_reference_seed_only": seed_only_count,
        "csv_synced": csv_count > 0,
        "by_exchange": by_exchange,
        "by_source": by_source,
        "indices_count": index_count,
        "last_sync_at": diag.get("last_instrument_sync_at"),
        "last_sync_summary": last_sync_summary,
        "coverage_status": (
            "GROWW_CSV_SYNCED"
            if csv_count > 0
            else "REFERENCE_SEED_ONLY"
        ),
        "coverage_disclosure": (
            last_sync_summary.get("coverage_note")
            if isinstance(last_sync_summary, dict) and last_sync_summary.get("coverage_note")
            else (
                f"Currently showing {total_active} static startup reference rows "
                f"(50 NIFTY 50 + 5 Realty + 5 Indices). Click 'Sync Official Groww Instrument CSV' "
                "to import the official Groww NSE/BSE CASH universe."
            )
        ),
    }


@router.get("/status")
def get_groww_status(db: Session = Depends(get_db)) -> dict[str, Any]:
    conn = _get_or_create_conn(db)
    creds = resolve_groww_credentials(conn)
    token_plain = creds["access_token"]
    now = datetime.now(timezone.utc)
    expires_utc = _as_utc(conn.token_expires_at)
    is_expired = bool(expires_utc and now >= expires_utc)

    diag = dict(conn.diagnostics or {})
    service_results = diag.get("service_results") if isinstance(diag.get("service_results"), dict) else {}

    recent_health = (
        db.query(ProviderHealthLog)
        .filter_by(provider="groww")
        .order_by(ProviderHealthLog.recorded_at.desc())
        .limit(12)
        .all()
    )
    recent_dq = (
        db.query(DataQualityLog)
        .order_by(DataQualityLog.recorded_at.desc())
        .limit(10)
        .all()
    )
    inst_audit = _build_instrument_audit(db, diag)
    candle_count = db.query(OHLCVCandle).count()
    ws_diag = groww_feed_manager.get_diagnostics()

    effective_status = conn.status
    if conn.status == "CONNECTED" and is_expired:
        effective_status = "EXPIRED"
    elif conn.status == "DISCONNECTED" and (token_plain or creds["api_key"]):
        effective_status = "CONFIGURED_UNVERIFIED"

    last_err_cat = diag.get("last_error_category")
    if effective_status == "DAILY_APPROVAL_REQUIRED" or last_err_cat == "DAILY_APPROVAL_REQUIRED":
        connection_state = "DAILY APPROVAL REQUIRED"
    elif effective_status == "EXPIRED":
        connection_state = "TOKEN EXPIRED"
    elif effective_status == "CONNECTED" and not conn.entitlement_live_data and last_err_cat == "MISSING_ENTITLEMENT":
        connection_state = "ENTITLEMENT MISSING"
    elif effective_status == "CONNECTED":
        connection_state = "TOKEN VALID"
    elif effective_status == "ERROR":
        connection_state = "AUTHENTICATION FAILED"
    elif effective_status == "CONFIGURED_UNVERIFIED" or token_plain or (creds["api_key"] and (creds["api_secret"] or creds["totp_secret"])):
        connection_state = "CONFIGURED UNVERIFIED"
    else:
        connection_state = "DISCONNECTED"

    last_auth_success_at = diag.get("last_auth_success_at") or (
        conn.last_verified_at.isoformat() if (conn.last_verified_at and conn.status == "CONNECTED") else None
    )
    last_instrument_sync_at = diag.get("last_instrument_sync_at")

    auth_sr = service_results.get("authentication") or {}
    quote_sr = service_results.get("live_quotes") or {}
    hist_sr = service_results.get("historical_candles") or {}
    port_sr = service_results.get("portfolio_readonly") or {}

    services = {
        "authentication": {
            "label": "Authentication",
            "status": (
                "EXPIRED"
                if (effective_status == "EXPIRED")
                else ("VERIFIED" if effective_status == "CONNECTED" else effective_status)
            ),
            "verified": effective_status == "CONNECTED",
            "last_success_at": last_auth_success_at,
            "detail": auth_sr.get("message")
            or (
                "Groww token verified."
                if effective_status == "CONNECTED"
                else (
                    conn.last_error
                    or (
                        "Credentials stored; click Test Connection to verify with Groww."
                        if effective_status == "CONFIGURED_UNVERIFIED"
                        else "No Groww credentials configured."
                    )
                )
            ),
            "error_category": auth_sr.get("error_category") or diag.get("last_error_category"),
        },
        "live_quotes": {
            "label": "Live Quotes",
            "status": (
                "VERIFIED"
                if conn.entitlement_live_data
                else ("ERROR" if quote_sr.get("status") == "ERROR" else "UNVERIFIED")
            ),
            "verified": bool(conn.entitlement_live_data),
            "last_success_at": conn.last_quote_at.isoformat() if conn.last_quote_at else None,
            "detail": quote_sr.get("message") or diag.get("live_quote") or "Awaiting verified Groww quote response.",
            "error_category": quote_sr.get("error_category"),
        },
        "historical_candles": {
            "label": "Historical Candles",
            "status": (
                "VERIFIED"
                if conn.entitlement_historical
                else ("ERROR" if hist_sr.get("status") == "ERROR" else "UNVERIFIED")
            ),
            "verified": bool(conn.entitlement_historical),
            "last_success_at": conn.last_candle_at.isoformat() if conn.last_candle_at else None,
            "detail": hist_sr.get("message")
            or diag.get("historical")
            or f"Stored candles: {candle_count}. Awaiting verified Groww historical candle fetch.",
            "error_category": hist_sr.get("error_category"),
        },
        "websocket_feed": {
            "label": "WebSocket Feed",
            "status": ws_diag.get("status", "DISCONNECTED"),
            "verified": ws_diag.get("status") == "CONNECTED" and ws_diag.get("last_heartbeat_at") is not None,
            "last_success_at": ws_diag.get("last_heartbeat_at"),
            "detail": ws_diag.get("last_error")
            or f"Subscriptions: {ws_diag.get('active_subscriptions', 0)}/{ws_diag.get('subscription_limit', 1000)}.",
            "error_category": None,
        },
        "portfolio_readonly": {
            "label": "Read-Only Portfolio",
            "status": (
                "VERIFIED"
                if conn.entitlement_portfolio
                else ("ERROR" if port_sr.get("status") == "ERROR" else "UNVERIFIED")
            ),
            "verified": bool(conn.entitlement_portfolio),
            "last_success_at": conn.last_portfolio_sync_at.isoformat() if conn.last_portfolio_sync_at else None,
            "detail": port_sr.get("message")
            or diag.get("portfolio")
            or "Read-only Groww holdings/positions sync unverified.",
            "error_category": port_sr.get("error_category"),
        },
        "instrument_sync": {
            "label": "Instrument Sync",
            "status": "SYNCED" if inst_audit["csv_synced"] else "SEED_ONLY",
            "verified": bool(inst_audit["csv_synced"]),
            "last_success_at": last_instrument_sync_at,
            "detail": (
                f"{inst_audit['from_groww_csv']:,} Groww CSV instruments imported "
                f"(NSE: {inst_audit['by_exchange'].get('NSE', 0):,}, BSE: {inst_audit['by_exchange'].get('BSE', 0):,})."
                if inst_audit["csv_synced"]
                else f"Seed only ({inst_audit['total_active']} static reference instruments). Official CSV not yet synced."
            ),
            "error_category": None,
        },
    }

    env_credential_mapping = {
        "GROWW_ACCESS_TOKEN": {
            "configured": bool(token_plain),
            "source": creds["sources"]["GROWW_ACCESS_TOKEN"],
            "masked": mask_secret(token_plain),
            "used_in_modes": ["access_token"],
        },
        "GROWW_API_KEY": {
            "configured": bool(creds["api_key"]),
            "source": creds["sources"]["GROWW_API_KEY"],
            "masked": mask_secret(creds["api_key"]),
            "used_in_modes": ["totp", "api_secret"],
        },
        "GROWW_API_SECRET": {
            "configured": bool(creds["api_secret"]),
            "source": creds["sources"]["GROWW_API_SECRET"],
            "masked": mask_secret(creds["api_secret"]),
            "used_in_modes": ["api_secret"],
        },
        "GROWW_TOTP_SECRET": {
            "configured": bool(creds["totp_secret"]),
            "source": creds["sources"]["GROWW_TOTP_SECRET"],
            "masked": mask_secret(creds["totp_secret"]),
            "used_in_modes": ["totp"],
        },
    }

    return {
        "provider": "groww",
        "status": effective_status,
        "connection_state": connection_state,
        "token_banner": "TOKEN VALID" if effective_status == "CONNECTED" else (
            "GROWW DAILY APPROVAL REQUIRED" if connection_state == "DAILY APPROVAL REQUIRED" else "TOKEN EXPIRED / INVALID"
        ),
        "rate_limiter_stats": groww_rate_limiter.stats(),
        "auth_mode": conn.auth_mode,
        "plan_name": conn.plan_name,
        "credential_source": creds["overall_source"],
        "has_access_token": bool(token_plain),
        "masked_token": mask_secret(token_plain),
        "has_api_key": bool(creds["api_key"]),
        "masked_api_key": mask_secret(creds["api_key"]),
        "has_api_secret": bool(creds["api_secret"]),
        "masked_api_secret": mask_secret(creds["api_secret"]),
        "has_totp_secret": bool(creds["totp_secret"]),
        "masked_totp_secret": mask_secret(creds["totp_secret"]),
        "env_credential_mapping": env_credential_mapping,
        "token_expires_at": conn.token_expires_at.isoformat() if conn.token_expires_at else None,
        "token_expiry_rule": "Official Groww Access Tokens expire daily at 6:00 AM IST.",
        "entitlements": {
            "live_data": conn.entitlement_live_data,
            "websocket": conn.entitlement_websocket,
            "historical": conn.entitlement_historical,
            "portfolio_readonly": conn.entitlement_portfolio,
            "live_order_execution": False,
        },
        "services": services,
        "timestamps": {
            "last_auth_success_at": last_auth_success_at,
            "last_verified_at": conn.last_verified_at.isoformat() if conn.last_verified_at else None,
            "last_quote_at": conn.last_quote_at.isoformat() if conn.last_quote_at else None,
            "last_candle_at": conn.last_candle_at.isoformat() if conn.last_candle_at else None,
            "last_portfolio_sync_at": conn.last_portfolio_sync_at.isoformat() if conn.last_portfolio_sync_at else None,
            "last_instrument_sync_at": last_instrument_sync_at,
            "last_ws_heartbeat_at": ws_diag.get("last_heartbeat_at"),
        },
        "last_error": conn.last_error,
        "last_error_category": diag.get("last_error_category"),
        "diagnostics": diag,
        "websocket_feed": ws_diag,
        "instrument_master_audit": inst_audit,
        "backend_health": {
            "backend_reachable": True,
            "database": check_db_health(),
            "live_order_execution_enabled": False,
        },
        "storage_stats": {
            "active_instruments": inst_audit["total_active"],
            "groww_csv_instruments": inst_audit["from_groww_csv"],
            "reference_seed_instruments": inst_audit["from_reference_seed_only"],
            "stored_candles": candle_count,
        },
        "subscription_disclosure": {
            "minimum_required_plan": "Groww Trading API Monthly Plan",
            "verified_price": "₹499 / month + 18% GST (approx. ₹588.82/month total)",
            "official_portal": "https://groww.in/trade-api",
            "api_keys_portal": "https://groww.in/trade-api/api-keys",
            "auto_purchase_enabled": False,
            "note": "Verify current pricing and taxes directly on Groww before activating. This app never purchases subscriptions automatically.",
        },
        "recent_health_logs": [
            {
                "component": h.component,
                "status": h.status,
                "latency_ms": h.latency_ms,
                "message": h.message,
                "recorded_at": h.recorded_at.isoformat(),
            }
            for h in recent_health
        ],
        "recent_data_quality_logs": [
            {
                "symbol": d.trading_symbol,
                "source": d.source,
                "issue_type": d.issue_type,
                "severity": d.severity,
                "details": d.details,
                "signal_disabled": d.signal_disabled,
                "recorded_at": d.recorded_at.isoformat(),
            }
            for d in recent_dq
        ],
    }


@router.post("/credentials")
async def save_groww_credentials(req: GrowwCredentialsRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Store encrypted Groww credentials backend-only and exchange TOTP/Approval credentials when selected."""
    mode = (req.auth_mode or "access_token").strip().lower()
    if mode == "approval":
        mode = "api_secret"
    if mode not in ("access_token", "totp", "api_secret"):
        raise ProviderError(
            "INVALID_AUTH_MODE",
            f"Unsupported auth_mode '{req.auth_mode}'. Choose Daily Access Token, API Key + TOTP, or API Key + Approval.",
            http_status=400,
            category="GROWW_API_REJECTED",
        )

    conn = _get_or_create_conn(db)
    conn.auth_mode = mode
    if req.plan_name:
        conn.plan_name = req.plan_name

    if req.api_key and req.api_key.strip():
        conn.encrypted_api_key = encrypt_secret(req.api_key.strip())
    if req.api_secret and req.api_secret.strip():
        conn.encrypted_api_secret = encrypt_secret(req.api_secret.strip())
    if req.totp_secret and req.totp_secret.strip():
        conn.encrypted_totp_secret = encrypt_secret(req.totp_secret.strip())

    creds = resolve_groww_credentials(conn)
    now = datetime.now(timezone.utc)

    if mode == "access_token":
        token_val = (req.access_token or "").strip() or creds["access_token"]
        if not token_val:
            raise ProviderError(
                "CREDENTIALS_MISSING",
                "Paste a valid GROWW_ACCESS_TOKEN (or set it in .env) before saving.",
                http_status=400,
                category="CREDENTIALS_MISSING",
            )
        if req.access_token and req.access_token.strip():
            conn.encrypted_access_token = encrypt_secret(req.access_token.strip())
        conn.token_expires_at = compute_next_6am_ist()
        conn.status = "CONFIGURED_UNVERIFIED"
        conn.last_error = None
        _update_diagnostics(conn, {"last_error_category": None})
        message = (
            "GROWW_ACCESS_TOKEN encrypted with Fernet and stored backend-only. "
            "Run Test Connection to verify live Groww authentication and entitlements."
        )
    else:
        api_key = (req.api_key or "").strip() or creds["api_key"]
        totp = (req.totp_secret or "").strip() or creds["totp_secret"]
        secret = (req.api_secret or "").strip() or creds["api_secret"]
        client = GrowwAPIClient()
        try:
            res = await client.exchange_for_access_token(
                auth_mode=mode,
                api_key=api_key,
                api_secret=secret,
                totp_secret=totp,
            )
            conn.encrypted_access_token = encrypt_secret(res["access_token"])
            conn.token_expires_at = res["expires_at"]
            conn.status = "CONFIGURED_UNVERIFIED"
            conn.last_error = None
            _update_diagnostics(
                conn,
                {
                    "last_auth_success_at": now.isoformat(),
                    "last_error_category": None,
                    "token_exchange_key_type": res.get("key_type"),
                },
            )
            db.add(
                ProviderHealthLog(
                    provider="groww",
                    component="auth",
                    status="HEALTHY",
                    message=f"Groww /v1/token/api/access succeeded via {res.get('key_type')} flow.",
                )
            )
            message = (
                f"Credentials encrypted backend-only and exchanged via Groww {res.get('key_type')} flow. "
                "Run Test Connection to verify quote, historical, and portfolio entitlements."
            )
        except ProviderError as exc:
            conn.status = "ERROR"
            conn.last_error = exc.message
            _update_diagnostics(conn, {"last_error_category": exc.category})
            db.add(
                ProviderHealthLog(
                    provider="groww",
                    component="auth",
                    status="DOWN",
                    message=f"[{exc.category}] {exc.message}",
                )
            )
            db.commit()
            raise

    db.commit()
    refreshed_creds = resolve_groww_credentials(conn)
    return {
        "status": conn.status,
        "auth_mode": conn.auth_mode,
        "masked_token": mask_secret(refreshed_creds["access_token"]),
        "masked_api_key": mask_secret(refreshed_creds["api_key"]),
        "masked_api_secret": mask_secret(refreshed_creds["api_secret"]),
        "masked_totp_secret": mask_secret(refreshed_creds["totp_secret"]),
        "token_expires_at": conn.token_expires_at.isoformat() if conn.token_expires_at else None,
        "message": message,
    }


@router.post("/test-connection")
async def test_groww_connection(db: Session = Depends(get_db)) -> dict[str, Any]:
    conn = _get_or_create_conn(db)
    creds = resolve_groww_credentials(conn)
    now = datetime.now(timezone.utc)
    token = creds["access_token"]
    expires_utc = _as_utc(conn.token_expires_at)
    is_expired = bool(expires_utc and now >= expires_utc)

    # If token is missing or expired and TOTP/Approval credentials exist, attempt official token exchange first
    exchange_mode: str | None = None
    if (not token or is_expired) and creds["api_key"]:
        if conn.auth_mode == "totp" and creds["totp_secret"]:
            exchange_mode = "totp"
        elif conn.auth_mode == "api_secret" and creds["api_secret"]:
            exchange_mode = "api_secret"
        elif not token:
            # Auto-detect configured env/DB exchange credentials when no direct access token is set
            if creds["totp_secret"]:
                exchange_mode = "totp"
            elif creds["api_secret"]:
                exchange_mode = "api_secret"

    if exchange_mode:
        exchange_client = GrowwAPIClient()
        try:
            ex_res = await exchange_client.exchange_for_access_token(
                auth_mode=exchange_mode,
                api_key=creds["api_key"],
                api_secret=creds["api_secret"],
                totp_secret=creds["totp_secret"],
            )
            token = ex_res["access_token"]
            conn.auth_mode = exchange_mode
            conn.encrypted_access_token = encrypt_secret(token)
            conn.token_expires_at = ex_res["expires_at"]
        except ProviderError as exc:
            is_approval_req = exc.category == "DAILY_APPROVAL_REQUIRED"
            conn.status = "DAILY_APPROVAL_REQUIRED" if is_approval_req else "ERROR"
            conn.last_error = exc.message
            _update_diagnostics(
                conn,
                {
                    "last_error_category": exc.category,
                    "service_results": {
                        "authentication": {
                            "ok": False,
                            "status": "DAILY_APPROVAL_REQUIRED" if is_approval_req else "ERROR",
                            "message": exc.message,
                            "error_code": exc.code,
                            "error_category": exc.category,
                            "checked_at": now.isoformat(),
                        }
                    },
                },
            )
            db.add(
                ProviderHealthLog(
                    provider="groww",
                    component="auth",
                    status="DOWN",
                    message=f"[{exc.category}] {exc.message}",
                )
            )
            db.commit()
            return {
                "connected": False,
                "connection_state": "DAILY APPROVAL REQUIRED" if is_approval_req else "AUTHENTICATION FAILED",
                "daily_approval_required": is_approval_req,
                "approval_portal_url": "https://groww.in/trade-api/api-keys",
                "entitlement_live_data": False,
                "entitlement_historical": False,
                "entitlement_portfolio": False,
                "latency_ms": None,
                "diagnostics": {"auth_exchange": f"{exc.code}: {exc.message}"},
                "error": exc.message,
                "error_code": exc.code,
                "error_category": exc.category,
            }

    client = GrowwAPIClient(access_token=token)
    res = await client.check_connection()

    check_now = datetime.now(timezone.utc)
    conn.entitlement_live_data = bool(res["entitlement_live_data"])
    conn.entitlement_historical = bool(res["entitlement_historical"])
    conn.entitlement_portfolio = bool(res["entitlement_portfolio"])
    conn.last_error = res["error"]

    # Record per-service last-success timestamps ONLY on genuine successful responses
    diag_updates: dict[str, Any] = {
        **res.get("diagnostics", {}),
        "service_results": res.get("service_results", {}),
        "last_checked_at": check_now.isoformat(),
        "last_error_category": res.get("error_category"),
    }
    if res["connected"]:
        conn.last_verified_at = check_now
        diag_updates["last_auth_success_at"] = check_now.isoformat()
    if res["entitlement_live_data"]:
        conn.last_quote_at = check_now
    if res["entitlement_historical"]:
        conn.last_candle_at = check_now
    if res["entitlement_portfolio"]:
        conn.last_portfolio_sync_at = check_now

    _update_diagnostics(conn, diag_updates)
    conn.status = "CONNECTED" if res["connected"] else ("DISCONNECTED" if not token else "ERROR")

    # Section 7 (v0.6.2): Automatically make GROWW_LIVE exclusive active live source once auth + live + historical pass
    auto_selected_groww = False
    if res["connected"] and res["entitlement_live_data"] and res["entitlement_historical"]:
        set_active_data_mode(db, "GROWW_LIVE")
        auto_selected_groww = True
        res["auto_selected_mode"] = "GROWW_LIVE"
    res["connection_state"] = "TOKEN VALID" if res["connected"] else "AUTHENTICATION FAILED"
    res["auto_selected_groww_live"] = auto_selected_groww

    db.add(
        ProviderHealthLog(
            provider="groww",
            component="rest",
            status="HEALTHY" if res["connected"] else "DOWN",
            latency_ms=res["latency_ms"],
            message=(
                f"[{res.get('error_category') or 'ERROR'}] {res['error']}"
                if res["error"]
                else "Connection and read-only entitlement probe succeeded"
            ),
        )
    )
    db.commit()

    if not res["connected"] and token:
        emit_alert(
            db,
            event_type="PROVIDER_DISCONNECTED",
            trigger_condition="Groww API connection check failed",
            message=res["error"] or "Groww authentication or entitlement verification failed.",
            source="groww_health_check",
            data_freshness="UNAVAILABLE",
            priority="CRITICAL",
        )
    return res


@router.post("/disconnect")
def disconnect_groww(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Clear stored encrypted Groww tokens locally and mark disconnected."""
    conn = _get_or_create_conn(db)
    conn.encrypted_access_token = ""
    conn.encrypted_api_key = ""
    conn.encrypted_api_secret = ""
    conn.encrypted_totp_secret = ""
    conn.status = "DISCONNECTED"
    conn.entitlement_live_data = False
    conn.entitlement_websocket = False
    conn.entitlement_historical = False
    conn.entitlement_portfolio = False
    conn.token_expires_at = None
    conn.last_error = None
    _update_diagnostics(conn, {"last_error_category": None, "service_results": {}})
    groww_feed_manager.mark_disconnected("User disconnected Groww session.")
    db.commit()
    return {
        "status": "DISCONNECTED",
        "revoke_note": "Local encrypted tokens cleared. To revoke API keys server-side, visit https://groww.in/trade-api/api-keys.",
    }


@router.post("/sync-instruments")
async def sync_groww_instruments(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Download official Groww instrument.csv and update PostgreSQL InstrumentMaster with full audit stats."""
    conn = _get_or_create_conn(db)
    client = GrowwAPIClient()
    try:
        csv_text = await client.download_instrument_csv()
    except ProviderError as exc:
        db.add(
            ProviderHealthLog(
                provider="groww",
                component="instruments",
                status="DOWN",
                message=f"[{exc.category}] {exc.message}",
            )
        )
        db.commit()
        raise

    summary = parse_and_sync_groww_instruments_csv(db, csv_text)
    _update_diagnostics(
        conn,
        {
            "last_instrument_sync_at": summary["synced_at"],
            "instrument_sync_summary": summary,
        },
    )
    db.add(
        ProviderHealthLog(
            provider="groww",
            component="instruments",
            status="HEALTHY",
            message=(
                f"Synced Groww instrument.csv: {summary['imported_cash_total']:,} NSE/BSE CASH imported "
                f"({summary['inserted']:,} inserted, {summary['updated']:,} updated) from "
                f"{summary['total_csv_rows_scanned']:,} rows scanned; {summary['excluded_total']:,} excluded."
            ),
        )
    )
    db.commit()
    return summary


@router.post("/fetch-quote")
async def fetch_live_quote(req: QuoteFetchRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Fetch one genuine Groww live quote and persist observation with full provenance."""
    conn = _get_or_create_conn(db)
    creds = resolve_groww_credentials(conn)
    client = GrowwAPIClient(access_token=creds["access_token"])
    try:
        quote = await client.get_quote(req.trading_symbol, req.exchange, req.segment)
    except ProviderError as exc:
        conn.last_error = exc.message
        _update_diagnostics(conn, {"last_error_category": exc.category})
        db.add(
            ProviderHealthLog(
                provider="groww",
                component="live_quote",
                status="DOWN",
                message=f"[{exc.category}] {exc.message}",
            )
        )
        db.commit()
        raise

    inst = (
        db.query(InstrumentMaster)
        .filter_by(exchange=quote.exchange, segment=quote.segment, trading_symbol=quote.trading_symbol)
        .first()
    )
    if not inst:
        inst = InstrumentMaster(
            exchange=quote.exchange,
            segment=quote.segment,
            trading_symbol=quote.trading_symbol,
            groww_symbol=f"{quote.exchange}-{quote.trading_symbol}",
            company_name=quote.trading_symbol,
            source="groww_live_quote_discovery",
        )
        db.add(inst)
        db.flush()

    obs = MarketObservation(
        instrument_id=inst.id,
        source=quote.source,
        data_classification=quote.data_classification,
        quality_status=quote.quality_status,
        ltp=quote.ltp,
        open_price=quote.open_price,
        high_price=quote.high_price,
        low_price=quote.low_price,
        prev_close=quote.prev_close,
        average_price=quote.average_price,
        change_abs=quote.change_abs,
        change_pct=quote.change_pct,
        volume=quote.volume,
        traded_value=quote.traded_value,
        bid_price=quote.bid_price,
        ask_price=quote.ask_price,
        bid_qty=quote.bid_qty,
        ask_qty=quote.ask_qty,
        provider_timestamp=quote.provider_timestamp,
        received_at=quote.received_at or datetime.now(timezone.utc),
        raw_metadata=quote.raw_metadata,
    )
    db.add(obs)
    if inst.is_index:
        db.add(
            MarketIndexSnapshot(
                symbol=inst.trading_symbol,
                exchange=inst.exchange,
                value=quote.ltp,
                open_value=quote.open_price,
                high_value=quote.high_price,
                low_value=quote.low_price,
                prev_close=quote.prev_close,
                change_abs=quote.change_abs,
                change_pct=quote.change_pct,
                source=quote.source,
                data_classification=quote.data_classification,
                provider_timestamp=quote.provider_timestamp,
            )
        )
    now = datetime.now(timezone.utc)
    conn.last_quote_at = now
    conn.last_verified_at = now
    conn.entitlement_live_data = True
    conn.status = "CONNECTED"
    conn.last_error = None
    _update_diagnostics(
        conn,
        {
            "last_auth_success_at": now.isoformat(),
            "last_error_category": None,
            "live_quote": f"OK ({quote.exchange}:{quote.trading_symbol} LTP={quote.ltp})",
        },
    )
    db.add(
        ProviderHealthLog(
            provider="groww",
            component="live_quote",
            status="HEALTHY",
            message=f"Fetched genuine Groww quote {quote.exchange}:{quote.trading_symbol} LTP={quote.ltp}",
        )
    )
    db.commit()

    return {
        "trading_symbol": quote.trading_symbol,
        "exchange": quote.exchange,
        "ltp": str(quote.ltp),
        "open": str(quote.open_price) if quote.open_price else None,
        "high": str(quote.high_price) if quote.high_price else None,
        "low": str(quote.low_price) if quote.low_price else None,
        "prev_close": str(quote.prev_close) if quote.prev_close else None,
        "change_abs": str(quote.change_abs) if quote.change_abs is not None else None,
        "change_pct": quote.change_pct,
        "volume": quote.volume,
        "source": quote.source,
        "data_classification": quote.data_classification,
        "provider_timestamp": quote.provider_timestamp.isoformat() if quote.provider_timestamp else None,
        "received_at": obs.received_at.isoformat(),
    }


@router.post("/sync-historical")
async def sync_historical_candles(req: HistoricalSyncRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Fetch genuine historical OHLCV candles from current Groww GET /v1/historical/candles and persist incrementally."""
    conn = _get_or_create_conn(db)
    creds = resolve_groww_credentials(conn)
    client = GrowwAPIClient(access_token=creds["access_token"])
    end_dt = datetime.now(timezone.utc)
    start_dt = end_dt - timedelta(days=req.days_back)

    inst_lookup = (
        db.query(InstrumentMaster)
        .filter_by(exchange=req.exchange.upper(), segment="CASH", trading_symbol=req.trading_symbol.upper())
        .first()
    )
    groww_sym = (inst_lookup.groww_symbol if inst_lookup and inst_lookup.groww_symbol else f"{req.exchange.upper()}-{req.trading_symbol.upper()}")

    try:
        candles = await client.get_historical_candles(
            trading_symbol=req.trading_symbol,
            start_time=start_dt,
            end_time=end_dt,
            interval_in_minutes=req.interval_in_minutes,
            candle_interval=req.candle_interval,
            groww_symbol=groww_sym,
            exchange=req.exchange,
        )
    except ProviderError as exc:
        conn.last_error = exc.message
        _update_diagnostics(conn, {"last_error_category": exc.category})
        db.add(
            ProviderHealthLog(
                provider="groww",
                component="historical",
                status="DOWN",
                message=f"[{exc.category}] {exc.message}",
            )
        )
        db.commit()
        raise

    inst = (
        db.query(InstrumentMaster)
        .filter_by(exchange=req.exchange.upper(), segment="CASH", trading_symbol=req.trading_symbol.upper())
        .first()
    )
    if not inst:
        inst = InstrumentMaster(
            exchange=req.exchange.upper(),
            segment="CASH",
            trading_symbol=req.trading_symbol.upper(),
            groww_symbol=f"{req.exchange.upper()}-{req.trading_symbol.upper()}",
            company_name=req.trading_symbol.upper(),
            source="groww_historical_discovery",
        )
        db.add(inst)
        db.flush()

    inserted = 0
    for c in candles:
        exists = (
            db.query(OHLCVCandle)
            .filter_by(instrument_id=inst.id, interval=c.interval, timestamp=c.timestamp, source=c.source)
            .first()
        )
        if exists:
            continue
        db.add(
            OHLCVCandle(
                instrument_id=inst.id,
                interval=c.interval,
                session_date=c.timestamp.astimezone(IST).date(),
                timestamp=c.timestamp,
                open=c.open,
                high=c.high,
                low=c.low,
                close=c.close,
                volume=c.volume,
                volume_source=c.volume_source,
                is_complete=c.is_complete,
                source=c.source,
                data_classification=c.data_classification,
                quality_status=c.quality_status,
            )
        )
        inserted += 1

    now = datetime.now(timezone.utc)
    conn.last_candle_at = now
    conn.last_verified_at = now
    conn.entitlement_historical = True
    conn.status = "CONNECTED"
    conn.last_error = None
    interval_label = f"{req.interval_in_minutes}m" if req.interval_in_minutes < 1440 else "1d"
    _update_diagnostics(
        conn,
        {
            "last_auth_success_at": now.isoformat(),
            "last_error_category": None,
            "historical": f"OK ({len(candles)} {interval_label} candles for {req.trading_symbol.upper()})",
        },
    )
    db.add(
        ProviderHealthLog(
            provider="groww",
            component="historical",
            status="HEALTHY",
            message=f"Synced {len(candles)} {interval_label} candles for {req.trading_symbol.upper()} ({inserted} new).",
        )
    )
    db.commit()

    return {
        "trading_symbol": req.trading_symbol.upper(),
        "groww_symbol": groww_sym,
        "interval": interval_label,
        "fetched": len(candles),
        "inserted_new": inserted,
        "source": "groww_historical_candles",
    }


@router.get("/orders-readonly")
async def get_groww_orders_readonly(
    segment: str = "CASH",
    page: int = 0,
    page_size: int = 100,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Read-only retrieval of today's Groww orders via GET /v1/order/list (never writes orders)."""
    conn = _get_or_create_conn(db)
    creds = resolve_groww_credentials(conn)
    client = GrowwAPIClient(access_token=creds["access_token"])
    orders = await client.get_order_list(segment=segment, page=page, page_size=page_size)
    return {
        "provider": "groww",
        "read_only": True,
        "live_order_execution_enabled": False,
        "segment": segment.upper(),
        "count": len(orders),
        "orders": orders,
    }


@router.post("/feed/unsubscribe")
def unsubscribe_feed(exchange_tokens: list[str]) -> dict[str, Any]:
    removed = groww_feed_manager.unsubscribe(exchange_tokens)
    return {
        "removed": removed,
        "active_subscriptions": len(groww_feed_manager.subscriptions),
        "feed_status": groww_feed_manager.status,
    }


@router.post("/feed/subscribe")
def subscribe_feed(req: SubscribeRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Subscribe instruments to GrowwFeedManager, resolving exchange_token from InstrumentMaster when needed."""
    resolved: list[dict[str, str]] = []
    unresolved_symbols: list[str] = []

    for item in req.instruments:
        token = str(item.get("exchange_token", "")).strip()
        sym = str(item.get("trading_symbol", "")).strip().upper()
        exch = str(item.get("exchange", "NSE")).strip().upper()
        seg = str(item.get("segment", "CASH")).strip().upper()

        if not token and sym:
            inst = (
                db.query(InstrumentMaster)
                .filter_by(exchange=exch, segment=seg, trading_symbol=sym)
                .first()
            )
            if inst and inst.exchange_token:
                token = inst.exchange_token
            else:
                unresolved_symbols.append(f"{exch}:{sym}")
                continue

        resolved.append(
            {
                "exchange_token": token,
                "trading_symbol": sym or token,
                "exchange": exch,
                "segment": seg,
            }
        )

    sub_result = groww_feed_manager.subscribe(resolved)
    sub_result["unresolved_symbols"] = unresolved_symbols
    sub_result["feed_status"] = groww_feed_manager.status
    return sub_result


@router.get("/live-dashboard-status")
def get_live_dashboard_status(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Unified Section 11 Live Groww Dashboard status (exclusive GROWW_LIVE source, zero secrets)."""
    conn = _get_or_create_conn(db)
    creds = resolve_groww_credentials(conn)
    active_mode = get_active_data_mode(db)
    live_svc = groww_live_service.get_status()
    ws_diag = live_svc["websocket"]

    diag = dict(conn.diagnostics or {})
    daily_approval_req = bool(
        diag.get("last_error_category") == "DAILY_APPROVAL_REQUIRED"
        or conn.status == "DAILY_APPROVAL_REQUIRED"
    )
    now = datetime.now(timezone.utc)
    token_exp = conn.token_expires_at
    token_is_expired = bool(
        token_exp
        and (token_exp.replace(tzinfo=timezone.utc) if token_exp.tzinfo is None else token_exp) <= now
    )
    # Resolve credential presence once, using the exact keys returned by
    # resolve_groww_credentials(). Never expose the secret values in this status API.
    has_access_token = bool(creds.get("access_token"))
    has_api_key = bool(creds.get("api_key"))
    has_api_secret = bool(creds.get("api_secret"))
    has_totp_secret = bool(creds.get("totp_secret"))

    if daily_approval_req:
        connection_state = "DAILY APPROVAL REQUIRED"
    elif token_is_expired or conn.status == "EXPIRED":
        connection_state = "TOKEN EXPIRED"
    elif conn.status == "CONNECTED" and has_access_token and not conn.entitlement_live_data and diag.get("last_error_category") == "MISSING_ENTITLEMENT":
        connection_state = "ENTITLEMENT MISSING"
    elif conn.status == "CONNECTED" and has_access_token and not token_is_expired:
        connection_state = "TOKEN VALID"
    elif conn.status == "ERROR":
        connection_state = "AUTHENTICATION FAILED"
    elif has_access_token or (has_api_key and (has_api_secret or has_totp_secret)) or conn.status == "CONFIGURED_UNVERIFIED":
        connection_state = "CONFIGURED UNVERIFIED"
    else:
        connection_state = "DISCONNECTED"

    # Model approval status for GROWW_LIVE
    active_models = db.query(MLModelArtifact).filter_by(is_active=True).all()
    groww_trained_models = [
        m for m in active_models
        if str((m.dataset_summary or {}).get("data_source") or "").startswith("groww_")
        and m.approval_status == "OUT-OF-SAMPLE VALIDATED"
    ]
    model_approval_status = "GROWW VALIDATED" if groww_trained_models else "MODEL NOT VALIDATED"

    groww_candles_count = (
        db.query(func.count(OHLCVCandle.id))
        .filter(OHLCVCandle.source.in_(("groww_historical_candles", "groww_live_canonical")))
        .scalar()
        or 0
    )
    groww_obs_count = (
        db.query(func.count(MarketObservation.id))
        .filter(MarketObservation.source.in_(("groww_rest_quote", "groww_ws_ltp")))
        .scalar()
        or 0
    )
    groww_forward_logs = (
        db.query(func.count(MLForwardPrediction.id))
        .filter(MLForwardPrediction.data_mode == "GROWW_LIVE")
        .scalar()
        or 0
    )

    warnings: list[str] = []
    if active_mode == "GROWW_LIVE":
        if connection_state != "TOKEN VALID":
            warnings.append(f"GROWW DISCONNECTED: Connection state is {connection_state}. Stale prices are NOT substituted; no live recommendations.")
        if not conn.entitlement_live_data:
            warnings.append("Groww live market-data entitlement is not verified.")
        if ws_diag["status"] != "CONNECTED" and live_svc["market_phase"]["is_open"]:
            warnings.append("GrowwFeed WebSocket is currently DISCONNECTED during open market hours.")
        if live_svc["reconciliation_status"] == "DIVERGENT":
            warnings.append("Live-vs-historical Groww candle reconciliation detected divergence — ML predictions blocked.")
        if model_approval_status == "MODEL NOT VALIDATED":
            warnings.append(
                "MODEL NOT VALIDATED ON GROWW DATA: Existing ML artifacts are Yahoo-trained; Groww live charts & monitoring remain active, unapproved trade recommendations are blocked."
            )

    return {
        "active_data_mode": active_mode,
        "exclusive_groww_live": active_mode == "GROWW_LIVE",
        "groww_live_status": (
            "GROWW LIVE"
            if (active_mode == "GROWW_LIVE" and connection_state == "TOKEN VALID" and conn.entitlement_live_data)
            else ("GROWW DISCONNECTED" if active_mode == "GROWW_LIVE" else f"NON-LIVE ({active_mode})")
        ),
        "live_order_execution_enabled": False,
        "connection_state": connection_state,
        "token_valid": connection_state == "TOKEN VALID",
        "token_expires_at": conn.token_expires_at.isoformat() if conn.token_expires_at else None,
        "daily_approval_required": daily_approval_req,
        "entitlements": {
            "portfolio": bool(conn.entitlement_portfolio),
            "live_data": bool(conn.entitlement_live_data),
            "historical": bool(conn.entitlement_historical),
            "websocket_sdk_available": ws_diag["ws_sdk_available"],
        },
        "websocket": {
            "status": ws_diag["status"],
            "sdk_version": ws_diag["ws_sdk_version"],
            "active_subscriptions": ws_diag["active_subscriptions"],
            "equity_subscriptions": ws_diag["equity_subscriptions"],
            "index_subscriptions": ws_diag["index_subscriptions"],
            "equity_ticks_received": ws_diag["equity_ticks_received"],
            "index_ticks_received": ws_diag["index_ticks_received"],
            "last_heartbeat_at": ws_diag["last_heartbeat_at"],
            "last_tick_at": ws_diag["last_tick_at"],
            "avg_provider_delay_ms": ws_diag["avg_provider_delay_ms"],
            "median_latency_ms": ws_diag.get("median_latency_ms"),
            "p95_latency_ms": ws_diag.get("p95_latency_ms"),
            "max_provider_delay_ms": ws_diag["max_provider_delay_ms"],
            "clock_skew_ms": ws_diag.get("clock_skew_ms", 0.0),
            "clock_skew_note": ws_diag.get("clock_skew_note"),
            "last_error": ws_diag["last_error"],
        },
        "timestamps": {
            "last_provider_timestamp": live_svc["last_provider_timestamp"],
            "last_ingestion_timestamp": live_svc["last_quote_refresh_at"],
            "last_reconciliation_at": live_svc["last_reconciliation_at"],
        },
        "quality": {
            "candle_quality_status": live_svc["candle_quality_status"],
            "volume_quality_status": live_svc["volume_quality_status"],
            "reconciliation_status": live_svc["reconciliation_status"],
            "volume_anomalies_count": live_svc["volume_anomalies_count"],
            "groww_candles_stored": groww_candles_count,
            "groww_observations_stored": groww_obs_count,
        },
        "model_approval_status": model_approval_status,
        "groww_trained_models_count": len(groww_trained_models),
        "paper_forward_status": {
            "groww_live_forward_predictions": groww_forward_logs,
            "paper_separate_from_actual_groww": True,
        },
        "market_phase": live_svc["market_phase"],
        "rate_limiter": live_svc["rate_limiter"],
        "data_warnings": warnings,
    }


@router.post("/live/start")
async def start_groww_live_feed(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Connect official GrowwFeed WebSocket + run immediate Groww live quote refresh (GROWW_LIVE only)."""
    ws_res = groww_live_service.ensure_websocket_connected(db)
    quote_res = await groww_live_service.refresh_live_quotes_once(db, force_when_closed=True)
    return {
        "websocket": ws_res,
        "quote_refresh": quote_res,
        "status": groww_live_service.get_status(),
    }


@router.post("/live/refresh")
async def refresh_groww_live_quotes(
    force_when_closed: bool = False,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Fetch a fresh batch of genuine Groww /v1/live-data/quote snapshots (never falls back to Yahoo)."""
    return await groww_live_service.refresh_live_quotes_once(db, force_when_closed=force_when_closed)


@router.post("/live/reconcile")
async def reconcile_groww_live_candles(
    symbols: list[str] | None = None,
    interval: str = "5m",
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Reconcile provisional live Groww candles against official GET /v1/historical/candles."""
    return await groww_live_service.reconcile_live_candles_with_historical(db, symbols=symbols, interval=interval)