"""Filing lifecycle and export, end to end, over HTTP and against PostgreSQL.

The renderers and the template validator have their own unit suites. What
is left is everything those cannot show:

* a filing cannot be approved by the person who drafted it;
* nothing is recorded as transmitted that was not approved;
* the first export is stored, and every later one returns *those* bytes,
  because the regulator holds the first document;
* a template version cannot be put in force by its author;
* a CTR cannot be drafted on an alert that never breached the threshold.

Driven through ASGI with ``httpx`` rather than ``TestClient``: the
database fixtures run on a session-scoped event loop, and ``TestClient``
starts a loop of its own.

A live filing — anything not rejected — occupies its (alert, type) pair,
which is itself under test in ``TestDrafting``. So the tests that leave a
filing in a terminal state each work on an alert of their own rather than
competing for one, and the tests that only need *a* draft share the first
alert and retire the draft afterwards.
"""

from __future__ import annotations

import hashlib
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from decimal import Decimal

import pytest
import pytest_asyncio
from fastapi.middleware.cors import CORSMiddleware
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select, update

from src.alerts.constants import FilingType
from src.alerts.filing_models import Filing
from src.alerts.models import Alert, RuleHitRecord
from src.auth.constants import UserRole
from src.auth.dependencies import current_user
from src.auth.models import User
from src.auth.security import hash_password
from src.config import Settings
from src.constants import (
    CONTENT_DISPOSITION_HEADER,
    CONTENT_SHA256_HEADER,
    PREVIEW_SAMPLE_HEADER,
    PREVIEW_SUBSTITUTIONS_HEADER,
    RiskLevel,
    Typology,
)
from src.database import build_engine, build_session_factory
from src.filing.constants import ExportFormat
from src.filing.models import FilingExport, FilingTemplate
from src.filing.template_seed import default_body
from src.main import create_app
from src.screening.constants import Channel, TxnType
from src.screening.models import Customer, Transaction

pytestmark = [
    pytest.mark.integration,
    pytest.mark.asyncio(loop_scope="session"),
]

PASSWORD = "Str0ng#Passw0rd!"
PREFIX = "/api/v1/filings"

ACCOUNT = "ACC-FILING-01"
CUSTOMER = "CUS-FILING-01"
AS_OF = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)

# One alert per group of tests, so a filing left approved or submitted by
# one group does not occupy the pair another group needs.
ALERT_ID = "ALTFILINGTEST01"  # shared; every draft on it is retired again
ALERT_NO_CTR_ID = "ALTFILINGTEST02"  # never breached the cash threshold
ALERT_LIFECYCLE_ID = "ALTFILINGTEST03"  # draft → submitted, left submitted
ALERT_EXPORT_ID = "ALTFILINGTEST04"  # one approved CTR, exported repeatedly
ALERT_TEMPLATE_ID = "ALTFILINGTEST05"  # drafts the template tests render
ALERT_IDS = (
    ALERT_ID,
    ALERT_NO_CTR_ID,
    ALERT_LIFECYCLE_ID,
    ALERT_EXPORT_ID,
    ALERT_TEMPLATE_ID,
)
TXN_IDS = ("TXN-FILING-001", "TXN-FILING-002", "TXN-FILING-003")


