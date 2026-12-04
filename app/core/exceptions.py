"""Custom exception hierarchy for the tech management application.

All application errors inherit from AppError, allowing centralized handling
in the error middleware. Each exception carries structured context (detail,
error_code) so API responses are informative without leaking internals.
"""

from typing import Any


class AppError(Exception):
    """Base application error. All domain exceptions inherit from this."""

    status_code: int = 500
    error_code: str = "INTERNAL_ERROR"

    def __init__(
        self,
        detail: str = "An unexpected error occurred",
        context: dict[str, Any] | None = None,
    ):
        self.detail = detail
        self.context = context or {}
        super().__init__(self.detail)


# --- Resource Errors ---


class NotFoundError(AppError):
    """Raised when a requested resource does not exist."""

    status_code = 404
    error_code = "NOT_FOUND"

    def __init__(self, resource: str, resource_id: str | int):
        detail = f"{resource} with id '{resource_id}' not found"
        super().__init__(detail=detail, context={"resource": resource, "id": resource_id})


class DuplicateError(AppError):
    """Raised when attempting to create a resource that already exists."""

    status_code = 409
    error_code = "DUPLICATE"

    def __init__(self, resource: str, field: str, value: str):
        detail = f"{resource} with {field}='{value}' already exists"
        context = {"resource": resource, "field": field, "value": value}
        super().__init__(detail=detail, context=context)


# --- Validation Errors ---


class ValidationError(AppError):
    """Raised when input data fails business-logic validation."""

    status_code = 422
    error_code = "VALIDATION_ERROR"

    def __init__(self, detail: str, field: str | None = None):
        context = {"field": field} if field else {}
        super().__init__(detail=detail, context=context)


# --- Database Errors ---


class DatabaseError(AppError):
    """Raised when a database operation fails unexpectedly."""

    status_code = 503
    error_code = "DATABASE_ERROR"

    def __init__(self, operation: str, detail: str = "Database operation failed"):
        super().__init__(detail=detail, context={"operation": operation})


class DatabaseConnectionError(DatabaseError):
    """Raised when the database is unreachable."""

    error_code = "DATABASE_CONNECTION_ERROR"

    def __init__(self):
        super().__init__(operation="connect", detail="Unable to connect to the database")


# --- Auth Errors ---


class AuthenticationError(AppError):
    """Raised when authentication credentials are missing or invalid."""

    status_code = 401
    error_code = "AUTHENTICATION_ERROR"

    def __init__(self, detail: str = "Invalid or missing authentication credentials"):
        super().__init__(detail=detail)


class AuthorizationError(AppError):
    """Raised when the user lacks permission for the requested action."""

    status_code = 403
    error_code = "AUTHORIZATION_ERROR"

    def __init__(self, action: str, resource: str):
        detail = f"Not authorized to {action} on {resource}"
        super().__init__(detail=detail, context={"action": action, "resource": resource})


# --- External Service Errors ---


class ExternalServiceError(AppError):
    """Raised when an external service call fails."""

    status_code = 502
    error_code = "EXTERNAL_SERVICE_ERROR"

    def __init__(self, service: str, detail: str = "External service unavailable"):
        super().__init__(detail=detail, context={"service": service})
