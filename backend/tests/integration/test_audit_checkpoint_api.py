"""The checkpoint endpoints, over HTTP and against PostgreSQL.

What only this suite can show, as distinct from the unit tests on the
cryptography and the service tests on the database:

* the literal paths are reachable at all. ``/audit/checkpoints/status``
  and ``/audit/checkpoints/export`` sit under a router that already has
  ``/audit`` routes, and a declaration order mistake turns one of them
  into a 404 no unit test would notice;
* the roles really are what the handlers declare — a supervisor may read
  the status, only an admin may sign, and only a compliance officer may
  export;
* the export arrives as a downloadable file rather than as JSON a browser
  renders, and the download is itself recorded in the audit trail;
* ``entries_since_latest`` counts real rows, which is the number that
  tells an operator how wide the current unanchored window is.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, update

from src.audit.constants import AuditAction
from src.audit.models import AuditCheckpoint, AuditEntry
from src.audit.service import AuditService
from src.auth.constants import UserRole
from src.auth.dependencies import current_user
from src.auth.models import User
from src.auth.security import hash_password
from src.common.dependencies import settings_dep
from src.config import Settings
from src.database import build_engine, build_session_factory
from src.main import create_app

pytestmark = [
    pytest.mark.integration,
    pytest.mark.asyncio(loop_scope="session"),
]

PASSWORD = "Str0ng#Passw0rd!"
PREFIX = "/api/v1/audit/checkpoints"


@pytest_asyncio.fixture(scope="module", loop_scope="session", autouse=True)
async def _clean_up(db_settings) -> AsyncIterator[None]:
    """Deactivate this module's users on the way out.

    The checkpoints themselves are left in place deliberately: the table
    is append-only by trigger, and a test fixture that dropped the trigger
    to tidy up would be the one piece of code in the suite doing exactly
    what the feature exists to prevent.
    """
    yield
    engine = build_engine(db_settings)
    factory = build_session_factory(engine)
    async with factory() as cleanup:
        await cleanup.execute(
            update(User).where(User.email.like("ckpt-%@example.com")).values(is_active=False)
        )
        await cleanup.commit()
    await engine.dispose()


@pytest_asyncio.fixture(scope="module", loop_scope="session")
async def signing_settings(db_settings, tmp_path_factory) -> Settings:
    """Settings with a real Ed25519 key on disk.

    Written to a temporary file rather than committed as a fixture: a
    private key in a repository is a private key published, even a
    throwaway one, and a reader skimming the test tree should never see a
    PEM block that looks usable.
    """
    key = Ed25519PrivateKey.generate()
    path = tmp_path_factory.mktemp("checkpoint-key") / "checkpoint.key"
    path.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    return db_settings.model_copy(update={"audit_checkpoint_key_path": str(path)})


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
async def ckpt_analyst(session, db_settings) -> User:
    return await _user(session, db_settings, UserRole.ANALYST, "ckpt-analyst@example.com")


@pytest_asyncio.fixture(loop_scope="session")
async def ckpt_supervisor(session, db_settings) -> User:
    return await _user(session, db_settings, UserRole.SUPERVISOR, "ckpt-supervisor@example.com")


@pytest_asyncio.fixture(loop_scope="session")
async def ckpt_officer(session, db_settings) -> User:
    return await _user(
        session, db_settings, UserRole.COMPLIANCE_OFFICER, "ckpt-officer@example.com"
    )


@pytest_asyncio.fixture(loop_scope="session")
async def ckpt_admin(session, db_settings) -> User:
    return await _user(session, db_settings, UserRole.ADMIN, "ckpt-admin@example.com")


@pytest_asyncio.fixture(loop_scope="session")
async def app(signing_settings):
    application = create_app(signing_settings)
    # ``settings_dep`` reads the process-wide cached settings, so handing
    # them to ``create_app`` is not enough to put the key path in front of
    # a request. Overriding it is how a test says "this deployment is
    # configured for signing" without mutating the environment every other
    # module in the session shares.
    application.dependency_overrides[settings_dep] = lambda: signing_settings
    async with (
        application.router.lifespan_context(application),
        AsyncClient(
            transport=ASGITransport(app=application), base_url="http://testserver"
        ) as client,
    ):
        yield application, client
    application.dependency_overrides.clear()


@pytest_asyncio.fixture(loop_scope="session")
async def unsigned_app(db_settings):
    """The same API with no signing key, which is a supported state."""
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
async def _an_audit_entry(session) -> None:
    """Something for a checkpoint to pin."""
    await AuditService(session).record(
        action=AuditAction.SCREENING_RUN, entity_type="screening_run", entity_id="CKPT-API"
    )
    await session.commit()


class TestSigning:
    async def test_an_admin_can_sign_on_demand(self, app, ckpt_admin):
        application, client = app
        as_user(application, ckpt_admin)

        response = await client.post(PREFIX)
        assert response.status_code == 201
        body = response.json()
        assert body["algorithm"] == "ed25519"
        assert len(body["chain_head_hash"]) == 64
        assert body["public_key_fingerprint"]

    async def test_a_compliance_officer_cannot_sign(self, app, ckpt_officer):
        """Signing writes. Reading and verifying do not."""
        application, client = app
        as_user(application, ckpt_officer)
        assert (await client.post(PREFIX)).status_code == 403

    async def test_signing_without_a_key_is_a_clear_failure(self, unsigned_app, ckpt_admin):
        """Not a 500: the deployment is unconfigured, and it says so."""
        application, client = unsigned_app
        as_user(application, ckpt_admin)

        response = await client.post(PREFIX)
        assert response.status_code >= 400
        assert "AUDIT_CHECKPOINT_KEY_PATH" in response.text


class TestStatus:
    async def test_a_supervisor_sees_the_unanchored_window(self, app, ckpt_admin, session):
        """``entries_since_latest`` is the honest headline number.

        Everything written after the last checkpoint is not yet anchored,
        so a rewrite confined to those rows would still verify. Reporting
        it is what keeps "the chain is anchored" from being an
        overstatement.
        """
        application, client = app
        as_user(application, ckpt_admin)
        await client.post(PREFIX)

        # Two more entries after the checkpoint.
        for index in range(2):
            await AuditService(session).record(
                action=AuditAction.SCREENING_RUN,
                entity_type="screening_run",
                entity_id=f"CKPT-WINDOW-{index}",
            )
        await session.commit()

        response = await client.get(f"{PREFIX}/status")
        assert response.status_code == 200
        body = response.json()
        assert body["is_configured"] is True
        assert body["latest"] is not None
        assert body["entries_since_latest"] >= 2
        assert "not yet covered" in body["message"]

    async def test_an_analyst_cannot_read_it(self, app, ckpt_analyst):
        """Reading the audit trail is itself an auditable activity."""
        application, client = app
        as_user(application, ckpt_analyst)
        assert (await client.get(f"{PREFIX}/status")).status_code == 403

    async def test_an_unconfigured_deployment_says_so(self, unsigned_app, ckpt_supervisor):
        """An empty list would read as "never checkpointed", which differs."""
        application, client = unsigned_app
        as_user(application, ckpt_supervisor)

        body = (await client.get(f"{PREFIX}/status")).json()
        assert body["is_configured"] is False
        assert "not anchored" in body["message"]


class TestVerify:
    async def test_recent_checkpoints_verify(self, app, ckpt_admin, ckpt_officer):
        application, client = app
        as_user(application, ckpt_admin)
        await client.post(PREFIX)

        as_user(application, ckpt_officer)
        response = await client.post(f"{PREFIX}/verify")
        assert response.status_code == 200
        body = response.json()
        assert body["checked"] >= 1
        assert body["all_sound"] is True
        first = body["items"][0]
        assert first["signature_valid"] is True
        assert first["key_is_trusted"] is True
        assert first["chain_matches"] is True

    async def test_a_supervisor_cannot_verify(self, app, ckpt_supervisor):
        """Verification is a compliance act, and it is not free to run."""
        application, client = app
        as_user(application, ckpt_supervisor)
        assert (await client.post(f"{PREFIX}/verify")).status_code == 403


class TestExport:
    async def test_the_export_downloads_and_is_audited(
        self, app, ckpt_admin, ckpt_officer, session
    ):
        """A bulk export of integrity evidence is a read worth recording."""
        application, client = app
        as_user(application, ckpt_admin)
        await client.post(PREFIX)

        before = await session.scalar(
            select(func.count())
            .select_from(AuditEntry)
            .where(AuditEntry.action == AuditAction.DATA_EXPORTED)
        )

        as_user(application, ckpt_officer)
        response = await client.get(f"{PREFIX}/export")
        assert response.status_code == 200
        assert "attachment" in response.headers["content-disposition"]
        assert "audit-checkpoints.json" in response.headers["content-disposition"]

        document = json.loads(response.text)
        assert document["algorithm"] == "ed25519"
        assert document["checkpoints"]
        assert "BEGIN PUBLIC KEY" in document["checkpoints"][0]["public_key_pem"]
        # The canonicalisation rule travels with the file, so the
        # verification does not require reading this codebase.
        assert "sorted keys" in document["canonicalisation"]

        session.expire_all()
        after = await session.scalar(
            select(func.count())
            .select_from(AuditEntry)
            .where(AuditEntry.action == AuditAction.DATA_EXPORTED)
        )
        assert (after or 0) == (before or 0) + 1

    async def test_an_analyst_cannot_export(self, app, ckpt_analyst):
        application, client = app
        as_user(application, ckpt_analyst)
        assert (await client.get(f"{PREFIX}/export")).status_code == 403


class TestListing:
    async def test_checkpoints_come_back_newest_first(self, app, ckpt_admin):
        application, client = app
        as_user(application, ckpt_admin)
        await client.post(PREFIX)
        await client.post(PREFIX)

        body = (await client.get(PREFIX)).json()
        sequences = [row["head_sequence"] for row in body["items"]]
        assert sequences == sorted(sequences, reverse=True)
        assert body["total"] >= 2

    async def test_the_signature_is_never_truncated_in_transit(self, app, ckpt_admin, session):
        """Base64 of 64 bytes, intact. A clipped signature verifies as a
        forgery, which would be reported as tampering rather than as the
        transport bug it was."""
        application, client = app
        as_user(application, ckpt_admin)
        await client.post(PREFIX)

        body = (await client.get(PREFIX)).json()
        stored = await session.scalar(
            select(AuditCheckpoint.signature).where(
                AuditCheckpoint.head_sequence == body["items"][0]["head_sequence"]
            )
        )
        assert body["items"][0]["signature"] == stored
