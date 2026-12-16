"""User administration against a real database.

These tests exist because the interesting parts of user administration are
*invariants*, and an invariant asserted in a unit test with a mocked
repository only proves the mock agrees with itself. The last-admin guard
counts rows; the uniqueness check races a unique index; the
must-change-password gate spans a login and a second request. None of
that is meaningful without Postgres.

Skipped automatically when no database is reachable — see
``tests/integration/conftest.py``.
"""

from __future__ import annotations

import pytest

from src.audit.service import AuditService
from src.auth.admin_service import UserAdminService, change_own_password
from src.auth.constants import UserRole
from src.auth.repository import UserRepository
from src.auth.security import hash_password, verify_password
from src.exceptions import AuthenticationError, ConflictError, NotFoundError, ValidationError

# ``loop_scope="session"``: these tests share the session-scoped database
# fixture, and a function-scoped loop would close connections the next
# test still holds — which surfaces as a teardown error, not a failure.
pytestmark = [
    pytest.mark.integration,
    pytest.mark.asyncio(loop_scope="session"),
]


async def _service(session, db_settings) -> UserAdminService:
    return UserAdminService(session=session, settings=db_settings, audit=AuditService(session))


async def _make_user(
    session,
    db_settings,
    *,
    email: str,
    role: UserRole = UserRole.ANALYST,
    # Suppression justified: a literal fixture credential in a test file,
    # never a default anywhere reachable from production code.
    password: str = "Str0ng!Password",  # noqa: S107
):
    """Create a user directly, bypassing the admin flow.

    Used for the *actors* in these tests. Going through the service would
    leave them flagged ``must_change_password``, which is correct
    behaviour and would make every test assert the gate rather than the
    thing it is actually about.
    """
    return await UserRepository(session).create(
        email=email,
        full_name=email.split("@")[0].title(),
        password_hash=hash_password(password, db_settings),
        role=role,
    )


class TestCreation:
    async def test_create_issues_a_usable_one_time_password(self, session, db_settings):
        admin = await _make_user(session, db_settings, email="a1@bank.test", role=UserRole.ADMIN)
        service = await _service(session, db_settings)

        issued = await service.create(
            email="New.Analyst@Bank.test",
            full_name="New Analyst",
            role=UserRole.ANALYST,
            actor=admin,
        )

        # The password works...
        assert verify_password(issued.temporary_password, issued.user.password_hash, db_settings)
        # ...and is immediately a liability until its owner replaces it.
        assert issued.user.must_change_password is True

    async def test_email_is_normalised_to_lower_case(self, session, db_settings):
        admin = await _make_user(session, db_settings, email="a2@bank.test", role=UserRole.ADMIN)
        service = await _service(session, db_settings)
        issued = await service.create(
            email="MiXeD.Case@Bank.TEST", full_name="Mixed", role=UserRole.ANALYST, actor=admin
        )
        assert issued.user.email == "mixed.case@bank.test"

    async def test_duplicate_email_is_a_conflict_not_a_crash(self, session, db_settings):
        """Without the pre-check this surfaces as an IntegrityError 500."""
        admin = await _make_user(session, db_settings, email="a3@bank.test", role=UserRole.ADMIN)
        service = await _service(session, db_settings)
        await service.create(
            email="dupe@bank.test", full_name="First", role=UserRole.ANALYST, actor=admin
        )
        with pytest.raises(ConflictError):
            await service.create(
                email="DUPE@bank.test", full_name="Second", role=UserRole.ANALYST, actor=admin
            )


