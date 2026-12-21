"""Notification channels, the outbox and one full drain, against real PostgreSQL.

What only an integration test can establish:

* a channel is created **disabled**, and its secret is in the database as
  ciphertext while the API reports only that one exists;
* the unique index over ``dedupe_key`` really does make a second enqueue
  of the same event a no-op — the producer never checks first;
* a notification written in a transaction that rolls back leaves nothing
  behind, which is the entire argument for an outbox;
* a drain cycle moves a row to ``delivered`` or, on a permanent failure,
  straight to ``dead`` without spending five pointless attempts.

The webhook receiver is an httpx ``MockTransport``, so no socket is
opened; everything else — the rows, the locks, the constraints — is real.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select, update

from src.auth.constants import UserRole
from src.auth.dependencies import current_user
from src.auth.models import User
from src.auth.security import hash_password
from src.common.dependencies import settings_dep
from src.config import Settings
from src.database import build_engine, build_session_factory
from src.main import create_app
from src.notifications.constants import NotificationEvent
from src.notifications.crypto import PREFIX
from src.notifications.dependencies import http_client
from src.notifications.dispatcher import NotificationDispatcher
from src.notifications.emitter import NotificationEmitter
from src.notifications.models import NotificationChannel, NotificationDelivery

pytestmark = [
    pytest.mark.integration,
    pytest.mark.asyncio(loop_scope="session"),
]

PASSWORD = "Str0ng#Passw0rd!"
PREFIX_URL = "/api/v1/notifications"
#: A valid Fernet key, fixed and worthless: it exists only in this file.
TEST_KEY = "o7IcKqMvKNSbGfsNQy1qEH4oF8W1cM6cQYv0S3bQ0mA="
WEBHOOK_URL = "https://hooks.example.invalid/aml"


@pytest_asyncio.fixture(scope="module", loop_scope="session", autouse=True)
async def _restore_single_admin(db_settings) -> AsyncIterator[None]:
    """Leave the administrator population as this module found it.

    Same reasoning as the tuning suite: these users are committed, and a
    second active administrator makes the "the last administrator cannot
    be deactivated" guard untestable against the same database.
    """
    yield
    engine = build_engine(db_settings)
    factory = build_session_factory(engine)
    async with factory() as cleanup:
        await cleanup.execute(
            delete(NotificationDelivery).where(
                NotificationDelivery.channel_id.in_(
                    select(NotificationChannel.id).where(
                        NotificationChannel.name.like("notify-test-%")
                    )
                )
            )
        )
        await cleanup.execute(
            delete(NotificationChannel).where(NotificationChannel.name.like("notify-test-%"))
        )
        await cleanup.execute(
            update(User).where(User.email.like("notify-%@example.com")).values(is_active=False)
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
async def notify_admin(session, db_settings) -> User:
    return await _user(session, db_settings, UserRole.ADMIN, "notify-admin@example.com")


@pytest_asyncio.fixture(loop_scope="session")
async def notify_officer(session, db_settings) -> User:
    return await _user(
        session, db_settings, UserRole.COMPLIANCE_OFFICER, "notify-officer@example.com"
    )


@pytest_asyncio.fixture(loop_scope="session")
async def notify_analyst(session, db_settings) -> User:
    return await _user(session, db_settings, UserRole.ANALYST, "notify-analyst@example.com")


@pytest.fixture
def receiver() -> dict:
    """A webhook receiver whose status code each test chooses."""
    state: dict = {"status": 200, "requests": []}

    def handler(request: httpx.Request) -> httpx.Response:
        state["requests"].append(request)
        return httpx.Response(state["status"])

    state["client"] = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return state


@pytest_asyncio.fixture(loop_scope="session")
async def settings_with_key(db_settings) -> Settings:
    """The suite's settings plus an encryption key, so secrets can be stored."""
    return db_settings.model_copy(update={"notifications_secret_key": TEST_KEY})


@pytest_asyncio.fixture(loop_scope="session")
async def app(settings_with_key, receiver):
    application = create_app(settings_with_key)
    application.dependency_overrides[http_client] = lambda: receiver["client"]
    # ``settings_dep`` returns the process-wide cached settings, so
    # passing settings to ``create_app`` alone does not reach the
    # services: the encryption key has to be overridden here too.
    application.dependency_overrides[settings_dep] = lambda: settings_with_key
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
async def clean_channels(db_settings) -> AsyncIterator[None]:
    """Remove this module's channels before each test that creates one."""
    engine = build_engine(db_settings)
    factory = build_session_factory(engine)
    async with factory() as cleanup:
        await cleanup.execute(
            delete(NotificationDelivery).where(
                NotificationDelivery.channel_id.in_(
                    select(NotificationChannel.id).where(
                        NotificationChannel.name.like("notify-test-%")
                    )
                )
            )
        )
        await cleanup.execute(
            delete(NotificationChannel).where(NotificationChannel.name.like("notify-test-%"))
        )
        await cleanup.commit()
    await engine.dispose()
    yield


