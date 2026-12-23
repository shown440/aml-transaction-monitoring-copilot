"""Authentication and authorisation dependencies.

Authorisation is a dependency, not a line of code in a handler.
``require_role`` produces a dependency any route can declare, so a new
endpoint cannot *forget* its guard — the signature either has one, or the
route is obviously public.
"""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from datetime import datetime
from typing import Annotated, Any

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from src.audit.checkpoint_service import AuditCheckpointService
from src.audit.service import AuditService
from src.auth.constants import UserRole
from src.auth.models import User
from src.auth.repository import UserRepository
from src.auth.service import AuthService
from src.auth.tokens import decode_token
from src.common.cache import LoginSourceThrottle, LoginThrottle, TokenDenylist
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


def audit_checkpoint_service(session: SessionDep, settings: SettingsDep) -> AuditCheckpointService:
    """The checkpoint service, built per request.

    Separate from ``audit_service`` because it needs settings and reads a
    key file, and because the audit service is a dependency of nearly
    every router — a key load on that path would be a file read per
    request for a feature almost none of them use.
    """
    return AuditCheckpointService(session, settings)


AuditCheckpointDep = Annotated[AuditCheckpointService, Depends(audit_checkpoint_service)]


def auth_service(
    request: Request, session: SessionDep, settings: SettingsDep, audit: AuditDep
) -> AuthService:
    redis = request.app.state.redis
    return AuthService(
        session=session,
        settings=settings,
        throttle=LoginThrottle(redis, settings),
        source_throttle=LoginSourceThrottle(redis, settings),
        denylist=TokenDenylist(redis),
        audit=audit,
    )


AuthDep = Annotated[AuthService, Depends(auth_service)]


def token_predates_password(
    issued_at: datetime,
    password_changed_at: datetime | None,
    token_password_epoch: datetime | None = None,
) -> bool:
    """Was this token minted before the current password was set?

    This is the rule that ends every session a rotated password could have
    opened, and it is pulled out of :func:`current_user` so it can be
    asserted directly — it is short, and its one subtlety only shows up
    under a stopwatch.

    **The precise test** compares the password epoch the token carries
    against the stored one. They are equal for a token minted under the
    current password and different for one minted under any earlier
    password, to microsecond precision, so rotation is detected exactly.

    **The fallback** is for a token issued before that claim existed —
    during a deploy, a live session's token has no ``pwd`` and refusing it
    would sign everybody out. It compares ``iat`` instead, at whole-second
    granularity, and the granularity is deliberate: a JWT's ``iat`` is an
    integer number of seconds (RFC 7519), so a token minted at 12:00:00.4
    carries 12:00:00 while ``password_changed_at`` keeps microseconds.
    Comparing those directly makes a token issued in the *same second* as
    a password change look older than the change, which refuses the
    session that change just created — a successful login followed by
    nothing but 401s, which is exactly how the defect presented. Flooring
    the stored instant keeps earlier seconds refused and bounds the
    leniency at the one second ``iat`` cannot express. New tokens never
    take this path.
    """
    if password_changed_at is None:
        return False
    if token_password_epoch is not None:
        return token_password_epoch != password_changed_at
    return issued_at < password_changed_at.replace(microsecond=0)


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
    #
    # The comparison is made at whole-second granularity, and that detail
    # is load-bearing. A JWT's ``iat`` is an integer number of seconds
    # (RFC 7519), so a token minted at 12:00:00.400 carries 12:00:00 —
    # while ``password_changed_at`` keeps microseconds. Comparing them
    # directly makes a token issued in the *same second* as the password
    # change look older than it, so an account created or reset and then
    # signed into within that second is handed a token the very next
    # request refuses. Logging in and immediately getting 401s is how that
    # looked from the outside.
    #
    # Truncating the stored instant rather than the claim is the safe
    # direction: a token minted in an earlier second is still refused, and
    # the leniency is bounded by the one second the claim cannot resolve.
    if token_predates_password(claims.issued_at, user.password_changed_at, claims.password_epoch):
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