class TestLastAdminGuard:
    """The invariant that protects the system from its own administrators."""

    async def test_the_only_admin_cannot_be_deactivated(self, session, db_settings):
        solo = await _make_user(session, db_settings, email="solo@bank.test", role=UserRole.ADMIN)
        other = await _make_user(
            session, db_settings, email="solo-helper@bank.test", role=UserRole.ADMIN
        )
        service = await _service(session, db_settings)
        # Two admins exist, so removing one is allowed.
        await service.set_active(user_id=other.id, is_active=False, actor=solo)
        # Now `solo` is the last one. Another admin must do the asking,
        # because self-deactivation is refused for its own reasons.
        reinstated = await _make_user(
            session, db_settings, email="solo-second@bank.test", role=UserRole.ADMIN
        )
        await service.set_active(user_id=reinstated.id, is_active=False, actor=solo)
        with pytest.raises(ConflictError, match="last active administrator"):
            await service.set_active(user_id=solo.id, is_active=False, actor=reinstated)

    async def test_the_only_admin_cannot_be_demoted(self, session, db_settings):
        """Demotion is the same outage as deactivation, by another route."""
        admin = await _make_user(session, db_settings, email="d1@bank.test", role=UserRole.ADMIN)
        peer = await _make_user(session, db_settings, email="d2@bank.test", role=UserRole.ADMIN)
        service = await _service(session, db_settings)
        await service.set_active(user_id=peer.id, is_active=False, actor=admin)
        with pytest.raises(ConflictError, match="last active administrator"):
            await service.update(
                user_id=admin.id, full_name=None, role=UserRole.ANALYST, actor=peer
            )


class TestSelfHarmGuards:
    async def test_nobody_changes_their_own_role(self, session, db_settings):
        admin = await _make_user(session, db_settings, email="s1@bank.test", role=UserRole.ADMIN)
        service = await _service(session, db_settings)
        with pytest.raises(ConflictError, match="your own role"):
            await service.update(
                user_id=admin.id, full_name=None, role=UserRole.SUPERVISOR, actor=admin
            )

    async def test_nobody_deactivates_themselves(self, session, db_settings):
        admin = await _make_user(session, db_settings, email="s2@bank.test", role=UserRole.ADMIN)
        service = await _service(session, db_settings)
        with pytest.raises(ConflictError, match="your own account"):
            await service.set_active(user_id=admin.id, is_active=False, actor=admin)

    async def test_admins_reset_others_not_themselves(self, session, db_settings):
        admin = await _make_user(session, db_settings, email="s3@bank.test", role=UserRole.ADMIN)
        service = await _service(session, db_settings)
        with pytest.raises(ConflictError, match="change-password"):
            await service.reset_password(user_id=admin.id, actor=admin)


class TestForgottenPasswordFlow:
    """The flow the brief actually asked for, end to end."""

    async def test_reset_then_change_closes_the_window(self, session, db_settings):
        admin = await _make_user(session, db_settings, email="f1@bank.test", role=UserRole.ADMIN)
        service = await _service(session, db_settings)
        issued = await service.create(
            email="forgetful@bank.test",
            full_name="Forgetful",
            role=UserRole.ANALYST,
            actor=admin,
        )
        user = issued.user

        # 1. The user forgets. An admin resets and reads out a new one.
        reset = await service.reset_password(user_id=user.id, actor=admin)
        assert reset.user.must_change_password is True
        assert verify_password(reset.temporary_password, reset.user.password_hash, db_settings)
        # The previous temporary password stops working immediately.
        assert not verify_password(issued.temporary_password, reset.user.password_hash, db_settings)

        # 2. The user signs in with it and sets one only they know.
        chosen = "My0wn!Chosen!Pass"
        await change_own_password(
            user=user,
            current_password=reset.temporary_password,
            new_password=chosen,
            session=session,
            settings=db_settings,
            audit=AuditService(session),
        )

        # 3. The window is shut: the admin's copy is dead, the owner's works.
        assert user.must_change_password is False
        assert verify_password(chosen, user.password_hash, db_settings)
        assert not verify_password(reset.temporary_password, user.password_hash, db_settings)

    async def test_a_reset_clears_a_lockout_in_the_same_write(self, session, db_settings):
        """A reset is also the answer to "I am locked out"."""
        admin = await _make_user(session, db_settings, email="f2@bank.test", role=UserRole.ADMIN)
        locked = await _make_user(session, db_settings, email="locked@bank.test")
        locked.failed_login_count = 9
        await session.flush()

        service = await _service(session, db_settings)
        await service.reset_password(user_id=locked.id, actor=admin)
        assert locked.failed_login_count == 0
        assert locked.locked_until is None

    async def test_unlock_leaves_the_password_alone(self, session, db_settings):
        """Unlock and reset answer different questions; keep them distinct."""
        admin = await _make_user(session, db_settings, email="f3@bank.test", role=UserRole.ADMIN)
        user = await _make_user(
            session, db_settings, email="stillknows@bank.test", password="Knows!ItWell9"
        )
        before = user.password_hash
        user.failed_login_count = 5
        await session.flush()

        service = await _service(session, db_settings)
        await service.unlock(user_id=user.id, actor=admin)

        assert user.failed_login_count == 0
        assert user.password_hash == before
        assert user.must_change_password is False


