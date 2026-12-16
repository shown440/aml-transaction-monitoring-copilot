"""User administration.

Everything an ``admin`` may do to an account lives here, so the invariants
hold wherever they are called from rather than being re-checked per route.

Three invariants, and each exists because of a specific failure:

1. **The last active admin cannot be deactivated or demoted.** Otherwise a
   routine tidy-up leaves a system nobody can administer, recoverable only
   by hand-editing the database — the worst possible day for a financial
   application to have no privileged user.
2. **Nobody may change their own role, or deactivate themselves.** Not
   because self-promotion is possible (an admin is already the top of the
   ladder) but because self-demotion is: an admin who drops to analyst by
   mistake cannot undo it, and the result is case 1 by another route.
3. **A password set by anybody other than the owner is temporary.** It is
   returned once, the account is flagged ``must_change_password``, and
   that flag refuses every endpoint except reading your own profile,
   changing your password and logging out. The window where an
   administrator knows a working credential for somebody else's audit
   identity therefore closes at first sign-in.

Role changes are *not* maker-checked. The decision is deliberate: the
hash-chained audit log records actor, before and after, so a change is
attributable and detectable, which was judged proportionate here. Filing
to the regulator is a different matter and does carry maker-checker, in
the database rather than in service code.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from src.audit.constants import AuditAction
from src.audit.service import AuditService
from src.auth.constants import UserRole
from src.auth.models import User
from src.auth.repository import UserRepository
from src.auth.security import (
    generate_temporary_password,
    hash_password,
    validate_password_strength,
    verify_password,
)
from src.config import Settings
from src.exceptions import (
    AuthenticationError,
    ConflictError,
    NotFoundError,
    ValidationError,
)

#: Upper bound on one page of users. A list endpoint without a ceiling is
#: an invitation to ask for every row at once.
MAX_PAGE_SIZE: int = 200


@dataclass(frozen=True, slots=True)
class IssuedCredential:
    """A user plus the one-time password just minted for them."""

    user: User
    temporary_password: str


class UserAdminService:
    """Administrative operations on user accounts."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        settings: Settings,
        audit: AuditService,
    ) -> None:
        self._session = session
        self._settings = settings
        self._audit = audit
        self._users = UserRepository(session)

    # ── Reads ─────────────────────────────────────────────────────────

    async def page(
        self,
        *,
        limit: int,
        offset: int,
        role: UserRole | None = None,
        is_active: bool | None = None,
        query: str | None = None,
    ) -> tuple[list[User], int]:
        if limit < 1 or limit > MAX_PAGE_SIZE:
            raise ValidationError(
                f"limit must be between 1 and {MAX_PAGE_SIZE}.",
                details={"limit": limit, "max": MAX_PAGE_SIZE},
            )
        if offset < 0:
            raise ValidationError("offset cannot be negative.", details={"offset": offset})
        return await self._users.page(
            limit=limit, offset=offset, role=role, is_active=is_active, query=query
        )

    async def get(self, user_id: str) -> User:
        user = await self._users.by_id(user_id)
        if user is None:
            # Signature is (resource, identifier) — it builds the message
            # and the details dict itself, so no kwargs here.
            raise NotFoundError("User", user_id)
        return user

    # ── Creation ──────────────────────────────────────────────────────

    async def create(
        self,
        *,
        email: str,
        full_name: str,
        role: UserRole,
        actor: User,
    ) -> IssuedCredential:
        """Create an account and mint its first password.

        The email is checked case-insensitively before insert. The unique
        index would catch a duplicate anyway, but as an
        ``IntegrityError`` — a 500 where the caller deserves "that address
        already has an account".
        """
        normalised = email.strip().lower()
        if await self._users.by_email(normalised) is not None:
            raise ConflictError(
                "An account already exists for that email address.",
                details={"email": normalised},
            )

        temporary = generate_temporary_password()
        user = await self._users.create(
            email=normalised,
            full_name=full_name,
            password_hash=hash_password(temporary, self._settings),
            role=role,
        )
        # Created accounts always start with a credential their owner did
        # not choose, so the window is open from the first moment.
        user.must_change_password = True
        await self._session.flush()

        await self._record(
            AuditAction.USER_CREATED,
            actor=actor,
            subject=user,
            payload={"role": role.value, "email": normalised},
        )
        return IssuedCredential(user=user, temporary_password=temporary)

    # ── Mutation ──────────────────────────────────────────────────────

    async def update(
        self,
        *,
        user_id: str,
        full_name: str | None,
        role: UserRole | None,
        actor: User,
    ) -> User:
        if full_name is None and role is None:
            raise ValidationError("Provide full_name, role, or both.")

        user = await self.get(user_id)
        before = user.role

        if role is not None and role != before:
            if user.id == actor.id:
                raise ConflictError(
                    "You cannot change your own role. Ask another administrator.",
                    details={"user_id": user.id},
                )
            # Demoting the last admin is the same outage as deactivating
            # them, so it is refused in the same place.
            if before is UserRole.ADMIN and not role.at_least(UserRole.ADMIN):
                await self._guard_last_admin(user)
            await self._users.set_role(user, role=role)

        if full_name is not None:
            user.full_name = full_name.strip()
            await self._session.flush()

        await self._record(
            AuditAction.USER_UPDATED,
            actor=actor,
            subject=user,
            payload={
                "role_before": before.value,
                "role_after": user.role.value,
                "full_name_changed": full_name is not None,
            },
        )
        return user

    async def set_active(self, *, user_id: str, is_active: bool, actor: User) -> User:
        user = await self.get(user_id)

        if not is_active:
            if user.id == actor.id:
                raise ConflictError(
                    "You cannot deactivate your own account.",
                    details={"user_id": user.id},
                )
            if user.role is UserRole.ADMIN:
                await self._guard_last_admin(user)

        if user.is_active == is_active:
            # Idempotent, and said plainly: re-running a deactivation is a
            # normal thing for a script to do, and raising on it would
            # make retries unsafe.
            return user

        await self._users.set_active(user, is_active=is_active)
        await self._record(
            AuditAction.USER_DEACTIVATED if not is_active else AuditAction.USER_UPDATED,
            actor=actor,
            subject=user,
            payload={"is_active": is_active},
        )
        return user

    async def reset_password(self, *, user_id: str, actor: User) -> IssuedCredential:
        """Issue a new temporary password for a user who has lost theirs.

        Available for any account including another administrator's, and
        **not** for the caller's own: a self-reset would hand you a
        password you then have to change, which is what
        ``POST /auth/change-password`` already does properly.
        """
        user = await self.get(user_id)
        if user.id == actor.id:
            raise ConflictError(
                "Use change-password to rotate your own credential.",
                details={"action": "POST /api/v1/auth/change-password"},
            )

        temporary = generate_temporary_password()
        await self._users.set_password(
            user,
            password_hash=hash_password(temporary, self._settings),
            must_change=True,
        )
        await self._record(
            AuditAction.USER_UPDATED,
            actor=actor,
            subject=user,
            payload={"password_reset": True, "must_change_password": True},
        )
        return IssuedCredential(user=user, temporary_password=temporary)

    async def unlock(self, *, user_id: str, actor: User) -> User:
        """Clear a failed-login lockout without touching the password.

        Separate from a reset because the two answer different questions.
        A locked-out user who still knows their password needs the lock
        released, not a new credential they must then change — and a reset
        would hide the fact that somebody was brute-forcing the account.
        """
        user = await self.get(user_id)
        await self._users.clear_lockout(user)
        await self._record(
            AuditAction.USER_UPDATED,
            actor=actor,
            subject=user,
            payload={"lockout_cleared": True},
        )
        return user

    # ── Internals ─────────────────────────────────────────────────────

    async def _guard_last_admin(self, user: User) -> None:
        """Refuse anything that would remove the final active admin."""
        if not user.is_active:
            return
        if await self._users.count_active_admins() <= 1:
            raise ConflictError(
                "This is the last active administrator. Appoint another one first, "
                "or the system can no longer be administered.",
                details={"user_id": user.id, "active_admins": 1},
            )

    async def _record(
        self,
        action: AuditAction,
        *,
        actor: User,
        subject: User,
        payload: dict[str, object],
    ) -> None:
        """Append one entry naming the actor and the account acted upon.

        ``entity_id`` is the *subject* and the actor is recorded in its own
        fields, so "what happened to this account" and "what did this
        person do" are both answerable from the same chain.
        """
        await self._audit.record(
            action=action,
            entity_type="user",
            entity_id=subject.id,
            payload={"subject_email": subject.email, **payload},
            actor_id=actor.id,
            actor_email=actor.email,
            actor_role=actor.role.value,
        )