def webhook_body(name: str = "notify-test-soc", **overrides) -> dict:
    body = {
        "name": name,
        "kind": "webhook",
        "events": ["alert.critical", "filing.pending_approval"],
        "config": {"url": WEBHOOK_URL, "secret": "topsecret"},
    }
    body.update(overrides)
    return body


class TestChannelConfiguration:
    async def test_the_event_vocabulary_comes_from_the_server(self, app, notify_officer) -> None:
        application, client = app
        as_user(application, notify_officer)
        response = await client.get(f"{PREFIX_URL}/events")
        assert response.status_code == 200
        body = response.json()
        # Hardcoded on purpose. This list is part of the public API — a
        # channel's subscription is stored against these strings — so a
        # change to it should break a test rather than pass silently.
        assert body["count"] == 8
        assert {"event": "alert.critical", "label": "Critical alert raised"} in body["events"]
        assert {
            "event": "filing.acknowledgement_overdue",
            "label": "Filing unacknowledged past its deadline",
        } in body["events"]

    async def test_a_channel_is_created_disabled(self, app, notify_admin, clean_channels) -> None:
        """The order is the control: create, test, then enable."""
        application, client = app
        as_user(application, notify_admin)
        response = await client.post(f"{PREFIX_URL}/channels", json=webhook_body())
        assert response.status_code == 201
        assert response.json()["enabled"] is False

    async def test_the_secret_is_stored_encrypted_and_never_returned(
        self, app, notify_admin, db_settings, clean_channels
    ) -> None:
        application, client = app
        as_user(application, notify_admin)
        created = (await client.post(f"{PREFIX_URL}/channels", json=webhook_body())).json()

        assert "secret" not in created["config"]
        assert created["has_secret"] is True

        engine = build_engine(db_settings)
        factory = build_session_factory(engine)
        async with factory() as reader:
            stored = await reader.get(NotificationChannel, created["id"])
            assert stored is not None
            # Ciphertext in the row, and the plaintext nowhere in it.
            assert stored.config["secret"].startswith(PREFIX)
            assert "topsecret" not in str(stored.config)
        await engine.dispose()

    async def test_a_duplicate_name_is_a_conflict(self, app, notify_admin, clean_channels) -> None:
        application, client = app
        as_user(application, notify_admin)
        await client.post(f"{PREFIX_URL}/channels", json=webhook_body())
        again = await client.post(f"{PREFIX_URL}/channels", json=webhook_body())
        assert again.status_code == 409

    async def test_an_unknown_event_names_itself_in_the_refusal(self, app, notify_admin) -> None:
        application, client = app
        as_user(application, notify_admin)
        response = await client.post(
            f"{PREFIX_URL}/channels",
            json=webhook_body(name="notify-test-bad-event", events=["alert.whenever"]),
        )
        assert response.status_code == 422
        assert "alert.whenever" in response.json()["error"]["message"]

    async def test_a_setting_that_does_not_apply_is_refused(self, app, notify_admin) -> None:
        """A configuration key that is silently ignored is a support call."""
        application, client = app
        as_user(application, notify_admin)
        response = await client.post(
            f"{PREFIX_URL}/channels",
            json=webhook_body(
                name="notify-test-wrong-keys",
                config={"url": WEBHOOK_URL, "host": "mail.example.invalid"},
            ),
        )
        assert response.status_code == 422
        assert "host" in response.json()["error"]["message"]

    async def test_credentials_in_the_url_are_refused(self, app, notify_admin) -> None:
        application, client = app
        as_user(application, notify_admin)
        response = await client.post(
            f"{PREFIX_URL}/channels",
            json=webhook_body(
                name="notify-test-creds",
                config={"url": "https://user:pass@hooks.example.invalid/aml"},
            ),
        )
        assert response.status_code == 422
        assert "credentials" in response.json()["error"]["message"]

    async def test_an_email_channel_needs_a_recipient(self, app, notify_admin) -> None:
        application, client = app
        as_user(application, notify_admin)
        response = await client.post(
            f"{PREFIX_URL}/channels",
            json={
                "name": "notify-test-mail",
                "kind": "email",
                "events": ["alert.critical"],
                "config": {"host": "mailhog", "port": 1025},
            },
        )
        assert response.status_code == 422
        assert "recipient" in response.json()["error"]["message"]

    async def test_an_unresubmitted_secret_is_kept(
        self, app, notify_admin, db_settings, clean_channels
    ) -> None:
        """The console cannot show a secret, so it cannot send one back."""
        application, client = app
        as_user(application, notify_admin)
        created = (await client.post(f"{PREFIX_URL}/channels", json=webhook_body())).json()

        renamed = await client.put(
            f"{PREFIX_URL}/channels/{created['id']}",
            json=webhook_body(name="notify-test-soc-renamed", config={"url": WEBHOOK_URL}),
        )
        assert renamed.status_code == 200
        assert renamed.json()["has_secret"] is True

    async def test_clearing_a_secret_is_explicit(self, app, notify_admin, clean_channels) -> None:
        application, client = app
        as_user(application, notify_admin)
        created = (await client.post(f"{PREFIX_URL}/channels", json=webhook_body())).json()
        cleared = await client.put(
            f"{PREFIX_URL}/channels/{created['id']}",
            json=webhook_body(config={"url": WEBHOOK_URL, "secret": ""}),
        )
        assert cleared.json()["has_secret"] is False

    async def test_the_kind_cannot_change(self, app, notify_admin, clean_channels) -> None:
        application, client = app
        as_user(application, notify_admin)
        created = (await client.post(f"{PREFIX_URL}/channels", json=webhook_body())).json()
        response = await client.put(
            f"{PREFIX_URL}/channels/{created['id']}",
            json={
                "name": "notify-test-soc",
                "kind": "email",
                "events": ["alert.critical"],
                "config": {"host": "mailhog", "port": 1025, "recipients": ["a@example.invalid"]},
            },
        )
        assert response.status_code == 422
        assert "kind cannot change" in response.json()["error"]["message"]


