"""User persistence.

Email lookups go through ``lower(email)`` to match the functional unique
index. Without that, a login as ``Analyst@bank.com`` misses the row stored
as ``analyst@bank.com`` and the user is told their password is wrong.
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.constants import UserRole
from src.auth.models import User
from src.common.clock import utc_now


class UserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def by_email(self, email: str) -> User | None:
        return (
            await self._session.execute(
                select(User).where(func.lower(User.email) == email.strip().lower())
            )
        ).scalar_one_or_none()

    async def by_id(self, user_id: str) -> User | None:
        return (
            await self._session.execute(select(User).where(User.id == user_id))
        ).scalar_one_or_none()

    async def create(
        self,
        *,
        email: str,
        full_name: str,
        password_hash: str,
        role: UserRole,
    ) -> User:
        user = User(
            email=email.strip().lower(),
            full_name=full_name.strip(),
            password_hash=password_hash,
            role=role,
            is_active=True,
            password_changed_at=utc_now(),
        )
        self._session.add(user)
        await self._session.flush()
        return user

    async def list_all(self, *, include_inactive: bool = False) -> list[User]:
        statement = select(User).order_by(User.role.desc(), User.email)
        if not include_inactive:
            statement = statement.where(User.is_active.is_(True))
        return list(await self._session.scalars(statement))

    async def record_login_success(self, user: User) -> None:
        """Stamp the login and clear the failure counter."""
        user.last_login_at = utc_now()
        user.failed_login_count = 0
        user.locked_until = None
        await self._session.flush()

    async def record_login_failure(
        self, user: User, *, max_attempts: int, lockout_minutes: int
    ) -> None:
        """Increment failures and lock the account at the threshold.

        Persisted as well as cached in Redis so a lockout survives a cache
        flush — otherwise ``FLUSHDB`` is a brute-force reset button.
        """
        from datetime import timedelta

        user.failed_login_count += 1
        if user.failed_login_count >= max_attempts:
            user.locked_until = utc_now() + timedelta(minutes=lockout_minutes)
        await self._session.flush()

    async def set_active(self, user: User, *, is_active: bool) -> User:
        """Deactivate or reactivate. Never deletes — see the model docstring."""
        user.is_active = is_active
        await self._session.flush()
        return user

    async def count_by_role(self) -> dict[str, int]:
        rows = await self._session.execute(
            select(User.role, func.count()).where(User.is_active.is_(True)).group_by(User.role)
        )
        return {role.value: int(count) for role, count in rows}

    async def set_role(self, user: User, *, role: UserRole) -> User:
        """Change a user's role. The caller checks authority, not this."""
        user.role = role
        await self._session.flush()
        return user

    async def set_password(self, user: User, *, password_hash: str, must_change: bool) -> User:
        """Replace the password hash and stamp the rotation time.

        ``password_changed_at`` is not bookkeeping: tokens issued before it
        are refused (see :func:`src.auth.dependencies.current_user`), so
        writing it here is what makes a password change end every session
        the old password could have opened. Setting the hash without the
        timestamp would leave an attacker's existing session alive through
        the very reset meant to evict them.
        """
        user.password_hash = password_hash
        user.password_changed_at = utc_now()
        user.must_change_password = must_change
        # A reset is also the answer to "I am locked out", so clear the
        # lockout in the same write rather than making it a second call
        # an operator can forget.
        user.failed_login_count = 0
        user.locked_until = None
        await self._session.flush()
        return user

    async def clear_lockout(self, user: User) -> User:
        """Release a lockout without touching the password."""
        user.failed_login_count = 0
        user.locked_until = None
        await self._session.flush()
        return user

    async def count_active_admins(self) -> int:
        """Active admins, for the last-admin guard.

        Counted live rather than cached. The guard it feeds is the only
        thing standing between a routine deactivation and a system nobody
        can administer, so a stale count is worse than no count.
        """
        return int(
            await self._session.scalar(
                select(func.count())
                .select_from(User)
                .where(User.role == UserRole.ADMIN, User.is_active.is_(True))
            )
            or 0
        )

    async def page(
        self,
        *,
        limit: int,
        offset: int,
        role: UserRole | None = None,
        is_active: bool | None = None,
        query: str | None = None,
    ) -> tuple[list[User], int]:
        """One page of users, plus the total matching the same filters.

        The count uses the identical predicate list, built once below. Two
        hand-written WHERE clauses drift, and the symptom is a pager that
        promises a page which does not exist.
        """
        filters = []
        if role is not None:
            filters.append(User.role == role)
        if is_active is not None:
            filters.append(User.is_active.is_(is_active))
        if query:
            like = f"%{query.strip().lower()}%"
            filters.append(
                func.lower(User.email).like(like) | func.lower(User.full_name).like(like)
            )

        total = int(
            await self._session.scalar(select(func.count()).select_from(User).where(*filters)) or 0
        )
        rows = list(
            await self._session.scalars(
                select(User)
                .where(*filters)
                # Most privileged first, then stable by email: a pager
                # without a total order can show one row on two pages.
                .order_by(User.role.desc(), User.email)
                .limit(limit)
                .offset(offset)
            )
        )
        return rows, total
