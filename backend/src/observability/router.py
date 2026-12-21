"""The scrape endpoint.

Mounted at the root rather than under `/api/v1`, alongside the health
probes: a scraper is not an API client, and versioning a metrics path
would break every scrape configuration the day the API version changes.

Authentication, and why it is not the usual kind
------------------------------------------------
Every other route on this service authenticates a *person* through a JWT
and a database read. A scraper has no session, no role and no audit
identity, so forcing it through that machinery would mean issuing it a
user account — a privileged one, since it runs unattended — which is a
worse outcome than the problem it solves.

Instead the endpoint takes a static bearer token, compared in constant
time, exactly as Prometheus' own `bearer_token` scrape option expects.
When no token is configured the endpoint is open, which is right for a
container network nobody outside can reach and wrong for an exposed
port — the setting's comment in `config.py` says so, and the response
below carries no customer data either way: it is counts, ages and
fingerprints, never names, amounts or identifiers.
"""

from __future__ import annotations

import hmac

from fastapi import APIRouter, Request, Response, status

from src.observability.constants import CONTENT_TYPE_LATEST

router = APIRouter(tags=["meta"])


@router.get(
    "/metrics",
    summary="Prometheus exposition — counters, histograms and state gauges",
    # Excluded from the OpenAPI document: it is not part of the API
    # contract, its payload is not JSON, and a client generator would
    # produce a method nobody should call.
    include_in_schema=False,
)
async def metrics(request: Request) -> Response:
    """The current metric values in the text exposition format."""
    settings = request.app.state.settings
    if not settings.metrics_enabled:
        # 404 rather than 403: a disabled endpoint should look absent, so
        # a misconfigured scraper reports "no such endpoint" rather than
        # "forbidden", which reads as a credential problem and sends
        # somebody looking for the wrong fix.
        return Response(status_code=status.HTTP_404_NOT_FOUND)

    expected = settings.metrics_token
    if expected and not _authorised(request.headers.get("authorization", ""), expected):
        return Response(status_code=status.HTTP_401_UNAUTHORIZED)

    service = request.app.state.metrics_service
    payload = await service.render()
    return Response(content=payload, media_type=CONTENT_TYPE_LATEST)


def _authorised(header: str, expected: str) -> bool:
    """Constant-time comparison of a `Bearer <token>` header.

    `hmac.compare_digest` rather than `==`, for the same reason the auth
    module uses it: a short-circuiting comparison leaks the length of the
    matching prefix to anybody who can time the response, and this token
    is long-lived and shared.
    """
    scheme, _, presented = header.partition(" ")
    if scheme.lower() != "bearer":
        return False
    return hmac.compare_digest(presented.strip(), expected)
