"""Centralized error handlers for the FastAPI application.

Registers exception handlers that convert AppError subclasses (and unexpected
exceptions) into structured JSON responses. This ensures:
  1. No error is silently swallowed.
  2. Internal details are never leaked to clients.
  3. Every error is logged with context for debugging.
"""

import logging
import traceback

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.exceptions import AppError

logger = logging.getLogger("josetechmanage.errors")


def register_error_handlers(app: FastAPI) -> None:
    """Attach global error handlers to the FastAPI app."""

    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
        """Handle all known application errors."""
        logger.warning(
            "AppError [%s] %s | path=%s context=%s",
            exc.error_code,
            exc.detail,
            request.url.path,
            exc.context,
        )
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error_code": exc.error_code,
                "detail": exc.detail,
                "context": exc.context if exc.context else None,
            },
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        """Handle Pydantic/FastAPI request validation errors.

        Converts them to our standard error format rather than relying on
        FastAPI's default 422 response shape.
        """
        errors = exc.errors()
        logger.warning("Validation error on %s: %s", request.url.path, errors)
        return JSONResponse(
            status_code=422,
            content={
                "error_code": "VALIDATION_ERROR",
                "detail": "Request validation failed",
                "context": {"errors": errors},
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        """Catch-all for truly unexpected errors.

        Logs the full traceback for debugging but returns a generic message
        to the client to avoid leaking internals. This is the safety net that
        ensures NO error is ever silently swallowed.
        """
        logger.error(
            "Unhandled exception on %s: %s\n%s",
            request.url.path,
            exc,
            traceback.format_exc(),
        )
        return JSONResponse(
            status_code=500,
            content={
                "error_code": "INTERNAL_ERROR",
                "detail": "An unexpected internal error occurred",
                "context": None,
            },
        )
