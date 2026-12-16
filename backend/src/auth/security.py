"""Password hashing and JWT minting/verification. No I/O, no database.

Choices worth defending in review
---------------------------------
**Argon2id, not bcrypt.** Winner of the Password Hashing Competition and
the OWASP first choice. It is memory-hard, so a GPU farm gains far less
over a CPU than it does against bcrypt. Cost parameters are configuration
because the correct value is whatever the production hardware can absorb.

**Short access token, rotating refresh token.** The access JWT is
stateless and lives ~15 minutes, so authorising a request needs no
database round trip. Sessions last via a refresh token that is *rotated
on every use* — presenting an already-used refresh token is the signature
of a stolen one, and that reuse is detectable because each token carries
its own ``jti``.

**A ``jti`` on every token.** Stateless JWTs cannot be un-issued. The
``jti`` gives logout and compromise response a handle: the id goes into a
short-lived Redis denylist, and the denylist only needs to outlive the
token's own TTL.

**Role travels in the token, but the API re-checks it.** The claim is a
fast path; the authority is the database row. A user demoted mid-session
must not keep their old powers until the token expires, so sensitive
endpoints reload the user.
"""

from __future__ import annotations

import hmac
import secrets
from typing import Final, Literal

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from argon2.low_level import Type as Argon2Type

from src.config import Settings
from src.exceptions import AuthenticationError

TokenKind = Literal["access", "refresh"]

_MIN_PASSWORD_LENGTH: Final[int] = 12
_ALGORITHM_LEEWAY_SECONDS: Final[int] = 10


# ── Password hashing ──────────────────────────────────────────────────


def _hasher(settings: Settings) -> PasswordHasher:
    return PasswordHasher(
        time_cost=settings.argon2_time_cost,
        memory_cost=settings.argon2_memory_cost_kib,
        parallelism=settings.argon2_parallelism,
        type=Argon2Type.ID,
    )


def hash_password(password: str, settings: Settings) -> str:
    """Return an Argon2id PHC string — salt and parameters included.

    Because the parameters are embedded in the hash, raising the cost
    later does not invalidate existing passwords:
    :func:`needs_rehash` reports which ones to upgrade on next login.
    """
    validate_password_strength(password)
    return _hasher(settings).hash(password)


def verify_password(password: str, password_hash: str, settings: Settings) -> bool:
    """Constant-time verification. ``False`` on any mismatch or bad hash.

    A corrupt or legacy hash is treated as a failed login rather than an
    exception, so one damaged row cannot take down authentication.
    """
    try:
        return _hasher(settings).verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str, settings: Settings) -> bool:
    """``True`` when a stored hash predates the current cost parameters."""
    try:
        return _hasher(settings).check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


def validate_password_strength(password: str) -> None:
    """Reject weak passwords at the point of setting them.

    Length does more for entropy than character-class rules, so the floor
    is 12 characters; the class requirements are kept only because most
    banking password policies mandate them.

    :raises AuthenticationError: with a message safe to show the user.
    """
    problems: list[str] = []
    if len(password) < _MIN_PASSWORD_LENGTH:
        problems.append(f"at least {_MIN_PASSWORD_LENGTH} characters")
    if not any(c.islower() for c in password):
        problems.append("a lower-case letter")
    if not any(c.isupper() for c in password):
        problems.append("an upper-case letter")
    if not any(c.isdigit() for c in password):
        problems.append("a digit")
    if password.isalnum():
        problems.append("a symbol")
    if problems:
        raise AuthenticationError(
            "Password must contain " + ", ".join(problems) + ".",
            code="weak_password",
        )


def generate_temporary_password(length: int = 16) -> str:
    """A random password that satisfies :func:`validate_password_strength`.

    Generated rather than chosen so that nobody picks it. An administrator
    who types a colleague's first password knows a credential for someone
    else's audit identity; an administrator who reads a generated one still
    does, but only until first login, because the account is flagged
    ``must_change_password`` and can do nothing else until it is changed.

    Built by construction, not by rejection sampling: one character is
    drawn from each required class and the remainder from the full
    alphabet, then the whole thing is shuffled. A generate-and-retry loop
    would pass its own test *on average* and still, rarely, hand back
    something the validator rejects — a failure that would surface as a
    500 on a colleague's first day rather than in a test.

    ``secrets`` throughout: this value guards an account, so the generator
    must be cryptographic.
    """
    if length < _MIN_PASSWORD_LENGTH:
        raise ValueError(
            f"A temporary password must be at least {_MIN_PASSWORD_LENGTH} characters."
        )

    lower = "abcdefghijkmnopqrstuvwxyz"  # no 'l'
    upper = "ABCDEFGHJKLMNPQRSTUVWXYZ"  # no 'I', no 'O'
    digits = "23456789"  # no '0', no '1'
    symbols = "!@#$%^&*?-_+="
    # Visually ambiguous characters are omitted on purpose. This password
    # is read off a screen and typed by hand at least once, and an 'l'
    # mistaken for a '1' becomes a support call that looks like a bug.

    alphabet = lower + upper + digits + symbols
    chars = [
        secrets.choice(lower),
        secrets.choice(upper),
        secrets.choice(digits),
        secrets.choice(symbols),
    ]
    chars += [secrets.choice(alphabet) for _ in range(length - len(chars))]
    secrets.SystemRandom().shuffle(chars)
    password = "".join(chars)

    # Belt and braces: the generator and the validator must agree, and a
    # future edit to either one must fail loudly here rather than quietly
    # issue a password that cannot be used.
    validate_password_strength(password)
    return password


def constant_time_equals(left: str, right: str) -> bool:
    """Timing-safe string comparison for tokens and opaque keys."""
    return hmac.compare_digest(left.encode(), right.encode())


def generate_opaque_token(byte_length: int = 48) -> str:
    """URL-safe random token for one-time links. Not a JWT, carries no claims."""
    return secrets.token_urlsafe(byte_length)
