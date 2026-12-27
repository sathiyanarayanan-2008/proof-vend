"""Centralized exception handling for ProofVend 2.0 API."""

import logging

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, OperationalError

logger = logging.getLogger("proofvend.errors")


class AppError(Exception):
    """Domain error mapped cleanly to HTTP status + structured JSON payload."""

    def __init__(self, message: str, status_code: int = 400, code: str = "APP_ERROR"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


def _error_body(code: str, detail: str | list, request: Request) -> dict:
    return {
        "error": {
            "code": code,
            "detail": detail,
            "path": request.url.path,
        },
        # Keep top-level `detail` for FastAPI/OpenAPI client compatibility
        "detail": detail,
    }


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError):
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_body(exc.code, exc.message, request),
        )

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_body(f"HTTP_{exc.status_code}", exc.detail, request),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        sanitized = []
        for err in exc.errors():
            sanitized.append(
                {
                    "loc": [str(x) for x in err.get("loc", [])],
                    "msg": err.get("msg", "Invalid value"),
                    "type": err.get("type", "value_error"),
                }
            )
        return JSONResponse(
            status_code=422,
            content=_error_body("VALIDATION_ERROR", sanitized, request),
        )

    @app.exception_handler(IntegrityError)
    async def integrity_error_handler(request: Request, exc: IntegrityError):
        logger.warning("Database integrity error on %s: %s", request.url.path, exc.orig)
        return JSONResponse(
            status_code=409,
            content=_error_body(
                "DB_CONFLICT",
                "Database constraint violated (duplicate unique value or invalid foreign key).",
                request,
            ),
        )

    @app.exception_handler(OperationalError)
    async def operational_error_handler(request: Request, exc: OperationalError):
        logger.error("Database operational error on %s: %s", request.url.path, exc.orig)
        return JSONResponse(
            status_code=503,
            content=_error_body(
                "DB_UNAVAILABLE",
                "Database connection error. Please check DATABASE_URL configuration.",
                request,
            ),
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        logger.exception("Unhandled error on %s: %s", request.url.path, exc)
        return JSONResponse(
            status_code=500,
            content=_error_body(
                "INTERNAL_SERVER_ERROR",
                "An unexpected server error occurred.",
                request,
            ),
        )
