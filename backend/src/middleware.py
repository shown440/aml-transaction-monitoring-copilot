"""Request correlation, security headers and access logging.

Correlation runs first and is the reason the rest is debuggable: an id is
bound into a ``contextvars`` context, so every log line and every audit
entry from that request carries it without being threaded through a single
function signature. When an analyst reports "my filing failed at 14:32",
the request id in the error response finds every line.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

from src.common.logging import actor_id_ctx, get_logger, request_id_ctx
from src.config import Settings
from src.constants import REQUEST_ID_HEADER

log = get_logger(__name__)

Handler = Callable[[Request], Awaitable[Response]]

#: Health and metrics endpoints, excluded from access logging. A probe
#: every few seconds would otherwise be most of the log volume and would
#: push real traffic out of any retention window.
_QUIET_PATHS = frozenset({"/health", "/health/live", "/health/ready", "/metrics", "/favicon.ico"})


class CorrelationMiddleware(BaseHTTPMiddleware):
    """Assign or adopt a request id and bind it for the request's lifetime."""

    async def dispatch(self, request: Request, call_next: Handler) -> Response:
        # Adopt an upstream id when a gateway supplies one, so a trace
        # spans services; otherwise mint one. Truncated because an
        # unbounded client-supplied header would end up in log lines and
        # audit rows.
        incoming = request.headers.get(REQUEST_ID_HEADER, "").strip()[:64]
        request_id = incoming or uuid.uuid4().hex

        token = request_id_ctx.set(request_id)
        actor_token = actor_id_ctx.set(None)
        request.state.request_id = request_id
        try:
            response = await call_next(request)
        finally:
            request_id_ctx.reset(token)
            actor_id_ctx.reset(actor_token)

        response.headers[REQUEST_ID_HEADER] = request_id
        return response


class AccessLogMiddleware(BaseHTTPMiddleware):
    """Structured access log with duration."""

    async def dispatch(self, request: Request, call_next: Handler) -> Response:
        if request.url.path in _QUIET_PATHS:
            return await call_next(request)

        began = time.perf_counter()
        response = await call_next(request)
        duration_ms = (time.perf_counter() - began) * 1000

        log.info(
            "http request",
            method=request.method,
            path=request.url.path,
            status=response.status_code,
            duration_ms=round(duration_ms, 1),
            client=request.client.host if request.client else None,
        )
        response.headers["X-Response-Time-Ms"] = f"{duration_ms:.1f}"
        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Baseline security headers on every response.

    Set here rather than relying on the reverse proxy: the proxy belongs to
    whoever deploys this, and a header this service depends on should not
    be somebody else's configuration to forget.
    """

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        super().__init__(app)
        self._settings = settings

    async def dispatch(self, request: Request, call_next: Handler) -> Response:
        response = await call_next(request)
        headers = response.headers

        headers.setdefault("X-Content-Type-Options", "nosniff")
        # Clickjacking: this API is never meant to be framed. An AML
        # console framed by an attacker's page is a UI-redress risk against
        # a privileged operator.
        headers.setdefault("X-Frame-Options", "DENY")
        headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        # The API serves JSON only, so the strictest CSP applies: nothing
        # loads, nothing frames it.
        headers.setdefault(
            "Content-Security-Policy",
            "default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
        )
        # Swagger UI needs to load its own assets, so /docs gets a narrower
        # policy rather than the API's blanket deny.
        if request.url.path.startswith(("/docs", "/redoc")):
            headers["Content-Security-Policy"] = (
                "default-src 'self'; img-src 'self' data: https://fastapi.tiangolo.com; "
                "script-src 'self' https://cdn.jsdelivr.net 'unsafe-inline'; "
                "style-src 'self' https://cdn.jsdelivr.net 'unsafe-inline'; "
                "frame-ancestors 'none'"
            )

        if self._settings.is_production:
            # Only over HTTPS: sent in development it would pin localhost
            # to HTTPS in the browser and break every other local project
            # on that origin.
            headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response


def register_middleware(app: FastAPI, settings: Settings) -> None:
    """Install middleware.

    Starlette runs these outermost-last, so the order below means
    correlation wraps everything: a security header or an access log line
    emitted by an outer layer still carries the request id.
    """
    app.add_middleware(SecurityHeadersMiddleware, settings=settings)
    app.add_middleware(AccessLogMiddleware)
    app.add_middleware(CorrelationMiddleware)
