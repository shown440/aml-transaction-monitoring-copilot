"""Case notes and attachments against real PostgreSQL.

What only an integration test can establish:

* the bytes really are stored in ``case_attachment_blobs`` and really do
  come back byte-identical through HTTP;
* withdrawing a document **deletes the blob row and keeps the metadata
  row** — the one erasure path in the system;
* the partial unique index refuses the same document twice on one case
  and permits it again after a withdrawal;
* a download writes an audit entry, which is the only place in this
  application where a *read* is recorded;
* the length floors are enforced by the database, not only by Pydantic.
"""

from __future__ import annotations

import hashlib
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, func, select, text, update

from src.alerts.models import Alert
from src.audit.constants import AuditAction
from src.audit.models import AuditEntry
from src.auth.constants import UserRole
from src.auth.dependencies import current_user
from src.auth.models import User
from src.auth.security import hash_password
from src.casework.constants import MAX_ATTACHMENTS_PER_CASE
from src.casework.models import CaseAttachment, CaseAttachmentBlob, CaseNote
from src.common.clock import utc_now
from src.config import Settings
from src.constants import RiskLevel
from src.database import build_engine, build_session_factory
from src.main import create_app

pytestmark = [
    pytest.mark.integration,
    pytest.mark.asyncio(loop_scope="session"),
]

PASSWORD = "Str0ng#Passw0rd!"
PREFIX = "/api/v1/cases"

ALERT_ID = "casetest0000000000000000000001"
ACCOUNT = "0019990001"
CUSTOMER = "CUS-CASE-0001"

PDF = b"%PDF-1.7\n1 0 obj\n<< /Case >>\nendobj\n%%EOF\n"
PDF_TWO = b"%PDF-1.7\n2 0 obj\n<< /Second >>\nendobj\n%%EOF\n"
NOTE_BODY = "Called the relationship manager; the deposits are claimed to be crop sales."


def _pdf(marker: int) -> bytes:
    """A distinct, valid PDF per upload, so digests differ by content."""
    return b"%PDF-1.7\n" + str(marker).encode() + b" 0 obj\n<<>>\nendobj\n%%EOF\n"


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


@pytest_asyncio.fixture(scope="module", loop_scope="session", autouse=True)
async def _cleanup(db_settings) -> AsyncIterator[None]:
    """Leave the database as this module found it.

    The users are committed because the service reads them back in another
    session, and a second active administrator would break the "the last
    administrator cannot be deactivated" guard in another file — so they
    are deactivated rather than deleted, which keeps every ``RESTRICT``
    foreign key satisfied.
    """
    yield
    engine = build_engine(db_settings)
    factory = build_session_factory(engine)
    async with factory() as cleanup:
        await cleanup.execute(delete(CaseNote).where(CaseNote.alert_id == ALERT_ID))
        await cleanup.execute(
            delete(CaseAttachmentBlob).where(
                CaseAttachmentBlob.attachment_id.in_(
                    select(CaseAttachment.id).where(CaseAttachment.alert_id == ALERT_ID)
                )
            )
        )
        await cleanup.execute(delete(CaseAttachment).where(CaseAttachment.alert_id == ALERT_ID))
        await cleanup.execute(delete(Alert).where(Alert.id == ALERT_ID))
        await cleanup.execute(
            update(User).where(User.email.like("case-%@example.com")).values(is_active=False)
        )
        await cleanup.commit()
    await engine.dispose()


@pytest_asyncio.fixture(loop_scope="session")
async def case_analyst(session, db_settings) -> User:
    return await _user(session, db_settings, UserRole.ANALYST, "case-analyst@example.com")


@pytest_asyncio.fixture(loop_scope="session")
async def case_supervisor(session, db_settings) -> User:
    return await _user(session, db_settings, UserRole.SUPERVISOR, "case-supervisor@example.com")


@pytest_asyncio.fixture(loop_scope="session")
async def case_officer(session, db_settings) -> User:
    return await _user(
        session, db_settings, UserRole.COMPLIANCE_OFFICER, "case-officer@example.com"
    )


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
async def alert(session) -> Alert:
    """One alert for the whole module, created once."""
    existing = await session.get(Alert, ALERT_ID)
    if existing is not None:
        return existing
    row = Alert(
        id=ALERT_ID,
        account_no=ACCOUNT,
        customer_id=CUSTOMER,
        as_of=utc_now(),
        txn_ids=["TXN-CASE-1"],
        rule_ids=["R002"],
        total_score=55,
        risk_level=RiskLevel.HIGH,
        requires_ctr=False,
        requires_str=True,
        evidence_hash="c" * 64,
    )
    session.add(row)
    await session.commit()
    return row


