"""FastAPI application entry point for the Cierre Contable backend."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx

from app.core.config import get_settings, parse_cors_origins
from app.core.time_utils import format_vet_iso, is_self_ping_allowed
from app.routers.companies import router as companies_router
from app.routers.firms import router as firms_router
from app.routers.statements import router as statements_router

try:
    from fastapi import FastAPI
    from fastapi.middleware.cors import CORSMiddleware

    FASTAPI_AVAILABLE = True
except ImportError:
    FastAPI = None  # type: ignore[assignment,misc]
    CORSMiddleware = None  # type: ignore[assignment,misc]
    FASTAPI_AVAILABLE = False

logger = logging.getLogger(__name__)

SELF_PING_INITIAL_DELAY = 30
SELF_PING_INTERVAL = 600
SELF_PING_TIMEOUT = 30.0

_TRUTHY_VALUES = frozenset({"1", "true", "yes", "on"})
_FALSY_VALUES = frozenset({"0", "false", "no", "off"})


def _resolve_self_ping_url() -> str:
    """Resolve the health endpoint URL used by the keep-alive self-ping loop."""
    render_url = (os.getenv("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")
    if render_url:
        return f"{render_url}/api/health"
    port = (os.getenv("PORT") or "8000").strip() or "8000"
    return f"http://localhost:{port}/api/health"


def _should_enable_self_ping() -> bool:
    """Decide whether the background self-ping task should run in this process."""
    raw = os.getenv("SELF_PING_ENABLED")
    if raw is not None:
        normalized = raw.strip().lower()
        if normalized in _FALSY_VALUES:
            return False
        if normalized in _TRUTHY_VALUES:
            return True
    return not bool(os.getenv("PYTEST_CURRENT_TEST"))


async def _self_ping_loop(
    url: str,
    *,
    initial_delay: float = SELF_PING_INITIAL_DELAY,
    interval: float = SELF_PING_INTERVAL,
    timeout: float = SELF_PING_TIMEOUT,
    client: httpx.AsyncClient | None = None,
    max_iterations: int | None = None,
) -> None:
    """Periodically ping the health endpoint during the active VET window."""
    try:
        if initial_delay > 0:
            await asyncio.sleep(initial_delay)

        iterations = 0
        while max_iterations is None or iterations < max_iterations:
            try:
                if is_self_ping_allowed():
                    if client is not None:
                        response = await client.get(url)
                    else:
                        async with httpx.AsyncClient(timeout=timeout) as ephemeral_client:
                            response = await ephemeral_client.get(url)
                    logger.info(
                        "[INFO] Self-ping %s -> HTTP %s (VET %s)",
                        url,
                        response.status_code,
                        format_vet_iso(),
                    )
                else:
                    logger.info(
                        "[INFO] Self-ping skipped outside active VET window (VET %s)",
                        format_vet_iso(),
                    )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("[WARN] Self-ping to %s failed: %s", url, exc)

            iterations += 1
            if max_iterations is not None and iterations >= max_iterations:
                break
            await asyncio.sleep(interval)
    except asyncio.CancelledError:
        logger.info("[INFO] Self-ping loop cancelled.")
        raise


@asynccontextmanager
async def lifespan(application: Any) -> AsyncIterator[None]:
    """Start and cleanly stop the Render keep-alive self-ping task."""
    task: asyncio.Task[None] | None = None
    if _should_enable_self_ping():
        target_url = _resolve_self_ping_url()
        logger.info("[INFO] Starting self-ping task for %s", target_url)
        task = asyncio.create_task(_self_ping_loop(target_url))
    else:
        logger.info("[INFO] Self-ping disabled for current environment.")

    application.state.self_ping_task = task
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task


def health_check() -> dict[str, str]:
    """Return service health status payload."""
    return {
        "status": "ok",
        "service": "cierre-contable-api",
        "fastapi_available": str(FASTAPI_AVAILABLE).lower(),
        "timestamp_vet": format_vet_iso(),
    }


def create_app():
    """Construct and configure the FastAPI application if FastAPI is installed."""
    if not FASTAPI_AVAILABLE or FastAPI is None:
        return None

    application = FastAPI(
        title="Cierre Contable Multi-Banco API",
        version="1.0.0",
        description="API para extraccion, clasificacion y exportacion a Excel de estados de cuenta.",
        lifespan=lifespan,
    )

    allow_origins = parse_cors_origins(os.getenv("CORS_ORIGINS") or get_settings().cors_origins)

    application.add_middleware(
        CORSMiddleware,
        allow_origins=allow_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.get("/api/health", tags=["health"])
    def get_health() -> dict[str, str]:
        return health_check()

    if firms_router is not None:
        application.include_router(firms_router)
    if companies_router is not None:
        application.include_router(companies_router)
    if statements_router is not None:
        application.include_router(statements_router)

    return application


app = create_app()