@pytest_asyncio.fixture(scope="module", loop_scope="session", autouse=True)
async def _clean_up(db_settings) -> AsyncIterator[None]:
    """Remove this module's rows and deactivate its users.

    These tests commit — the application opens its own sessions, so an
    uncommitted row would be invisible to the request — which means the
    per-test rollback cannot undo them.

    Exports are deleted before filings because an export pins the
    template version that produced it with ``ON DELETE RESTRICT``. That
    is the right constraint: a document that has gone to a regulator must
    not lose the record of how it was built. For the same reason users
    are deactivated rather than deleted — a filing always names its
    author.

    One thing is deliberately *not* undone: the extra STR-XML version
    authored by ``TestTemplateAdministration``. Its body is identical to
    the shipped one, so it changes no output, and removing it would mean
    removing the exports that cite it.
    """
    yield
    engine = build_engine(db_settings)
    factory = build_session_factory(engine)
    async with factory() as cleanup:
        filing_ids = (
            await cleanup.scalars(select(Filing.id).where(Filing.alert_id.in_(ALERT_IDS)))
        ).all()
        if filing_ids:
            await cleanup.execute(
                delete(FilingExport).where(FilingExport.filing_id.in_(filing_ids))
            )
        await cleanup.execute(delete(Filing).where(Filing.alert_id.in_(ALERT_IDS)))
        await cleanup.execute(delete(RuleHitRecord).where(RuleHitRecord.alert_id.in_(ALERT_IDS)))
        await cleanup.execute(delete(Alert).where(Alert.id.in_(ALERT_IDS)))
        await cleanup.execute(delete(Transaction).where(Transaction.account_no == ACCOUNT))
        await cleanup.execute(delete(Customer).where(Customer.customer_id == CUSTOMER))
        await cleanup.execute(delete(FilingTemplate).where(FilingTemplate.code.like("TEST-FIL%")))
        await cleanup.execute(
            update(User).where(User.email.like("fil-%@example.com")).values(is_active=False)
        )
        await cleanup.commit()
    await engine.dispose()


async def _user(session, settings: Settings, role: UserRole, email: str) -> User:
    existing = await session.scalar(select(User).where(User.email == email))
    if existing is not None:
        # A previous run deactivated them on the way out.
        existing.is_active = True
        existing.role = role
        await session.commit()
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
async def fil_analyst(session, db_settings) -> User:
    return await _user(session, db_settings, UserRole.ANALYST, "fil-analyst@example.com")


@pytest_asyncio.fixture(loop_scope="session")
async def fil_officer(session, db_settings) -> User:
    return await _user(session, db_settings, UserRole.COMPLIANCE_OFFICER, "fil-officer@example.com")


@pytest_asyncio.fixture(loop_scope="session")
async def fil_admin(session, db_settings) -> User:
    return await _user(session, db_settings, UserRole.ADMIN, "fil-admin@example.com")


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
    """Stand in for the bearer token.

    The login path has its own tests; repeating it here would only make
    every assertion below depend on it.
    """
    application.dependency_overrides[current_user] = lambda: user


@pytest_asyncio.fixture(loop_scope="session", autouse=True)
async def alerts_under_test(session) -> None:
    """Five alerts over one customer, three transactions and a rule hit each.

    Committed, because each request opens its own session. Created once
    for the module: every test reads the same alerts and only the filings
    change.
    """
    existing = await session.scalar(select(Alert).where(Alert.id == ALERT_ID))
    if existing is not None:
        return

    session.add(
        Customer(
            customer_id=CUSTOMER,
            full_name="Rahim Uddin Ahmed",
            account_opened_at=AS_OF,
            kyc_risk_rating=RiskLevel.HIGH,
            occupation="Wholesale trader",
            declared_monthly_income=Decimal("120000.00"),
            is_pep=False,
            country="BD",
            national_id="SYN9876543210",
            date_of_birth=datetime(1985, 2, 11, tzinfo=UTC).date(),
            branch_code="0004",
            is_synthetic=True,
        )
    )
    for index, txn_id in enumerate(TXN_IDS, start=1):
        session.add(
            Transaction(
                txn_id=txn_id,
                occurred_at=datetime(2026, 5, 28 + index, 10, 0, tzinfo=UTC),
                account_no=ACCOUNT,
                customer_id=CUSTOMER,
                amount=Decimal("950000.00"),
                txn_type=TxnType.CASH_DEPOSIT,
                channel=Channel.BRANCH,
                counterparty_country="BD",
                # Ampersand and angle brackets on purpose: the XML
                # document has to escape them rather than drop them.
                counterparty_name="Padma Traders & Co <Ltd>",
                branch_code="0004",
                narration="Cash deposit, counter 3",
                is_synthetic=True,
            )
        )

    for position, alert_id in enumerate(ALERT_IDS):
        requires_ctr = alert_id != ALERT_NO_CTR_ID
        session.add(
            Alert(
                id=alert_id,
                account_no=ACCOUNT,
                customer_id=CUSTOMER,
                as_of=AS_OF,
                txn_ids=list(TXN_IDS),
                rule_ids=["R001", "R002"] if requires_ctr else ["R002"],
                total_score=70,
                risk_level=RiskLevel.HIGH,
                requires_ctr=requires_ctr,
                requires_str=True,
                # Distinct per alert, so a filing that snapshotted the
                # wrong alert's evidence would be visible rather than
                # merely plausible.
                evidence_hash=str(position) * 64,
            )
        )
        session.add(
            RuleHitRecord(
                alert_id=alert_id,
                rule_id="R002",
                rule_name="Structuring",
                severity=RiskLevel.HIGH,
                score=45,
                typology=Typology.STRUCTURING,
                evidence={"count": 3},
                regulation_ref="BFIU Circular — structuring",
            )
        )
    await session.commit()