@pytest_asyncio.fixture(loop_scope="session")
async def empty_case(db_settings) -> AsyncIterator[None]:
    """Clear the case file before a test that counts what is in it."""
    engine = build_engine(db_settings)
    factory = build_session_factory(engine)
    async with factory() as cleanup:
        await cleanup.execute(
            delete(CaseAttachmentBlob).where(
                CaseAttachmentBlob.attachment_id.in_(
                    select(CaseAttachment.id).where(CaseAttachment.alert_id == ALERT_ID)
                )
            )
        )
        await cleanup.execute(delete(CaseAttachment).where(CaseAttachment.alert_id == ALERT_ID))
        await cleanup.execute(delete(CaseNote).where(CaseNote.alert_id == ALERT_ID))
        await cleanup.commit()
    await engine.dispose()
    yield


def _upload(content: bytes, name: str = "statement.pdf", kind: str = "statement") -> dict:
    return {
        "files": {"file": (name, content, "application/pdf")},
        "data": {"kind": kind, "description": "Branch counter deposit slips"},
    }


# ══════════════════════════════════════════════════════════════════════
#  Vocabulary
# ══════════════════════════════════════════════════════════════════════


class TestVocabulary:
    async def test_the_console_reads_its_selects_from_the_server(self, app, case_analyst) -> None:
        application, client = app
        as_user(application, case_analyst)

        body = (await client.get(f"{PREFIX}/kinds")).json()

        assert {item["value"] for item in body["note_kinds"]} == {
            "observation",
            "customer_contact",
            "internal_escalation",
            "regulator_correspondence",
        }
        assert "application/pdf" in body["accepted_content_types"]
        assert ".pdf" in body["accepted_extensions"]
        assert body["max_attachments"] == MAX_ATTACHMENTS_PER_CASE


# ══════════════════════════════════════════════════════════════════════
#  Notes
# ══════════════════════════════════════════════════════════════════════


