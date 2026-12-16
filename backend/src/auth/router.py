"""Authentication endpoints.

The refresh token is delivered as an httpOnly cookie and never in a JSON
body. JavaScript cannot read it, so an XSS bug reaches at most a
15-minute access token rather than a week-long session. The cookie is also
``SameSite`` and scoped to the refresh path, so it is not attached to
ordinary API calls and has a smaller exposure surface than a header would.
"""

from __future__ import annotations

from fastapi import APIRouter, Request, Response, status

from src.auth.admin_service import change_own_password
from src.auth.dependencies import AuditDep, AuthDep, CurrentUser
from src.auth.mappers import user_dto
from src.auth.schemas import ChangePasswordIn, LoginIn, TokenOut, UserOut
from src.auth.service import AuthResult
from src.common.dependencies import SessionDep, SettingsDep
from src.config import Settings
from src.constants import REFRESH_COOKIE_NAME
from src.exceptions import AuthenticationError

router = APIRouter(prefix="/auth", tags=["authentication"])

#: Path the refresh cookie is scoped to, so it is not sent on every request.
_REFRESH_PATH = "/api/v1/auth"


@router.post(
    "/login",
    response_model=TokenOut,
    summary="Exchange credentials for an access token",
    responses={
        401: {"description": "Invalid credentials, or an inactive account"},
        429: {"description": "Too many failed attempts; the account is throttled"},
    },
)
async def login(
    payload: LoginIn,
    request: Request,
    response: Response,
    auth: AuthDep,
    settings: SettingsDep,
) -> TokenOut:
    """Authenticate and start a session."""
    result = await auth.login(
        email=payload.email,
        password=payload.password,
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    _set_refresh_cookie(response, result, settings)
    return _token_response(result, settings)


@router.post(
    "/refresh",
    response_model=TokenOut,
    summary="Rotate the token pair",
    responses={401: {"description": "Token invalid, expired, reused, or session revoked"}},
)
async def refresh(
    request: Request,
    response: Response,
    auth: AuthDep,
    settings: SettingsDep,
) -> TokenOut:
    """Issue a new token pair and invalidate the one presented.

    Rotation on every use is what makes a stolen refresh token detectable:
    the second use of a given token can only come from a second copy, and
    that burns the whole session.
    """
    token = request.cookies.get(REFRESH_COOKIE_NAME)
    if not token:
        raise AuthenticationError("No refresh token present.", code="token_missing")

    result = await auth.refresh(
        refresh_token=token,
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    _set_refresh_cookie(response, result, settings)
    return _token_response(result, settings)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke the current session",
)
async def logout(
    request: Request,
    response: Response,
    user: CurrentUser,
    auth: AuthDep,
    settings: SettingsDep,
) -> None:
    """End the session and clear the cookie.

    Succeeds even if the cookie is missing or unparseable: a user clicking
    "sign out" must always end up signed out.
    """
    await auth.logout(
        refresh_token=request.cookies.get(REFRESH_COOKIE_NAME),
        actor=user,
        ip_address=_client_ip(request),
    )
    response.delete_cookie(
        REFRESH_COOKIE_NAME,
        path=_REFRESH_PATH,
        domain=settings.cookie_domain or None,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
    )


@router.post(
    "/change-password",
    response_model=UserOut,
    status_code=status.HTTP_200_OK,
    summary="Change your own password",
)
async def change_password(
    payload: ChangePasswordIn,
    user: CurrentUser,
    session: SessionDep,
    settings: SettingsDep,
    audit: AuditDep,
) -> UserOut:
    """Rotate your own credential.

    Depends on ``CurrentUser``, **not** on the role dependencies: a user
    holding a temporary password is refused everywhere else, and this is
    the endpoint they need in order to stop holding one. Guarding it the
    usual way would lock the account out of the only route that unlocks it.

    Every other session ends. ``password_changed_at`` moves to now, and
    access tokens issued before that instant are refused — so if the
    reason for changing the password was that somebody else had it, this
    call evicts them. The caller's own token is minted before the change
    too, so the caller is signed out as well; that is the correct, if
    mildly annoying, consequence of making this honest.
    """
    updated = await change_own_password(
        user=user,
        current_password=payload.current_password,
        new_password=payload.new_password,
        session=session,
        settings=settings,
        audit=audit,
    )
    return user_dto(updated)


@router.get("/me", response_model=UserOut, summary="The authenticated user")
async def me(user: CurrentUser) -> UserOut:
    """Who am I, and what may I do?

    The frontend calls this on load to decide which navigation and actions
    to render. Those decisions are presentation only — every endpoint
    enforces its own role requirement server-side.
    """
    return user_dto(user)


# ── Helpers ───────────────────────────────────────────────────────────


def _set_refresh_cookie(response: Response, result: AuthResult, settings: Settings) -> None:
    response.set_cookie(
        REFRESH_COOKIE_NAME,
        result.refresh.token,
        max_age=settings.refresh_token_ttl_days * 86_400,
        path=_REFRESH_PATH,
        domain=settings.cookie_domain or None,
        # Unreadable by JavaScript — the whole point.
        httponly=True,
        # False in local development, where there is no TLS. The
        # production config validator refuses to boot with it off.
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
    )


def _token_response(result: AuthResult, settings: Settings) -> TokenOut:
    return TokenOut(
        access_token=result.access.token,
        expires_in_seconds=settings.access_token_ttl_minutes * 60,
        user=user_dto(result.user),
    )


def _client_ip(request: Request) -> str | None:
    """Caller IP, honouring one proxy hop.

    Only the first ``X-Forwarded-For`` entry is taken, and only because
    this service is expected to sit behind exactly one reverse proxy. The
    header is client-controlled, so the value is treated as a
    *correlation hint* in the audit log — never as an authorisation input.
    """
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()[:45] or None
    return request.client.host if request.client else None
