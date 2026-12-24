"""The rule administration endpoints over HTTP.

``test_rule_admin.py`` covers the service and its controls. What is left
to prove here is the part only the HTTP layer can get wrong: the role
floor on each route, the status codes, and whether a staged change is
*reported* as staged — because an administrator who reads "applied" when
a threshold is in fact still pending would quote the wrong figure to a
regulator.

Driven through ASGI with ``httpx`` rather than ``TestClient``: the
database fixtures run on a session-scoped event loop, and ``TestClient``
starts a loop of its own.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update

from src.auth.constants import UserRole
from src.auth.dependencies import current_user
from src.auth.models import User
from src.auth.security import hash_password
from src.config import Settings
from src.database import build_engine, build_session_factory
from src.main import create_app
from src.screening.rules.registry import rule_ids
from tests.conftest import VELOCITY_DEFAULTS

pytestmark = [
    pytest.mark.integration,
    pytest.mark.asyncio(loop_scope="session"),
]

PASSWORD = "Str0ng#Passw0rd!"
PREFIX = "/api/v1/rules"


@pytest_asyncio.fixture(scope="module", loop_scope="session", autouse=True)
async def _restore_single_admin(db_settings) -> AsyncIterator[None]:
    """Leave the admin population as this module found it.

    The users created here are committed, so they outlive the per-test
    rollback — and an extra active administrator makes the "the last
    admin cannot be deactivated" guard untestable in the same database.
    They are deactivated rather than deleted because rule definitions and
    version rows reference them with ``ON DELETE RESTRICT``, which is the
    right constraint: an audit trail that can lose its actor is not one.
    """
    yield
    engine = build_engine(db_settings)
    factory = build_session_factory(engine)
    async with factory() as cleanup:
        await cleanup.execute(
            update(User).where(User.email.like("api-%@example.com")).values(is_active=False)
        )
        await cleanup.commit()
    await engine.dispose()


async def _user(session, settings: Settings, role: UserRole, email: str) -> User:
    """A committed user row, created once and then reused.

    Committed, not just flushed: the application under test opens its own
    sessions, so a row left uncommitted in the test's transaction would be
    invisible to the request — and the foreign key on a change request
    would fail.

    Because it commits, it also outlives the per-test rollback, so the
    lookup is not an optimisation: re-inserting would violate the
    case-insensitive unique index on email.
    """
    existing = await session.scalar(select(User).where(User.email == email))
    if existing is not None:
        return existing
    user = User(
        email=email,
        full_name=email.split("@")[0],
        password_hash=hash_password(PASSWORD, settings),
        role=role,
        is_active=True,
        must_change_password=False,
    )
    session.add(user)
    await session.commit()
    return user


@pytest_asyncio.fixture(loop_scope="session")
async def api_admin(session, db_settings) -> User:
    return await _user(session, db_settings, UserRole.ADMIN, "api-admin@example.com")


@pytest_asyncio.fixture(loop_scope="session")
async def api_officer(session, db_settings) -> User:
    return await _user(session, db_settings, UserRole.COMPLIANCE_OFFICER, "api-officer@example.com")


@pytest_asyncio.fixture(loop_scope="session")
async def api_analyst(session, db_settings) -> User:
    return await _user(session, db_settings, UserRole.ANALYST, "api-analyst@example.com")


@pytest_asyncio.fixture(loop_scope="session")
async def app(db_settings):
    """The real application, pointed at the throwaway database.

    Authentication is overridden per test by swapping ``current_user``;
    the token mechanics have their own tests and are not what these
    routes are being examined for.
    """
    application = create_app(db_settings)
    # ``ASGITransport`` does not run the lifespan, and the engine and
    # session factory are created there — without this every request
    # fails on a missing ``state.session_factory``.
    async with (
        application.router.lifespan_context(application),
        AsyncClient(
            transport=ASGITransport(app=application), base_url="http://testserver"
        ) as client,
    ):
        yield application, client


def as_user(application, user: User) -> None:
    application.dependency_overrides[current_user] = lambda: user


@pytest_asyncio.fixture(loop_scope="session")
async def scratch_rule(app, api_admin) -> str:
    """A throwaway custom rule for the mutating tests to act on.

    These tests commit, so anything they change to a built-in would still
    be changed when the service-level suite runs against the same
    database and expects the seeded state. A rule created per test keeps
    them independent without a cleanup step that could itself fail.
    """
    application, client = app
    as_user(application, api_admin)
    response = await client.post(
        PREFIX,
        json={
            "template_id": "velocity_spike",
            "rule_name": "Scratch rule",
            "description": "Created by a test; safe to change.",
            "regulation_ref": "Internal — test",
            "parameters": {**VELOCITY_DEFAULTS, "velocity_max_txn_per_day": 20},
            "reason": "test fixture",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["definition"]["rule_id"]


@pytest_asyncio.fixture(loop_scope="session")
async def admin_client(app, api_admin) -> AsyncIterator[AsyncClient]:
    application, client = app
    as_user(application, api_admin)
    yield client
    application.dependency_overrides.clear()


# ══════════════════════════════════════════════════════════════════════
#  Role floors
# ══════════════════════════════════════════════════════════════════════


class TestRoleFloors:
    async def test_an_analyst_may_read_the_catalogue(self, app, api_analyst):
        application, client = app
        as_user(application, api_analyst)
        response = await client.get(f"{PREFIX}/definitions")
        assert response.status_code == 200
        assert response.json()["count"] >= 7

    async def test_an_analyst_may_not_create(self, app, api_analyst):
        application, client = app
        as_user(application, api_analyst)
        response = await client.post(
            PREFIX,
            json={
                "template_id": "cash_threshold",
                "rule_name": "No",
                "parameters": {"ctr_threshold": "900000.00", "ctr_score": 25},
                "reason": "should be refused",
            },
        )
        assert response.status_code == 403

    async def test_an_analyst_may_not_disable(self, app, api_analyst):
        application, client = app
        as_user(application, api_analyst)
        response = await client.post(
            f"{PREFIX}/R001/enabled", json={"enabled": False, "reason": "no"}
        )
        assert response.status_code == 403

    async def test_an_admin_may_not_approve_as_an_analyst_cannot(self, app, api_analyst):
        application, client = app
        as_user(application, api_analyst)
        response = await client.post(
            f"{PREFIX}/change-requests/00000000-0000-0000-0000-000000000000/approve",
            json={"reason": "no"},
        )
        assert response.status_code == 403

    async def test_anonymous_access_is_refused(self, db_settings):
        application = create_app(db_settings)
        async with (
            application.router.lifespan_context(application),
            AsyncClient(
                transport=ASGITransport(app=application), base_url="http://testserver"
            ) as client,
        ):
            response = await client.get(f"{PREFIX}/definitions")
        assert response.status_code == 401


# ══════════════════════════════════════════════════════════════════════
#  Reads
# ══════════════════════════════════════════════════════════════════════


class TestReads:
    async def test_templates_describe_their_own_parameters(self, admin_client):
        """The form is built from this, so the bounds must be in it.

        A UI carrying its own copy of each limit drifts from the server's
        the first time one changes, and the administrator is then told a
        value is valid right up until it is refused.
        """
        response = await admin_client.get(f"{PREFIX}/templates")
        assert response.status_code == 200
        body = response.json()
        assert body["count"] == len(rule_ids())
        cash = next(t for t in body["templates"] if t["template_id"] == "cash_threshold")
        threshold = next(p for p in cash["parameters"] if p["name"] == "ctr_threshold")
        assert threshold["kind"] == "money"
        assert threshold["direction"] == "higher_is_looser"
        assert threshold["minimum"] is not None

    async def test_definitions_can_be_filtered_by_scope(self, admin_client):
        enabled = await admin_client.get(f"{PREFIX}/definitions", params={"scope": "enabled"})
        disabled = await admin_client.get(f"{PREFIX}/definitions", params={"scope": "disabled"})
        assert enabled.status_code == 200
        assert disabled.status_code == 200
        # Disjoint by construction, whatever else the suite has created.
        enabled_ids = {row["rule_id"] for row in enabled.json()["definitions"]}
        disabled_ids = {row["rule_id"] for row in disabled.json()["definitions"]}
        assert enabled_ids.isdisjoint(disabled_ids)
        assert all(row["is_enabled"] for row in enabled.json()["definitions"])

    async def test_an_unknown_scope_is_a_422(self, admin_client):
        response = await admin_client.get(f"{PREFIX}/definitions", params={"scope": "sideways"})
        assert response.status_code == 422

    async def test_versions_are_listed_newest_first(self, admin_client):
        response = await admin_client.get(f"{PREFIX}/R001/versions")
        assert response.status_code == 200
        body = response.json()
        assert body["rule_id"] == "R001"
        assert body["versions"][0]["valid_to"] is None

    async def test_versions_of_an_unknown_rule_is_a_404(self, admin_client):
        response = await admin_client.get(f"{PREFIX}/R999/versions")
        assert response.status_code == 404


# ══════════════════════════════════════════════════════════════════════
#  Writing
# ══════════════════════════════════════════════════════════════════════


class TestWrites:
    async def test_backtest_previews_without_storing(self, admin_client):
        before = (await admin_client.get(f"{PREFIX}/definitions")).json()["count"]
        response = await admin_client.post(
            f"{PREFIX}/backtest",
            json={
                "template_id": "cash_threshold",
                "parameters": {"ctr_threshold": "250000.00", "ctr_score": 25},
            },
        )
        assert response.status_code == 200
        report = response.json()
        assert report["passed"] is True
        assert report["backtest"]["accounts_screened"] > 0
        after = (await admin_client.get(f"{PREFIX}/definitions")).json()["count"]
        assert after == before

    async def test_a_bad_parameter_is_refused_with_its_name(self, admin_client):
        response = await admin_client.post(
            f"{PREFIX}/backtest",
            json={
                "template_id": "cash_threshold",
                "parameters": {"ctr_threshold": "-5.00", "ctr_score": 25},
            },
        )
        assert response.status_code == 422
        assert "ctr_threshold" in response.text

    async def test_creating_returns_201_with_the_check_report(self, admin_client):
        response = await admin_client.post(
            PREFIX,
            json={
                "template_id": "velocity_spike",
                "rule_name": "Velocity at 10 (API)",
                "description": "Created through the API.",
                "regulation_ref": "Internal",
                "parameters": {**VELOCITY_DEFAULTS, "velocity_max_txn_per_day": 10},
                "reason": "pilot segment",
            },
        )
        assert response.status_code == 201
        body = response.json()
        assert body["definition"]["rule_id"].startswith("R1")
        assert body["check_report"]["passed"] is True

    async def test_tightening_reports_itself_as_applied(self, admin_client, scratch_rule):
        response = await admin_client.patch(
            f"{PREFIX}/{scratch_rule}",
            json={
                "parameters": {**VELOCITY_DEFAULTS, "velocity_max_txn_per_day": 12},
                "reason": "tightening after review",
            },
        )
        assert response.status_code == 200
        body = response.json()
        assert body["applied"] is True
        assert body["awaiting_approval"] is False

    async def test_loosening_reports_itself_as_pending(self, admin_client, scratch_rule):
        """The distinction an administrator must not misread."""
        response = await admin_client.patch(
            f"{PREFIX}/{scratch_rule}",
            json={
                "parameters": {**VELOCITY_DEFAULTS, "velocity_max_txn_per_day": 60},
                "reason": "too many hits",
            },
        )
        assert response.status_code == 200
        body = response.json()
        assert body["applied"] is False
        assert body["awaiting_approval"] is True
        assert body["loosenings"][0]["parameter"] == "velocity_max_txn_per_day"

    async def test_a_second_pending_change_is_a_409(self, admin_client, scratch_rule):
        """One change in flight per rule; see the partial unique index."""
        first = await admin_client.post(
            f"{PREFIX}/{scratch_rule}/enabled", json={"enabled": False, "reason": "noisy"}
        )
        assert first.status_code == 200
        assert first.json()["awaiting_approval"] is True

        second = await admin_client.post(
            f"{PREFIX}/{scratch_rule}/enabled", json={"enabled": False, "reason": "still noisy"}
        )
        assert second.status_code == 409


# ══════════════════════════════════════════════════════════════════════
#  The full maker-checker round trip
# ══════════════════════════════════════════════════════════════════════


class TestApprovalFlow:
    async def test_disable_then_approve_takes_the_rule_out_of_force(
        self, app, api_admin, api_officer, scratch_rule
    ):
        application, client = app

        as_user(application, api_admin)
        staged = await client.post(
            f"{PREFIX}/{scratch_rule}/enabled",
            json={"enabled": False, "reason": "pass-through retune"},
        )
        assert staged.status_code == 200
        request_id = staged.json()["change_request"]["id"]

        # The requester may not approve, whatever their rank.
        refused = await client.post(
            f"{PREFIX}/change-requests/{request_id}/approve", json={"reason": "me again"}
        )
        assert refused.status_code == 403

        as_user(application, api_officer)
        approved = await client.post(
            f"{PREFIX}/change-requests/{request_id}/approve",
            json={"reason": "agreed, retune and re-enable"},
        )
        assert approved.status_code == 200
        assert approved.json()["definition"]["is_enabled"] is False

        listing = await client.get(f"{PREFIX}/definitions", params={"scope": "disabled"})
        assert scratch_rule in [row["rule_id"] for row in listing.json()["definitions"]]
        application.dependency_overrides.clear()

    async def test_rejecting_leaves_the_rule_untouched(
        self, app, api_admin, api_officer, scratch_rule
    ):
        application, client = app

        as_user(application, api_admin)
        staged = await client.post(
            f"{PREFIX}/{scratch_rule}/enabled", json={"enabled": False, "reason": "noisy"}
        )
        request_id = staged.json()["change_request"]["id"]

        as_user(application, api_officer)
        rejected = await client.post(
            f"{PREFIX}/change-requests/{request_id}/reject",
            json={"reason": "income mismatch is a board metric"},
        )
        assert rejected.status_code == 200
        assert rejected.json()["change_request"]["status"] == "rejected"

        still_on = await client.get(f"{PREFIX}/definitions", params={"scope": "enabled"})
        assert scratch_rule in [row["rule_id"] for row in still_on.json()["definitions"]]
        application.dependency_overrides.clear()

    async def test_the_queue_can_be_filtered_by_status(self, app, api_admin, api_officer):
        application, client = app
        as_user(application, api_officer)
        response = await client.get(f"{PREFIX}/change-requests", params={"status": "rejected"})
        assert response.status_code == 200
        assert all(row["status"] == "rejected" for row in response.json()["change_requests"])
        application.dependency_overrides.clear()
