"""The regulator's side of a filing, over HTTP and against PostgreSQL.

The checks themselves are unit-tested without a database. What only this
suite can show is the part that depends on the schema and the routing:

* ``GET /filings/outstanding`` is reachable at all — it is a literal path
  declared before ``/{filing_id}``, and getting that order wrong turns it
  into a 404 that no unit test would notice;
* the deadline really is written at submission, by the submission
  endpoint, rather than derived when somebody reads the row;
* the log and the denormalised ``ack_state`` are written in one
  transaction, so the column never disagrees with the thread;
* the ``CHECK`` constraints behind the service refuse the same payloads
  the service refuses, which is what makes the service's checks a
  convenience rather than the only guard;
* a rejection emits a notification, and nothing else does;
* ``raise_overdue`` produces one notification per filing per day however
  many times the daily job runs.

Each class works on an alert of its own: a live filing occupies its
(alert, type) pair, and every filing here is left submitted on purpose.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, func, select, text, update

from src.alerts.filing_models import Filing, FilingAcknowledgement
from src.alerts.models import Alert, RuleHitRecord
from src.audit.constants import AuditAction
from src.audit.models import AuditEntry
from src.auth.constants import UserRole
from src.auth.dependencies import current_user
from src.auth.models import User
from src.auth.security import hash_password
from src.config import Settings
from src.constants import RiskLevel, Typology
from src.database import build_engine, build_session_factory
from src.main import create_app
from src.notifications.constants import ChannelKind, NotificationEvent
from src.notifications.models import NotificationChannel, NotificationDelivery
from src.screening.constants import Channel, TxnType
from src.screening.models import Customer, Transaction

pytestmark = [
    pytest.mark.integration,
    pytest.mark.asyncio(loop_scope="session"),
]

PASSWORD = "Str0ng#Passw0rd!"
PREFIX = "/api/v1/filings"

ACCOUNT = "ACC-ACK-01"
CUSTOMER = "CUS-ACK-01"
AS_OF = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)

ALERT_THREAD_ID = "ALTACKTEST00001"  # acknowledged, then queried
ALERT_REJECT_ID = "ALTACKTEST00002"  # rejected by the regulator, terminal
ALERT_GUARD_ID = "ALTACKTEST00003"  # never transmitted
ALERT_OVERDUE_ID = "ALTACKTEST00004"  # backdated so it is past its deadline
ALERT_IDS = (ALERT_THREAD_ID, ALERT_REJECT_ID, ALERT_GUARD_ID, ALERT_OVERDUE_ID)
TXN_IDS = ("TXN-ACK-001", "TXN-ACK-002", "TXN-ACK-003")

#: A subscriber has to exist for anything to be queued: the emitter
#: writes one row per subscribed channel and nothing at all when there
#: are none. A webhook pointed at a sink nobody serves is enough — the
#: worker is not running in these tests, so the row is never delivered.
CHANNEL_NAME = "ack-test-sink"


@pytest_asyncio.fixture(scope="module", loop_scope="session", autouse=True)
async def _clean_up(db_settings) -> AsyncIterator[None]:
    """Remove this module's rows on the way out.

    These tests commit, because each request opens its own session, so
    the per-test rollback cannot undo them. Acknowledgements are deleted
    before filings: the log pins its filing with ``ON DELETE RESTRICT``,
    which is the right constraint — correspondence that loses the filing
    it belongs to answers nothing.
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
                delete(FilingAcknowledgement).where(FilingAcknowledgement.filing_id.in_(filing_ids))
            )
            await cleanup.execute(
                delete(NotificationDelivery).where(NotificationDelivery.entity_id.in_(filing_ids))
            )
        await cleanup.execute(delete(Filing).where(Filing.alert_id.in_(ALERT_IDS)))
        await cleanup.execute(delete(RuleHitRecord).where(RuleHitRecord.alert_id.in_(ALERT_IDS)))
        await cleanup.execute(delete(Alert).where(Alert.id.in_(ALERT_IDS)))
        await cleanup.execute(delete(Transaction).where(Transaction.account_no == ACCOUNT))
        await cleanup.execute(delete(Customer).where(Customer.customer_id == CUSTOMER))
        await cleanup.execute(
            delete(NotificationChannel).where(NotificationChannel.name == CHANNEL_NAME)
        )
        await cleanup.execute(
            update(User).where(User.email.like("ack-%@example.com")).values(is_active=False)
        )
        await cleanup.commit()
    await engine.dispose()