class TestEnabling:
    async def test_disabling_needs_a_reason(self, app, notify_admin, clean_channels) -> None:
        """Disabling means a critical alert reaches nobody here."""
        application, client = app
        as_user(application, notify_admin)
        created = (await client.post(f"{PREFIX_URL}/channels", json=webhook_body())).json()
        await client.post(f"{PREFIX_URL}/channels/{created['id']}/enable", json={"enabled": True})

        refused = await client.post(
            f"{PREFIX_URL}/channels/{created['id']}/enable",
            json={"enabled": False, "reason": "no"},
        )
        assert refused.status_code == 422

        accepted = await client.post(
            f"{PREFIX_URL}/channels/{created['id']}/enable",
            json={"enabled": False, "reason": "Receiver decommissioned in the SOC migration"},
        )
        assert accepted.status_code == 200
        assert accepted.json()["enabled"] is False

    async def test_enabling_needs_no_reason(self, app, notify_admin, clean_channels) -> None:
        application, client = app
        as_user(application, notify_admin)
        created = (await client.post(f"{PREFIX_URL}/channels", json=webhook_body())).json()
        response = await client.post(
            f"{PREFIX_URL}/channels/{created['id']}/enable", json={"enabled": True}
        )
        assert response.status_code == 200
        assert response.json()["enabled"] is True


class TestRoles:
    async def test_an_analyst_cannot_see_the_destinations(self, app, notify_analyst) -> None:
        application, client = app
        as_user(application, notify_analyst)
        assert (await client.get(f"{PREFIX_URL}/channels")).status_code == 403

    async def test_an_officer_can_read_but_not_configure(self, app, notify_officer) -> None:
        application, client = app
        as_user(application, notify_officer)
        assert (await client.get(f"{PREFIX_URL}/channels")).status_code == 200
        created = await client.post(
            f"{PREFIX_URL}/channels", json=webhook_body(name="notify-test-officer")
        )
        assert created.status_code == 403


