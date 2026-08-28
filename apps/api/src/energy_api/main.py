"""FastAPI 应用入口。"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from energy_api.db.session import dispose_engine, init_engine
from energy_api.deps import init_clock
from energy_api.modules.assets.router import router as assets_router
from energy_api.modules.dashboard.router import router as dashboard_router
from energy_api.modules.forecast.router import router as forecast_router
from energy_api.modules.health.router import router as health_router
from energy_api.modules.intraday.router import router as intraday_router
from energy_api.modules.optimization.router import router as optimization_router
from energy_api.modules.park.router import router as park_router
from energy_api.modules.review.router import router as review_router
from energy_api.modules.scenario.router import router as scenario_router
from energy_api.modules.simulation.router import router as simulation_router
from energy_api.modules.tariff.router import router as tariff_router
from energy_api.modules.telemetry.router import router as telemetry_router
from energy_api.modules.workflow.router import router as workflow_router
from energy_api.response import fail
from energy_api.services.intraday_scheduler import IntradayTickCoordinator
from energy_core.errors import PlatformError
from energy_core.logging import configure_logging, get_logger, trace_id_var
from energy_core.settings import get_settings

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(level=settings.log_level, json_output=settings.log_json)
    init_engine(settings)
    clock = init_clock(settings)
    logger.info(
        "api.startup",
        environment=settings.environment,
        clock_mode=clock.state().mode.value,
        sim_time=clock.state().now.isoformat(),
    )
    scheduler_task: asyncio.Task[None] | None = None
    if settings.intraday_rolling_enabled:
        scheduler = IntradayTickCoordinator(
            clock=clock,
            park_id=settings.default_park_id,
        )
        scheduler_task = asyncio.create_task(
            scheduler.run_forever(poll_seconds=settings.intraday_scheduler_poll_seconds),
            name="intraday-rolling-scheduler",
        )
        logger.info("intraday.scheduler_started")
    try:
        yield
    finally:
        if scheduler_task is not None:
            scheduler_task.cancel()
            with suppress(asyncio.CancelledError):
                await scheduler_task
        dispose_engine()
        logger.info("api.shutdown")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="园区智慧能源预测与优化调度平台 API",
        version="0.1.0",
        description="阶段一：峰谷套利闭环",
        openapi_url=f"{settings.api_prefix}/openapi.json",
        docs_url=f"{settings.api_prefix}/docs",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def attach_trace_id(
        request: Request, call_next: Callable[[Request], Awaitable[JSONResponse]]
    ) -> JSONResponse:
        request_id = request.headers.get("X-Request-Id") or f"req_{uuid.uuid4().hex[:16]}"
        request.state.request_id = request_id
        token = trace_id_var.set(request_id)
        try:
            response = await call_next(request)
        finally:
            trace_id_var.reset(token)
        response.headers["X-Request-Id"] = request_id
        return response

    @app.exception_handler(PlatformError)
    async def handle_platform_error(request: Request, exc: PlatformError) -> JSONResponse:
        request_id = getattr(request.state, "request_id", "-")
        logger.warning("api.domain_error", code=exc.code, message=exc.message, **exc.details)
        return JSONResponse(
            status_code=exc.http_status,
            content=fail(request_id, exc.code, exc.message, **exc.details).model_dump(),
        )

    for router in (
        health_router,
        simulation_router,
        park_router,
        dashboard_router,
        assets_router,
        review_router,
        scenario_router,
        forecast_router,
        optimization_router,
        workflow_router,
        intraday_router,
        tariff_router,
        telemetry_router,
    ):
        app.include_router(router, prefix=settings.api_prefix)

    return app


app = create_app()
