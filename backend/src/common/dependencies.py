"""Application-wide FastAPI dependencies.

Shared resources — the connection pools, the HTTP client, the LLM
provider — are built **once** in the lifespan and held on ``app.state``.
Constructing them per request would add a TLS handshake and a pool setup
to every call.

Domain-specific dependencies live in that domain's own
``dependencies.py``: the current principal and role guards in
``src.auth``, service accessors in ``src.screening``, ``src.alerts`` and
``src.audit``.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Coroutine
from typing import Annotated, Any

from fastapi import Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from src.common.cache import IdempotencyStore, RateLimiter
from src.config import Settings, get_settings
from src.constants import (
    IDEMPOTENCY_KEY_HEADER,
    RATE_LIMIT_LIMIT_HEADER,
    RATE_LIMIT_REMAINING_HEADER,
    RATE_LIMIT_RESET_HEADER,
)
from src.database import session_scope
from src.exceptions import RateLimitExceededError

# ── Resources ─────────────────────────────────────────────────────────


def settings_dep() -> Settings:
    return get_settings()


SettingsDep = Annotated[Settings, Depends(settings_dep)]


async def db_session(request: Request) -> AsyncIterator[AsyncSession]:
    """Request-scoped session: one request, one transaction."""
    async for session in session_scope(request.app.state.session_factory):
        yield session


SessionDep = Annotated[AsyncSession, Depends(db_session)]


def idempotency_store(request: Request, settings: SettingsDep) -> IdempotencyStore:
    return IdempotencyStore(request.app.state.redis, settings)


IdempotencyDep = Annotated[IdempotencyStore, Depends(idempotency_store)]


def idempotency_key(request: Request) -> str | None:
    return request.headers.get(IDEMPOTENCY_KEY_HEADER) or None


IdempotencyKeyDep = Annotated[str | None, Depends(idempotency_key)]


# ── Rate limiting ─────────────────────────────────────────────────────


def rate_limit(bucket: str, limit_attr: str) -> Callable[..., Coroutine[Any, Any, None]]:
    """Dependency factory applying a per-subject rate limit.

    Keyed on the authenticated principal, not the IP: analysts share an
    office NAT, and an IP-keyed limit would let one person's bulk
    screening throttle the whole team.

    The principal is read from ``request.state.actor`` rather than taken
    as a dependency. Declaring ``CurrentUser`` here would make
    ``common`` import ``auth``, and ``auth`` already imports ``common`` —
    a cycle. By the time a guarded route runs, the auth dependency has
    already put the resolved user on request state, so there is nothing
    to re-resolve. Falling back to the client address keeps an unguarded
    route limited rather than unlimited.
    """

    async def guard(
        request: Request,
        # Must be annotated ``Response``, not ``Any``. FastAPI decides what
        # a parameter *is* from its annotation: ``Response`` means "hand me
        # the outgoing response object", while ``Any`` is an ordinary data
        # parameter, so FastAPI required a request field literally named
        # "response" and rejected every call with 422 before this function
        # ever ran. That failed the two routes this guard protects — drafting
        # a narrative and running a screen — while the guard's own logic was
        # perfectly correct.
        response: Response,
        settings: SettingsDep,
    ) -> None:
        if not settings.rate_limit_enabled:
            return

        actor = getattr(request.state, "actor", None)
        subject = getattr(actor, "id", None) or (
            request.client.host if request.client else "anonymous"
        )

        limit = int(getattr(settings, limit_attr))
        limiter = RateLimiter(request.app.state.redis)
        allowed, remaining, reset_in = await limiter.check(
            subject=str(subject), bucket=bucket, limit=limit
        )
        # Advertise the budget so a client can pace itself rather than
        # discovering the limit by being rejected.
        response.headers[RATE_LIMIT_LIMIT_HEADER] = str(limit)
        response.headers[RATE_LIMIT_REMAINING_HEADER] = str(remaining)
        response.headers[RATE_LIMIT_RESET_HEADER] = str(reset_in)
        if not allowed:
            raise RateLimitExceededError(reset_in)

    return guard
