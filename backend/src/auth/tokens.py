"""JWT minting and verification. No I/O, no database.

Split from password hashing on purpose: the skill keeps token handling
(``tokens.py``) apart from credential storage (``security.py``), and they
genuinely change for different reasons — a token format follows the
identity provider, a hash cost follows the hardware.

Choices worth defending in review
---------------------------------
**Short access token, rotating refresh token.** The access JWT is
stateless and lives ~15 minutes, so authorising a request needs no
database round trip. Sessions last via a refresh token that is *rotated
on every use* — presenting an already-used refresh token is the signature
of a stolen one, and that reuse is detectable because each token carries
its own ``jti``.

**A ``jti`` on every token.** Stateless JWTs cannot be un-issued. The
``jti`` gives logout and compromise response a handle: the id goes into a
short-lived denylist, which only needs to outlive the token's own TTL.

**Role travels in the token, but the API re-checks it.** The claim is a
fast path; the authority is the database row. A user demoted mid-session
must not keep their old powers until the token expires.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Final, Literal

import jwt

from src.auth.constants import UserRole
from src.common.clock import utc_now
from src.config import Settings
from src.exceptions import AuthenticationError

TokenKind = Literal["access", "refresh"]

_ALGORITHM_LEEWAY_SECONDS: Final[int] = 10


@dataclass(frozen=True, slots=True)
class TokenClaims:
    """Validated claims lifted out of a JWT.

    Frozen: once a token is verified its claims are a fact about that
    request and nothing downstream should be able to edit them.
    """

    subject: str
    role: UserRole
    kind: TokenKind
    jti: str
    issued_at: datetime
    expires_at: datetime
    session_id: str
    #: The user's ``password_changed_at`` at the moment this token was
    #: minted, to microsecond precision. ``None`` on a token issued before
    #: this claim existed, and on an account whose password has never been
    #: rotated. See ``token_predates_password`` for why ``iat`` alone
    #: cannot do this job.
    password_epoch: datetime | None = None


@dataclass(frozen=True, slots=True)
class IssuedToken:
    token: str
    jti: str
    expires_at: datetime


def _mint(
    *,
    subject: str,
    role: UserRole,
    kind: TokenKind,
    session_id: str,
    ttl: timedelta,
    settings: Settings,
    password_epoch: datetime | None = None,
) -> IssuedToken:
    now = utc_now()
    expires_at = now + ttl
    jti = str(uuid.uuid4())
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role.value,
        "kind": kind,
        "sid": session_id,
        "jti": jti,
        "iat": int(now.timestamp()),
        "nbf": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
    }
    # Carried with sub-second precision, unlike ``iat``, which RFC 7519
    # defines as whole seconds. A rotation is detected by comparing this
    # against the stored value exactly, so a token minted microseconds
    # before a password change is refused and one minted microseconds
    # after is not — a distinction ``iat`` cannot express.
    if password_epoch is not None:
        payload["pwd"] = password_epoch.timestamp()
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return IssuedToken(token=token, jti=jti, expires_at=expires_at)


def issue_access_token(
    *,
    subject: str,
    role: UserRole,
    session_id: str,
    settings: Settings,
    password_epoch: datetime | None = None,
) -> IssuedToken:
    """Short-lived bearer token. Authorises requests with no DB lookup."""
    return _mint(
        subject=subject,
        role=role,
        kind="access",
        session_id=session_id,
        ttl=timedelta(minutes=settings.access_token_ttl_minutes),
        settings=settings,
        password_epoch=password_epoch,
    )


def issue_refresh_token(
    *,
    subject: str,
    role: UserRole,
    session_id: str,
    settings: Settings,
    password_epoch: datetime | None = None,
) -> IssuedToken:
    """Long-lived token, delivered as an httpOnly cookie.

    Kept out of JavaScript's reach so an XSS bug cannot lift a durable
    credential — the worst it can reach is a 15-minute access token.
    """
    return _mint(
        subject=subject,
        role=role,
        kind="refresh",
        session_id=session_id,
        ttl=timedelta(days=settings.refresh_token_ttl_days),
        settings=settings,
        password_epoch=password_epoch,
    )


def decode_token(token: str, *, expect: TokenKind, settings: Settings) -> TokenClaims:
    """Verify signature, lifetime, issuer, audience and token kind.

    ``expect`` is not ceremony. Without it, a refresh token — which lives
    for days — would be accepted as a bearer token on every endpoint, and
    the short access lifetime would buy nothing. Token confusion is a real
    class of JWT bug, so the kind is checked explicitly.

    :raises AuthenticationError: on any verification failure.
    """
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            audience=settings.jwt_audience,
            issuer=settings.jwt_issuer,
            leeway=_ALGORITHM_LEEWAY_SECONDS,
            options={"require": ["exp", "iat", "sub", "jti", "aud", "iss"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Session expired.", code="token_expired") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthenticationError("Invalid token.", code="token_invalid") from exc

    if payload.get("kind") != expect:
        raise AuthenticationError(f"Expected a {expect} token.", code="token_wrong_kind")
    try:
        role = UserRole(payload["role"])
    except (KeyError, ValueError) as exc:
        raise AuthenticationError("Token carries an unknown role.", code="token_invalid") from exc

    return TokenClaims(
        subject=str(payload["sub"]),
        role=role,
        kind=expect,
        jti=str(payload["jti"]),
        issued_at=datetime.fromtimestamp(payload["iat"], tz=utc_now().tzinfo),
        password_epoch=(
            datetime.fromtimestamp(payload["pwd"], tz=utc_now().tzinfo)
            if payload.get("pwd") is not None
            else None
        ),
        expires_at=datetime.fromtimestamp(payload["exp"], tz=utc_now().tzinfo),
        session_id=str(payload.get("sid", "")),
    )


def new_session_id() -> str:
    """Correlates an access/refresh pair so a whole session can be revoked."""
    return str(uuid.uuid4())