async def _user(session, settings: Settings, role: UserRole, email: str) -> User:
    existing = await session.scalar(select(User).where(User.email == email))
    if existing is not None:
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
async def ack_analyst(session, db_settings) -> User:
    return await _user(session, db_settings, UserRole.ANALYST, "ack-analyst@example.com")


@pytest_asyncio.fixture(loop_scope="session")
async def ack_officer(session, db_settings) -> User:
    return await _user(session, db_settings, UserRole.COMPLIANCE_OFFICER, "ack-officer@example.com")


@pytest_asyncio.fixture(loop_scope="session", autouse=True)
async def subscribed_channel(session, ack_officer) -> NotificationChannel:
    """One enabled webhook subscribed to the two acknowledgement events."""
    existing = await session.scalar(
        select(NotificationChannel).where(NotificationChannel.name == CHANNEL_NAME)
    )
    if existing is not None:
        return existing
    channel = NotificationChannel(
        name=CHANNEL_NAME,
        kind=ChannelKind.WEBHOOK,
        enabled=True,
        events=[
            NotificationEvent.FILING_REGULATOR_REJECTED.value,
            NotificationEvent.FILING_ACK_OVERDUE.value,
        ],
        config={"url": "http://127.0.0.1:9/ack-sink"},
        created_by=ack_officer.id,
    )
    session.add(channel)
    await session.commit()
    return channel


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