class TestTesting:
    async def test_a_test_send_reports_the_result_inline(
        self, app, notify_admin, receiver, clean_channels
    ) -> None:
        application, client = app
        as_user(application, notify_admin)
        created = (await client.post(f"{PREFIX_URL}/channels", json=webhook_body())).json()

        receiver["status"] = 204
        response = await client.post(f"{PREFIX_URL}/channels/{created['id']}/test")
        assert response.status_code == 200
        assert response.json() == {"delivered": True, "detail": "HTTP 204", "retryable": False}
        assert receiver["requests"][-1].headers["X-AML-Event"] == "channel.test"

    async def test_a_failed_test_is_still_a_200(
        self, app, notify_admin, receiver, clean_channels
    ) -> None:
        """The request succeeded in doing what was asked; the failure is the answer."""
        application, client = app
        as_user(application, notify_admin)
        created = (await client.post(f"{PREFIX_URL}/channels", json=webhook_body())).json()

        receiver["status"] = 404
        response = await client.post(f"{PREFIX_URL}/channels/{created['id']}/test")
        assert response.status_code == 200
        assert response.json()["delivered"] is False

        # And the channel's own health summary now says so.
        channel = (await client.get(f"{PREFIX_URL}/channels/{created['id']}")).json()
        assert channel["last_failure_at"] is not None
        assert channel["last_error"] == "HTTP 404"

    async def test_a_test_does_not_enter_the_outbox(
        self, app, notify_admin, receiver, clean_channels
    ) -> None:
        application, client = app
        as_user(application, notify_admin)
        created = (await client.post(f"{PREFIX_URL}/channels", json=webhook_body())).json()
        await client.post(f"{PREFIX_URL}/channels/{created['id']}/test")

        outbox = (
            await client.get(f"{PREFIX_URL}/outbox", params={"channel_id": created["id"]})
        ).json()
        assert outbox["total"] == 0


