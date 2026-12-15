"""One error shape for every non-2xx response: JSON {"error": <code>, "detail": ...}.

    raise ApiError(404, "not_found", "Claim CLM-0042 not found")

register_error_handlers(app) maps everything to that shape:
  - ApiError                  -> its status, code and detail (logged as `request_error`)
  - RequestValidationError    -> 422 validation_error, one {"loc", "message"} per problem
  - HTTPException (404, 405)  -> not_found / method_not_allowed, keeping headers such as Allow
  - any other exception       -> 500 internal_error; the traceback is logged under the request
                                 ID, and the client only gets that ID (never a stack trace)
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from src.api.logging_setup import log_event, request_id_var
from src.api.middleware import HEADER as REQUEST_ID_HEADER
from src.api.schemas import ErrorOut

logger = logging.getLogger(__name__)

_HTTP_ERROR_CODES = {404: "not_found", 405: "method_not_allowed"}

# OpenAPI `responses=` entries for the documented error statuses.
RESPONSES: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorOut, "description": "Unknown claim"},
    422: {"model": ErrorOut, "description": "Invalid request: wrong types or formats, unknown fields, bad file"},
    500: {"model": ErrorOut, "description": "Unexpected error (details are in the server log under the request ID)"},
}


class ApiError(Exception):
    """An error the API answers on purpose, with a status, a stable code and a detail for the client."""

    def __init__(self, status: int, error: str, detail: Any) -> None:
        super().__init__(f"{status} {error}")
        self.status, self.error, self.detail = status, error, detail


def validation_error(loc: str, message: str) -> ApiError:
    """A 422 for one field, in the same shape as the schema validation errors."""
    return ApiError(422, "validation_error", [{"loc": loc, "message": message}])


def error_response(status: int, error: str, detail: Any) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": error, "detail": detail})


async def _api_error(request: Request, exc: ApiError) -> JSONResponse:
    log_event(logger, "request_error", status=exc.status, error=exc.error)
    return error_response(exc.status, exc.error, exc.detail)


async def _request_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    detail = [
        {"loc": "/".join(str(p) for p in e.get("loc", ()) if p != "body") or "body", "message": e.get("msg", "")}
        for e in exc.errors()
    ]
    log_event(logger, "request_error", status=422, error="validation_error")
    return error_response(422, "validation_error", detail)


async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    response = error_response(exc.status_code, _HTTP_ERROR_CODES.get(exc.status_code, "http_error"), exc.detail)
    response.headers.update(exc.headers or {})  # e.g. the Allow header a 405 must carry (RFC 9110)
    return response


async def _unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    # Starlette runs this handler outside the middleware, so the request ID comes from request.state.
    request_id = getattr(request.state, "request_id", "-")
    token = request_id_var.set(request_id)
    try:  # the traceback goes to the log only, never to the client
        log_event(
            logger, "unhandled_error", level=logging.ERROR, exc_info=exc, method=request.method, path=request.url.path
        )
    finally:
        request_id_var.reset(token)
    response = error_response(
        500, "internal_error", f"Unexpected error (request ID {request_id}). The details are in the server log."
    )
    response.headers[REQUEST_ID_HEADER] = request_id
    return response


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, _api_error)
    app.add_exception_handler(RequestValidationError, _request_validation_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(Exception, _unexpected_error)