@pytest_asyncio.fixture(loop_scope="session", autouse=True)
async def alerts_under_test(session) -> None:
    """Four alerts over one customer, each able to carry an STR."""
    existing = await session.scalar(select(Alert).where(Alert.id == ALERT_THREAD_ID))
    if existing is not None:
        return

    session.add(
        Customer(
            customer_id=CUSTOMER,
            full_name="Nasrin Akter Chowdhury",
            account_opened_at=AS_OF,
            kyc_risk_rating=RiskLevel.HIGH,
            occupation="Garment supplier",
            declared_monthly_income=Decimal("150000.00"),
            is_pep=False,
            country="BD",
            national_id="SYN1122334455",
            date_of_birth=datetime(1982, 7, 4, tzinfo=UTC).date(),
            branch_code="0007",
            is_synthetic=True,
        )
    )
    for index, txn_id in enumerate(TXN_IDS, start=1):
        session.add(
            Transaction(
                txn_id=txn_id,
                occurred_at=datetime(2026, 5, 28 + index, 11, 0, tzinfo=UTC),
                account_no=ACCOUNT,
                customer_id=CUSTOMER,
                amount=Decimal("880000.00"),
                txn_type=TxnType.CASH_DEPOSIT,
                channel=Channel.BRANCH,
                counterparty_country="BD",
                counterparty_name="Jamuna Fabrics",
                branch_code="0007",
                narration="Cash deposit, counter 1",
                is_synthetic=True,
            )
        )

    for position, alert_id in enumerate(ALERT_IDS):
        session.add(
            Alert(
                id=alert_id,
                account_no=ACCOUNT,
                customer_id=CUSTOMER,
                as_of=AS_OF,
                txn_ids=list(TXN_IDS),
                rule_ids=["R001", "R002"],
                total_score=72,
                risk_level=RiskLevel.HIGH,
                requires_ctr=True,
                requires_str=True,
                evidence_hash=f"a{position}" * 32,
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


async def _submitted_filing(
    client, application, analyst: User, officer: User, alert_id: str
) -> dict:
    """Drive one filing all the way to transmitted.

    Through the real endpoints rather than by inserting a row: the point
    of several assertions below is that ``POST /submitted`` is what writes
    the deadline, and a hand-built row would skip exactly that.
    """
    as_user(application, analyst)
    drafted = await client.post(
        PREFIX,
        json={
            "alert_id": alert_id,
            "filing_type": "str",
            "narrative_text": "Three sub-threshold cash deposits over three days.",
        },
    )
    assert drafted.status_code == 201, drafted.text
    filing_id = drafted.json()["filing"]["id"]

    staged = await client.post(f"{PREFIX}/{filing_id}/submit-for-approval")
    assert staged.status_code == 200, staged.text

    as_user(application, officer)
    approved = await client.post(
        f"{PREFIX}/{filing_id}/approve", json={"reason": "Reviewed the evidence."}
    )
    assert approved.status_code == 200, approved.text

    sent = await client.post(f"{PREFIX}/{filing_id}/submitted", json={})
    assert sent.status_code == 200, sent.text
    return sent.json()["filing"]


def _iso(moment: datetime) -> str:
    return moment.isoformat()


class TestSubmissionOpensTheClock:
    async def test_transmission_sets_the_state_and_the_deadline(
        self, app, ack_analyst, ack_officer, db_settings
    ) -> None:
        """Both written by the submission, not derived on read.

        `ack_due_at` is the agreement made at that moment. Deriving it
        later from the current setting would let a configuration change
        rewrite the history of what was agreed.
        """
        application, client = app
        filing = await _submitted_filing(
            client, application, ack_analyst, ack_officer, ALERT_THREAD_ID
        )

        assert filing["ack_state"] == "awaiting"
        assert filing["ack_state_label"] == "Awaiting acknowledgement"
        assert filing["is_outstanding"] is True
        assert filing["acknowledged_at"] is None

        submitted_at = datetime.fromisoformat(filing["submitted_at"])
        due_at = datetime.fromisoformat(filing["ack_due_at"])
        assert due_at - submitted_at == timedelta(days=db_settings.filing_ack_sla_days)

    async def test_it_appears_on_the_outstanding_list(self, app, ack_analyst) -> None:
        """Also the test that the route is reachable.

        ``/outstanding`` is a literal path that has to be declared before
        ``/{filing_id}``; declared after it, every request here would be
        read as a filing id and answered 404.
        """
        application, client = app
        as_user(application, ack_analyst)
        response = await client.get(f"{PREFIX}/outstanding")
        assert response.status_code == 200, response.text

        body = response.json()
        refs = {row["filing"]["alert_id"] for row in body["filings"]}
        assert ALERT_THREAD_ID in refs
        assert body["total"] == len(body["filings"])

    async def test_the_list_is_oldest_first(self, app, ack_analyst) -> None:
        """The order somebody working the list actually wants."""
        application, client = app
        as_user(application, ack_analyst)
        body = (await client.get(f"{PREFIX}/outstanding")).json()
        sent = [row["filing"]["submitted_at"] for row in body["filings"]]
        assert sent == sorted(sent)


class TestRecordingAResponse:
    async def test_an_analyst_may_read_the_thread_but_not_write_to_it(
        self, app, ack_analyst
    ) -> None:
        """Reading is analyst work — they have to see what was asked.

        Recording is the officer's: they are the counterparty to the
        regulator and the person accountable for the answer.
        """
        application, client = app
        as_user(application, ack_analyst)
        filing_id = await _filing_id(client, ALERT_THREAD_ID)

        assert (await client.get(f"{PREFIX}/{filing_id}/acknowledgements")).status_code == 200
        refused = await client.post(
            f"{PREFIX}/{filing_id}/acknowledgements",
            json={
                "state": "acknowledged",
                "received_at": _iso(datetime.now(tz=UTC)),
                "reference": "BFIU/STR/2026/0001",
            },
        )
        assert refused.status_code == 403, refused.text

    async def test_an_acknowledgement_updates_the_row_and_the_thread_together(
        self, app, ack_officer, session
    ) -> None:
        application, client = app
        as_user(application, ack_officer)
        filing_id = await _filing_id(client, ALERT_THREAD_ID)
        # Derived from the filing rather than from "yesterday": the
        # submission happened moments ago in this suite, and a response
        # dated before it is refused — correctly — by the service.
        # The submission instant itself: in this suite it is seconds old,
        # so "yesterday" would predate it and "in a moment" would be in
        # the future. Both boundaries are allowed deliberately.
        received = datetime.fromisoformat(
            (await client.get(f"{PREFIX}/{filing_id}")).json()["filing"]["submitted_at"]
        )

        response = await client.post(
            f"{PREFIX}/{filing_id}/acknowledgements",
            json={
                "state": "acknowledged",
                "received_at": _iso(received),
                "reference": "BFIU/STR/2026/0001",
                "note": "Receipt confirmed by return letter.",
            },
        )
        assert response.status_code == 201, response.text
        entry = response.json()["acknowledgement"]
        assert entry["state"] == "acknowledged"
        assert entry["reference"] == "BFIU/STR/2026/0001"
        # Their date and ours are both stored, and they differ.
        assert entry["received_at"] != entry["recorded_at"]

        filing = (await client.get(f"{PREFIX}/{filing_id}")).json()["filing"]
        assert filing["ack_state"] == "acknowledged"
        assert filing["is_outstanding"] is False
        assert filing["acknowledged_at"] is not None
        # The reference is promoted onto the filing, so the list view can
        # show it without reading the thread for every row.
        assert filing["regulator_ack_ref"] == "BFIU/STR/2026/0001"
        # The filing's own status is untouched: it was submitted, and a
        # reply from the regulator does not change what we did.
        assert filing["status"] == "submitted"

    async def test_an_answered_filing_leaves_the_outstanding_list(self, app, ack_officer) -> None:
        application, client = app
        as_user(application, ack_officer)
        body = (await client.get(f"{PREFIX}/outstanding")).json()
        assert ALERT_THREAD_ID not in {row["filing"]["alert_id"] for row in body["filings"]}

    async def test_a_later_query_reopens_it_and_appends(self, app, ack_officer) -> None:
        """A regulator that accepts a report and queries it a week later is
        ordinary. The thread keeps both letters."""
        application, client = app
        as_user(application, ack_officer)
        filing_id = await _filing_id(client, ALERT_THREAD_ID)

        response = await client.post(
            f"{PREFIX}/{filing_id}/acknowledgements",
            json={
                "state": "queried",
                "received_at": _iso(datetime.now(tz=UTC)),
                "note": "Asked for the account opening file and the KYC refresh.",
            },
        )
        assert response.status_code == 201, response.text

        thread = (await client.get(f"{PREFIX}/{filing_id}/acknowledgements")).json()
        assert [row["state"] for row in thread["acknowledgements"]] == ["acknowledged", "queried"]

        filing = (await client.get(f"{PREFIX}/{filing_id}")).json()["filing"]
        assert filing["ack_state"] == "queried"
        assert filing["is_outstanding"] is True
        # Cleared, because the question is open again: "when did they
        # accept this?" has no answer while a query is outstanding.
        assert filing["acknowledged_at"] is None

    async def test_the_response_is_audited_with_the_logging_delay(
        self, app, ack_officer, session
    ) -> None:
        """How long it sat before somebody typed it in.

        A letter logged three weeks after it arrived is a control weakness
        of a different kind, and this payload is where it is visible.
        """
        application, client = app
        as_user(application, ack_officer)
        filing_id = await _filing_id(client, ALERT_THREAD_ID)

        entry = await session.scalar(
            select(AuditEntry)
            .where(
                AuditEntry.action == AuditAction.FILING_ACKNOWLEDGEMENT_RECORDED,
                AuditEntry.entity_id == filing_id,
            )
            .order_by(AuditEntry.sequence.desc())
            .limit(1)
        )
        assert entry is not None
        assert entry.payload["state"] == "queried"
        assert entry.payload["logged_after_days"] >= 0


class TestRefusals:
    async def test_nothing_can_answer_a_filing_that_was_never_sent(
        self, app, ack_analyst, ack_officer
    ) -> None:
        application, client = app
        as_user(application, ack_analyst)
        drafted = await client.post(
            PREFIX,
            json={
                "alert_id": ALERT_GUARD_ID,
                "filing_type": "str",
                "narrative_text": "Three sub-threshold cash deposits over three days.",
            },
        )
        assert drafted.status_code == 201, drafted.text
        filing_id = drafted.json()["filing"]["id"]

        as_user(application, ack_officer)
        response = await client.post(
            f"{PREFIX}/{filing_id}/acknowledgements",
            json={
                "state": "acknowledged",
                "received_at": _iso(datetime.now(tz=UTC)),
                "reference": "BFIU/STR/2026/0002",
            },
        )
        assert response.status_code == 409, response.text
        assert "never sent" in response.text

    async def test_an_outcome_without_a_reference_is_refused(self, app, ack_officer) -> None:
        application, client = app
        as_user(application, ack_officer)
        filing_id = await _filing_id(client, ALERT_THREAD_ID)
        response = await client.post(
            f"{PREFIX}/{filing_id}/acknowledgements",
            json={"state": "acknowledged", "received_at": _iso(datetime.now(tz=UTC))},
        )
        assert response.status_code == 422, response.text
        assert "reference" in response.text

    async def test_a_query_without_detail_is_refused(self, app, ack_officer) -> None:
        application, client = app
        as_user(application, ack_officer)
        filing_id = await _filing_id(client, ALERT_THREAD_ID)
        response = await client.post(
            f"{PREFIX}/{filing_id}/acknowledgements",
            json={
                "state": "queried",
                "received_at": _iso(datetime.now(tz=UTC)),
                "note": "called",
            },
        )
        assert response.status_code == 422, response.text

    async def test_awaiting_cannot_be_logged_as_a_response(self, app, ack_officer) -> None:
        application, client = app
        as_user(application, ack_officer)
        filing_id = await _filing_id(client, ALERT_THREAD_ID)
        response = await client.post(
            f"{PREFIX}/{filing_id}/acknowledgements",
            json={
                "state": "awaiting",
                "received_at": _iso(datetime.now(tz=UTC)),
                "reference": "BFIU/STR/2026/0003",
            },
        )
        assert response.status_code == 422, response.text

    async def test_a_future_date_is_refused(self, app, ack_officer) -> None:
        application, client = app
        as_user(application, ack_officer)
        filing_id = await _filing_id(client, ALERT_THREAD_ID)
        response = await client.post(
            f"{PREFIX}/{filing_id}/acknowledgements",
            json={
                "state": "acknowledged",
                "received_at": _iso(datetime.now(tz=UTC) + timedelta(days=2)),
                "reference": "BFIU/STR/2026/0004",
            },
        )
        assert response.status_code == 422, response.text
        assert "future" in response.text

    async def test_a_date_before_the_submission_is_refused(self, app, ack_officer) -> None:
        application, client = app
        as_user(application, ack_officer)
        filing_id = await _filing_id(client, ALERT_THREAD_ID)
        response = await client.post(
            f"{PREFIX}/{filing_id}/acknowledgements",
            json={
                "state": "acknowledged",
                "received_at": _iso(datetime(2026, 1, 1, tzinfo=UTC)),
                "reference": "BFIU/STR/2026/0005",
            },
        )
        assert response.status_code == 422, response.text
        assert "predate" in response.text

    async def test_the_database_refuses_a_referenceless_outcome_too(
        self, app, ack_analyst, ack_officer, session
    ) -> None:
        """The service's check is a convenience; this is the guard.

        Inserted with raw SQL, bypassing the service entirely, so what is
        being tested is the ``CHECK`` constraint rather than the Python
        that normally runs in front of it.
        """
        application, client = app
        as_user(application, ack_analyst)
        filing_id = await _filing_id(client, ALERT_THREAD_ID)
        with pytest.raises(Exception, match="ack_outcome_requires_reference"):
            await session.execute(
                text(
                    "INSERT INTO aml_core.filing_acknowledgements "
                    "(id, filing_id, state, reference, note, received_at, recorded_at, "
                    "recorded_by) "
                    "VALUES (:id, :filing_id, 'acknowledged', NULL, '', now(), now(), :actor)"
                ),
                {"id": "ACKRAW000000001", "filing_id": filing_id, "actor": ack_officer.id},
            )
        await session.rollback()


class TestRejection:
    async def test_a_rejection_is_terminal_and_tells_somebody(
        self, app, ack_analyst, ack_officer, session
    ) -> None:
        """Three facts in one test, because they are one event.

        The filing stays ``submitted`` — it was sent, and a refusal does
        not unsend it. A notification is emitted, because a refused
        filing is an unmet obligation nobody is otherwise watching. And
        the thread closes: a refused report is re-filed as a new one, so
        the record of what was originally sent stays exactly as sent.
        """
        application, client = app
        filing = await _submitted_filing(
            client, application, ack_analyst, ack_officer, ALERT_REJECT_ID
        )
        filing_id = filing["id"]

        as_user(application, ack_officer)
        response = await client.post(
            f"{PREFIX}/{filing_id}/acknowledgements",
            json={
                "state": "rejected",
                "received_at": _iso(datetime.now(tz=UTC)),
                "reference": "BFIU/STR/2026/0099",
                "note": "Narrative did not identify the source of funds.",
            },
        )
        assert response.status_code == 201, response.text

        refreshed = (await client.get(f"{PREFIX}/{filing_id}")).json()["filing"]
        assert refreshed["status"] == "submitted"
        assert refreshed["ack_state"] == "rejected"
        assert refreshed["is_outstanding"] is False

        queued = await session.scalar(
            select(func.count())
            .select_from(NotificationDelivery)
            .where(
                NotificationDelivery.entity_id == filing_id,
                NotificationDelivery.event == NotificationEvent.FILING_REGULATOR_REJECTED,
            )
        )
        assert queued == 1

        again = await client.post(
            f"{PREFIX}/{filing_id}/acknowledgements",
            json={
                "state": "queried",
                "received_at": _iso(datetime.now(tz=UTC)),
                "note": "Asked a follow-up question about the same report.",
            },
        )
        assert again.status_code == 409, again.text
        assert "Re-file" in again.text

    async def test_a_rejected_filing_is_not_on_the_chase_list(self, app, ack_analyst) -> None:
        """It is closed on this filing and open on its replacement.

        Leaving it on the list forever would mean the list could never be
        worked to zero, which is how a worklist stops being read.
        """
        application, client = app
        as_user(application, ack_analyst)
        body = (await client.get(f"{PREFIX}/outstanding")).json()
        assert ALERT_REJECT_ID not in {row["filing"]["alert_id"] for row in body["filings"]}


class TestOverdue:
    async def test_overdue_only_narrows_the_list_and_counts_the_wait(
        self, app, ack_analyst, ack_officer, session
    ) -> None:
        """The deadline is backdated rather than the clock moved forward.

        Changing the row is the honest way to put a filing in the past:
        patching ``utc_now`` would test the patch, and the production
        query reads this column.
        """
        application, client = app
        filing = await _submitted_filing(
            client, application, ack_analyst, ack_officer, ALERT_OVERDUE_ID
        )
        long_ago = datetime.now(tz=UTC) - timedelta(days=30)
        await session.execute(
            update(Filing)
            .where(Filing.id == filing["id"])
            .values(submitted_at=long_ago, ack_due_at=long_ago + timedelta(days=5))
        )
        await session.commit()

        as_user(application, ack_analyst)
        overdue = (await client.get(f"{PREFIX}/outstanding", params={"overdue_only": True})).json()
        rows = {row["filing"]["alert_id"]: row for row in overdue["filings"]}
        assert ALERT_OVERDUE_ID in rows
        assert rows[ALERT_OVERDUE_ID]["overdue"] is True
        assert rows[ALERT_OVERDUE_ID]["days_waiting"] >= 30
        assert overdue["overdue"] == overdue["total"]

    async def test_the_daily_job_raises_one_notification_per_day(
        self, app, db_settings, session
    ) -> None:
        """Run twice on purpose.

        The dedupe key carries the date, so a job that runs again after a
        restart — or twice because somebody triggered it by hand — does
        not notify the same filing twice.
        """
        from src.audit.service import AuditService
        from src.filing.acknowledgement import AcknowledgementService
        from src.notifications.emitter import NotificationEmitter

        filing_id = await session.scalar(
            select(Filing.id).where(Filing.alert_id == ALERT_OVERDUE_ID)
        )

        engine = build_engine(db_settings)
        factory = build_session_factory(engine)
        try:
            for _ in range(2):  # twice on purpose
                async with factory() as worker_session:
                    service = AcknowledgementService(
                        worker_session,
                        db_settings,
                        AuditService(worker_session),
                        NotificationEmitter(worker_session, db_settings),
                    )
                    raised = await service.raise_overdue()
                    assert raised >= 1
                    await worker_session.commit()
        finally:
            await engine.dispose()

        queued = await session.scalar(
            select(func.count())
            .select_from(NotificationDelivery)
            .where(
                NotificationDelivery.entity_id == filing_id,
                NotificationDelivery.event == NotificationEvent.FILING_ACK_OVERDUE,
            )
        )
        # One per subscribed channel, not one per run: the second run was
        # swallowed by the dedupe index.
        assert queued == 1


async def _filing_id(client, alert_id: str) -> str:
    """The live filing on one alert, read back through the API."""
    response = await client.get(PREFIX, params={"alert_id": alert_id})
    assert response.status_code == 200, response.text
    filings = response.json()["filings"]
    assert len(filings) == 1, filings
    return str(filings[0]["id"])
