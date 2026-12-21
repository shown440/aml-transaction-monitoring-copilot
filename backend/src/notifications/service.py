"""Configuring where compliance signals go, and administering the outbox.

The decisions in this module, in the order they matter.

**A new channel is created disabled.** Always, with no option to create it
enabled. The credentials have not been proven to work, the event list has
not been reviewed by anybody but its author, and the first thing a wrongly
configured channel does is tell the wrong people about a critical alert.
Creating, testing and enabling are three acts, and the order is the
control.

**A secret is write-only.** The API accepts ``secret`` and ``password``
and never returns them — not masked, not truncated, not as a length. What
it returns is whether one is configured, which is the only thing the
console needs to render the form honestly. An administrator who has lost
the SMTP password gets it from wherever they got it the first time, not
from a compliance tool's REST API.

**Testing does not go through the outbox.** A test is sent inline, so the
administrator sees the result in the response rather than having to watch
a queue, and nothing about a test is ever stored as a notification. A test
delivery sitting in the outbox would show up in "what were we told about?"
forever, and it answers a different question.

**Nothing is deleted.** A channel is disabled; an outbox row stays. Both
are the record of who was told what, which is a question an examiner asks
about any control that is supposed to escalate.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from src.audit.constants import AuditAction
from src.audit.service import AuditService
from src.auth.constants import UserRole
from src.auth.models import User
from src.common.clock import utc_now
from src.common.logging import get_logger
from src.config import Settings
from src.exceptions import (
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ValidationError,
)
from src.notifications.constants import (
    ALL_EVENTS,
    EMAIL_KEYS,
    SECRET_KEYS,
    WEBHOOK_KEYS,
    ChannelKind,
    DeliveryStatus,
    NotificationEvent,
)
from src.notifications.crypto import open_config, secret_box
from src.notifications.delivery import DeliveryOutcome, EmailSender, WebhookSender
from src.notifications.models import NotificationChannel, NotificationDelivery
from src.notifications.payload import build_test_payload, console_link
from src.notifications.repository import NotificationRepository

log = get_logger(__name__)

__all__ = ["ChannelDraft", "NotificationService", "OutboxPage"]

#: Seeing where compliance signals are sent is oversight work: a
#: compliance officer is accountable for escalation having happened.
#: Changing a destination is administration.
READ_ROLE = UserRole.COMPLIANCE_OFFICER
WRITE_ROLE = UserRole.ADMIN


@dataclass(frozen=True, slots=True)
class ChannelDraft:
    """A validated channel configuration, ready to store.

    Separate from the request schema so validation has one home: the
    router parses shapes, this dataclass is the result of checking
    meanings, and the service only ever stores something that has been
    through both.
    """

    name: str
    kind: ChannelKind
    events: list[str]
    config: dict[str, Any]


@dataclass(frozen=True, slots=True)
class OutboxPage:
    """One page of the outbox, with the per-status depths beside it."""

    items: list[NotificationDelivery]
    total: int
    counts: dict[str, int]


class NotificationService:
    """Channel administration, inline tests, and outbox queries."""

    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        audit: AuditService,
        http_client: httpx.AsyncClient,
    ) -> None:
        self._session = session
        self._settings = settings
        self._audit = audit
        self._http = http_client
        self._repo = NotificationRepository(session)

    # ── Channels ──────────────────────────────────────────────────

    async def channels(self, *, actor: User) -> list[NotificationChannel]:
        self._require(actor, READ_ROLE, "view notification channels")
        return list(await self._repo.channels())

    async def channel(self, channel_id: str, *, actor: User) -> NotificationChannel:
        self._require(actor, READ_ROLE, "view notification channels")
        return await self._require_channel(channel_id)

    async def create_channel(self, draft: ChannelDraft, *, actor: User) -> NotificationChannel:
        """Store a new, disabled channel."""
        self._require(actor, WRITE_ROLE, "configure notification channels")
        if await self._repo.channel_named(draft.name) is not None:
            raise ConflictError(f"A channel named '{draft.name}' already exists.")

        channel = NotificationChannel(
            name=draft.name,
            kind=draft.kind,
            events=draft.events,
            config=self._seal(draft.config),
            enabled=False,
            created_by=actor.id,
        )
        self._repo.add_channel(channel)
        await self._repo.flush_and_refresh(channel)
        await self._audit.record(
            action=AuditAction.NOTIFICATION_CHANNEL_CREATED,
            entity_type="notification_channel",
            entity_id=channel.id,
            actor_id=actor.id,
            payload={
                "name": channel.name,
                "kind": channel.kind.value,
                "events": list(channel.events),
                # The destination is recorded, the credential never is.
                "destination": self._destination(draft.config, draft.kind),
            },
        )
        return channel

    async def update_channel(
        self,
        channel_id: str,
        draft: ChannelDraft,
        *,
        actor: User,
    ) -> NotificationChannel:
        """Replace a channel's name, events and configuration.

        A secret absent from the submitted configuration is **kept**, not
        cleared: the console cannot show it, so it cannot send it back,
        and treating its absence as "remove the password" would silently
        break a working channel every time somebody renamed it. Clearing
        is explicit — send the key with an empty string.
        """
        self._require(actor, WRITE_ROLE, "configure notification channels")
        channel = await self._require_channel(channel_id)
        if draft.name != channel.name and await self._repo.channel_named(draft.name) is not None:
            raise ConflictError(f"A channel named '{draft.name}' already exists.")
        if draft.kind is not channel.kind:
            raise ValidationError(
                "A channel's kind cannot change. Create a new channel instead, so the "
                "record of what the old destination received stays intact."
            )

        config = self._seal(draft.config, previous=channel.config)
        channel.name = draft.name
        channel.events = draft.events
        channel.config = config
        channel.updated_by = actor.id
        await self._repo.flush_and_refresh(channel)
        await self._audit.record(
            action=AuditAction.NOTIFICATION_CHANNEL_UPDATED,
            entity_type="notification_channel",
            entity_id=channel.id,
            actor_id=actor.id,
            payload={
                "name": channel.name,
                "events": list(channel.events),
                "destination": self._destination(config, channel.kind),
                "secret_changed": any(key in draft.config for key in SECRET_KEYS),
            },
        )
        return channel

    async def set_enabled(
        self,
        channel_id: str,
        *,
        enabled: bool,
        reason: str,
        actor: User,
    ) -> NotificationChannel:
        """Start or stop delivery to one channel.

        Disabling asks for a reason and enabling does not, which looks
        backwards until you ask who is harmed by each. Enabling a channel
        adds a recipient; disabling one means a critical alert will reach
        nobody at this destination, and "why did nothing escalate on the
        14th?" is a question that needs an answer in the record.
        """
        self._require(actor, WRITE_ROLE, "configure notification channels")
        channel = await self._require_channel(channel_id)
        if channel.enabled == enabled:
            return channel
        if not enabled and len(reason.strip()) < 10:
            raise ValidationError(
                "Disabling a channel needs a reason of at least 10 characters: it stops "
                "notifications reaching this destination."
            )

        channel.enabled = enabled
        channel.updated_by = actor.id
        await self._repo.flush_and_refresh(channel)
        await self._audit.record(
            action=(
                AuditAction.NOTIFICATION_CHANNEL_ENABLED
                if enabled
                else AuditAction.NOTIFICATION_CHANNEL_DISABLED
            ),
            entity_type="notification_channel",
            entity_id=channel.id,
            actor_id=actor.id,
            payload={"name": channel.name, "reason": reason.strip()},
        )
        return channel

    async def test_channel(self, channel_id: str, *, actor: User) -> DeliveryOutcome:
        """Send one test message now and report what happened.

        Runs against a **disabled** channel too, which is the whole point:
        testing before enabling is the order this service is built to
        encourage. The attempt is audited either way, because a test send
        is still traffic leaving the institution.
        """
        self._require(actor, WRITE_ROLE, "test notification channels")
        channel = await self._require_channel(channel_id)

        payload = build_test_payload(
            environment=self._settings.app_env.value,
            console_url=console_link(self._settings.console_base_url, "", ""),
            channel_id=channel.id,
            occurred_at=utc_now(),
        )
        outcome = await self._send(channel, payload)
        self._record_attempt(channel, outcome, at=utc_now())
        await self._audit.record(
            action=AuditAction.NOTIFICATION_CHANNEL_TESTED,
            entity_type="notification_channel",
            entity_id=channel.id,
            actor_id=actor.id,
            payload={
                "name": channel.name,
                "delivered": outcome.delivered,
                "detail": outcome.detail,
            },
        )
        return outcome

    # ── The outbox ────────────────────────────────────────────────

    async def outbox(
        self,
        *,
        actor: User,
        status: DeliveryStatus | None,
        channel_id: str | None,
        limit: int,
        offset: int,
    ) -> OutboxPage:
        self._require(actor, READ_ROLE, "view the notification outbox")
        items, total = await self._repo.deliveries(
            status=status, channel_id=channel_id, limit=limit, offset=offset
        )
        counts = await self._repo.counts_by_status()
        return OutboxPage(
            items=list(items),
            total=total,
            counts={status.value: counts.get(status, 0) for status in DeliveryStatus},
        )

    async def retry(self, delivery_id: str, *, actor: User) -> NotificationDelivery:
        """Make a dead delivery due again, with a fresh attempt budget.

        The attempt counter is reset rather than continued. A retry is a
        deliberate act taken after somebody fixed the receiver, so
        starting it one attempt from death would make the fix look like it
        had not worked.
        """
        self._require(actor, WRITE_ROLE, "retry a notification")
        delivery = await self._repo.delivery(delivery_id)
        if delivery is None:
            raise NotFoundError("notification delivery", delivery_id)
        if delivery.status is not DeliveryStatus.DEAD:
            raise ConflictError(
                f"Only a dead delivery can be retried; this one is '{delivery.status.value}'."
            )

        delivery.status = DeliveryStatus.PENDING
        delivery.attempts = 0
        delivery.next_attempt_at = utc_now()
        delivery.last_error = ""
        await self._session.flush()
        await self._audit.record(
            action=AuditAction.NOTIFICATION_DELIVERY_RETRIED,
            entity_type="notification_delivery",
            entity_id=delivery.id,
            actor_id=actor.id,
            payload={"event": delivery.event.value, "channel_id": delivery.channel_id},
        )
        return delivery

    # ── Shared with the worker ────────────────────────────────────

    async def _send(self, channel: NotificationChannel, payload: dict[str, Any]) -> DeliveryOutcome:
        """One attempt against one channel, with its secrets decrypted."""
        config = self._open(channel.config)
        if channel.kind is ChannelKind.WEBHOOK:
            return await WebhookSender(
                self._http, self._settings.notification_timeout_seconds
            ).send(config, payload)
        return await EmailSender(self._settings.notification_timeout_seconds).send(config, payload)

    @staticmethod
    def _record_attempt(
        channel: NotificationChannel, outcome: DeliveryOutcome, *, at: datetime
    ) -> None:
        """Keep the channel's health summary current."""
        if outcome.delivered:
            channel.last_success_at = at
            channel.last_error = ""
        else:
            channel.last_failure_at = at
            channel.last_error = outcome.detail[:500]

    # ── Validation and secrets ────────────────────────────────────

    def draft_from(
        self,
        *,
        name: str,
        kind: ChannelKind,
        events: list[str],
        config: dict[str, Any],
    ) -> ChannelDraft:
        """Check a submitted configuration and return it ready to store.

        Every rejection here is phrased as what is wrong with the
        configuration, not as a schema error, because the person reading
        it is configuring a destination in a form — "port must be between
        1 and 65535" is actionable, "value_error.number.not_ge" is not.
        """
        clean_name = name.strip()
        if not clean_name:
            raise ValidationError("A channel needs a name.")

        known = {event.value for event in ALL_EVENTS}
        unknown = [event for event in events if event not in known]
        if unknown:
            raise ValidationError(f"Unknown event(s): {', '.join(sorted(unknown))}.")
        if not events:
            raise ValidationError(
                "A channel must subscribe to at least one event, or it is configuration "
                "that does nothing."
            )

        allowed = WEBHOOK_KEYS if kind is ChannelKind.WEBHOOK else EMAIL_KEYS
        extra = set(config) - allowed
        if extra:
            raise ValidationError(
                f"These settings do not apply to a {kind.value} channel: "
                f"{', '.join(sorted(extra))}."
            )

        checked = (
            self._check_webhook(config)
            if kind is ChannelKind.WEBHOOK
            else self._check_email(config)
        )
        # De-duplicate the subscription list while keeping the declared
        # order, so a repeated checkbox cannot produce two notifications.
        ordered = [event.value for event in ALL_EVENTS if event.value in set(events)]
        return ChannelDraft(name=clean_name, kind=kind, events=ordered, config=checked)

    def _check_webhook(self, config: dict[str, Any]) -> dict[str, Any]:
        url = str(config.get("url") or "").strip()
        if not url:
            raise ValidationError("A webhook channel needs a URL.")
        if not url.startswith(("http://", "https://")):
            raise ValidationError("A webhook URL must start with http:// or https://.")
        if "@" in url.split("/", 3)[2]:
            # Credentials in the authority component would be stored in
            # the clear in a column that is not treated as a secret.
            raise ValidationError(
                "A webhook URL must not embed credentials. Use the signing secret, or a "
                "header, so the credential is stored encrypted."
            )
        if self._settings.is_production and url.startswith("http://"):
            raise ValidationError(
                "In production a webhook must use https:// — the payload names a case id."
            )

        checked: dict[str, Any] = {"url": url}
        if "secret" in config:
            checked["secret"] = str(config["secret"] or "")
        headers = config.get("headers")
        if headers is not None:
            if not isinstance(headers, dict) or any(
                not isinstance(k, str) or not isinstance(v, str) for k, v in headers.items()
            ):
                raise ValidationError("Webhook headers must be a flat object of strings.")
            checked["headers"] = dict(headers)
        return checked

    def _check_email(self, config: dict[str, Any]) -> dict[str, Any]:
        host = str(config.get("host") or "").strip()
        if not host:
            raise ValidationError("An email channel needs an SMTP host.")
        port = int(config.get("port") or 25)
        if not 1 <= port <= 65_535:
            raise ValidationError("The SMTP port must be between 1 and 65535.")

        recipients = [str(r).strip() for r in (config.get("recipients") or []) if str(r).strip()]
        if not recipients:
            raise ValidationError("An email channel needs at least one recipient.")
        for address in recipients:
            if "@" not in address or address.startswith("@") or address.endswith("@"):
                raise ValidationError(f"'{address}' is not an email address.")

        use_tls = bool(config.get("use_tls"))
        use_starttls = bool(config.get("use_starttls"))
        if use_tls and use_starttls:
            raise ValidationError(
                "Choose either implicit TLS (port 465) or STARTTLS (port 587), not both."
            )

        checked: dict[str, Any] = {
            "host": host,
            "port": port,
            "use_tls": use_tls,
            "use_starttls": use_starttls,
            "recipients": recipients,
            "sender": str(config.get("sender") or "").strip() or "aml-copilot@localhost",
        }
        username = str(config.get("username") or "").strip()
        if username:
            checked["username"] = username
        if "password" in config:
            checked["password"] = str(config["password"] or "")
        return checked

    def _seal(
        self, config: dict[str, Any], *, previous: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Encrypt the secret values, carrying forward the ones not resubmitted."""
        box = None
        sealed = dict(config)
        for key in SECRET_KEYS:
            if key in sealed:
                if sealed[key]:
                    box = box or secret_box(self._settings)
                    sealed[key] = box.seal(str(sealed[key]))
                else:
                    # Explicitly cleared.
                    sealed.pop(key)
            elif previous and previous.get(key):
                sealed[key] = previous[key]
        return sealed

    def _open(self, config: dict[str, Any]) -> dict[str, Any]:
        """Decrypt the secret values for one send."""
        return open_config(config, self._settings)

    @staticmethod
    def _destination(config: dict[str, Any], kind: ChannelKind) -> str:
        """A one-line description of where this channel points, for the audit trail."""
        if kind is ChannelKind.WEBHOOK:
            url = str(config.get("url", ""))
            # Host and scheme only: a path can carry a token, and several
            # chat vendors put exactly that in it.
            parts = url.split("/")
            return "/".join(parts[:3]) + "/…" if len(parts) > 3 else url
        recipients = config.get("recipients") or []
        return f"{config.get('host', '')}:{config.get('port', '')} → {len(recipients)} recipient(s)"

    # ── Helpers ───────────────────────────────────────────────────

    async def _require_channel(self, channel_id: str) -> NotificationChannel:
        channel = await self._repo.channel(channel_id)
        if channel is None:
            raise NotFoundError("notification channel", channel_id)
        return channel

    @staticmethod
    def _require(actor: User, role: UserRole, what: str) -> None:
        if not actor.role.at_least(role):
            raise AuthorizationError(f"Only a {role.value} or above may {what}.")

    @staticmethod
    def has_secret(config: dict[str, Any], key: str) -> bool:
        """Whether a secret is configured, which is all the API will say."""
        return bool(config.get(key))

    @staticmethod
    def events_of(channel: NotificationChannel) -> list[NotificationEvent]:
        return [event for event in ALL_EVENTS if event.value in (channel.events or [])]
