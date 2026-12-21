"""Watchlist administration end to end, over HTTP and against PostgreSQL.

The matcher and the parsers have their own unit suites. What is left to
prove is everything those cannot: that a pending version screens nothing,
that the person who uploaded a list cannot be the person who activates
it, that activation closes the previous version at the same instant the
new one opens, and that an exemption suppresses a match only once two
people have signed for it.

Driven through ASGI with ``httpx`` rather than ``TestClient``: the
database fixtures run on a session-scoped event loop, and ``TestClient``
starts a loop of its own.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select, update

from src.auth.constants import UserRole
from src.auth.dependencies import current_user
from src.auth.models import User
from src.auth.security import hash_password
from src.config import Settings
from src.database import build_engine, build_session_factory
from src.main import create_app
from src.watchlist.models import Watchlist

pytestmark = [
    pytest.mark.integration,
    pytest.mark.asyncio(loop_scope="session"),
]

PASSWORD = "Str0ng#Passw0rd!"
PREFIX = "/api/v1/watchlists"
CODE = "TEST-WL"

CSV_HEADER = "external_id,full_name,entity_type,country,date_of_birth,programs,aliases\n"
FIRST_UPLOAD = (
    CSV_HEADER
    + "WL-1,Mohammad Khaled Hossain,person,BD,1971-04-18,SYN-DEMO,Md Khalid Hussain\n"
    + "WL-2,Abdul Karim Sheikh,person,BD,,SYN-DEMO,\n"
).encode()
SECOND_UPLOAD = (
    CSV_HEADER
    + "WL-1,Mohammad Khaled Hossain,person,BD,1971-04-18,SYN-DEMO,Md Khalid Hussain\n"
    + "WL-3,Farhana Begum Chowdhury,person,BD,,SYN-DEMO,\n"
).encode()


def _file(payload: bytes, name: str = "list.csv") -> dict[str, tuple[str, bytes, str]]:
    return {"file": (name, payload, "text/csv")}


@pytest_asyncio.fixture(scope="module", loop_scope="session", autouse=True)
async def _clean_up(db_settings) -> AsyncIterator[None]:
    """Remove this module's list and deactivate its users.

    These tests commit — the application opens its own sessions, so an
    uncommitted row would be invisible to the request — which means the
    per-test rollback cannot undo them. The list is deleted (entries and
    versions cascade); the users are deactivated rather than deleted,
    because version rows reference them with ``ON DELETE RESTRICT``. That
    is the right constraint: an audit trail that can lose its actor is
    not an audit trail.
    """
    yield
    engine = build_engine(db_settings)
    factory = build_session_factory(engine)
    async with factory() as cleanup:
        await cleanup.execute(delete(Watchlist).where(Watchlist.code == CODE))
        await cleanup.execute(
            update(User).where(User.email.like("wl-%@example.com")).values(is_active=False)
        )
        await cleanup.commit()
    await engine.dispose()


async def _user(session, settings: Settings, role: UserRole, email: str) -> User:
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
async def wl_admin(session, db_settings) -> User:
    return await _user(session, db_settings, UserRole.ADMIN, "wl-admin@example.com")


@pytest_asyncio.fixture(loop_scope="session")
async def wl_officer(session, db_settings) -> User:
    return await _user(session, db_settings, UserRole.COMPLIANCE_OFFICER, "wl-officer@example.com")


@pytest_asyncio.fixture(loop_scope="session")
async def wl_analyst(session, db_settings) -> User:
    return await _user(session, db_settings, UserRole.ANALYST, "wl-analyst@example.com")


@pytest_asyncio.fixture(loop_scope="session")
async def app(db_settings):
    application = create_app(db_settings)
    async with (
        application.router.lifespan_context(application),
        AsyncClient(
            transport=ASGITransport(app=application), base_url="http://testserver"
        ) as client,
    ):
        yield application, client
    application.dependency_overrides.clear()


def as_user(application, user: User) -> None:
    application.dependency_overrides[current_user] = lambda: user


@pytest_asyncio.fixture(loop_scope="session")
async def watchlist(app, wl_admin) -> str:
    """One registered list for the whole module, created once."""
    application, client = app
    as_user(application, wl_admin)
    existing = await client.get(PREFIX)
    if any(row["code"] == CODE for row in existing.json()["watchlists"]):
        return CODE
    response = await client.post(
        PREFIX,
        json={
            "code": CODE,
            "name": "Integration Test List",
            "source": "internal",
            "description": "Created by a test; safe to delete.",
        },
    )
    assert response.status_code == 201, response.text
    return CODE


async def _upload(client, application, uploader, code: str, payload: bytes) -> dict:
    as_user(application, uploader)
    response = await client.post(f"{PREFIX}/{code}/versions", files=_file(payload))
    assert response.status_code == 201, response.text
    return response.json()


# ══════════════════════════════════════════════════════════════════════
#  Role floors
# ══════════════════════════════════════════════════════════════════════


class TestRoleFloors:
    async def test_an_analyst_may_read_the_lists(self, app, wl_analyst, watchlist):
        """An analyst clearing a sanctions alert has to see the list.

        Hiding it would make the alert unexplainable to the person
        expected to explain it.
        """
        application, client = app
        as_user(application, wl_analyst)
        response = await client.get(PREFIX)
        assert response.status_code == 200
        assert response.json()["count"] >= 1

    async def test_an_analyst_may_not_register_a_list(self, app, wl_analyst):
        application, client = app
        as_user(application, wl_analyst)
        response = await client.post(
            PREFIX, json={"code": "NOPE-1", "name": "Nope", "source": "internal"}
        )
        assert response.status_code == 403

    async def test_an_analyst_may_not_upload(self, app, wl_analyst, watchlist):
        application, client = app
        as_user(application, wl_analyst)
        response = await client.post(f"{PREFIX}/{watchlist}/versions", files=_file(FIRST_UPLOAD))
        assert response.status_code == 403

    async def test_an_analyst_may_test_a_name(self, app, wl_analyst):
        """The question an analyst asks while working a case."""
        application, client = app
        as_user(application, wl_analyst)
        response = await client.post(f"{PREFIX}/screen", json={"name": "Mohammad Khaled Hossain"})
        assert response.status_code == 200

    async def test_an_admin_may_not_approve_their_own_upload(
        self, app, wl_admin, wl_officer, watchlist
    ):
        """An administrator outranks the approver floor, which is the trap.

        Without an explicit check the role test would pass and the
        maker-checker rule would be enforced only by a ``CHECK``
        constraint, surfacing as a 500 instead of a refusal.
        """
        application, client = app
        uploaded = await _upload(client, application, wl_admin, watchlist, FIRST_UPLOAD)
        version_id = uploaded["version"]["id"]

        as_user(application, wl_admin)
        refused = await client.post(f"{PREFIX}/versions/{version_id}/activate", json={})
        assert refused.status_code == 409

        as_user(application, wl_officer)
        accepted = await client.post(
            f"{PREFIX}/versions/{version_id}/activate",
            json={"reason": "Reviewed against the publisher's figures"},
        )
        assert accepted.status_code == 200
        assert accepted.json()["version"]["status"] == "active"


# ══════════════════════════════════════════════════════════════════════
#  The upload lifecycle
# ══════════════════════════════════════════════════════════════════════


class TestLifecycle:
    async def test_a_pending_version_screens_nothing(self, app, wl_admin, wl_officer, watchlist):
        """Parsed, counted, stored — and inert until somebody signs.

        The names are in the database. What keeps them out of screening is
        the absent validity interval, not a flag the read path might
        forget to check.
        """
        application, client = app
        uploaded = await _upload(client, application, wl_admin, watchlist, SECOND_UPLOAD)
        version_id = uploaded["version"]["id"]
        assert uploaded["version"]["status"] == "pending"
        assert uploaded["version"]["valid_from"] is None

        screened = await client.post(f"{PREFIX}/screen", json={"name": "Farhana Begum Chowdhury"})
        assert screened.status_code == 200
        matched_ids = {row["listed_id"] for row in screened.json()["matches"]}
        assert "WL-3" not in matched_ids

        as_user(application, wl_officer)
        await client.post(
            f"{PREFIX}/versions/{version_id}/reject",
            json={"reason": "Uploaded for the pending-version test only"},
        )

    async def test_the_diff_is_computed_against_what_is_live(
        self, app, wl_admin, wl_officer, watchlist
    ):
        """One added, one removed — the numbers the approver is asked about.

        A publisher's truncated feed and a legitimate de-listing look
        identical in the file. These counts are the only thing that tells
        them apart before activation.
        """
        application, client = app
        uploaded = await _upload(client, application, wl_admin, watchlist, SECOND_UPLOAD)
        assert uploaded["version"]["added_count"] == 1
        assert uploaded["version"]["removed_count"] == 1
        assert uploaded["added_sample"] == ["WL-3"]
        assert uploaded["removed_sample"] == ["WL-2"]
        assert uploaded["is_shrinking"] is False

        as_user(application, wl_officer)
        await client.post(
            f"{PREFIX}/versions/{uploaded['version']['id']}/reject",
            json={"reason": "Uploaded for the diff test only"},
        )

    async def test_a_second_pending_upload_is_refused(self, app, wl_admin, wl_officer, watchlist):
        """One decision at a time.

        Two pending versions would let a list be activated out of order,
        and "which file did we approve?" is not a question with two
        answers.
        """
        application, client = app
        first = await _upload(client, application, wl_admin, watchlist, SECOND_UPLOAD)
        as_user(application, wl_admin)
        second = await client.post(f"{PREFIX}/{watchlist}/versions", files=_file(SECOND_UPLOAD))
        assert second.status_code == 409

        as_user(application, wl_officer)
        await client.post(
            f"{PREFIX}/versions/{first['version']['id']}/reject",
            json={"reason": "Uploaded for the concurrency test only"},
        )

    async def test_rejecting_discards_the_names_and_keeps_the_record(
        self, app, wl_admin, wl_officer, watchlist
    ):
        """The row stays because the refusal is the evidence.

        Deleting it would leave "a file was uploaded and refused"
        provable only from the audit log.
        """
        application, client = app
        uploaded = await _upload(client, application, wl_admin, watchlist, SECOND_UPLOAD)
        version_id = uploaded["version"]["id"]

        as_user(application, wl_officer)
        rejected = await client.post(
            f"{PREFIX}/versions/{version_id}/reject",
            json={"reason": "Row count is half the publisher's figure"},
        )
        assert rejected.status_code == 200
        assert rejected.json()["version"]["status"] == "rejected"
        assert rejected.json()["version"]["entry_count"] == 0

        entries = await client.get(f"{PREFIX}/versions/{version_id}/entries")
        assert entries.json()["total"] == 0

    async def test_rejecting_needs_a_reason(self, app, wl_admin, wl_officer, watchlist):
        application, client = app
        uploaded = await _upload(client, application, wl_admin, watchlist, SECOND_UPLOAD)
        as_user(application, wl_officer)
        refused = await client.post(
            f"{PREFIX}/versions/{uploaded['version']['id']}/reject", json={"reason": "   "}
        )
        assert refused.status_code == 422

        await client.post(
            f"{PREFIX}/versions/{uploaded['version']['id']}/reject",
            json={"reason": "Uploaded for the reason test only"},
        )

    async def test_activation_closes_the_previous_version(
        self, app, wl_admin, wl_officer, watchlist
    ):
        """Contiguous intervals, from one timestamp.

        A gap would make a replay of an alert raised inside it screen
        against no list at all; an overlap would screen against two.
        """
        application, client = app
        uploaded = await _upload(client, application, wl_admin, watchlist, SECOND_UPLOAD)
        as_user(application, wl_officer)
        await client.post(
            f"{PREFIX}/versions/{uploaded['version']['id']}/activate",
            json={"reason": "Publisher refresh, counts reconciled"},
        )

        versions = (await client.get(f"{PREFIX}/{watchlist}/versions")).json()["versions"]
        active = [row for row in versions if row["status"] == "active"]
        superseded = [row for row in versions if row["status"] == "superseded"]
        assert len(active) == 1
        assert superseded, "the previous version should have been superseded"
        closed = max(superseded, key=lambda row: row["version"])
        assert closed["valid_to"] == active[0]["valid_from"]

    async def test_an_empty_file_is_refused(self, app, wl_admin, watchlist):
        application, client = app
        as_user(application, wl_admin)
        response = await client.post(f"{PREFIX}/{watchlist}/versions", files=_file(b"   "))
        assert response.status_code == 422

    async def test_a_file_with_no_usable_entries_is_refused(self, app, wl_admin, watchlist):
        """Named, not accepted as an empty list.

        An upload that stored zero names and reported success would
        switch a list off without anybody deciding to.
        """
        application, client = app
        as_user(application, wl_admin)
        response = await client.post(
            f"{PREFIX}/{watchlist}/versions", files=_file(CSV_HEADER.encode())
        )
        assert response.status_code == 422


# ══════════════════════════════════════════════════════════════════════
#  Screening and exemptions
# ══════════════════════════════════════════════════════════════════════


class TestScreeningAndExemptions:
    async def test_the_name_test_finds_a_transliterated_variant(self, app, wl_analyst, watchlist):
        """The screen reads the same index the engine reads."""
        application, client = app
        as_user(application, wl_analyst)
        response = await client.post(f"{PREFIX}/screen", json={"name": "Md Khalid Hussain"})
        assert response.status_code == 200
        body = response.json()
        assert body["match_count"] >= 1
        assert any(row["listed_id"] == "WL-1" for row in body["matches"])

    async def test_a_name_too_short_to_screen_is_refused(self, app, wl_analyst):
        application, client = app
        as_user(application, wl_analyst)
        response = await client.post(f"{PREFIX}/screen", json={"name": "A"})
        assert response.status_code == 422

    async def test_an_exemption_needs_two_people_before_it_suppresses(
        self, app, wl_analyst, wl_officer, watchlist
    ):
        """Requested by whoever read the match, approved by somebody else.

        Until the second signature the match keeps alerting, which is the
        correct behaviour for a decision that has been argued but not
        accepted.
        """
        application, client = app
        as_user(application, wl_analyst)
        created = await client.post(
            f"{PREFIX}/exemptions",
            json={
                "customer_id": "CUST-EXEMPT-1",
                "watchlist_code": watchlist,
                "entry_external_id": "WL-1",
                "listed_name": "Mohammad Khaled Hossain",
                "reason": "Different date of birth and national identity number on file",
            },
        )
        assert created.status_code == 201, created.text
        exemption = created.json()["exemption"]
        assert exemption["is_active"] is False

        # A second person: the analyst requested it, the officer accepts
        # it. The service refuses the requester even when they hold the
        # approver role, and a CHECK constraint refuses it again.
        as_user(application, wl_officer)
        approved = await client.post(f"{PREFIX}/exemptions/{exemption['id']}/approve", json={})
        assert approved.status_code == 200
        body = approved.json()["exemption"]
        assert body["is_active"] is True
        # Defaulted rather than demanded on the form: an exemption with no
        # end date is a permanent blind spot nobody revisits.
        assert body["expires_at"] is not None

        revoked = await client.post(
            f"{PREFIX}/exemptions/{exemption['id']}/revoke",
            json={"reason": "Customer relationship reviewed again"},
        )
        assert revoked.status_code == 200
        assert revoked.json()["exemption"]["is_active"] is False

    async def test_a_thin_reason_is_refused(self, app, wl_analyst, watchlist):
        """ "ok" is how a cleared match becomes unreviewable a year later."""
        application, client = app
        as_user(application, wl_analyst)
        response = await client.post(
            f"{PREFIX}/exemptions",
            json={
                "customer_id": "CUST-EXEMPT-2",
                "watchlist_code": watchlist,
                "entry_external_id": "WL-1",
                "reason": "ok",
            },
        )
        assert response.status_code == 422


# ══════════════════════════════════════════════════════════════════════
#  Switching a list off
# ══════════════════════════════════════════════════════════════════════


class TestEnabling:
    async def test_switching_off_needs_a_compliance_officer_and_a_reason(
        self, app, wl_analyst, wl_officer, watchlist
    ):
        """An analyst cannot; an officer can, and must say why.

        An administrator can too — the roles are ranked and ``admin``
        outranks ``compliance_officer``. That is a deliberate limit of
        this control and is stated in the service: switching a list off is
        restricted and audited rather than staged for a second signature,
        because a list carries no parameters and a second approval queue
        to govern one boolean would be machinery nobody maintains. The
        compensating control is the audit entry and the drop in screened
        names that the metrics expose.
        """
        application, client = app
        as_user(application, wl_analyst)
        refused = await client.patch(
            f"{PREFIX}/{watchlist}/enabled", json={"enabled": False, "reason": "testing"}
        )
        assert refused.status_code == 403

        as_user(application, wl_officer)
        blank = await client.patch(
            f"{PREFIX}/{watchlist}/enabled", json={"enabled": False, "reason": "  "}
        )
        assert blank.status_code == 422

        disabled = await client.patch(
            f"{PREFIX}/{watchlist}/enabled",
            json={"enabled": False, "reason": "Publisher feed suspended pending review"},
        )
        assert disabled.status_code == 200
        assert disabled.json()["watchlist"]["is_enabled"] is False

        # Restored, because the module's other tests screen against it.
        restored = await client.patch(
            f"{PREFIX}/{watchlist}/enabled",
            json={"enabled": True, "reason": "Publisher feed resumed"},
        )
        assert restored.status_code == 200

    async def test_switching_to_the_state_it_is_already_in_is_refused(
        self, app, wl_officer, watchlist
    ):
        application, client = app
        as_user(application, wl_officer)
        response = await client.patch(
            f"{PREFIX}/{watchlist}/enabled",
            json={"enabled": True, "reason": "Already enabled"},
        )
        assert response.status_code == 409
