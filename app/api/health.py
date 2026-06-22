"""Health check endpoint with proper error reporting."""

import logging

from fastapi import APIRouter
from sqlalchemy import text

from app.core.exceptions import DatabaseConnectionError
from app.db.engine import async_session_factory

router = APIRouter(tags=["health"])
logger = logging.getLogger("josetechmanage.health")


@router.get("/health")
async def health_check() -> dict:
    """Check application and database health.

    Returns a structured response indicating service status.
    Raises DatabaseConnectionError if the DB is unreachable rather than
    silently returning a degraded status.
    """
    try:
        async with async_session_factory() as session:
            await session.execute(text("SELECT 1"))
    except Exception as exc:
        logger.error("Health check failed — database unreachable: %s", exc)
        raise DatabaseConnectionError() from exc

    return {"status": "healthy", "database": "connected"}
