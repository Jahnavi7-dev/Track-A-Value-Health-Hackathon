"""Request ID and access log for every HTTP request.

Each request gets an ID: the caller's `X-Request-ID` header if it is a safe token, else a new
random one. The ID is
  - put in the logging context (src/api/logging_setup.request_id_var), so every log line written
    while the request runs carries it, from the API, the extractor and the engine alike;
  - stored on the request (request.state.request_id) for the error handlers;
  - sent back in the `X-Request-ID` response header, also on errors.
When the request ends, one `request` line is logged with method, path, status and latency.

A plain ASGI middleware, not Starlette's BaseHTTPMiddleware: it adds no extra task or response
buffering, and it sees responses produced by the exception handlers too.
"""

from __future__ import annotations

import logging
import re
import time
import uuid

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from src.api.logging_setup import log_event, request_id_var

HEADER = "X-Request-ID"
# A caller's ID is reused only if it is short and has no characters that could forge log fields.
_SAFE_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

logger = logging.getLogger("src.api.access")


def request_id_from(headers: list[tuple[bytes, bytes]]) -> str:
    """The caller's X-Request-ID if it is safe, otherwise a new 32-character hex ID."""
    wanted = HEADER.lower().encode("latin-1")
    for name, value in headers:
        if name.lower() == wanted:
            candidate = value.decode("latin-1").strip()
            if _SAFE_ID.match(candidate):
                return candidate
            break
    return uuid.uuid4().hex


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = request_id_from(scope.get("headers", []))
        scope.setdefault("state", {})["request_id"] = request_id
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status = 500  # if the app fails before sending a response

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)[HEADER] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            log_event(
                logger,
                "request",
                level=logging.WARNING if status >= 500 else logging.INFO,
                method=scope["method"],
                path=scope["path"],
                status=status,
                latency_ms=round((time.perf_counter() - started) * 1000, 1),
            )
            request_id_var.reset(token)