class TestNotes:
    async def test_a_note_is_appended_and_read_back_in_order(
        self, app, case_analyst, empty_case
    ) -> None:
        application, client = app
        as_user(application, case_analyst)

        first = await client.post(
            f"{PREFIX}/{ALERT_ID}/notes",
            json={"kind": "observation", "body": NOTE_BODY},
        )
        assert first.status_code == 201
        second = await client.post(
            f"{PREFIX}/{ALERT_ID}/notes",
            json={"kind": "customer_contact", "body": "Second entry on the same case file."},
        )
        assert second.status_code == 201

        case = (await client.get(f"{PREFIX}/{ALERT_ID}")).json()
        assert [note["kind"] for note in case["notes"]] == ["observation", "customer_contact"]
        assert case["notes"][0]["kind_label"] == "Observation"
        assert case["notes"][0]["retracted_at"] is None

    async def test_a_short_note_is_refused_before_it_reaches_the_database(
        self, app, case_analyst
    ) -> None:
        application, client = app
        as_user(application, case_analyst)

        response = await client.post(
            f"{PREFIX}/{ALERT_ID}/notes", json={"kind": "observation", "body": "too short"}
        )
        assert response.status_code == 422

    async def test_the_length_floor_is_also_a_database_constraint(self, session) -> None:
        # The API is one way in. A script, a backfill and a manual INSERT
        # are three others, and the floor has to hold for all of them.
        with pytest.raises(Exception, match="note_body_length"):
            await session.execute(
                text(
                    "INSERT INTO case_notes (id, alert_id, author_id, kind, body) "
                    "VALUES ('x', :alert, "
                    "(SELECT id FROM users LIMIT 1), 'observation', 'short')"
                ),
                {"alert": ALERT_ID},
            )
        await session.rollback()

    async def test_a_note_on_an_unknown_case_is_a_404(self, app, case_analyst) -> None:
        application, client = app
        as_user(application, case_analyst)

        response = await client.post(
            f"{PREFIX}/doesnotexist000000000000000000/notes",
            json={"kind": "observation", "body": NOTE_BODY},
        )
        assert response.status_code == 404

    async def test_an_analyst_cannot_retract(self, app, case_analyst, empty_case) -> None:
        application, client = app
        as_user(application, case_analyst)
        note_id = (
            await client.post(
                f"{PREFIX}/{ALERT_ID}/notes", json={"kind": "observation", "body": NOTE_BODY}
            )
        ).json()["note"]["id"]

        response = await client.post(
            f"{PREFIX}/notes/{note_id}/retract",
            json={"reason": "Wrong case file entirely."},
        )
        assert response.status_code == 403

    async def test_a_supervisor_retracts_and_the_text_survives(
        self, app, case_analyst, case_supervisor, empty_case
    ) -> None:
        application, client = app
        as_user(application, case_analyst)
        note_id = (
            await client.post(
                f"{PREFIX}/{ALERT_ID}/notes", json={"kind": "observation", "body": NOTE_BODY}
            )
        ).json()["note"]["id"]

        as_user(application, case_supervisor)
        response = await client.post(
            f"{PREFIX}/notes/{note_id}/retract",
            json={"reason": "Recorded against the wrong customer."},
        )

        assert response.status_code == 200
        note = response.json()["note"]
        assert note["retracted_at"] is not None
        assert note["retraction_reason"] == "Recorded against the wrong customer."
        # The point of a retraction rather than a delete: the original
        # statement is still there to be read.
        assert note["body"] == NOTE_BODY

    async def test_retracting_twice_is_a_conflict(
        self, app, case_analyst, case_supervisor, empty_case
    ) -> None:
        application, client = app
        as_user(application, case_analyst)
        note_id = (
            await client.post(
                f"{PREFIX}/{ALERT_ID}/notes", json={"kind": "observation", "body": NOTE_BODY}
            )
        ).json()["note"]["id"]

        as_user(application, case_supervisor)
        payload = {"reason": "Recorded against the wrong customer."}
        assert (await client.post(f"{PREFIX}/notes/{note_id}/retract", json=payload)).status_code
        second = await client.post(f"{PREFIX}/notes/{note_id}/retract", json=payload)
        assert second.status_code == 409

    async def test_a_retraction_without_a_reason_is_refused(
        self, app, case_analyst, case_supervisor, empty_case
    ) -> None:
        application, client = app
        as_user(application, case_analyst)
        note_id = (
            await client.post(
                f"{PREFIX}/{ALERT_ID}/notes", json={"kind": "observation", "body": NOTE_BODY}
            )
        ).json()["note"]["id"]

        as_user(application, case_supervisor)
        response = await client.post(f"{PREFIX}/notes/{note_id}/retract", json={"reason": "typo"})
        assert response.status_code == 422


# ══════════════════════════════════════════════════════════════════════
#  Attachments
# ══════════════════════════════════════════════════════════════════════


