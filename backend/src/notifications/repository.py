"""Every database access notification delivery makes.

Two reads carry the design, and both are worth reading closely.

**Claiming due deliveries** uses ``FOR UPDATE SKIP LOCKED``. Two worker
processes draining the same outbox must never both send the same
notification, and the naive guard — "select, then update a claimed flag" —
has a race between the select and the update that only appears under load.
``SKIP LOCKED`` pushes the mutual exclusion into the database, where the
row lock already is: the second worker does not wait behind the first, it
takes different rows.

**Enqueueing** relies on the unique index over ``dedupe_key`` and
``ON CONFLICT DO NOTHING``. The producer does not check whether a
notification already exists, because a check followed by an insert has the
same race as above and is three round trips instead of one.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.notifications.constants import ChannelKind, DeliveryStatus, NotificationEvent
from src.notifications.models import NotificationChannel, NotificationDelivery

__all__ = ["NotificationRepository"]


class NotificationRepository:
    """Channels and the outbox. No HTTP, no SMTP, no policy."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ── Channels ──────────────────────────────────────────────────

    def add_channel(self, channel: NotificationChannel) -> None:
        self._session.add(channel)

    async def channel(self, channel_id: str) -> NotificationChannel | None:
        return await self._session.get(NotificationChannel, channel_id)

    async def channel_named(self, name: str) -> NotificationChannel | None:
        """Used only to turn a duplicate name into a clear 409."""
        result = await self._session.execute(
            select(NotificationChannel).where(NotificationChannel.name == name)
        )
        return result.scalar_one_or_none()

    async def channels(self, *, kind: ChannelKind | None = None) -> Sequence[NotificationChannel]:
        statement = select(NotificationChannel).order_by(
            NotificationChannel.kind, NotificationChannel.name
        )
        if kind is not None:
            statement = statement.where(NotificationChannel.kind == kind)
        result = await self._session.execute(statement)
        return result.scalars().all()

    async def subscribers(self, event: NotificationEvent) -> list[NotificationChannel]:
        """The enabled channels subscribed to one event.

        The subscription filter is applied in Python, not in SQL. The
        number of channels an institution configures is in single figures,
        the partial index already narrows the read to the enabled ones,
        and a JSONB containment predicate here would be an index nobody
        can use for a list of six constants.
        """
        result = await self._session.execute(
            select(NotificationChannel).where(NotificationChannel.enabled.is_(True))
        )
        return [c for c in result.scalars().all() if event.value in (c.events or [])]

    async def flush_and_refresh(self, instance: Any) -> None:
        """Flush, then reload the server-maintained columns.

        ``updated_at`` carries ``onupdate=func.now()``, so reading it back
        after a flush is a lazy load — and a lazy load on an async session
        raises ``MissingGreenlet``, turning a request that succeeded into
        a 503. The same helper exists in the filing repository for the
        same reason, found the same way.
        """
        await self._session.flush()
        await self._session.refresh(instance)

    # ── The outbox ────────────────────────────────────────────────

    async def enqueue(self, rows: Iterable[dict[str, Any]]) -> int:
        """Insert outbox rows, ignoring ones that already exist.

        Returns the number actually inserted, which the caller logs: a
        producer that believes it queued five notifications and queued
        none is worth seeing in a log line.
        """
        batch = list(rows)
        if not batch:
            return 0
        statement = (
            pg_insert(NotificationDelivery)
            .values(batch)
            .on_conflict_do_nothing(index_elements=["dedupe_key"])
            .returning(NotificationDelivery.id)
        )
        result = await self._session.execute(statement)
        return len(result.scalars().all())

    async def claim_due(self, *, now: datetime, limit: int) -> Sequence[NotificationDelivery]:
        """Lock up to ``limit`` deliveries that are due, skipping locked rows.

        The lock is held for the lifetime of the caller's transaction,
        which is the drain cycle. That is deliberate: the row must stay
        claimed while the HTTP or SMTP attempt is in flight, or a second
        worker starting mid-attempt would send it again.
        """
        result = await self._session.execute(
            select(NotificationDelivery)
            .where(
                NotificationDelivery.status == DeliveryStatus.PENDING,
                NotificationDelivery.next_attempt_at <= now,
            )
            .order_by(NotificationDelivery.next_attempt_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        return result.scalars().all()

    async def delivery(self, delivery_id: str) -> NotificationDelivery | None:
        return await self._session.get(NotificationDelivery, delivery_id)

    async def deliveries(
        self,
        *,
        status: DeliveryStatus | None = None,
        channel_id: str | None = None,
        limit: int,
        offset: int,
    ) -> tuple[Sequence[NotificationDelivery], int]:
        """One page of the outbox, newest first, with the total."""
        statement: Select[Any] = select(NotificationDelivery)
        conditions = []
        if status is not None:
            conditions.append(NotificationDelivery.status == status)
        if channel_id is not None:
            conditions.append(NotificationDelivery.channel_id == channel_id)
        if conditions:
            statement = statement.where(*conditions)

        total = await self._session.scalar(select(func.count()).select_from(statement.subquery()))
        page = await self._session.execute(
            statement.order_by(NotificationDelivery.created_at.desc()).limit(limit).offset(offset)
        )
        return page.scalars().all(), int(total or 0)

    async def counts_by_status(self) -> dict[DeliveryStatus, int]:
        """Outbox depth per status, for the console header and the gauge."""
        result = await self._session.execute(
            select(NotificationDelivery.status, func.count()).group_by(NotificationDelivery.status)
        )
        return {status: int(count) for status, count in result.all()}
