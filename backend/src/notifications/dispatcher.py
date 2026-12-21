"""Draining the outbox: the worker's half of delivery.

One cycle does exactly this: claim a bounded batch of due rows, attempt
each one, and write the result back. The transaction spans the whole
cycle, because the row lock taken by ``FOR UPDATE SKIP LOCKED`` is what
stops a second worker sending the same notification, and a lock released
before the attempt finishes protects nothing.

The backoff
-----------
Exponential from a configured base, doubling per attempt, capped. The cap
matters more than the curve: without it, attempt twelve at a 30-second
base is seventeen hours away, which is indistinguishable from giving up
while still occupying a row that says "pending". With it, a receiver that
comes back after an outage gets its queue delivered within one capped
interval.

No jitter, and that is a deliberate omission rather than an oversight.
Jitter exists to stop a thundering herd of independent clients
synchronising on one server; here the entire herd is one worker draining
one bounded batch, and the batch size is the thing that protects the
receiver.

Why a cycle commits once at the end
-----------------------------------
Each attempt's result is written to its row, and the whole batch commits
together. A per-row commit would release the lock mid-batch and let a
second worker claim rows this one is still working through. The failure
mode of the single commit — a worker killed mid-cycle re-delivers the
batch — is the at-least-once guarantee the receiver is already told to
expect, and every payload carries the delivery id it can deduplicate on.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from src.common.clock import utc_now
from src.common.logging import get_logger
from src.config import Settings
from src.exceptions import ConfigurationError
from src.notifications.constants import ChannelKind, DeliveryStatus
from src.notifications.crypto import open_config
from src.notifications.delivery import DeliveryOutcome, EmailSender, WebhookSender
from src.notifications.models import NotificationChannel, NotificationDelivery
from src.notifications.repository import NotificationRepository

log = get_logger(__name__)

__all__ = ["DrainReport", "NotificationDispatcher", "next_attempt_delay"]


def next_attempt_delay(attempts: int, settings: Settings) -> timedelta:
    """How long to wait before attempt number ``attempts + 1``.

    ``attempts`` is the number already made, so the first retry waits the
    base interval rather than twice it. Doubling is computed by shifting
    rather than by ``**`` to keep it exact for large attempt counts, and
    the result is clamped before it becomes a timedelta.
    """
    exponent = max(attempts - 1, 0)
    # A guard against a configured max_attempts large enough to overflow
    # the shift into something absurd before the clamp sees it.
    exponent = min(exponent, 20)
    seconds = settings.notification_backoff_seconds * (2**exponent)
    return timedelta(seconds=min(seconds, settings.notification_backoff_max_seconds))


@dataclass(frozen=True, slots=True)
class DrainReport:
    """What one cycle did, for the log line and the job's return value."""

    claimed: int
    delivered: int
    retrying: int
    dead: int
    skipped: int

    @property
    def is_quiet(self) -> bool:
        """True when there was nothing to do, so the log can stay quiet."""
        return self.claimed == 0


class NotificationDispatcher:
    """Sends what the outbox owes. Holds no request state."""

    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        http_client: httpx.AsyncClient,
    ) -> None:
        self._session = session
        self._settings = settings
        self._repo = NotificationRepository(session)
        self._webhook = WebhookSender(http_client, settings.notification_timeout_seconds)
        self._email = EmailSender(settings.notification_timeout_seconds)

    async def drain(self, *, now: datetime | None = None) -> DrainReport:
        """Attempt every due delivery, up to the configured batch size."""
        if not self._settings.notifications_enabled:
            # Rows keep accumulating and stay due. That is the documented
            # behaviour of the switch: turning delivery off must not lose
            # the notifications from the quiet period.
            return DrainReport(0, 0, 0, 0, 0)

        moment = now or utc_now()
        due = await self._repo.claim_due(now=moment, limit=self._settings.notification_batch_size)
        if not due:
            return DrainReport(0, 0, 0, 0, 0)

        delivered = retrying = dead = skipped = 0
        for row in due:
            channel = await self._repo.channel(row.channel_id)
            if channel is None or not channel.enabled:
                # The channel was disabled after the row was queued. The
                # row is left pending rather than killed: re-enabling the
                # channel should deliver what was owed, and declaring it
                # dead would make a temporary silence permanent.
                skipped += 1
                continue

            outcome = await self._attempt(channel, row)
            if outcome.delivered:
                delivered += 1
            elif self._is_final(row, outcome):
                dead += 1
            else:
                retrying += 1

        await self._session.commit()
        report = DrainReport(len(due), delivered, retrying, dead, skipped)
        if not report.is_quiet:
            log.info(
                "notification drain",
                claimed=report.claimed,
                delivered=report.delivered,
                retrying=report.retrying,
                dead=report.dead,
                skipped=report.skipped,
            )
        return report

    async def _attempt(
        self, channel: NotificationChannel, row: NotificationDelivery
    ) -> DeliveryOutcome:
        """Send one row and write its result, including the channel's health."""
        try:
            config = open_config(channel.config, self._settings)
        except ConfigurationError as exc:
            # The key is missing or wrong. Retrying cannot help, and
            # declaring the row dead is honest: somebody has to fix the
            # environment, and the channel's ``last_error`` will say so.
            outcome = DeliveryOutcome.permanent(exc.message[:200])
        else:
            sender = self._webhook if channel.kind is ChannelKind.WEBHOOK else self._email
            outcome = await sender.send(config, dict(row.payload))

        at = utc_now()
        row.attempts += 1
        if outcome.delivered:
            row.status = DeliveryStatus.DELIVERED
            row.delivered_at = at
            row.last_error = ""
            channel.last_success_at = at
            channel.last_error = ""
            return outcome

        row.last_error = outcome.detail[:500]
        channel.last_failure_at = at
        channel.last_error = outcome.detail[:500]
        if self._is_final(row, outcome):
            row.status = DeliveryStatus.DEAD
        else:
            row.next_attempt_at = at + next_attempt_delay(row.attempts, self._settings)
        return outcome

    def _is_final(self, row: NotificationDelivery, outcome: DeliveryOutcome) -> bool:
        """Whether this failure ends the delivery rather than postponing it."""
        if not outcome.retryable:
            return True
        return row.attempts >= self._settings.notification_max_attempts
