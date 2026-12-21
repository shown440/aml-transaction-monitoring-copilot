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
from src.observability.constants import UNMATCHED_ROUTE
from src.observability.metrics import active_metrics, record_http_request

log = get_logger(__name__)

Handler = Callable[[Request], Awaitable[Response]]

#: Health and metrics endpoints, excluded from access logging. A probe
#: every few seconds would otherwise be most of the log volume and would
#: push real traffic out of any retention window.
_QUIET_PATHS = frozenset({"/health", "/health/live", "/health/ready", "/metrics", "/favicon.ico"})

#: Paths left out of the HTTP metrics. The scrape endpoint measures the
#: application, so measuring the scrape would make request volume a graph
#: of Prometheus' own polling; the probes are excluded for the same reason
#: they are excluded from the access log.
_METRICS_EXEMPT_PATHS = _QUIET_PATHS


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


class MetricsMiddleware(BaseHTTPMiddleware):
    """Count requests and time them, labelled by route template.

    The label has to be the template — ``/api/v1/alerts/{alert_id}`` —
    and not the resolved path, or every alert anybody opens becomes its
    own time series and the endpoint eventually costs more than the
    service it measures. Starlette puts the matched route in the scope,
    so the template is read from there after the handler returns; a
    request that matched nothing is labelled once, as ``<unmatched>``,
    which is also what a path scanner collapses into.

    The scrape endpoint itself is skipped. Counting a scrape makes the
    graph of request volume a graph of its own monitoring.
    """

    async def dispatch(self, request: Request, call_next: Handler) -> Response:
        if request.url.path in _METRICS_EXEMPT_PATHS:
            return await call_next(request)

        in_flight = active_metrics().http_in_flight
        in_flight.inc()
        began = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            # An unhandled exception still happened to a request, and a
            # 5xx that never reaches the counter is the one a dashboard
            # most needs. The exception handlers turn this into a
            # response; the metric records what the client will see.
            record_http_request(
                method=request.method,
                route=_route_template(request),
                status_code=500,
                duration=time.perf_counter() - began,
            )
            raise
        finally:
            in_flight.dec()

        record_http_request(
            method=request.method,
            route=_route_template(request),
            status_code=response.status_code,
            duration=time.perf_counter() - began,
        )
        return response


def _route_template(request: Request) -> str:
    """The matched route's full path pattern, or the unmatched sentinel.

    Starlette puts the matched route in the scope, but when routers are
    included under a prefix the route object carries only its own
    relative pattern (``/alerts/{alert_id}``), not the mounted one. A
    label of ``/alerts/{alert_id}`` would then collide with any other
    router that happens to declare the same tail, and no dashboard query
    could tell the two apart.

    The mounted prefix is recovered from the request path rather than
    from the router's internals: the route's pattern is by construction
    the tail of the path that matched it, so the leading segments of the
    concrete path that the pattern does not account for are the prefix.
    That holds whatever the framework names its private attributes. If
    the segment counts do not line up - a converter that swallows
    slashes would do it - the relative pattern is used unchanged, which
    is a less precise label but never a wrong one.
    """
    route = request.scope.get("route")
    pattern = getattr(route, "path", None)
    if not isinstance(pattern, str):
        return UNMATCHED_ROUTE

    concrete = request.scope.get("path")
    if not isinstance(concrete, str):
        return pattern

    pattern_depth = pattern.count("/")
    prefix_segments = concrete.split("/")[: -pattern_depth or None]
    if pattern_depth == 0 or len(prefix_segments) + pattern_depth != concrete.count("/") + 1:
        return pattern
    return "/".join(prefix_segments) + pattern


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
    # Inside the access log, outside correlation: a request counted here
    # has already been timed by the same clock the log line reports, and
    # the duration the histogram sees is the one the client experienced.
    app.add_middleware(MetricsMiddleware)
    app.add_middleware(CorrelationMiddleware)