async def _draft(
    client,
    application,
    actor: User,
    *,
    alert_id: str = ALERT_ID,
    filing_type: str = "str",
) -> dict:
    as_user(application, actor)
    response = await client.post(
        PREFIX,
        json={
            "alert_id": alert_id,
            "filing_type": filing_type,
            "narrative_text": "Three sub-threshold cash deposits over three days.",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["filing"]


async def _retire(client, application, approver: User, filing_id: str) -> None:
    """Reject a filing so the next test can draft one on the same alert.

    Rejection — rather than deletion — is how a filing leaves the way: it
    is the one terminal state the partial unique index allows more than
    once, which is the point of
    ``test_a_rejected_filing_does_not_block_a_rework``.
    """
    as_user(application, approver)
    response = await client.post(
        f"{PREFIX}/{filing_id}/reject",
        json={"reason": "Retired by the test suite to free the alert."},
    )
    assert response.status_code == 200, response.text


# ══════════════════════════════════════════════════════════════════════
#  The field catalogue and the shipped templates
# ══════════════════════════════════════════════════════════════════════


class TestCatalogueAndDefaults:
    async def test_the_catalogue_is_served_from_the_code_that_resolves_it(self, app, fil_analyst):
        application, client = app
        as_user(application, fil_analyst)
        response = await client.get(f"{PREFIX}/fields")
        assert response.status_code == 200
        payload = response.json()
        report_keys = {item["key"] for item in payload["report_fields"]}
        txn_keys = {item["key"] for item in payload["transaction_fields"]}
        assert "filing.ref" in report_keys
        assert "txn.amount" in txn_keys
        # No field may appear in both scopes: that disjointness is what
        # makes the header/rows validation meaningful.
        assert report_keys.isdisjoint(txn_keys)

    async def test_the_six_shipped_templates_are_in_force(self, app, fil_analyst):
        """The migration seeds them active, so day one can export."""
        application, client = app
        as_user(application, fil_analyst)
        response = await client.get(f"{PREFIX}/templates")
        assert response.status_code == 200
        templates = {row["code"]: row for row in response.json()["templates"]}
        for code in ("CTR-XML", "CTR-CSV", "CTR-PDF", "STR-XML", "STR-CSV", "STR-PDF"):
            assert code in templates, code
            assert templates[code]["current_version"] >= 1
            assert templates[code]["is_enabled"] is True


# ══════════════════════════════════════════════════════════════════════
#  Role floors
# ══════════════════════════════════════════════════════════════════════


class TestRoleFloors:
    async def test_an_analyst_may_draft(self, app, fil_analyst, fil_officer):
        application, client = app
        filing = await _draft(client, application, fil_analyst)
        assert filing["status"] == "draft"
        assert filing["filing_ref"].startswith("STR-")
        await _retire(client, application, fil_officer, filing["id"])

    async def test_an_analyst_may_not_approve(self, app, fil_analyst, fil_officer):
        application, client = app
        filing = await _draft(client, application, fil_analyst)
        as_user(application, fil_analyst)
        response = await client.post(f"{PREFIX}/{filing['id']}/approve", json={"reason": ""})
        assert response.status_code == 403
        await _retire(client, application, fil_officer, filing["id"])

    async def test_an_analyst_may_not_author_a_template(self, app, fil_analyst):
        application, client = app
        as_user(application, fil_analyst)
        response = await client.post(
            f"{PREFIX}/templates",
            json={
                "code": "TEST-FIL-NOPE",
                "name": "Nope",
                "filing_type": "str",
                "export_format": "xml",
            },
        )
        assert response.status_code == 403


# ══════════════════════════════════════════════════════════════════════
#  Drafting
# ══════════════════════════════════════════════════════════════════════


class TestDrafting:
    async def test_a_ctr_is_refused_on_an_alert_that_never_breached_the_threshold(
        self, app, fil_analyst
    ):
        """The database refuses it too (``ctr_requires_r001``).

        Refusing it in the service as well means the analyst reads a
        sentence instead of a constraint violation.
        """
        application, client = app
        as_user(application, fil_analyst)
        response = await client.post(
            PREFIX,
            json={
                "alert_id": ALERT_NO_CTR_ID,
                "filing_type": "ctr",
                "narrative_text": "The threshold was never breached.",
            },
        )
        assert response.status_code == 409
        assert "threshold" in response.text

    async def test_a_second_live_filing_of_the_same_type_is_refused(
        self, app, fil_analyst, fil_officer
    ):
        application, client = app
        first = await _draft(client, application, fil_analyst)
        as_user(application, fil_analyst)
        response = await client.post(
            PREFIX,
            json={"alert_id": ALERT_ID, "filing_type": "str", "narrative_text": "Again."},
        )
        assert response.status_code == 409
        # The refusal names the filing in the way, so the analyst can go
        # and look at it rather than guess.
        assert first["filing_ref"] in response.text
        await _retire(client, application, fil_officer, first["id"])

    async def test_a_rejected_filing_does_not_block_a_rework(self, app, fil_analyst, fil_officer):
        """Rejection is how a filing is corrected, not how it is lost."""
        application, client = app
        first = await _draft(client, application, fil_analyst)
        await _retire(client, application, fil_officer, first["id"])
        second = await _draft(client, application, fil_analyst)
        assert second["id"] != first["id"]
        await _retire(client, application, fil_officer, second["id"])

    async def test_references_are_sequential_within_the_year(self, app, fil_analyst, fil_officer):
        application, client = app
        first = await _draft(client, application, fil_analyst)
        await _retire(client, application, fil_officer, first["id"])
        second = await _draft(client, application, fil_analyst)
        await _retire(client, application, fil_officer, second["id"])

        year = datetime.now(UTC).year
        assert first["filing_ref"].startswith(f"STR-{year}-")
        assert int(second["filing_ref"].split("-")[-1]) == (
            int(first["filing_ref"].split("-")[-1]) + 1
        )

    async def test_the_filing_snapshots_the_evidence_it_was_based_on(
        self, app, fil_analyst, fil_officer
    ):
        """A copy of the hash, not a pointer to it.

        The alert can be re-screened; what was filed cannot change.
        """
        application, client = app
        filing = await _draft(client, application, fil_analyst)
        assert filing["evidence_hash"] == "0" * 64
        await _retire(client, application, fil_officer, filing["id"])


# ══════════════════════════════════════════════════════════════════════
#  Maker-checker
# ══════════════════════════════════════════════════════════════════════


class TestMakerChecker:
    async def test_the_drafter_cannot_approve_their_own_filing(self, app, fil_officer, fil_admin):
        """Drafted by an officer, so the role floor is not what refuses it.

        An officer can approve filings in general; this one is refused
        because it is theirs. Drafting it as an analyst would prove only
        that an analyst cannot approve anything.
        """
        application, client = app
        filing = await _draft(client, application, fil_officer)
        as_user(application, fil_officer)
        await client.post(f"{PREFIX}/{filing['id']}/submit-for-approval")

        response = await client.post(f"{PREFIX}/{filing['id']}/approve", json={"reason": ""})
        assert response.status_code == 403
        assert "second person" in response.text

        await _retire(client, application, fil_admin, filing["id"])

    async def test_an_unapproved_filing_cannot_be_recorded_as_transmitted(
        self, app, fil_analyst, fil_officer
    ):
        application, client = app
        filing = await _draft(client, application, fil_analyst)
        as_user(application, fil_officer)
        response = await client.post(f"{PREFIX}/{filing['id']}/submitted", json={})
        assert response.status_code == 409
        assert "unapproved" in response.text
        await _retire(client, application, fil_officer, filing["id"])

    async def test_a_rejection_must_say_why(self, app, fil_analyst, fil_officer):
        application, client = app
        filing = await _draft(client, application, fil_analyst, filing_type="ctr")
        as_user(application, fil_officer)
        response = await client.post(f"{PREFIX}/{filing['id']}/reject", json={"reason": "no"})
        assert response.status_code == 422
        await _retire(client, application, fil_officer, filing["id"])

    async def test_the_full_path_from_draft_to_submitted(self, app, fil_analyst, fil_officer):
        application, client = app
        filing = await _draft(client, application, fil_analyst, alert_id=ALERT_LIFECYCLE_ID)

        as_user(application, fil_analyst)
        staged = await client.post(f"{PREFIX}/{filing['id']}/submit-for-approval")
        assert staged.json()["filing"]["status"] == "pending_approval"

        as_user(application, fil_officer)
        approved = await client.post(
            f"{PREFIX}/{filing['id']}/approve", json={"reason": "Reviewed the evidence."}
        )
        assert approved.status_code == 200, approved.text
        body = approved.json()["filing"]
        assert body["status"] == "approved"
        assert body["approved_by"] == fil_officer.id
        assert body["is_submittable"] is True

        submitted = await client.post(
            f"{PREFIX}/{filing['id']}/submitted", json={"regulator_ack_ref": "BFIU-ACK-0001"}
        )
        assert submitted.status_code == 200, submitted.text
        final = submitted.json()["filing"]
        assert final["status"] == "submitted"
        assert final["regulator_ack_ref"] == "BFIU-ACK-0001"
        assert final["submitted_at"] is not None

    async def test_a_submitted_filing_awaits_nobody(self, app, fil_officer):
        """``awaiting_my_approval`` is a work queue, not a filter on type."""
        application, client = app
        as_user(application, fil_officer)
        response = await client.get(
            PREFIX, params={"alert_id": ALERT_LIFECYCLE_ID, "awaiting_my_approval": True}
        )
        assert response.status_code == 200
        assert response.json()["filings"] == []


# ══════════════════════════════════════════════════════════════════════
#  Export
# ══════════════════════════════════════════════════════════════════════


class TestExport:
    @pytest_asyncio.fixture(loop_scope="session")
    async def approved_filing(self, app, fil_analyst, fil_officer) -> dict:
        """One approved CTR for the whole group, created once.

        Written to find an existing one first, because the fixture is
        function-scoped: drafting a second CTR on this alert is exactly
        what the service refuses.
        """
        application, client = app
        as_user(application, fil_analyst)
        found = await client.get(PREFIX, params={"alert_id": ALERT_EXPORT_ID, "filing_type": "ctr"})
        live = [row for row in found.json()["filings"] if row["status"] != "rejected"]
        if live:
            return live[0]

        filing = await _draft(
            client, application, fil_analyst, alert_id=ALERT_EXPORT_ID, filing_type="ctr"
        )
        as_user(application, fil_analyst)
        await client.post(f"{PREFIX}/{filing['id']}/submit-for-approval")
        as_user(application, fil_officer)
        approved = await client.post(
            f"{PREFIX}/{filing['id']}/approve", json={"reason": "Reviewed the evidence."}
        )
        assert approved.status_code == 200, approved.text
        return approved.json()["filing"]

    @pytest.mark.parametrize("export_format", ["xml", "csv", "pdf"])
    async def test_every_format_produces_a_document(
        self, app, fil_analyst, approved_filing, export_format: str
    ):
        application, client = app
        as_user(application, fil_analyst)
        response = await client.post(f"{PREFIX}/{approved_filing['id']}/export/{export_format}")
        assert response.status_code == 200, response.text
        export = response.json()["export"]
        assert export["byte_size"] > 0
        assert len(export["content_sha256"]) == 64

    async def test_the_stored_bytes_are_returned_on_every_later_export(
        self, app, fil_analyst, approved_filing
    ):
        """The regulator holds the first document, so a re-export must not re-render.

        Checked on the row's identity, not only on its bytes: the
        renderers are deterministic, so identical bytes would say nothing
        about whether a second artefact had been produced.
        """
        application, client = app
        as_user(application, fil_analyst)
        first = (await client.post(f"{PREFIX}/{approved_filing['id']}/export/xml")).json()
        second = (await client.post(f"{PREFIX}/{approved_filing['id']}/export/xml")).json()
        assert first["export"]["id"] == second["export"]["id"]
        assert first["export"]["rendered_at"] == second["export"]["rendered_at"]

    async def test_the_download_serves_the_bytes_with_their_checksum(
        self, app, fil_analyst, approved_filing
    ):
        application, client = app
        as_user(application, fil_analyst)
        metadata = (await client.post(f"{PREFIX}/{approved_filing['id']}/export/xml")).json()[
            "export"
        ]

        response = await client.get(f"{PREFIX}/{approved_filing['id']}/export/xml")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("application/xml")
        assert approved_filing["filing_ref"] in response.headers["content-disposition"]
        assert response.headers["x-content-sha256"] == metadata["content_sha256"]
        # The header is not taken on trust: the bytes are hashed again here.
        assert hashlib.sha256(response.content).hexdigest() == metadata["content_sha256"]

    async def test_the_document_carries_the_filing_and_its_transactions(
        self, app, fil_analyst, approved_filing
    ):
        application, client = app
        as_user(application, fil_analyst)
        await client.post(f"{PREFIX}/{approved_filing['id']}/export/xml")
        document = (
            await client.get(f"{PREFIX}/{approved_filing['id']}/export/xml")
        ).content.decode()

        assert approved_filing["filing_ref"] in document
        assert ACCOUNT in document
        assert TXN_IDS[0] in document
        # Escaped, not raw, and not dropped either.
        assert "Padma Traders &amp; Co &lt;Ltd&gt;" in document
        # Money as an exact decimal string: no float ever touches it.
        assert "950000.00" in document

    async def test_the_export_records_which_template_version_produced_it(
        self, app, fil_analyst, approved_filing, session
    ):
        application, client = app
        as_user(application, fil_analyst)
        export = (await client.post(f"{PREFIX}/{approved_filing['id']}/export/csv")).json()[
            "export"
        ]
        assert export["template_version_id"]

        stored = await session.scalar(select(FilingExport).where(FilingExport.id == export["id"]))
        assert stored is not None
        assert stored.template_version_id == export["template_version_id"]
        assert hashlib.sha256(stored.content).hexdigest() == export["content_sha256"]

    async def test_the_filing_detail_lists_its_artefacts_without_their_bytes(
        self, app, fil_analyst, approved_filing
    ):
        application, client = app
        as_user(application, fil_analyst)
        await client.post(f"{PREFIX}/{approved_filing['id']}/export/pdf")
        response = await client.get(f"{PREFIX}/{approved_filing['id']}")
        assert response.status_code == 200
        exports = response.json()["exports"]
        assert exports
        for export in exports:
            assert "content" not in export
            assert export["byte_size"] > 0

    async def test_a_rejected_filing_has_no_document(self, app, fil_analyst, fil_officer):
        application, client = app
        filing = await _draft(client, application, fil_analyst)
        await _retire(client, application, fil_officer, filing["id"])
        as_user(application, fil_analyst)
        response = await client.post(f"{PREFIX}/{filing['id']}/export/xml")
        assert response.status_code == 409
        assert "rejected" in response.text


# ══════════════════════════════════════════════════════════════════════
#  Template administration
# ══════════════════════════════════════════════════════════════════════


class TestTemplateAdministration:
    async def test_a_second_template_for_one_obligation_is_refused(self, app, fil_admin):
        """One template per (type, format), so provenance has a single answer."""
        application, client = app
        as_user(application, fil_admin)
        response = await client.post(
            f"{PREFIX}/templates",
            json={
                "code": "TEST-FIL-DUP",
                "name": "Duplicate",
                "filing_type": "str",
                "export_format": "xml",
            },
        )
        assert response.status_code == 409
        assert "already exists" in response.text

    async def test_an_invalid_body_is_refused_with_every_problem_at_once(self, app, fil_admin):
        """Not the first problem: an editor should fix them in one pass."""
        application, client = app
        as_user(application, fil_admin)
        response = await client.post(
            f"{PREFIX}/templates/STR-XML/versions",
            json={
                "body": {
                    "header": [
                        # A transaction field in the header, an element
                        # name XML will not accept, and a source that is
                        # not in the catalogue at all.
                        {"key": "bad name", "label": "Bad", "source": "txn.amount"},
                        {"key": "unknown", "label": "Unknown", "source": "customer.secret"},
                    ],
                    "rows": [],
                },
                "notes": "Deliberately wrong.",
            },
        )
        assert response.status_code == 422
        problems = response.json()["error"]["details"]["problems"]
        assert len(problems) >= 3

    async def test_the_author_cannot_put_their_own_version_in_force(
        self, app, fil_admin, fil_officer
    ):
        """Authored by an admin, who outranks the approver floor.

        So the refusal cannot come from the role: it has to come from the
        maker-checker rule, which is what this asserts. The body is the
        shipped one unchanged — under test is the approval path, not the
        content.
        """
        application, client = app
        as_user(application, fil_admin)
        body = default_body(FilingType.STR, ExportFormat.XML).model_dump(mode="json")
        authored = await client.post(
            f"{PREFIX}/templates/STR-XML/versions",
            json={"body": body, "notes": "No change; exercising the approval path."},
        )
        assert authored.status_code == 201, authored.text
        version = authored.json()["version"]
        assert version["status"] == "pending"
        assert version["valid_from"] is None  # a pending version renders nothing

        refused = await client.post(
            f"{PREFIX}/templates/versions/{version['id']}/activate", json={"reason": ""}
        )
        assert refused.status_code == 403
        assert "second person" in refused.text

        # And a second person can.
        as_user(application, fil_officer)
        activated = await client.post(
            f"{PREFIX}/templates/versions/{version['id']}/activate",
            json={"reason": "Reviewed against the schema."},
        )
        assert activated.status_code == 200, activated.text
        assert activated.json()["version"]["status"] == "active"
        assert activated.json()["version"]["valid_from"] is not None

    async def test_activating_closed_the_previous_version_at_the_same_instant(
        self, app, fil_analyst
    ):
        """No instant belongs to two versions, and none to neither.

        Reads back the history the previous test created rather than
        building a third version, which would prove the same thing twice.
        """
        application, client = app
        as_user(application, fil_analyst)
        response = await client.get(f"{PREFIX}/templates/STR-XML/versions")
        versions = sorted(response.json()["versions"], key=lambda row: row["version"])
        current, previous = versions[-1], versions[-2]
        assert current["status"] == "active"
        assert previous["status"] == "superseded"
        assert previous["valid_to"] == current["valid_from"]
        assert current["valid_to"] is None

    async def test_the_author_cannot_reject_their_own_version_either(
        self, app, fil_admin, fil_officer
    ):
        """Withdrawing a draft is reasonable; recording it as a review is not."""
        application, client = app
        as_user(application, fil_admin)
        authored = await client.post(
            f"{PREFIX}/templates/STR-CSV/versions",
            json={
                "body": default_body(FilingType.STR, ExportFormat.CSV).model_dump(mode="json"),
                "notes": "Authored so that it can be refused.",
            },
        )
        assert authored.status_code == 201, authored.text
        version_id = authored.json()["version"]["id"]

        refused = await client.post(
            f"{PREFIX}/templates/versions/{version_id}/reject",
            json={"reason": "Changed my mind about this one."},
        )
        assert refused.status_code == 403

        as_user(application, fil_officer)
        rejected = await client.post(
            f"{PREFIX}/templates/versions/{version_id}/reject",
            json={"reason": "Duplicate of the version already in force."},
        )
        assert rejected.status_code == 200, rejected.text
        assert rejected.json()["version"]["status"] == "rejected"
        assert rejected.json()["version"]["valid_from"] is None

    async def test_a_preview_renders_the_sample_without_storing_anything(self, app, fil_admin):
        application, client = app
        as_user(application, fil_admin)
        response = await client.post(
            f"{PREFIX}/templates/preview",
            json={
                "body": default_body(FilingType.STR, ExportFormat.XML).model_dump(mode="json"),
                "export_format": "xml",
            },
        )
        assert response.status_code == 200, response.text
        assert response.headers["x-preview-sample"] == "true"
        # Every identifier in the sample carries a prefix, so a preview
        # can never be mistaken for a real document.
        assert "SAMPLE" in response.content.decode()

    async def test_a_preview_can_use_a_real_filing(self, app, fil_admin, fil_analyst, fil_officer):
        """The useful case: a real filing is where a KYC gap shows up."""
        application, client = app
        filing = await _draft(client, application, fil_analyst, alert_id=ALERT_TEMPLATE_ID)
        as_user(application, fil_admin)
        response = await client.post(
            f"{PREFIX}/templates/preview",
            json={
                "body": default_body(FilingType.STR, ExportFormat.CSV).model_dump(mode="json"),
                "export_format": "csv",
                "filing_id": filing["id"],
            },
        )
        assert response.status_code == 200, response.text
        assert response.headers["x-preview-sample"] == "false"
        assert filing["filing_ref"] in response.content.decode("utf-8-sig")
        await _retire(client, application, fil_officer, filing["id"])

    async def test_a_template_out_of_use_produces_nothing(self, app, fil_officer, fil_analyst):
        """Switched off, then back on again.

        A template is put out of use when its schema is under review, and
        while it is, the honest answer to an export request is a refusal
        rather than a document built from a template nobody trusts.
        """
        application, client = app
        as_user(application, fil_officer)
        off = await client.patch(
            f"{PREFIX}/templates/STR-XML/enabled",
            json={"enabled": False, "reason": "Suspended while the schema is reviewed."},
        )
        assert off.status_code == 200, off.text
        assert off.json()["template"]["is_enabled"] is False

        filing = await _draft(client, application, fil_analyst, alert_id=ALERT_TEMPLATE_ID)
        as_user(application, fil_analyst)
        refused = await client.post(f"{PREFIX}/{filing['id']}/export/xml")
        assert refused.status_code == 409
        assert "out of use" in refused.text

        as_user(application, fil_officer)
        back_on = await client.patch(
            f"{PREFIX}/templates/STR-XML/enabled",
            json={"enabled": True, "reason": "Schema review completed."},
        )
        assert back_on.status_code == 200, back_on.text
        assert back_on.json()["template"]["is_enabled"] is True
        await _retire(client, application, fil_officer, filing["id"])

    async def test_switching_a_template_off_needs_a_reason(self, app, fil_officer):
        application, client = app
        as_user(application, fil_officer)
        response = await client.patch(
            f"{PREFIX}/templates/STR-CSV/enabled",
            json={"enabled": False, "reason": "why"},
        )
        assert response.status_code == 422


class TestDocumentHeadersAreReadableCrossOrigin:
    """The console is served from another origin to the API.

    A header that is not listed in the CORS ``expose_headers`` is not an
    error in the browser — it reads as *absent*. The download screen would
    then check a document against a missing checksum, find nothing to
    disagree with, and report that the file matched its record. A control
    that silently does nothing is worse than no control, because somebody
    relies on it, so the exposure is asserted here rather than assumed.
    """

    async def test_the_checksum_and_filename_headers_are_exposed(self, app):
        application, _client = app
        exposed = _cors_option(application, "expose_headers")
        assert CONTENT_SHA256_HEADER in exposed
        assert CONTENT_DISPOSITION_HEADER in exposed

    async def test_the_preview_headers_are_exposed(self, app):
        application, _client = app
        exposed = _cors_option(application, "expose_headers")
        # The template editor reads both to warn that a convincing preview
        # came from fictional data, and which characters a format dropped.
        assert PREVIEW_SAMPLE_HEADER in exposed
        assert PREVIEW_SUBSTITUTIONS_HEADER in exposed


def _cors_option(application, name: str) -> list[str]:
    """One keyword argument of the app's CORS middleware."""
    for middleware in application.user_middleware:
        if middleware.cls is CORSMiddleware:
            return list(middleware.kwargs[name])
    raise AssertionError("the application has no CORS middleware")