class TestChangeOwnPassword:
    async def test_the_current_password_must_be_correct(self, session, db_settings):
        user = await _make_user(
            session, db_settings, email="c1@bank.test", password="Original!Pass9"
        )
        with pytest.raises(AuthenticationError):
            await change_own_password(
                user=user,
                current_password="not-the-password",
                new_password="Brand!NewPass9",
                session=session,
                settings=db_settings,
                audit=AuditService(session),
            )

    async def test_the_new_password_must_differ(self, session, db_settings):
        same = "Original!Pass9"
        user = await _make_user(session, db_settings, email="c2@bank.test", password=same)
        with pytest.raises(ValidationError, match="differ"):
            await change_own_password(
                user=user,
                current_password=same,
                new_password=same,
                session=session,
                settings=db_settings,
                audit=AuditService(session),
            )

    async def test_a_weak_new_password_is_refused(self, session, db_settings):
        user = await _make_user(
            session, db_settings, email="c3@bank.test", password="Original!Pass9"
        )
        with pytest.raises(AuthenticationError, match="Password must contain"):
            await change_own_password(
                user=user,
                current_password="Original!Pass9",
                new_password="short",
                session=session,
                settings=db_settings,
                audit=AuditService(session),
            )

    async def test_changing_a_password_stamps_the_rotation_time(self, session, db_settings):
        """This stamp is what ends every other session; without it the
        reset does not actually evict anyone."""
        user = await _make_user(
            session, db_settings, email="c4@bank.test", password="Original!Pass9"
        )
        before = user.password_changed_at
        await change_own_password(
            user=user,
            current_password="Original!Pass9",
            new_password="Rotated!Pass9",
            session=session,
            settings=db_settings,
            audit=AuditService(session),
        )
        assert user.password_changed_at is not None
        assert before is None or user.password_changed_at > before


class TestReadsAndPaging:
    async def test_unknown_user_is_a_not_found(self, session, db_settings):
        service = await _service(session, db_settings)
        with pytest.raises(NotFoundError):
            await service.get("00000000-0000-0000-0000-0000000000ff")

    async def test_limit_is_bounded(self, session, db_settings):
        """An unbounded list endpoint is an invitation to fetch everything."""
        service = await _service(session, db_settings)
        with pytest.raises(ValidationError):
            await service.page(limit=10_000, offset=0)

    async def test_page_total_counts_all_matches_not_the_page(self, session, db_settings):
        admin = await _make_user(session, db_settings, email="p1@bank.test", role=UserRole.ADMIN)
        service = await _service(session, db_settings)
        for n in range(4):
            await service.create(
                email=f"paged{n}@bank.test",
                full_name=f"Paged {n}",
                role=UserRole.ANALYST,
                actor=admin,
            )
        users, total = await service.page(limit=2, offset=0, query="paged")
        assert len(users) == 2
        assert total == 4