class TestOutboxAndDelivery:
    async def test_an_event_reaches_every_subscriber_once(
        self, app, notify_admin, settings_with_key, db_settings, clean_channels
    ) -> None:
        """The dedupe index makes a second enqueue a no-op, with no check first."""
        application, client = app
        as_user(application, notify_admin)
        created = (await client.post(f"{PREFIX_URL}/channels", json=webhook_body())).json()
        await client.post(f"{PREFIX_URL}/channels/{created['id']}/enable", json={"enabled": True})

        engine = build_engine(db_settings)
        factory = build_session_factory(engine)
        async with factory() as producer:
            emitter = NotificationEmitter(producer, settings_with_key)
            first = await emitter.emit(
                event=NotificationEvent.ALERT_CRITICAL,
                entity_type="alert",
                entity_id="ALTNOTIFY0000000000000000000001",
                detail={"risk_level": "critical", "score": 90, "rules": ["R009"]},
            )
            second = await emitter.emit(
                event=NotificationEvent.ALERT_CRITICAL,
                entity_type="alert",
                entity_id="ALTNOTIFY0000000000000000000001",
                detail={"risk_level": "critical", "score": 90, "rules": ["R009"]},
            )
            await producer.commit()
        await engine.dispose()

        assert (first, second) == (1, 0)
        outbox = (
            await client.get(f"{PREFIX_URL}/outbox", params={"channel_id": created["id"]})
        ).json()
        assert outbox["total"] == 1
        assert outbox["deliveries"][0]["status"] == "pending"

    async def test_a_rolled_back_change_queues_nothing(
        self, app, notify_admin, settings_with_key, db_settings, clean_channels
    ) -> None:
        """The whole argument for an outbox, asserted."""
        application, client = app
        as_user(application, notify_admin)
        created = (await client.post(f"{PREFIX_URL}/channels", json=webhook_body())).json()
        await client.post(f"{PREFIX_URL}/channels/{created['id']}/enable", json={"enabled": True})

        engine = build_engine(db_settings)
        factory = build_session_factory(engine)
        async with factory() as producer:
            await NotificationEmitter(producer, settings_with_key).emit(
                event=NotificationEvent.ALERT_CRITICAL,
                entity_type="alert",
                entity_id="ALTROLLBACK00000000000000000001",
                detail={"risk_level": "critical"},
            )
            await producer.rollback()
        await engine.dispose()

        outbox = (
            await client.get(f"{PREFIX_URL}/outbox", params={"channel_id": created["id"]})
        ).json()
        assert outbox["total"] == 0

    async def test_a_drain_delivers_and_records_the_time(
        self, app, notify_admin, settings_with_key, db_settings, receiver, clean_channels
    ) -> None:
        application, client = app
        as_user(application, notify_admin)
        created = (await client.post(f"{PREFIX_URL}/channels", json=webhook_body())).json()
        await client.post(f"{PREFIX_URL}/channels/{created['id']}/enable", json={"enabled": True})

        engine = build_engine(db_settings)
        factory = build_session_factory(engine)
        async with factory() as producer:
            await NotificationEmitter(producer, settings_with_key).emit(
                event=NotificationEvent.ALERT_CRITICAL,
                entity_type="alert",
                entity_id="ALTDRAIN000000000000000000000001",
                detail={"risk_level": "critical", "score": 85, "rules": ["R001"]},
            )
            await producer.commit()

        receiver["status"] = 200
        async with factory() as worker:
            report = await NotificationDispatcher(
                worker, settings_with_key, receiver["client"]
            ).drain()
        await engine.dispose()

        assert (report.claimed, report.delivered, report.dead) == (1, 1, 0)
        row = (
            await client.get(f"{PREFIX_URL}/outbox", params={"channel_id": created["id"]})
        ).json()["deliveries"][0]
        assert row["status"] == "delivered"
        assert row["delivered_at"] is not None
        assert row["attempts"] == 1
        # The receiver saw a signed body for the real event.
        assert receiver["requests"][-1].headers["X-AML-Event"] == "alert.critical"

    async def test_a_permanent_failure_dies_on_the_first_attempt(
        self, app, notify_admin, settings_with_key, db_settings, receiver, clean_channels
    ) -> None:
        """Five more attempts at a 404 is latency added to a wrong answer."""
        application, client = app
        as_user(application, notify_admin)
        created = (await client.post(f"{PREFIX_URL}/channels", json=webhook_body())).json()
        await client.post(f"{PREFIX_URL}/channels/{created['id']}/enable", json={"enabled": True})

        engine = build_engine(db_settings)
        factory = build_session_factory(engine)
        async with factory() as producer:
            await NotificationEmitter(producer, settings_with_key).emit(
                event=NotificationEvent.ALERT_CRITICAL,
                entity_type="alert",
                entity_id="ALTDEAD0000000000000000000000001",
                detail={"risk_level": "critical"},
            )
            await producer.commit()

        receiver["status"] = 404
        async with factory() as worker:
            report = await NotificationDispatcher(
                worker, settings_with_key, receiver["client"]
            ).drain()
        await engine.dispose()

        assert (report.delivered, report.dead) == (0, 1)
        row = (
            await client.get(f"{PREFIX_URL}/outbox", params={"channel_id": created["id"]})
        ).json()["deliveries"][0]
        assert row["status"] == "dead"
        assert row["attempts"] == 1
        assert row["last_error"] == "HTTP 404"

    async def test_a_transient_failure_is_scheduled_rather_than_killed(
        self, app, notify_admin, settings_with_key, db_settings, receiver, clean_channels
    ) -> None:
        application, client = app
        as_user(application, notify_admin)
        created = (await client.post(f"{PREFIX_URL}/channels", json=webhook_body())).json()
        await client.post(f"{PREFIX_URL}/channels/{created['id']}/enable", json={"enabled": True})

        engine = build_engine(db_settings)
        factory = build_session_factory(engine)
        async with factory() as producer:
            await NotificationEmitter(producer, settings_with_key).emit(
                event=NotificationEvent.ALERT_CRITICAL,
                entity_type="alert",
                entity_id="ALTRETRY000000000000000000000001",
                detail={"risk_level": "critical"},
            )
            await producer.commit()

        receiver["status"] = 503
        async with factory() as worker:
            report = await NotificationDispatcher(
                worker, settings_with_key, receiver["client"]
            ).drain()
        await engine.dispose()

        assert (report.retrying, report.dead) == (1, 0)
        row = (
            await client.get(f"{PREFIX_URL}/outbox", params={"channel_id": created["id"]})
        ).json()["deliveries"][0]
        assert row["status"] == "pending"
        assert row["attempts"] == 1

    async def test_a_dead_delivery_can_be_retried_with_a_fresh_budget(
        self, app, notify_admin, settings_with_key, db_settings, receiver, clean_channels
    ) -> None:
        application, client = app
        as_user(application, notify_admin)
        created = (await client.post(f"{PREFIX_URL}/channels", json=webhook_body())).json()
        await client.post(f"{PREFIX_URL}/channels/{created['id']}/enable", json={"enabled": True})

        engine = build_engine(db_settings)
        factory = build_session_factory(engine)
        async with factory() as producer:
            await NotificationEmitter(producer, settings_with_key).emit(
                event=NotificationEvent.ALERT_CRITICAL,
                entity_type="alert",
                entity_id="ALTREVIVE00000000000000000000001",
                detail={"risk_level": "critical"},
            )
            await producer.commit()

        receiver["status"] = 404
        async with factory() as worker:
            await NotificationDispatcher(worker, settings_with_key, receiver["client"]).drain()

        dead = (await client.get(f"{PREFIX_URL}/outbox", params={"status": "dead"})).json()[
            "deliveries"
        ][0]
        revived = await client.post(f"{PREFIX_URL}/outbox/{dead['id']}/retry")
        assert revived.status_code == 200
        assert revived.json()["status"] == "pending"
        assert revived.json()["attempts"] == 0

        # And it really is sendable again.
        receiver["status"] = 200
        async with factory() as worker:
            report = await NotificationDispatcher(
                worker, settings_with_key, receiver["client"]
            ).drain()
        await engine.dispose()
        assert report.delivered == 1

    async def test_only_a_dead_delivery_can_be_retried(
        self, app, notify_admin, settings_with_key, db_settings, clean_channels
    ) -> None:
        application, client = app
        as_user(application, notify_admin)
        created = (await client.post(f"{PREFIX_URL}/channels", json=webhook_body())).json()
        await client.post(f"{PREFIX_URL}/channels/{created['id']}/enable", json={"enabled": True})

        engine = build_engine(db_settings)
        factory = build_session_factory(engine)
        async with factory() as producer:
            await NotificationEmitter(producer, settings_with_key).emit(
                event=NotificationEvent.ALERT_CRITICAL,
                entity_type="alert",
                entity_id="ALTPENDING0000000000000000000001",
                detail={"risk_level": "critical"},
            )
            await producer.commit()
        await engine.dispose()

        pending = (await client.get(f"{PREFIX_URL}/outbox")).json()["deliveries"][0]
        response = await client.post(f"{PREFIX_URL}/outbox/{pending['id']}/retry")
        assert response.status_code == 409

    async def test_a_disabled_channel_keeps_what_it_was_owed(
        self, app, notify_admin, settings_with_key, db_settings, receiver, clean_channels
    ) -> None:
        """Disabling is a pause, not a deletion: re-enabling delivers the backlog."""
        application, client = app
        as_user(application, notify_admin)
        created = (await client.post(f"{PREFIX_URL}/channels", json=webhook_body())).json()
        await client.post(f"{PREFIX_URL}/channels/{created['id']}/enable", json={"enabled": True})

        engine = build_engine(db_settings)
        factory = build_session_factory(engine)
        async with factory() as producer:
            await NotificationEmitter(producer, settings_with_key).emit(
                event=NotificationEvent.ALERT_CRITICAL,
                entity_type="alert",
                entity_id="ALTPAUSED00000000000000000000001",
                detail={"risk_level": "critical"},
            )
            await producer.commit()

        await client.post(
            f"{PREFIX_URL}/channels/{created['id']}/enable",
            json={"enabled": False, "reason": "Paused while the receiver is migrated"},
        )
        async with factory() as worker:
            paused = await NotificationDispatcher(
                worker, settings_with_key, receiver["client"]
            ).drain()
        assert (paused.skipped, paused.delivered) == (1, 0)

        await client.post(f"{PREFIX_URL}/channels/{created['id']}/enable", json={"enabled": True})
        receiver["status"] = 200
        async with factory() as worker:
            resumed = await NotificationDispatcher(
                worker, settings_with_key, receiver["client"]
            ).drain()
        await engine.dispose()
        assert resumed.delivered == 1

    async def test_delivery_switched_off_queues_without_sending(
        self, app, notify_admin, settings_with_key, db_settings, receiver, clean_channels
    ) -> None:
        """The switch must not lose the quiet period's notifications."""
        application, client = app
        as_user(application, notify_admin)
        created = (await client.post(f"{PREFIX_URL}/channels", json=webhook_body())).json()
        await client.post(f"{PREFIX_URL}/channels/{created['id']}/enable", json={"enabled": True})

        engine = build_engine(db_settings)
        factory = build_session_factory(engine)
        async with factory() as producer:
            await NotificationEmitter(producer, settings_with_key).emit(
                event=NotificationEvent.ALERT_CRITICAL,
                entity_type="alert",
                entity_id="ALTSWITCH00000000000000000000001",
                detail={"risk_level": "critical"},
            )
            await producer.commit()

        off = settings_with_key.model_copy(update={"notifications_enabled": False})
        async with factory() as worker:
            report = await NotificationDispatcher(worker, off, receiver["client"]).drain()
        assert report.claimed == 0

        async with factory() as worker:
            resumed = await NotificationDispatcher(
                worker, settings_with_key, receiver["client"]
            ).drain()
        await engine.dispose()
        assert resumed.delivered == 1
