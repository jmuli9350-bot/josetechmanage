"""Application entry point.

Creates the FastAPI app with:
- Structured error handling (no silent swallowing)
- Database lifecycle management
- Proper startup/shutdown with error propagation
"""

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.admin import router as admin_router
from app.api.assets import router as assets_router
from app.api.health import router as health_router
from app.core.error_handlers import register_error_handlers
from app.db.engine import engine, init_db

logger = logging.getLogger("josetechmanage")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Manage application startup and shutdown.

    Startup errors (e.g., DB connection failure) are propagated — the app
    will not start in a broken state and silently serve 500s.
    """
    logger.info("Starting josetechmanage application")
    await init_db()
    logger.info("Database ready")
    yield
    logger.info("Shutting down josetechmanage application")
    await engine.dispose()
    logger.info("Database connections closed")


def create_app() -> FastAPI:
    """Application factory."""
    app = FastAPI(
        title="JoseTechManage",
        description="Tech & school management API with robust error handling",
        version="0.1.0",
        lifespan=lifespan,
    )

    register_error_handlers(app)
    app.include_router(health_router)
    app.include_router(assets_router, prefix="/api/v1")
    app.include_router(admin_router, prefix="/api/v1")

    return app


app = create_app()
