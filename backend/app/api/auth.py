"""Single-user auth, personal settings, risk configuration, and system health routes."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import check_db_health, get_db
from app.models.tables import UserSetting
from app.quant.costs import CostSchedule
from app.quant.data_quality import get_market_phase
from app.security import create_session_token, hash_password, verify_password

router = APIRouter(prefix="/api/v1", tags=["Auth & Settings"])


class LoginRequest(BaseModel):
    username: str
    password: str


class PasswordSetupRequest(BaseModel):
    username: str = "trader"
    password: str


class SettingsUpdateRequest(BaseModel):
    theme: str | None = None
    total_trading_capital: float | None = None
    available_capital: float | None = None
    max_risk_per_trade_amount: float | None = None
    max_risk_per_trade_pct: float | None = None
    max_daily_loss: float | None = None
    max_trades_per_day: int | None = None
    max_simultaneous_positions: int | None = None
    max_capital_exposure_pct: float | None = None
    max_sector_exposure_pct: float | None = None
    min_net_rr_ratio: float | None = None
    max_consecutive_losses: int | None = None
    loss_cooldown_minutes: int | None = None
    min_liquidity_traded_value: float | None = None
    max_spread_pct: float | None = None
    intraday_squareoff_time_ist: str | None = None
    # Part 13 expanded user preferences (unconfigured until explicitly entered by user)
    preferred_sectors: list[str] | None = None
    excluded_stocks: list[str] | None = None
    trading_horizon: str | None = None
    max_portfolio_concentration_pct: float | None = None


def _get_or_create_settings(db: Session) -> UserSetting:
    row = db.query(UserSetting).first()
    if not row:
        row = UserSetting(
            username=get_settings().app_username,
            password_hash=get_settings().app_password_hash,
            cost_config=CostSchedule().to_dict(),
        )
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def _serialize_settings(row: UserSetting) -> dict[str, Any]:
    cfg = row.cost_config if isinstance(row.cost_config, dict) else CostSchedule().to_dict()
    prefs = cfg.get("preferences") if isinstance(cfg.get("preferences"), dict) else {}
    return {
        "username": row.username,
        "password_configured": bool(row.password_hash),
        "theme": row.theme,
        "capital_configured": row.total_trading_capital is not None and row.available_capital is not None,
        "total_trading_capital": float(row.total_trading_capital) if row.total_trading_capital is not None else None,
        "available_capital": float(row.available_capital) if row.available_capital is not None else None,
        "max_risk_per_trade_amount": float(row.max_risk_per_trade_amount) if row.max_risk_per_trade_amount is not None else None,
        "max_risk_per_trade_pct": row.max_risk_per_trade_pct,
        "max_daily_loss": float(row.max_daily_loss) if row.max_daily_loss is not None else None,
        "max_trades_per_day": row.max_trades_per_day,
        "max_simultaneous_positions": row.max_simultaneous_positions,
        "max_capital_exposure_pct": row.max_capital_exposure_pct,
        "max_sector_exposure_pct": row.max_sector_exposure_pct,
        "min_net_rr_ratio": row.min_net_rr_ratio,
        "max_consecutive_losses": row.max_consecutive_losses,
        "loss_cooldown_minutes": row.loss_cooldown_minutes,
        "min_liquidity_traded_value": float(row.min_liquidity_traded_value),
        "max_spread_pct": row.max_spread_pct,
        "intraday_squareoff_time_ist": row.intraday_squareoff_time_ist,
        "preferred_sectors": prefs.get("preferred_sectors", []),
        "excluded_stocks": prefs.get("excluded_stocks", []),
        "trading_horizon": prefs.get("trading_horizon"),
        "max_portfolio_concentration_pct": prefs.get("max_portfolio_concentration_pct"),
        "cost_config": cfg,
        "live_order_execution_enabled": False,
        "live_execution_policy": "STRICTLY PROHIBITED IN INITIAL RELEASE (Spec §53)",
    }


@router.get("/health")
def health_check() -> dict[str, Any]:
    return {
        "status": "ok",
        "database": check_db_health(),
        "market_phase": get_market_phase(),
        "live_order_execution_enabled": False,
    }


@router.post("/auth/setup")
def setup_local_password(req: PasswordSetupRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    if len(req.password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters.")
    row = _get_or_create_settings(db)
    row.username = req.username.strip() or "trader"
    row.password_hash = hash_password(req.password)
    db.commit()
    token = create_session_token(row.username)
    return {"status": "configured", "username": row.username, "session_token": token}


@router.post("/auth/login")
def login(req: LoginRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    row = _get_or_create_settings(db)
    if not row.password_hash:
        raise HTTPException(status_code=400, detail="Local password not set yet. Call /api/v1/auth/setup first.")
    if req.username != row.username or not verify_password(req.password, row.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials.")
    return {"status": "authenticated", "username": row.username, "session_token": create_session_token(row.username)}


@router.get("/settings")
def get_user_settings(db: Session = Depends(get_db)) -> dict[str, Any]:
    return _serialize_settings(_get_or_create_settings(db))


@router.put("/settings")
def update_user_settings(req: SettingsUpdateRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    row = _get_or_create_settings(db)
    data = req.model_dump(exclude_unset=True)
    decimal_fields = {
        "total_trading_capital",
        "available_capital",
        "max_risk_per_trade_amount",
        "max_daily_loss",
        "min_liquidity_traded_value",
    }
    pref_fields = {"preferred_sectors", "excluded_stocks", "trading_horizon", "max_portfolio_concentration_pct"}
    prefs_updates: dict[str, Any] = {}
    for k, v in data.items():
        if k in pref_fields:
            if k == "excluded_stocks" and isinstance(v, list):
                prefs_updates[k] = sorted({str(s).strip().upper() for s in v if str(s).strip()})
            elif k == "preferred_sectors" and isinstance(v, list):
                prefs_updates[k] = sorted({str(s).strip() for s in v if str(s).strip()})
            else:
                prefs_updates[k] = v
        elif k in decimal_fields and v is not None:
            setattr(row, k, Decimal(str(v)))
        else:
            setattr(row, k, v)
    if prefs_updates:
        cfg = dict(row.cost_config or CostSchedule().to_dict())
        existing_prefs = dict(cfg.get("preferences") or {})
        existing_prefs.update(prefs_updates)
        cfg["preferences"] = existing_prefs
        row.cost_config = cfg
    db.commit()
    db.refresh(row)
    return _serialize_settings(row)
