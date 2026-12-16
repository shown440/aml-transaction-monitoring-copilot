"""ORM user → API DTO.

One mapper, used by every endpoint that returns a user. The alternative —
each router building ``UserOut`` itself — is how a field gets added to the
schema and silently stays absent from one of the three places that
construct it.
"""

from __future__ import annotations

from src.auth.models import User
from src.auth.schemas import UserOut


def user_dto(user: User) -> UserOut:
    """Map a user row to its public representation.

    ``password_hash``, ``failed_login_count`` and ``locked_until`` are
    deliberately not carried across. ``is_locked`` is exposed instead of
    ``locked_until``: an administrator needs to know *that* an account is
    locked, and the exact expiry invites the UI to count down to it,
    which turns an internal throttle into a documented promise.
    """
    return UserOut(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        is_active=user.is_active,
        created_at=user.created_at,
        last_login_at=user.last_login_at,
        must_change_password=user.must_change_password,
        is_locked=user.is_locked,
    )
