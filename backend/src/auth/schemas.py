"""Authentication API schemas."""

from __future__ import annotations

from pydantic import Field

from src.auth.constants import UserRole
from src.common.schemas.base import Schema, UtcDatetime


class LoginIn(Schema):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=256)


class UserOut(Schema):
    user_id: str
    email: str
    full_name: str
    role: UserRole
    is_active: bool
    created_at: UtcDatetime
    last_login_at: UtcDatetime | None = None
    #: True while a credential somebody else has seen is still in force.
    #: Exposed so the UI can route straight to the change-password screen
    #: instead of letting the user discover it by being refused everywhere.
    must_change_password: bool = False
    #: Surfaced so an administrator can see a lockout without inferring it
    #: from a failed login count.
    is_locked: bool = False


class TokenOut(Schema):
    """The refresh token is deliberately absent.

    It is set as an httpOnly cookie instead, so JavaScript cannot read it.
    An XSS bug then reaches at most a 15-minute access token rather than a
    week-long session.
    """

    access_token: str
    token_type: str = "Bearer"
    expires_in_seconds: int
    user: UserOut


# ── Self-service ──────────────────────────────────────────────────────


class ChangePasswordIn(Schema):
    """Changing your own password.

    The current password is required even though the caller is already
    authenticated. An unattended desk or a stolen access token should not
    be enough to take over an account permanently, and re-entering the
    password is what distinguishes "this session" from "this person".

    A user holding a temporary password has one they can quote, so the
    same endpoint serves both the ordinary change and the forced one —
    one code path, hence one set of rules to get right.
    """

    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


# ── Administration ────────────────────────────────────────────────────


class UserCreateIn(Schema):
    """No password field, deliberately.

    The server generates it, so an administrator never chooses a
    colleague's credential. See
    :func:`src.auth.security.generate_temporary_password`.
    """

    email: str = Field(min_length=3, max_length=255)
    full_name: str = Field(min_length=1, max_length=200)
    role: UserRole = UserRole.ANALYST


class UserUpdateIn(Schema):
    """Both fields optional; at least one is required by the service.

    Role is separated from the password endpoints on purpose: granting
    privilege and restoring access are different acts with different
    audit meanings, and merging them produces one log entry where a
    reviewer needs two.
    """

    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    role: UserRole | None = None


class TemporaryPasswordOut(Schema):
    """A generated password, returned exactly once.

    It is never stored in plaintext and cannot be retrieved again — only
    its Argon2id hash is kept. A lost one is replaced by another reset,
    which is cheap; a retrievable one would mean a readable password
    store, which is not.
    """

    user: UserOut
    temporary_password: str
    #: Stated in the payload rather than left to documentation, because
    #: the caller is the one who has to pass the warning on.
    note: str = (
        "Shown once. Share it over a channel you trust. "
        "The user must change it at next sign-in before they can do anything else."
    )


class UserPageOut(Schema):
    users: list[UserOut]
    total: int
    limit: int
    offset: int
