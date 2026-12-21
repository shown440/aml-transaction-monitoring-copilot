"""Delivery mechanics with no database and no network.

What these cover, in order of how much they matter:

* **the retryable / permanent split** — a wrong URL must die on the first
  attempt and a restarting receiver must not, because retrying a
  permanent failure is latency added to a wrong answer;
* **the signature** — over timestamp *and* body, so a replayed body is
  rejectable without the receiver keeping state;
* **the payload's silence** — no customer, account, amount or narrative
  reaches a webhook or an inbox;
* **the backoff curve and its cap**.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import smtplib
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest

from src.config import Settings
from src.exceptions import ConfigurationError
from src.notifications.constants import (
    SIGNATURE_HEADER,
    SIGNATURE_TIMESTAMP_HEADER,
    NotificationEvent,
)
from src.notifications.crypto import PREFIX, SecretBox, open_config
from src.notifications.delivery import EmailSender, WebhookSender, sign_body
from src.notifications.dispatcher import next_attempt_delay
from src.notifications.payload import build_payload, build_test_payload, console_link, dedupe_key

MOMENT = datetime(2026, 3, 14, 9, 30, tzinfo=UTC)
#: A valid Fernet key, fixed so the tests are deterministic. It protects
#: nothing: it exists only in this file.
TEST_KEY = "o7IcKqMvKNSbGfsNQy1qEH4oF8W1cM6cQYv0S3bQ0mA="


def payload_for(event: NotificationEvent = NotificationEvent.ALERT_CRITICAL) -> dict[str, Any]:
    return build_payload(
        event=event,
        entity_type="alert",
        entity_id="ALT000000000000000000000000000001",
        occurred_at=MOMENT,
        detail={"risk_level": "critical", "score": 85, "rules": ["R001", "R009"]},
        environment="development",
        console_url="http://localhost:5173/alerts/ALT000000000000000000000000000001",
    )


def client_returning(status_code: int) -> httpx.AsyncClient:
    """An httpx client whose every request gets one canned response."""

    def handler(request: httpx.Request) -> httpx.Response:
        handler.seen = request  # type: ignore[attr-defined]
        return httpx.Response(status_code, text="ignored body")

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


class TestWebhookOutcomes:
    @pytest.mark.asyncio
    async def test_a_2xx_is_delivered(self) -> None:
        async with client_returning(204) as client:
            outcome = await WebhookSender(client, 5.0).send(
                {"url": "https://hooks.example.invalid/aml"}, payload_for()
            )
        assert outcome.delivered is True
        assert outcome.detail == "HTTP 204"

    @pytest.mark.asyncio
    @pytest.mark.parametrize("status_code", [500, 502, 503, 429, 408])
    async def test_a_receiver_problem_is_retryable(self, status_code: int) -> None:
        async with client_returning(status_code) as client:
            outcome = await WebhookSender(client, 5.0).send(
                {"url": "https://hooks.example.invalid/aml"}, payload_for()
            )
        assert outcome.delivered is False
        assert outcome.retryable is True

    @pytest.mark.asyncio
    @pytest.mark.parametrize("status_code", [400, 401, 403, 404, 410, 422])
    async def test_a_request_problem_is_not_retryable(self, status_code: int) -> None:
        """A wrong URL or a revoked token fails identically six times."""
        async with client_returning(status_code) as client:
            outcome = await WebhookSender(client, 5.0).send(
                {"url": "https://hooks.example.invalid/aml"}, payload_for()
            )
        assert outcome.delivered is False
        assert outcome.retryable is False

    @pytest.mark.asyncio
    async def test_a_timeout_is_retryable(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectTimeout("too slow", request=request)

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            outcome = await WebhookSender(client, 5.0).send(
                {"url": "https://hooks.example.invalid/aml"}, payload_for()
            )
        assert (outcome.delivered, outcome.retryable) == (False, True)

    @pytest.mark.asyncio
    async def test_a_channel_with_no_url_dies_rather_than_retrying(self) -> None:
        async with client_returning(200) as client:
            outcome = await WebhookSender(client, 5.0).send({}, payload_for())
        assert (outcome.delivered, outcome.retryable) == (False, False)
        assert "no URL" in outcome.detail


class TestSignature:
    def test_the_timestamp_is_inside_the_signed_material(self) -> None:
        body = b'{"event":"alert.critical"}'
        expected = hmac.new(b"topsecret", b"2026-03-14T09:30:00+00:00." + body, hashlib.sha256)
        assert sign_body("topsecret", "2026-03-14T09:30:00+00:00", body) == (
            f"sha256={expected.hexdigest()}"
        )

    def test_a_different_timestamp_changes_the_signature(self) -> None:
        body = b"{}"
        assert sign_body("s", "a", body) != sign_body("s", "b", body)

    @pytest.mark.asyncio
    async def test_the_signature_covers_the_bytes_that_were_sent(self) -> None:
        """Serialise once, sign that, send that. Re-encoding would break it."""
        async with client_returning(200) as client:
            sender = WebhookSender(client, 5.0)
            await sender.send(
                {"url": "https://hooks.example.invalid/aml", "secret": "topsecret"},
                payload_for(),
            )
            request = client._transport.handler.seen  # type: ignore[attr-defined]

        timestamp = request.headers[SIGNATURE_TIMESTAMP_HEADER]
        assert request.headers[SIGNATURE_HEADER] == sign_body(
            "topsecret", timestamp, request.content
        )
        # And the bytes really are the payload, not a re-serialisation.
        assert json.loads(request.content)["event"] == "alert.critical"

    @pytest.mark.asyncio
    async def test_an_unsigned_channel_sends_no_signature_header(self) -> None:
        async with client_returning(200) as client:
            await WebhookSender(client, 5.0).send(
                {"url": "https://hooks.example.invalid/aml"}, payload_for()
            )
            request = client._transport.handler.seen  # type: ignore[attr-defined]
        assert SIGNATURE_HEADER not in request.headers

    @pytest.mark.asyncio
    async def test_a_configured_header_cannot_overwrite_the_signature(self) -> None:
        async with client_returning(200) as client:
            await WebhookSender(client, 5.0).send(
                {
                    "url": "https://hooks.example.invalid/aml",
                    "secret": "topsecret",
                    "headers": {"X-AML-Signature": "sha256=forged", "X-Team": "soc"},
                },
                payload_for(),
            )
            request = client._transport.handler.seen  # type: ignore[attr-defined]
        assert request.headers[SIGNATURE_HEADER] != "sha256=forged"
        assert request.headers["X-Team"] == "soc"


class TestPayloadSilence:
    """The rule from `payload.py`, asserted rather than trusted."""

    def test_a_payload_carries_a_pointer_and_a_classification(self) -> None:
        body = payload_for()
        assert body["entity"] == {
            "type": "alert",
            "id": "ALT000000000000000000000000000001",
        }
        assert body["event_label"] == "Critical alert raised"
        assert body["link"].endswith("/alerts/ALT000000000000000000000000000001")

    def test_nothing_identifying_appears_anywhere_in_the_json(self) -> None:
        rendered = json.dumps(payload_for()).lower()
        for forbidden in ("account", "customer", "amount", "name", "narrative", "nid"):
            assert forbidden not in rendered, forbidden

    def test_the_timestamp_states_its_offset(self) -> None:
        assert payload_for()["occurred_at"].endswith("+00:00")

    def test_a_test_payload_is_not_a_real_event(self) -> None:
        body = build_test_payload(
            environment="development",
            console_url="http://localhost:5173",
            channel_id="ch-1",
            occurred_at=MOMENT,
        )
        assert body["event"] == "channel.test"
        assert body["event"] not in {event.value for event in NotificationEvent}
        assert body["detail"]["test"] is True

    def test_an_unknown_entity_type_links_to_the_console_root(self) -> None:
        assert console_link("http://localhost:5173/", "nonsense", "x") == "http://localhost:5173"

    def test_the_dedupe_key_distinguishes_a_second_cycle(self) -> None:
        first = dedupe_key("ch-1", NotificationEvent.FILING_PENDING_APPROVAL, "f-1")
        second = dedupe_key("ch-1", NotificationEvent.FILING_PENDING_APPROVAL, "f-1", "cycle-2")
        assert first != second
        assert len(second) <= 160


class TestEmail:
    def test_the_subject_names_the_environment_outside_production(self) -> None:
        sender = EmailSender(5.0)
        message = sender._compose(
            {"sender": "aml@example.invalid"}, payload_for(), ["compliance@example.invalid"]
        )
        assert message["Subject"] == "[development] Critical alert raised"

    def test_the_body_states_what_it_does_not_carry(self) -> None:
        message = EmailSender(5.0)._compose({}, payload_for(), ["a@example.invalid"])
        body = message.get_content()
        assert "no customer, account or amount detail" in body
        assert "ALT000000000000000000000000000001" in body

    @pytest.mark.asyncio
    async def test_a_channel_with_no_recipient_dies_rather_than_retrying(self) -> None:
        outcome = await EmailSender(5.0).send({"host": "localhost"}, payload_for())
        assert (outcome.delivered, outcome.retryable) == (False, False)

    @pytest.mark.asyncio
    async def test_a_4xx_from_the_mail_server_is_retryable(self, monkeypatch) -> None:
        """451 is "try later" in the protocol itself."""

        def explode(*args: Any, **kwargs: Any) -> None:
            raise smtplib.SMTPResponseException(451, b"mailbox busy")

        monkeypatch.setattr(smtplib, "SMTP", explode)
        outcome = await EmailSender(5.0).send(
            {"host": "mail.example.invalid", "recipients": ["a@example.invalid"]},
            payload_for(),
        )
        assert (outcome.delivered, outcome.retryable) == (False, True)

    @pytest.mark.asyncio
    async def test_a_5xx_from_the_mail_server_is_not(self, monkeypatch) -> None:
        def explode(*args: Any, **kwargs: Any) -> None:
            raise smtplib.SMTPResponseException(550, b"no such mailbox")

        monkeypatch.setattr(smtplib, "SMTP", explode)
        outcome = await EmailSender(5.0).send(
            {"host": "mail.example.invalid", "recipients": ["a@example.invalid"]},
            payload_for(),
        )
        assert (outcome.delivered, outcome.retryable) == (False, False)


class TestBackoff:
    def test_the_first_retry_waits_the_base_interval(self) -> None:
        settings = Settings(notification_backoff_seconds=30)
        assert next_attempt_delay(1, settings) == timedelta(seconds=30)

    def test_each_attempt_doubles(self) -> None:
        settings = Settings(notification_backoff_seconds=30)
        assert [next_attempt_delay(n, settings).total_seconds() for n in (1, 2, 3, 4)] == [
            30.0,
            60.0,
            120.0,
            240.0,
        ]

    def test_the_cap_holds(self) -> None:
        """Without it, attempt twelve is seventeen hours away."""
        settings = Settings(notification_backoff_seconds=30, notification_backoff_max_seconds=1800)
        assert next_attempt_delay(12, settings) == timedelta(seconds=1800)


class TestSecrets:
    def test_a_sealed_secret_round_trips(self) -> None:
        box = SecretBox(TEST_KEY)
        sealed = box.seal("hunter2")
        assert sealed.startswith(PREFIX)
        assert "hunter2" not in sealed
        assert box.open(sealed) == "hunter2"

    def test_an_empty_secret_stays_empty(self) -> None:
        """Empty means "this channel has no secret", a legitimate state."""
        box = SecretBox(TEST_KEY)
        assert box.seal("") == ""
        assert box.open("") == ""

    def test_a_key_that_cannot_read_a_row_is_a_configuration_error(self) -> None:
        sealed = SecretBox(TEST_KEY).seal("hunter2")
        other = SecretBox("5EL7Z0M0pG0IqO9eZ3dC5k2xGm7nJHSLb9n0PE2nPSQ=")
        with pytest.raises(ConfigurationError, match="NOTIFICATIONS_SECRET_KEY"):
            other.open(sealed)

    def test_no_key_configured_is_reported_as_configuration(self) -> None:
        with pytest.raises(ConfigurationError, match="NOTIFICATIONS_SECRET_KEY"):
            SecretBox("")

    def test_a_plaintext_value_is_refused_rather_than_used(self) -> None:
        with pytest.raises(ConfigurationError):
            SecretBox(TEST_KEY).open("hunter2")

    def test_open_config_decrypts_only_the_secret_keys(self) -> None:
        settings = Settings(notifications_secret_key=TEST_KEY)
        sealed = SecretBox(TEST_KEY).seal("hunter2")
        opened = open_config({"host": "mail", "port": 587, "password": sealed}, settings)
        assert opened == {"host": "mail", "port": 587, "password": "hunter2"}
