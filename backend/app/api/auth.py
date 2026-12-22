"""Single-user auth, personal settings, risk configuration, and system health routes."""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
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


_HHMM_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
VALID_THEMES = {"dark", "light"}
VALID_HORIZONS = {"INTRADAY", "SWING_1_2D", "POSITIONAL", "DELIVERY"}


class SettingsUpdateRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "theme": "dark",
                "total_trading_capital": 100000,
                "available_capital": 50000,
                "max_risk_per_trade_amount": 1000,
                "max_risk_per_trade_pct": 1.0,
                "max_daily_loss": 3000,
                "max_trades_per_day": 5,
                "max_simultaneous_positions": 3,
                "max_capital_exposure_pct": 50.0,
                "max_sector_exposure_pct": 30.0,
                "min_net_rr_ratio": 2.0,
                "max_consecutive_losses": 3,
                "loss_cooldown_minutes": 30,
                "min_liquidity_traded_value": 10000000,
                "max_spread_pct": 0.25,
                "intraday_squareoff_time_ist": "15:15",
                "preferred_sectors": ["Banking", "IT"],
                "excluded_stocks": [],
                "trading_horizon": "INTRADAY",
                "max_portfolio_concentration_pct": 25.0,
            }
        }
    )

    theme: str | None = None
    total_trading_capital: float | None = Field(default=None, gt=0)
    available_capital: float | None = Field(default=None, ge=0)
    max_risk_per_trade_amount: float | None = Field(default=None, gt=0)
    max_risk_per_trade_pct: float | None = Field(default=None, gt=0, le=100)
    max_daily_loss: float | None = Field(default=None, gt=0)
    max_trades_per_day: int | None = Field(default=None, ge=1, le=200)
    max_simultaneous_positions: int | None = Field(default=None, ge=1, le=50)
    max_capital_exposure_pct: float | None = Field(default=None, gt=0, le=100)
    max_sector_exposure_pct: float | None = Field(default=None, gt=0, le=100)
    min_net_rr_ratio: float | None = Field(default=None, ge=0.5, le=20)
    max_consecutive_losses: int | None = Field(default=None, ge=1, le=20)
    loss_cooldown_minutes: int | None = Field(default=None, ge=0, le=1440)
    min_liquidity_traded_value: float | None = Field(default=None, ge=0)
    max_spread_pct: float | None = Field(default=None, gt=0, le=10)
    intraday_squareoff_time_ist: str | None = None
    # Expanded user preferences (unconfigured until explicitly entered by user)
    preferred_sectors: list[str] | None = None
    excluded_stocks: list[str] | None = None
    trading_horizon: str | None = None
    max_portfolio_concentration_pct: float | None = Field(default=None, gt=0, le=100)

    @field_validator("theme")
    @classmethod
    def _validate_theme(cls, v: str | None) -> str | None:
        if v is None:
            return None
        clean = v.strip().lower()
        if clean not in VALID_THEMES:
            raise ValueError(f"theme must be one of {sorted(VALID_THEMES)}")
        return clean

    @field_validator("intraday_squareoff_time_ist")
    @classmethod
    def _validate_squareoff(cls, v: str | None) -> str | None:
        if v is None:
            return None
        clean = v.strip()
        m = _HHMM_RE.match(clean)
        if not m:
            raise ValueError("intraday_squareoff_time_ist must be in HH:MM 24-hour IST format (e.g. '15:15')")
        hh, mm = int(m.group(1)), int(m.group(2))
        if (hh, mm) < (9, 15) or (hh, mm) > (15, 29):
            raise ValueError("intraday_squareoff_time_ist must be within NSE regular trading hours (09:15 to 15:29 IST)")
        return clean

    @field_validator("trading_horizon")
    @classmethod
    def _validate_horizon(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        clean = v.strip().upper()
        if clean not in VALID_HORIZONS:
            raise ValueError(f"trading_horizon must be one of {sorted(VALID_HORIZONS)}")
        return clean

    @model_validator(mode="after")
    def _validate_cross_fields(self) -> "SettingsUpdateRequest":
        if (
            self.total_trading_capital is not None
            and self.available_capital is not None
            and self.available_capital > self.total_trading_capital
        ):
            raise ValueError("available_capital cannot exceed total_trading_capital")
        if (
            self.max_risk_per_trade_amount is not None
            and self.max_daily_loss is not None
            and self.max_risk_per_trade_amount > self.max_daily_loss
        ):
            raise ValueError("max_risk_per_trade_amount cannot exceed max_daily_loss")
        return self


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

    # Reject explicit null for non-nullable DB columns instead of raising 500 IntegrityError
    non_nullable_fields = {
        "theme",
        "min_net_rr_ratio",
        "loss_cooldown_minutes",
        "min_liquidity_traded_value",
        "max_spread_pct",
        "intraday_squareoff_time_ist",
    }
    for nn in non_nullable_fields:
        if nn in data and data[nn] is None:
            raise HTTPException(
                status_code=422,
                detail=f"Field '{nn}' cannot be null; omit it to keep its current saved value.",
            )

    # Cross-field check against existing persisted values when only one side is updated
    eff_total = Decimal(str(data["total_trading_capital"])) if ("total_trading_capital" in data and data["total_trading_capital"] is not None) else row.total_trading_capital
    eff_avail = Decimal(str(data["available_capital"])) if ("available_capital" in data and data["available_capital"] is not None) else row.available_capital
    if eff_total is not None and eff_avail is not None and eff_avail > eff_total:
        raise HTTPException(
            status_code=422,
            detail=f"available_capital (₹{eff_avail}) cannot exceed total_trading_capital (₹{eff_total}).",
        )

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
        elif k in decimal_fields:
            setattr(row, k, Decimal(str(v)) if v is not None else None)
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
