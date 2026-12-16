"""Authentication and authorisation dependencies.

Authorisation is a dependency, not a line of code in a handler.
``require_role`` produces a dependency any route can declare, so a new
endpoint cannot *forget* its guard — the signature either has one, or the
route is obviously public.
"""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Annotated, Any

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from src.audit.service import AuditService
from src.auth.constants import UserRole
from src.auth.models import User
from src.auth.repository import UserRepository
from src.auth.service import AuthService
from src.auth.tokens import decode_token
from src.common.cache import LoginThrottle, TokenDenylist
from src.common.dependencies import SessionDep, SettingsDep
from src.common.logging import actor_id_ctx
from src.exceptions import AuthenticationError, AuthorizationError

#: ``auto_error=False`` so a missing header raises our own
#: ``AuthenticationError`` and reaches the standard envelope, rather than
#: FastAPI emitting a bare 403 the frontend cannot interpret.
_bearer = HTTPBearer(auto_error=False, description="Access token from POST /auth/login")


def audit_service(session: SessionDep) -> AuditService:
    return AuditService(session)


AuditDep = Annotated[AuditService, Depends(audit_service)]


def auth_service(
    request: Request, session: SessionDep, settings: SettingsDep, audit: AuditDep
) -> AuthService:
    redis = request.app.state.redis
    return AuthService(
        session=session,
        settings=settings,
        throttle=LoginThrottle(redis, settings),
        denylist=TokenDenylist(redis),
        audit=audit,
    )


AuthDep = Annotated[AuthService, Depends(auth_service)]


async def current_user(
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    """Resolve the caller from the bearer token.

    The token's role claim is **not** trusted for authorisation. The user
    row is reloaded and its current role used, so a demotion or a
    deactivation takes effect immediately instead of waiting out the
    token's lifetime. That costs one indexed primary-key lookup per
    request — the right trade in a system where roles are the control.

    :raises AuthenticationError: missing, invalid, revoked or orphaned token.
    """
    if credentials is None or not credentials.credentials:
        raise AuthenticationError("Authentication required.", code="token_missing")

    claims = decode_token(credentials.credentials, expect="access", settings=settings)

    # A session revoked by logout, or burned by refresh-reuse detection,
    # must stop its unexpired access tokens too.
    denylist = TokenDenylist(request.app.state.redis)
    if await denylist.is_session_revoked(claims.session_id):
        raise AuthenticationError("Session is no longer valid.", code="session_revoked")

    user = await UserRepository(session).by_id(claims.subject)
    if user is None or not user.is_active or user.is_locked:
        raise AuthenticationError("Session is no longer valid.", code="user_inactive")

    # Password epoch. A token minted before the current password was set
    # belongs to the previous password, so changing or resetting a password
    # ends every session that password could have opened — including an
    # attacker's, which is the entire point of resetting it. The session
    # denylist cannot do this job: it is keyed by session id, and the whole
    # problem is that we do not know which sessions exist.
    if user.password_changed_at is not None and claims.issued_at < user.password_changed_at:
        raise AuthenticationError("Your password changed; sign in again.", code="password_rotated")

    # Bind for logging and auditing: every line from here answers "who".
    actor_id_ctx.set(user.id)
    request.state.actor = user
    return user


CurrentUser = Annotated[User, Depends(current_user)]


async def active_user(user: CurrentUser) -> User:
    """A caller holding a credential only they know.

    ``must_change_password`` means somebody else has seen this account's
    password — it was generated at creation, or set by an administrator
    during a reset. Such a session is deliberately admitted rather than
    refused, because the holder needs it to *set* a private password; it
    simply may not do anything else.

    The distinction matters for the audit trail. While the window is open,
    an action recorded under this user id cannot be attributed to this
    person, so maker-checker's guarantee of "two distinct user ids" no
    longer implies two people. Letting the session read alerts would be
    harmless; letting it approve a filing would not, and the cheap, safe
    rule is to allow neither.

    Every role dependency below is built on this, so a new endpoint is
    covered by writing it the usual way — the safe thing is the default
    rather than something each route has to remember.
    """
    if user.must_change_password:
        raise AuthorizationError(
            "A temporary password is in use. Set a new password before continuing.",
            code="password_change_required",
            details={"action": "POST /api/v1/auth/change-password"},
        )
    return user


ActiveUser = Annotated[User, Depends(active_user)]


def require_role(
    minimum: UserRole,
) -> Callable[[User], Coroutine[Any, Any, User]]:
    """Dependency factory enforcing a minimum role.

    Roles are ranked, so ``require_role(SUPERVISOR)`` admits supervisors,
    compliance officers and admins. Ranking rather than exact matching
    avoids the bug where adding a role silently locks the most privileged
    users out of an endpoint.

    The frontend's guards are presentation only. This is the enforcement.
    """

    async def guard(user: ActiveUser) -> User:
        if not user.role.at_least(minimum):
            raise AuthorizationError(
                f"This action requires the {minimum.value} role or above; "
                f"your role is {user.role.value}.",
                details={"required": minimum.value, "actual": user.role.value},
            )
        return user

    return guard


RequireAnalyst = Annotated[User, Depends(require_role(UserRole.ANALYST))]
RequireSupervisor = Annotated[User, Depends(require_role(UserRole.SUPERVISOR))]
RequireComplianceOfficer = Annotated[User, Depends(require_role(UserRole.COMPLIANCE_OFFICER))]
RequireAdmin = Annotated[User, Depends(require_role(UserRole.ADMIN))]
