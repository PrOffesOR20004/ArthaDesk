"""FastAPI Application Entrypoint & WebSocket Market Stream Hub."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError

from app import database
from app.api import ai_assistant, auth, decisions_v080, groww, intraday_v075, market, market_data, ml_lab, paper, portfolio, replay_backtest, strategies, testing_replay, v070_terminal, workspace
from app.ai.proactive_monitor import proactive_monitor_worker
from app.config import configure_logging, get_settings
from app.models import tables  # noqa: F401
from app.providers.base import ProviderError
from app.providers.demo.poller import demo_feed_poller
from app.providers.groww.feed import groww_feed_manager, stream_hub
from app.providers.groww.live_service import groww_live_service
from app.providers.groww.instruments import seed_reference_instruments
from app.services.analytics_service import seed_initial_workspace_data
from app.services.paper_trading import get_or_create_default_paper_account
from app.services.position_surveillance import position_surveillance_engine
from app.services.universe_scanner import ensure_verified_instrument_metadata, universe_rolling_scanner

configure_logging()
logger = logging.getLogger(__name__)


def bootstrap_database() -> None:
    """Ensure tables exist and idempotently seed static reference metadata (ZERO fake market data)."""
    database.Base.metadata.create_all(bind=database.engine)
    db = database.SessionLocal()
    try:
        seed_reference_instruments(db)
        ensure_verified_instrument_metadata(db)
        seed_initial_workspace_data(db)
        get_or_create_default_paper_account(db)
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        bootstrap_database()
        logger.info("Database schema and reference metadata bootstrapped successfully.")
    except Exception as exc:
        logger.error("Database bootstrap failed on startup: %s", exc)
    demo_feed_poller.start()
    groww_live_service.start()
    universe_rolling_scanner.start()
    position_surveillance_engine.start()
    proactive_monitor_worker.start()
    try:
        yield
    finally:
        await proactive_monitor_worker.stop()
        await position_surveillance_engine.stop()
        await universe_rolling_scanner.stop()
        await groww_live_service.stop()
        await demo_feed_poller.stop()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="StockPredic — Personal Indian Market & Quant Trading Intelligence API",
        version="0.1.0",
        description=(
            "Private, single-user NSE/BSE market intelligence, 15m ORB & multi-strategy quant engine, "
            "read-only Groww portfolio monitor, independent paper simulator, market replay, and backtesting API. "
            "Live order execution is strictly prohibited in this release."
        ),
        lifespan=lifespan,
    )

    extra_origins = [
        o.strip() for o in (settings.cors_allow_origins or "").split(",") if o.strip()
    ]
    allow_origins = list(
        dict.fromkeys(
            [
                settings.frontend_origin,
                "http://localhost:3000",
                "http://127.0.0.1:3000",
                *extra_origins,
            ]
        )
    )
    cors_kwargs: dict = {
        "allow_origins": allow_origins,
        "allow_credentials": True,
        "allow_methods": ["*"],
        "allow_headers": ["*"],
    }
    if settings.app_env.lower() == "development":
        cors_kwargs["allow_origin_regex"] = r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$"

    @app.middleware("http")
    async def catch_unhandled_inside_cors(request: Request, call_next):
        try:
            return await call_next(request)
        except ProviderError as exc:
            status_code = exc.http_status if exc.http_status and 400 <= exc.http_status <= 599 else 400
            return JSONResponse(status_code=status_code, content=exc.to_dict())
        except OperationalError as exc:
            logger.error("PostgreSQL operational failure: %s", exc)
            db_info = database.check_db_health()
            target = f"{db_info.get('host')}:{db_info.get('port')}/{db_info.get('database')}"
            return JSONResponse(
                status_code=503,
                content={
                    "detail": (
                        f"Database unavailable at {target}. Verify PostgreSQL is running and "
                        "DATABASE_URL / POSTGRES_HOST_PORT in .env match the active PostgreSQL port."
                    ),
                    "error_code": "DATABASE_UNAVAILABLE",
                    "error_category": "DATABASE_UNAVAILABLE",
                    "http_status": 503,
                },
            )
        except IntegrityError as exc:
            logger.error("Database integrity error: %s", exc)
            return JSONResponse(
                status_code=409,
                content={
                    "detail": f"Database constraint conflict while persisting data: {exc.orig}",
                    "error_code": "DATABASE_INTEGRITY_ERROR",
                    "error_category": "BACKEND_ERROR",
                    "http_status": 409,
                },
            )
        except SQLAlchemyError as exc:
            logger.error("Database error: %s", exc)
            return JSONResponse(
                status_code=500,
                content={
                    "detail": "Backend database error while processing request.",
                    "error_code": "DATABASE_ERROR",
                    "error_category": "BACKEND_ERROR",
                    "http_status": 500,
                },
            )
        except Exception as exc:
            logger.exception("Unhandled backend exception: %s", exc)
            return JSONResponse(
                status_code=500,
                content={
                    "detail": f"Unexpected backend error ({type(exc).__name__}): {exc}",
                    "error_code": "INTERNAL_SERVER_ERROR",
                    "error_category": "BACKEND_ERROR",
                    "http_status": 500,
                },
            )

    app.add_middleware(CORSMiddleware, **cors_kwargs)

    @app.exception_handler(ProviderError)
    async def provider_error_handler(_request: Request, exc: ProviderError) -> JSONResponse:
        status_code = exc.http_status if exc.http_status and 400 <= exc.http_status <= 599 else 400
        return JSONResponse(status_code=status_code, content=exc.to_dict())

    @app.exception_handler(OperationalError)
    async def db_operational_error_handler(_request: Request, exc: OperationalError) -> JSONResponse:
        logger.error("PostgreSQL operational failure: %s", exc)
        db_info = database.check_db_health()
        target = f"{db_info.get('host')}:{db_info.get('port')}/{db_info.get('database')}"
        return JSONResponse(
            status_code=503,
            content={
                "detail": (
                    f"Database unavailable at {target}. Verify PostgreSQL is running and "
                    "DATABASE_URL / POSTGRES_HOST_PORT in .env match the active PostgreSQL port."
                ),
                "error_code": "DATABASE_UNAVAILABLE",
                "error_category": "DATABASE_UNAVAILABLE",
                "http_status": 503,
            },
        )

    @app.exception_handler(IntegrityError)
    async def db_integrity_error_handler(_request: Request, exc: IntegrityError) -> JSONResponse:
        logger.error("Database integrity error: %s", exc)
        return JSONResponse(
            status_code=409,
            content={
                "detail": f"Database constraint conflict while persisting data: {exc.orig}",
                "error_code": "DATABASE_INTEGRITY_ERROR",
                "error_category": "BACKEND_ERROR",
                "http_status": 409,
            },
        )

    @app.exception_handler(SQLAlchemyError)
    async def db_generic_error_handler(_request: Request, exc: SQLAlchemyError) -> JSONResponse:
        logger.error("Database error: %s", exc)
        return JSONResponse(
            status_code=500,
            content={
                "detail": "Backend database error while processing request.",
                "error_code": "DATABASE_ERROR",
                "error_category": "BACKEND_ERROR",
                "http_status": 500,
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled backend exception: %s", exc)
        return JSONResponse(
            status_code=500,
            content={
                "detail": f"Unexpected backend error ({type(exc).__name__}): {exc}",
                "error_code": "INTERNAL_SERVER_ERROR",
                "error_category": "BACKEND_ERROR",
                "http_status": 500,
            },
        )

    app.include_router(auth.router)
    app.include_router(groww.router)
    app.include_router(market_data.router)
    app.include_router(market.router)
    app.include_router(strategies.router)
    app.include_router(portfolio.router)
    app.include_router(v070_terminal.router)
    app.include_router(decisions_v080.router)
    app.include_router(intraday_v075.router)
    app.include_router(paper.router)
    app.include_router(replay_backtest.router)
    app.include_router(workspace.router)
    app.include_router(ml_lab.router)
    app.include_router(ai_assistant.router)
    app.include_router(testing_replay.router)

    @app.websocket("/ws/market")
    async def ws_market_stream(websocket: WebSocket):
        client_id = websocket.query_params.get("client_id")
        await stream_hub.connect(websocket, client_id=client_id)
        try:
            await websocket.send_json(
                {
                    "type": "FEED_STATUS",
                    "payload": groww_feed_manager.get_diagnostics(),
                }
            )
            await websocket.send_json(
                {
                    "type": "DEMO_POLLER_STATUS",
                    "payload": demo_feed_poller.get_status(),
                }
            )
            while True:
                data = await websocket.receive_json()
                if data.get("type") == "PING":
                    await websocket.send_json({"type": "PONG", "feed": groww_feed_manager.get_diagnostics()})
                elif data.get("type") == "ALERT_ACK_RECEIVED":
                    stream_hub.browser_delivery_acks += 1
        except WebSocketDisconnect:
            await stream_hub.disconnect(websocket)
        except Exception:
            await stream_hub.disconnect(websocket)

    return app


app = create_app()
