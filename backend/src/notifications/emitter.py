"""The producer side: writing notifications into the outbox.

This is the object every other domain holds. It has one method, it writes
rows and it never sends anything — which is the whole point. A service
that raises an alert calls ``emit`` and carries on; whether a webhook
receiver is reachable is not that service's problem and must not become
its latency or its error.

Why emission is inside the caller's transaction
-----------------------------------------------
Deliberately, and it is the only design choice here that could be argued
with. The alternative — emit after commit — means a crash between the
commit and the emit loses the notification silently, and nothing in the
database records that anybody was owed one. Writing inside the
transaction makes the notification exactly as durable as the change it
describes: both or neither.

The cost is that a bug in emission fails the request that was about to
succeed. That cost is accepted rather than hidden, because the available
alternative is worse: catching the error here would leave the caller
holding a transaction PostgreSQL has already aborted, and every statement
after that point would fail with a confusing error about a different
thing. An emission failure is a programming error — a bad enum, a missing
channel row — and it should be loud, in the request that caused it.

What emission does *not* do
---------------------------
It does not decide whether anybody should be told. The channels decide
that, by subscribing. A caller that emits an event nobody subscribes to
has written nothing and spent one indexed read, which is the right price
for keeping the producers ignorant of the destinations.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from src.common.clock import utc_now
from src.common.logging import get_logger
from src.config import Settings
from src.notifications.constants import NotificationEvent
from src.notifications.payload import build_payload, console_link, dedupe_key
from src.notifications.repository import NotificationRepository

log = get_logger(__name__)

__all__ = ["NotificationEmitter"]


class NotificationEmitter:
    """Writes one event to every channel subscribed to it."""

    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self._repository = NotificationRepository(session)
        self._settings = settings

    async def emit(
        self,
        *,
        event: NotificationEvent,
        entity_type: str,
        entity_id: str,
        detail: dict[str, Any] | None = None,
        dedupe_suffix: str = "",
    ) -> int:
        """Queue this event for every subscriber. Returns rows written.

        ``detail`` must contain nothing that identifies a customer — see
        ``payload.py`` for the rule and the reason. ``dedupe_suffix``
        distinguishes legitimate repeats of the same event for the same
        entity, such as a filing entering approval a second time.
        """
        channels = await self._repository.subscribers(event)
        if not channels:
            return 0

        occurred_at = utc_now()
        rows: list[dict[str, Any]] = []
        for channel in channels:
            payload = build_payload(
                event=event,
                entity_type=entity_type,
                entity_id=entity_id,
                occurred_at=occurred_at,
                detail=detail or {},
                environment=self._settings.app_env.value,
                console_url=console_link(self._settings.console_base_url, entity_type, entity_id),
            )
            rows.append(
                {
                    "channel_id": channel.id,
                    "event": event,
                    "entity_type": entity_type,
                    "entity_id": entity_id,
                    "payload": payload,
                    "dedupe_key": dedupe_key(channel.id, event, entity_id, dedupe_suffix),
                    # Due immediately. The worker's drain cycle decides
                    # how soon "immediately" actually is, which keeps the
                    # producer free of any scheduling knowledge.
                    "next_attempt_at": occurred_at,
                }
            )

        written = await self._repository.enqueue(rows)
        if written != len(rows):
            # Not an error: the difference is suppressed duplicates, which
            # is the deduplication index doing its job. Logged because a
            # producer that always writes zero is usually a wrong
            # ``dedupe_suffix``.
            log.debug(
                "notification deduplicated",
                # ``event`` is structlog's own key for the message, so the
                # field has to be named around it.
                notification_event=event.value,
                entity_id=entity_id,
                queued=written,
                subscribers=len(rows),
            )
        return written