async def change_own_password(
    *,
    user: User,
    current_password: str,
    new_password: str,
    session: AsyncSession,
    settings: Settings,
    audit: AuditService,
) -> User:
    """Rotate the caller's own password.

    Not a method on the service above because it is not an administrative
    act — it is the one password operation a user performs on themselves,
    and it is available to every role.

    The current password is verified even though the caller already holds
    a valid token. A token proves "this session"; the password proves
    "this person", and only the second should be enough to change a
    credential permanently.
    """
    if not verify_password(current_password, user.password_hash, settings):
        # Same wording as a failed login, and deliberately vague: a
        # distinct message here would confirm account state to whoever is
        # holding a borrowed session.
        raise AuthenticationError("Current password is incorrect.", code="invalid_credentials")

    if new_password == current_password:
        raise ValidationError(
            "The new password must differ from the current one.",
            details={"field": "new_password"},
        )

    # Raises with a message naming what is missing.
    validate_password_strength(new_password)

    await UserRepository(session).set_password(
        user,
        password_hash=hash_password(new_password, settings),
        # The owner chose this one, so the window is closed.
        must_change=False,
    )
    await audit.record(
        action=AuditAction.USER_UPDATED,
        entity_type="user",
        entity_id=user.id,
        payload={"password_changed": True, "self_service": True},
        actor_id=user.id,
        actor_email=user.email,
        actor_role=user.role.value,
    )
    return user