class TestAttachments:
    async def test_the_bytes_are_stored_and_returned_identically(
        self, app, case_analyst, session, empty_case
    ) -> None:
        application, client = app
        as_user(application, case_analyst)

        created = await client.post(f"{PREFIX}/{ALERT_ID}/attachments", **_upload(PDF))
        assert created.status_code == 201
        attachment = created.json()["attachment"]
        assert attachment["byte_size"] == len(PDF)
        assert attachment["content_sha256"] == hashlib.sha256(PDF).hexdigest()

        # In the blob table, not on the metadata row.
        stored = await session.scalar(
            select(CaseAttachmentBlob.content).where(
                CaseAttachmentBlob.attachment_id == attachment["id"]
            )
        )
        assert stored == PDF

        downloaded = await client.get(f"{PREFIX}/attachments/{attachment['id']}/content")
        assert downloaded.status_code == 200
        assert downloaded.content == PDF

    async def test_a_download_is_served_as_an_opaque_attachment(
        self, app, case_analyst, empty_case
    ) -> None:
        application, client = app
        as_user(application, case_analyst)
        attachment = (await client.post(f"{PREFIX}/{ALERT_ID}/attachments", **_upload(PDF))).json()[
            "attachment"
        ]

        response = await client.get(f"{PREFIX}/attachments/{attachment['id']}/content")

        # Never the stored content type: a document served back under a
        # renderable type on the console's own origin is stored XSS.
        assert response.headers["content-type"] == "application/octet-stream"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert "attachment;" in response.headers["content-disposition"]
        assert "statement.pdf" in response.headers["content-disposition"]
        assert response.headers["x-content-sha256"] == attachment["content_sha256"]

    async def test_an_executable_is_refused_on_its_declared_type(self, app, case_analyst) -> None:
        application, client = app
        as_user(application, case_analyst)

        response = await client.post(
            f"{PREFIX}/{ALERT_ID}/attachments",
            files={"file": ("payload.exe", b"MZ\x90\x00", "application/x-msdownload")},
            data={"kind": "other"},
        )
        assert response.status_code == 422

    async def test_html_wearing_a_pdf_name_is_refused_on_its_bytes(self, app, case_analyst) -> None:
        application, client = app
        as_user(application, case_analyst)

        response = await client.post(
            f"{PREFIX}/{ALERT_ID}/attachments",
            files={"file": ("statement.pdf", b"<script>alert(1)</script>", "application/pdf")},
            data={"kind": "statement"},
        )
        assert response.status_code == 422

    async def test_the_same_document_twice_on_one_case_is_a_conflict(
        self, app, case_analyst, empty_case
    ) -> None:
        application, client = app
        as_user(application, case_analyst)

        assert (
            await client.post(f"{PREFIX}/{ALERT_ID}/attachments", **_upload(PDF))
        ).status_code == 201
        # A different name, the same bytes: the duplicate guard is keyed
        # on the digest, so renaming must not make it a new document.
        again = await client.post(f"{PREFIX}/{ALERT_ID}/attachments", **_upload(PDF, "copy.pdf"))
        assert again.status_code == 409

    async def test_a_different_document_is_accepted(self, app, case_analyst, empty_case) -> None:
        application, client = app
        as_user(application, case_analyst)

        assert (
            await client.post(f"{PREFIX}/{ALERT_ID}/attachments", **_upload(PDF))
        ).status_code == 201
        assert (
            await client.post(f"{PREFIX}/{ALERT_ID}/attachments", **_upload(PDF_TWO, "two.pdf"))
        ).status_code == 201

    async def test_the_case_file_reports_what_is_held_against_the_limit(
        self, app, case_analyst, empty_case
    ) -> None:
        application, client = app
        as_user(application, case_analyst)
        await client.post(f"{PREFIX}/{ALERT_ID}/attachments", **_upload(PDF))

        case = (await client.get(f"{PREFIX}/{ALERT_ID}")).json()

        assert case["attachments_held"] == 1
        assert case["attachments_limit"] == MAX_ATTACHMENTS_PER_CASE
        assert case["stored_bytes"] == len(PDF)


# ══════════════════════════════════════════════════════════════════════
#  Withdrawal — the one erasure path
# ══════════════════════════════════════════════════════════════════════


