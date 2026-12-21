"""Watchlist persistence and the screening read path.

Two access patterns, and they pull in opposite directions.

**Screening** needs every entry of every active list, once per run, as
plain frozen objects it can index in memory. It must never run a query
per transaction, and it must never hand ORM rows to the rule engine —
a lazy load inside an async rule evaluation raises rather than silently
working.

**Administration** needs paged reads, a diff between two versions, and a
similarity search for the name-test screen. Those run against the tables
directly, which is what the trigram index on ``normalised_name`` exists
for.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.common.logging import get_logger
from src.constants import BULK_INSERT_CHUNK_SIZE
from src.watchlist.constants import EntityType, VersionStatus
from src.watchlist.matching import (
    WatchlistEntrySnapshot,
    snapshots_for,
)
from src.watchlist.models import Watchlist, WatchlistEntry, WatchlistExemption, WatchlistVersion
from src.watchlist.parsers import ParsedEntry

log = get_logger(__name__)

__all__ = ["WatchlistRepository"]


class WatchlistRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ── Lists ────────────────────────────────────────────────────────

    async def lists(self, *, enabled_only: bool = False) -> list[Watchlist]:
        statement = select(Watchlist).order_by(Watchlist.code)
        if enabled_only:
            statement = statement.where(Watchlist.is_enabled.is_(True))
        return list(await self._session.scalars(statement))

    async def by_code(self, code: str) -> Watchlist | None:
        return await self._session.scalar(select(Watchlist).where(Watchlist.code == code.upper()))

    async def add_list(self, watchlist: Watchlist) -> Watchlist:
        self._session.add(watchlist)
        await self._session.flush()
        await self._session.refresh(watchlist)
        return watchlist

    async def set_list_enabled(self, watchlist: Watchlist, *, enabled: bool) -> Watchlist:
        watchlist.is_enabled = enabled
        await self._session.flush()
        # Refreshed because ``updated_at`` is set by the database on
        # update; reading it off an expired attribute under asyncio is a
        # ``MissingGreenlet``, not a stale value.
        await self._session.refresh(watchlist)
        return watchlist

    # ── Versions ─────────────────────────────────────────────────────

    async def versions(self, watchlist_id: str) -> list[WatchlistVersion]:
        return list(
            await self._session.scalars(
                select(WatchlistVersion)
                .where(WatchlistVersion.watchlist_id == watchlist_id)
                .order_by(WatchlistVersion.version.desc())
            )
        )

    async def version(self, version_id: str) -> WatchlistVersion | None:
        return await self._session.get(WatchlistVersion, version_id)

    async def next_version_number(self, watchlist_id: str) -> int:
        highest = await self._session.scalar(
            select(func.max(WatchlistVersion.version)).where(
                WatchlistVersion.watchlist_id == watchlist_id
            )
        )
        return int(highest or 0) + 1

    async def pending_version(self, watchlist_id: str) -> WatchlistVersion | None:
        """The upload waiting for a decision, if there is one.

        At most one is allowed in flight. A second queued upload would
        make "approve the pending version" ambiguous, and an approver
        clicking the wrong one puts the wrong names into screening.
        """
        return await self._session.scalar(
            select(WatchlistVersion).where(
                WatchlistVersion.watchlist_id == watchlist_id,
                WatchlistVersion.status == VersionStatus.PENDING,
            )
        )

    async def active_version(self, watchlist_id: str) -> WatchlistVersion | None:
        return await self._session.scalar(
            select(WatchlistVersion).where(
                WatchlistVersion.watchlist_id == watchlist_id,
                WatchlistVersion.status == VersionStatus.ACTIVE,
            )
        )

    async def add_version(self, version: WatchlistVersion) -> WatchlistVersion:
        self._session.add(version)
        await self._session.flush()
        await self._session.refresh(version)
        return version

    async def bulk_insert_entries(self, version_id: str, entries: Sequence[ParsedEntry]) -> int:
        """Write the parsed names of one version.

        Chunked multi-row inserts: a 17,000-entry sanctions list in one
        statement risks the server's parameter limit and holds a single
        long lock instead of several short ones.

        Aliases are stored on the entry **and** indexed as screening
        names when the snapshot is built. A sanctions list exists largely
        because of its aliases, so an alias that is stored but never
        compared would be the most expensive kind of dead data.
        """
        if not entries:
            return 0

        inserted = 0
        for start in range(0, len(entries), BULK_INSERT_CHUNK_SIZE):
            chunk = entries[start : start + BULK_INSERT_CHUNK_SIZE]
            statement = pg_insert(WatchlistEntry).values(
                [
                    {
                        "version_id": version_id,
                        "external_id": entry.external_id,
                        "full_name": entry.full_name,
                        "normalised_name": entry.normalised,
                        "phonetic_keys": entry.phonetic_keys,
                        "entity_type": entry.entity_type,
                        "country": entry.country,
                        "date_of_birth": entry.date_of_birth,
                        "programs": list(entry.programs),
                        "aliases": list(entry.aliases),
                        "remarks": entry.remarks,
                    }
                    for entry in chunk
                ]
            )
            result = await self._session.execute(
                statement.on_conflict_do_nothing(
                    index_elements=[WatchlistEntry.version_id, WatchlistEntry.external_id]
                )
            )
            inserted += result.rowcount or 0
        await self._session.flush()
        return inserted

    async def external_ids(self, version_id: str) -> set[str]:
        """Publisher ids in a version — the input to a diff.

        Compared by id rather than by name: a publisher correcting a
        spelling is one changed entry, and a name-based diff would report
        it as one addition plus one removal.
        """
        rows = await self._session.scalars(
            select(WatchlistEntry.external_id).where(WatchlistEntry.version_id == version_id)
        )
        return set(rows)

    async def delete_entries(self, version_id: str) -> int:
        """Drop a rejected version's names.

        Only ever called for a version that was never activated. An
        activated version's entries are evidence and are never deleted —
        an alert that matched them has to stay explainable.
        """
        result = await self._session.execute(
            delete(WatchlistEntry).where(WatchlistEntry.version_id == version_id)
        )
        return result.rowcount or 0

    async def close_active_versions(self, watchlist_id: str, *, at: datetime) -> None:
        """Supersede whatever is currently in force.

        Sets ``valid_to`` rather than deleting, so a historical alert can
        still resolve the list as it stood when the alert was raised.
        """
        await self._session.execute(
            update(WatchlistVersion)
            .where(
                WatchlistVersion.watchlist_id == watchlist_id,
                WatchlistVersion.status == VersionStatus.ACTIVE,
            )
            .values(status=VersionStatus.SUPERSEDED, valid_to=at)
        )

    # ── The screening snapshot ───────────────────────────────────────

    async def snapshot_entries(self, as_of: datetime) -> list[WatchlistEntrySnapshot]:
        """Every screenable name in force at ``as_of``.

        One query, joined and ordered, returning frozen value objects.
        The ordering is explicit because candidate ranking reaches the
        evidence: an unordered read could rank two equally scored matches
        differently between runs and break the hash.

        Resolved by validity interval, not by ``status``. A replay of a
        March alert must screen March's list, and the version that was
        active in March is ``SUPERSEDED`` today.
        """
        statement = (
            select(WatchlistEntry, WatchlistVersion, Watchlist)
            .join(WatchlistVersion, WatchlistEntry.version_id == WatchlistVersion.id)
            .join(Watchlist, WatchlistVersion.watchlist_id == Watchlist.id)
            .where(
                Watchlist.is_enabled.is_(True),
                WatchlistVersion.valid_from.is_not(None),
                WatchlistVersion.valid_from <= as_of,
                or_(WatchlistVersion.valid_to.is_(None), WatchlistVersion.valid_to > as_of),
            )
            .order_by(Watchlist.code, WatchlistEntry.external_id)
        )
        rows = await self._session.execute(statement)

        snapshots: list[WatchlistEntrySnapshot] = []
        for entry, version, watchlist in rows:
            snapshots.extend(_to_snapshots(entry, version, watchlist))
        return snapshots

    # ── Administration reads ─────────────────────────────────────────

    async def search_entries(
        self, *, query: str, limit: int = 25, version_ids: Sequence[str] | None = None
    ) -> list[WatchlistEntry]:
        """Trigram similarity search, for the name-test screen.

        ``%`` (similarity above the session threshold) rather than
        ``ILIKE '%…%'``: a substring scan cannot use an index and cannot
        find "Khalid" from "Khaled" at all.
        """
        statement = (
            select(WatchlistEntry)
            .where(WatchlistEntry.normalised_name.op("%")(query))
            .order_by(func.similarity(WatchlistEntry.normalised_name, query).desc())
            .limit(limit)
        )
        if version_ids:
            statement = statement.where(WatchlistEntry.version_id.in_(version_ids))
        return list(await self._session.scalars(statement))

    async def entries_page(
        self, version_id: str, *, limit: int, offset: int, search: str | None = None
    ) -> tuple[list[WatchlistEntry], int]:
        conditions: list[Any] = [WatchlistEntry.version_id == version_id]
        if search:
            conditions.append(WatchlistEntry.normalised_name.ilike(f"%{search.lower()}%"))
        where = and_(*conditions)

        total = int(
            await self._session.scalar(
                select(func.count()).select_from(WatchlistEntry).where(where)
            )
            or 0
        )
        rows = await self._session.scalars(
            select(WatchlistEntry)
            .where(where)
            .order_by(WatchlistEntry.normalised_name)
            .limit(limit)
            .offset(offset)
        )
        return list(rows), total

    # ── Exemptions ───────────────────────────────────────────────────

    async def exemptions(
        self, *, customer_id: str | None = None, active_only: bool = False
    ) -> list[WatchlistExemption]:
        statement = select(WatchlistExemption).order_by(WatchlistExemption.created_at.desc())
        if customer_id:
            statement = statement.where(WatchlistExemption.customer_id == customer_id)
        if active_only:
            statement = statement.where(WatchlistExemption.is_active.is_(True))
        return list(await self._session.scalars(statement))

    async def exemption(self, exemption_id: str) -> WatchlistExemption | None:
        return await self._session.get(WatchlistExemption, exemption_id)

    async def add_exemption(self, exemption: WatchlistExemption) -> WatchlistExemption:
        self._session.add(exemption)
        await self._session.flush()
        await self._session.refresh(exemption)
        return exemption

    async def active_exemption_keys(self, as_of: datetime) -> set[tuple[str, str, str]]:
        """``(customer_id, watchlist_code, entry_external_id)`` in force now.

        Expiry is applied here rather than by a job: an exemption that
        lapsed yesterday must stop suppressing today, and a nightly sweep
        that failed would leave a blind spot open silently.
        """
        rows = await self._session.execute(
            select(
                WatchlistExemption.customer_id,
                WatchlistExemption.watchlist_code,
                WatchlistExemption.entry_external_id,
            ).where(
                WatchlistExemption.is_active.is_(True),
                or_(
                    WatchlistExemption.expires_at.is_(None),
                    WatchlistExemption.expires_at > as_of,
                ),
            )
        )
        return {(customer, code, entry) for customer, code, entry in rows}


def _to_snapshots(
    entry: WatchlistEntry, version: WatchlistVersion, watchlist: Watchlist
) -> list[WatchlistEntrySnapshot]:
    """One row → one snapshot per screenable name (the name and its aliases).

    Delegates to the matcher's own expansion so the database path and the
    file path index an entry under exactly the same set of names.
    """
    return snapshots_for(
        watchlist_code=watchlist.code,
        watchlist_name=watchlist.name,
        version=version.version,
        external_id=entry.external_id,
        full_name=entry.full_name,
        aliases=entry.aliases,
        entity_type=EntityType(entry.entity_type),
        country=entry.country or "",
        programs=entry.programs,
    )
