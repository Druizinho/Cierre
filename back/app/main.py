"""FastAPI application entry point for the Cierre Contable backend."""

from __future__ import annotations

import os

from app.core.config import get_settings, parse_cors_origins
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


def health_check() -> dict[str, str]:
    """Return service health status payload."""
    return {
        "status": "ok",
        "service": "cierre-contable-api",
        "fastapi_available": str(FASTAPI_AVAILABLE).lower(),
    }


def create_app():
    """Construct and configure the FastAPI application if FastAPI is installed."""
    if not FASTAPI_AVAILABLE or FastAPI is None:
        return None

    application = FastAPI(
        title="Cierre Contable Multi-Banco API",
        version="1.0.0",
        description="API para extraccion, clasificacion y exportacion a Excel de estados de cuenta.",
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