class TestWithdrawal:
    async def test_an_analyst_cannot_withdraw(self, app, case_analyst, empty_case) -> None:
        application, client = app
        as_user(application, case_analyst)
        attachment = (await client.post(f"{PREFIX}/{ALERT_ID}/attachments", **_upload(PDF))).json()[
            "attachment"
        ]

        response = await client.post(
            f"{PREFIX}/attachments/{attachment['id']}/withdraw",
            json={"reason": "Attached to the wrong case."},
        )
        assert response.status_code == 403

    async def test_the_bytes_go_and_the_record_stays(
        self, app, case_analyst, case_officer, session, empty_case
    ) -> None:
        application, client = app
        as_user(application, case_analyst)
        attachment = (await client.post(f"{PREFIX}/{ALERT_ID}/attachments", **_upload(PDF))).json()[
            "attachment"
        ]

        as_user(application, case_officer)
        response = await client.post(
            f"{PREFIX}/attachments/{attachment['id']}/withdraw",
            json={"reason": "Belongs to a different customer's case."},
        )

        assert response.status_code == 200
        withdrawn = response.json()["attachment"]
        assert withdrawn["withdrawn_at"] is not None
        assert withdrawn["withdrawal_reason"] == "Belongs to a different customer's case."
        # Metadata kept, including the digest — the only remaining way to
        # say which document this was.
        assert withdrawn["content_sha256"] == attachment["content_sha256"]
        assert withdrawn["byte_size"] == len(PDF)

        blob = await session.scalar(
            select(func.count())
            .select_from(CaseAttachmentBlob)
            .where(CaseAttachmentBlob.attachment_id == attachment["id"])
        )
        assert blob == 0

    async def test_a_withdrawn_document_cannot_be_downloaded(
        self, app, case_analyst, case_officer, empty_case
    ) -> None:
        application, client = app
        as_user(application, case_analyst)
        attachment = (await client.post(f"{PREFIX}/{ALERT_ID}/attachments", **_upload(PDF))).json()[
            "attachment"
        ]

        as_user(application, case_officer)
        await client.post(
            f"{PREFIX}/attachments/{attachment['id']}/withdraw",
            json={"reason": "Belongs to a different customer's case."},
        )

        response = await client.get(f"{PREFIX}/attachments/{attachment['id']}/content")
        assert response.status_code == 409

    async def test_the_same_document_may_be_uploaded_again_after_a_withdrawal(
        self, app, case_analyst, case_officer, empty_case
    ) -> None:
        # Why the unique index is partial: an accidental withdrawal must
        # be correctable without deleting the record of the withdrawal.
        application, client = app
        as_user(application, case_analyst)
        attachment = (await client.post(f"{PREFIX}/{ALERT_ID}/attachments", **_upload(PDF))).json()[
            "attachment"
        ]

        as_user(application, case_officer)
        await client.post(
            f"{PREFIX}/attachments/{attachment['id']}/withdraw",
            json={"reason": "Withdrawn by mistake, re-uploading."},
        )

        as_user(application, case_analyst)
        again = await client.post(f"{PREFIX}/{ALERT_ID}/attachments", **_upload(PDF))
        assert again.status_code == 201

    async def test_a_withdrawn_document_frees_a_slot(
        self, app, case_analyst, case_officer, empty_case
    ) -> None:
        application, client = app
        as_user(application, case_analyst)
        attachment = (await client.post(f"{PREFIX}/{ALERT_ID}/attachments", **_upload(PDF))).json()[
            "attachment"
        ]

        as_user(application, case_officer)
        await client.post(
            f"{PREFIX}/attachments/{attachment['id']}/withdraw",
            json={"reason": "Belongs to a different customer's case."},
        )

        as_user(application, case_analyst)
        case = (await client.get(f"{PREFIX}/{ALERT_ID}")).json()
        assert case["attachments_held"] == 0
        assert case["stored_bytes"] == 0
        # The row is still listed, so the history is visible.
        assert len(case["attachments"]) == 1


# ══════════════════════════════════════════════════════════════════════
#  Audit
# ══════════════════════════════════════════════════════════════════════


class TestAudit:
    async def test_a_download_records_who_read_the_document(
        self, app, case_analyst, session, empty_case
    ) -> None:
        application, client = app
        as_user(application, case_analyst)
        attachment = (await client.post(f"{PREFIX}/{ALERT_ID}/attachments", **_upload(PDF))).json()[
            "attachment"
        ]

        await client.get(f"{PREFIX}/attachments/{attachment['id']}/content")

        entry = await session.scalar(
            select(AuditEntry)
            .where(
                AuditEntry.action == AuditAction.CASE_ATTACHMENT_DOWNLOADED,
                AuditEntry.entity_id == attachment["id"],
            )
            .order_by(AuditEntry.sequence.desc())
            .limit(1)
        )
        assert entry is not None
        assert entry.actor_id == case_analyst.id
        assert entry.payload["content_sha256"] == attachment["content_sha256"]

    async def test_a_note_audit_entry_records_its_length_not_its_text(
        self, app, case_analyst, session, empty_case
    ) -> None:
        application, client = app
        as_user(application, case_analyst)
        note = (
            await client.post(
                f"{PREFIX}/{ALERT_ID}/notes", json={"kind": "observation", "body": NOTE_BODY}
            )
        ).json()["note"]

        entry = await session.scalar(
            select(AuditEntry).where(
                AuditEntry.action == AuditAction.CASE_NOTE_ADDED,
                AuditEntry.entity_id == note["id"],
            )
        )
        assert entry is not None
        assert entry.payload["body_length"] == len(NOTE_BODY)
        # The text is already stored and readable through the case;
        # copying it into an immutable chain would duplicate customer
        # detail into the one table that is never amended.
        assert NOTE_BODY not in str(entry.payload)
