"""Application configuration with strict backend-only secret handling."""

from __future__ import annotations

import logging
import os
import re
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

IST = ZoneInfo("Asia/Kolkata")
ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = Field(default="development")
    app_host: str = Field(default="127.0.0.1")
    app_port: int = Field(default=8000)
    frontend_origin: str = Field(default="http://127.0.0.1:3000")
    cors_allow_origins: str = Field(default="")

    # Single-user authentication & local encryption
    app_secret_key: str = Field(default="dev-only-change-me-in-env-at-least-32-chars")
    app_username: str = Field(default="trader")
    app_password_hash: str = Field(default="")

    # PostgreSQL 17 primary database (default 5432 matches .env.example & Docker Compose)
    postgres_host_port: int = Field(default=5432)
    database_url: str = Field(
        default="postgresql+psycopg://postgres:postgres@127.0.0.1:5432/stockpredic"
    )

    # Official Groww Trading API (backend-only)
    groww_api_base_url: str = Field(default="https://api.groww.in")
    groww_api_version: str = Field(default="1.0")
    groww_access_token: str = Field(default="")
    groww_api_key: str = Field(default="")
    groww_api_secret: str = Field(default="")
    groww_totp_secret: str = Field(default="")
    groww_instruments_csv_url: str = Field(
        default="https://growwapi-assets.groww.in/instruments/instrument.csv"
    )

    # Hard guardrail: live order execution is strictly prohibited in initial release (Spec §53)
    live_order_execution_enabled: bool = Field(default=False)

    # Optional TrueData isolated testing & historical replay feed (backend-only; NEVER production failover)
    truedata_enabled: bool = Field(default=False)
    truedata_username: str = Field(default="")
    truedata_password: str = Field(default="")
    truedata_mode: str = Field(default="testing")
    truedata_replay_enabled: bool = Field(default=False)
    truedata_live_paper_enabled: bool = Field(default=False)
    truedata_live_url: str = Field(default="push.truedata.in")
    truedata_replay_url: str = Field(default="replay.truedata.in")
    truedata_port: int = Field(default=8082)

    # ArthaDesk v0.7.4.1 AI Provider & Research Configuration (FCC-first; backend-only; optional)
    ai_preferred_provider: str = Field(default="fcc")  # fcc | auto | ollama | anthropic | deterministic
    anthropic_api_key: str = Field(default="")
    anthropic_base_url: str = Field(default="https://api.anthropic.com")
    anthropic_model: str = Field(default="claude-sonnet-4-20250514")
    fcc_base_url: str = Field(default="http://127.0.0.1:8082")
    fcc_api_key: str = Field(default="")
    fcc_model: str = Field(default="nvidia_nim/nvidia/nemotron-3.5-lightning-30b-a3b")
    fcc_fast_model: str = Field(default="claude-3-freecc-no-thinking/nvidia_nim/nvidia/nemotron-3.5-lightning-30b-a3b")
    fcc_secondary_model: str = Field(default="open_router/openrouter/free")
    fcc_share_portfolio_context: bool = Field(default=True)
    ollama_base_url: str = Field(default="http://127.0.0.1:11434")
    ollama_model: str = Field(default="gemma3:1b")
    tavily_api_key: str = Field(default="")
    brave_api_key: str = Field(default="")
    ai_web_search_enabled: bool = Field(default=True)
    ai_max_tool_iterations: int = Field(default=4)
    ai_request_timeout_sec: float = Field(default=55.0)
    proactive_monitor_interval_sec: int = Field(default=60)

    @field_validator("live_order_execution_enabled")
    @classmethod
    def enforce_no_live_execution(cls, v: bool) -> bool:
        if v:
            raise ValueError(
                "LIVE_ORDER_EXECUTION_ENABLED cannot be True in this release (Spec §53)."
            )
        return False


class SecretRedactingFilter(logging.Filter):
    """Redacts bearer tokens, API secrets, and credential-like fields from all logs."""

    _PATTERNS = [
        (re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE), r"\1[REDACTED]"),
        (
            re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b"),
            "[REDACTED_JWT]",
        ),
        (
            re.compile(
                r"((?:api_key|api_secret|access_token|totp_secret|totp|checksum|password|token|truedata_username|truedata_password)\s*[\"']?\s*[=:]\s*[\"']?)([^\s,&\"'}]+)",
                re.IGNORECASE,
            ),
            r"\1[REDACTED]",
        ),
        (
            re.compile(r"\b[0-9a-f]{64}\b", re.IGNORECASE),
            "[REDACTED_SHA256]",
        ),
        (
            re.compile(r"(postgresql(?:\+\w+)?://[^:\s/]+:)([^@\s]+)(@)", re.IGNORECASE),
            r"\1[REDACTED]\3",
        ),
    ]

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        for pattern, replacement in self._PATTERNS:
            msg = pattern.sub(replacement, msg)
        record.msg = msg
        record.args = ()
        return True


def configure_logging() -> None:
    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        )
    redactor = SecretRedactingFilter()
    for handler in root.handlers:
        handler.addFilter(redactor)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def reload_settings() -> Settings:
    get_settings.cache_clear()
    return get_settings()
