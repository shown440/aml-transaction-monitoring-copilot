"""Filing persistence: the filings themselves, their templates, their exports.

Why the filing reads live here and not in ``alerts``
----------------------------------------------------
``AlertRepository`` is the analyst queue: it reads and transitions alerts.
A filing is a different lifecycle with a different actor set, and the
queries it needs — "every filing awaiting a second signature", "the
template in force for an STR in XML", "the bytes we sent" — have nothing
in common with the queue. Keeping them together would mean one repository
serving two domains, which is how a repository becomes a grab bag.

The one query worth reading closely
-----------------------------------
``active_template_version`` resolves a template **by time**, not by a
status flag, exactly as the watchlist read path does. Re-exporting a
filing that was produced in March must use March's template, and a flag
cannot answer that question after the template has moved on.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.alerts.constants import AcknowledgementState, FilingStatus, FilingType
from src.alerts.filing_models import Filing, FilingAcknowledgement
from src.alerts.models import Alert, NarrativeRecord
from src.auth.models import User
from src.filing.constants import ExportFormat, TemplateStatus
from src.filing.models import FilingExport, FilingTemplate, FilingTemplateVersion
from src.screening.models import Customer, Transaction

__all__ = ["FilingRepository"]


class FilingRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ── Filings ──────────────────────────────────────────────────────

    async def filing(self, filing_id: str, *, for_update: bool = False) -> Filing | None:
        """One filing. ``for_update`` locks it for a lifecycle transition.

        The lock is not optional on an approval path: two approvers
        clicking at the same moment on a filing whose constraint only
        forbids *the maker* approving would otherwise both succeed, and
        the second would silently overwrite the first's name.
        """
        statement = select(Filing).where(Filing.id == filing_id)
        if for_update:
            statement = statement.with_for_update()
        return await self._session.scalar(statement)

    async def filing_by_ref(self, filing_ref: str) -> Filing | None:
        return await self._session.scalar(select(Filing).where(Filing.filing_ref == filing_ref))

    async def live_filing_for(self, alert_id: str, filing_type: FilingType) -> Filing | None:
        """The filing of this type on this alert that has not been rejected.

        Mirrors the partial unique index ``uq_filings_alert_type_live``:
        a rejected draft does not block a rework, anything else does.
        """
        return await self._session.scalar(
            select(Filing).where(
                Filing.alert_id == alert_id,
                Filing.filing_type == filing_type,
                Filing.status != FilingStatus.REJECTED,
            )
        )

    async def filings(
        self,
        *,
        status: FilingStatus | None = None,
        filing_type: FilingType | None = None,
        alert_id: str | None = None,
        awaiting_me: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[Sequence[Filing], int]:
        """A page of filings, newest first, plus the unpaged total.

        ``awaiting_me`` filters to filings this user may actually decide:
        pending approval and not drafted by them. The alternative — show
        everything and let the UI grey out the ones they cannot touch —
        produces a queue whose length means nothing.
        """
        conditions = []
        if status is not None:
            conditions.append(Filing.status == status)
        if filing_type is not None:
            conditions.append(Filing.filing_type == filing_type)
        if alert_id is not None:
            conditions.append(Filing.alert_id == alert_id)
        if awaiting_me is not None:
            conditions.extend(
                [Filing.status == FilingStatus.PENDING_APPROVAL, Filing.drafted_by != awaiting_me]
            )

        base: Select[tuple[Filing]] = select(Filing)
        if conditions:
            base = base.where(and_(*conditions))

        total = await self._session.scalar(select(func.count()).select_from(base.subquery()))
        rows = await self._session.scalars(
            base.order_by(Filing.created_at.desc()).limit(limit).offset(offset)
        )
        return list(rows), int(total or 0)

    async def next_filing_sequence(self, filing_type: FilingType, year: int) -> int:
        """The next number in this type's yearly series.

        Serialised with a transaction-scoped advisory lock rather than a
        sequence object. Two reasons. A sequence gapped by a rolled-back
        draft would leave the regulator's correspondence referring to
        ``STR-2026-000041`` with no 40 in existence, which is a question
        nobody wants to answer. And the series has to restart each year,
        which a sequence does not do without a scheduled reset nobody
        remembers to run.

        The lock is released at commit, so the window is the few
        milliseconds between reading the maximum and inserting the row.
        """
        key = f"filing_ref:{filing_type.value}:{year}"
        await self._session.execute(select(func.pg_advisory_xact_lock(func.hashtext(key))))
        prefix = f"{filing_type.value.upper()}-{year}-"
        highest = await self._session.scalar(
            select(func.max(Filing.filing_ref)).where(Filing.filing_ref.startswith(prefix))
        )
        if highest is None:
            return 1
        return int(highest.removeprefix(prefix)) + 1

    async def add_filing(self, filing: Filing) -> Filing:
        self._session.add(filing)
        await self._session.flush()
        await self._session.refresh(filing)
        return filing

    async def flush_and_refresh(self, *instances: object) -> None:
        """Write the pending changes, then reload what the database keeps.

        Every mutating path needs this, which is why it lives here rather
        than being repeated in the service. ``updated_at`` carries
        ``onupdate=func.now()``, so SQLAlchemy expires it on flush and the
        next read of it is a lazy load. Under asyncio a lazy load does
        not block and wait — it raises ``MissingGreenlet``, which arrives
        at the caller as a ``503`` from a request that in fact succeeded.
        Refreshing here turns that into one deliberate SELECT.
        """
        await self._session.flush()
        for instance in instances:
            await self._session.refresh(instance)

    # ── Regulator acknowledgement ────────────────────────────────────

    def add_acknowledgement(self, row: FilingAcknowledgement) -> FilingAcknowledgement:
        """Stage one regulator response. No flush: the caller commits it
        together with the denormalised state it also updates on the
        filing, so the log and the column can never disagree."""
        self._session.add(row)
        return row

    async def acknowledgements(self, filing_id: str) -> Sequence[FilingAcknowledgement]:
        """The correspondence thread for one filing, oldest first.

        Ordered by the regulator's own ``received_at`` and then by the
        moment it was logged, so two letters received on the same date
        still read in the order they were entered rather than at random.
        """
        statement = (
            select(FilingAcknowledgement)
            .where(FilingAcknowledgement.filing_id == filing_id)
            .order_by(FilingAcknowledgement.received_at, FilingAcknowledgement.recorded_at)
        )
        return (await self._session.scalars(statement)).all()

    async def outstanding_filings(
        self, *, overdue_only: bool = False, now: datetime
    ) -> Sequence[Filing]:
        """Filings that were sent and are still waiting on the regulator.

        The operational question this whole feature exists to answer:
        *what have we reported and heard nothing about?* Filtered on the
        denormalised ``ack_state`` so it is an index scan rather than a
        join against the correspondence log, and ordered by the deadline
        so the most overdue is first.
        """
        statement = select(Filing).where(
            Filing.ack_state.in_([AcknowledgementState.AWAITING, AcknowledgementState.QUERIED])
        )
        if overdue_only:
            statement = statement.where(Filing.ack_due_at < now)
        return (await self._session.scalars(statement.order_by(Filing.ack_due_at))).all()

    async def acknowledgement_counts(self) -> dict[AcknowledgementState, int]:
        """How many submitted filings sit in each regulator state."""
        rows = await self._session.execute(
            select(Filing.ack_state, func.count())
            .where(Filing.ack_state.is_not(None))
            .group_by(Filing.ack_state)
        )
        return {state: int(count) for state, count in rows.all() if state is not None}

    async def oldest_outstanding_submission(self) -> datetime | None:
        """When the longest-waiting unanswered filing was submitted.

        An age, not a count: one filing unacknowledged for ninety days is
        a worse fact than thirty unacknowledged for a day, and a count
        cannot tell the two apart.
        """
        return await self._session.scalar(
            select(func.min(Filing.submitted_at)).where(
                Filing.ack_state.in_([AcknowledgementState.AWAITING, AcknowledgementState.QUERIED])
            )
        )

    # ── What a filing is rendered from ───────────────────────────────

    async def alert_with_hits(self, alert_id: str) -> Alert | None:
        """The alert and its rule hits, eagerly.

        ``selectinload`` rather than a lazy relationship: the alert's
        relationships are ``raise_on_sql``, so a render that needed a hit
        it had not loaded would raise instead of quietly emitting SQL on
        a greenlet that cannot await it.
        """
        return await self._session.scalar(
            select(Alert).where(Alert.id == alert_id).options(selectinload(Alert.rule_hits))
        )

    async def customer(self, customer_id: str) -> Customer | None:
        return await self._session.scalar(
            select(Customer).where(Customer.customer_id == customer_id)
        )

    async def transactions(self, txn_ids: Sequence[str]) -> list[Transaction]:
        """The transactions in an alert's scope, in the alert's own order.

        The alert stores ``txn_ids`` as an array and that order is part of
        the evidence, so the rows are re-sorted to match it rather than
        returned in whatever order the planner chose. A document whose
        transaction table is ordered differently from the evidence it
        cites invites exactly the wrong question.
        """
        if not txn_ids:
            return []
        rows = await self._session.scalars(
            select(Transaction).where(Transaction.txn_id.in_(list(txn_ids)))
        )
        by_id = {row.txn_id: row for row in rows}
        return [by_id[txn_id] for txn_id in txn_ids if txn_id in by_id]

    async def narrative(self, narrative_id: str | None) -> NarrativeRecord | None:
        if narrative_id is None:
            return None
        return await self._session.scalar(
            select(NarrativeRecord).where(NarrativeRecord.id == narrative_id)
        )

    async def latest_narrative_for(self, alert_id: str) -> NarrativeRecord | None:
        """The newest narrative on an alert, whatever its status.

        Whatever its status deliberately: a ``fallback`` narrative is a
        legitimate thing to file on — it is built from the rule evidence —
        and a draft that refused to pick it up would leave the analyst
        writing the text by hand while a perfectly good template
        narrative sat unused.
        """
        return await self._session.scalar(
            select(NarrativeRecord)
            .where(NarrativeRecord.alert_id == alert_id)
            .order_by(NarrativeRecord.created_at.desc())
            .limit(1)
        )

    async def user_names(self, user_ids: Sequence[str | None]) -> dict[str, str]:
        """Display names for the actors a document names.

        One query for every id a filing mentions, rather than one per
        actor. A filing names at most three people, so this is not a
        performance story — it is a "no query inside a render" story.
        """
        wanted = [user_id for user_id in user_ids if user_id]
        if not wanted:
            return {}
        rows = await self._session.execute(
            select(User.id, User.full_name).where(User.id.in_(wanted))
        )
        return {str(user_id): str(name) for user_id, name in rows.all()}

    # ── Templates ────────────────────────────────────────────────────

    async def templates(self, *, enabled_only: bool = False) -> list[FilingTemplate]:
        statement = select(FilingTemplate).order_by(
            FilingTemplate.filing_type, FilingTemplate.export_format
        )
        if enabled_only:
            statement = statement.where(FilingTemplate.is_enabled.is_(True))
        return list(await self._session.scalars(statement))

    async def template_by_code(self, code: str) -> FilingTemplate | None:
        return await self._session.scalar(
            select(FilingTemplate).where(FilingTemplate.code == code.upper())
        )

    async def template_by_id(self, template_id: str) -> FilingTemplate:
        """The template a version belongs to.

        Returns the row rather than ``None``: a version row cannot exist
        without its template (the foreign key cascades), so a missing one
        is a bug and not a condition to branch on.
        """
        template = await self._session.get(FilingTemplate, template_id)
        if template is None:  # pragma: no cover — FK guarantees it
            msg = f"Filing template {template_id} vanished"
            raise LookupError(msg)
        return template

    async def template_for(
        self, filing_type: FilingType, export_format: ExportFormat
    ) -> FilingTemplate | None:
        return await self._session.scalar(
            select(FilingTemplate).where(
                FilingTemplate.filing_type == filing_type,
                FilingTemplate.export_format == export_format,
            )
        )

    async def add_template(self, template: FilingTemplate) -> FilingTemplate:
        self._session.add(template)
        await self._session.flush()
        await self._session.refresh(template)
        return template

    async def versions(self, template_id: str) -> list[FilingTemplateVersion]:
        return list(
            await self._session.scalars(
                select(FilingTemplateVersion)
                .where(FilingTemplateVersion.template_id == template_id)
                .order_by(FilingTemplateVersion.version.desc())
            )
        )

    async def version(
        self, version_id: str, *, for_update: bool = False
    ) -> FilingTemplateVersion | None:
        statement = select(FilingTemplateVersion).where(FilingTemplateVersion.id == version_id)
        if for_update:
            statement = statement.with_for_update()
        return await self._session.scalar(statement)

    async def next_version_number(self, template_id: str) -> int:
        highest = await self._session.scalar(
            select(func.max(FilingTemplateVersion.version)).where(
                FilingTemplateVersion.template_id == template_id
            )
        )
        return int(highest or 0) + 1

    async def add_version(self, version: FilingTemplateVersion) -> FilingTemplateVersion:
        self._session.add(version)
        await self._session.flush()
        await self._session.refresh(version)
        return version

    async def active_version(
        self, template_id: str, *, at: datetime
    ) -> FilingTemplateVersion | None:
        """The version in force at ``at``, resolved by validity interval.

        ``[valid_from, valid_to)`` — half-open, so the instant a new
        version takes over belongs to the new one and no instant belongs
        to both. The same convention as the watchlist read path, and for
        the same reason: two versions claiming one moment is how a replay
        stops being reproducible.
        """
        return await self._session.scalar(
            select(FilingTemplateVersion)
            .where(
                FilingTemplateVersion.template_id == template_id,
                FilingTemplateVersion.valid_from.is_not(None),
                FilingTemplateVersion.valid_from <= at,
                or_(
                    FilingTemplateVersion.valid_to.is_(None),
                    FilingTemplateVersion.valid_to > at,
                ),
            )
            .order_by(FilingTemplateVersion.valid_from.desc())
            .limit(1)
        )

    async def close_active_versions(self, template_id: str, *, at: datetime) -> None:
        """Mark whatever is in force as superseded, closing its interval.

        Done in the same transaction and at the same instant as the new
        version's ``valid_from``, so the two intervals meet exactly.
        """
        rows = await self._session.scalars(
            select(FilingTemplateVersion)
            .where(
                FilingTemplateVersion.template_id == template_id,
                FilingTemplateVersion.status == TemplateStatus.ACTIVE,
            )
            .with_for_update()
        )
        for row in rows:
            row.status = TemplateStatus.SUPERSEDED
            row.valid_to = at

    # ── Exports ──────────────────────────────────────────────────────

    async def export(self, filing_id: str, export_format: ExportFormat) -> FilingExport | None:
        return await self._session.scalar(
            select(FilingExport).where(
                FilingExport.filing_id == filing_id,
                FilingExport.export_format == export_format,
            )
        )

    async def exports_for(self, filing_id: str) -> list[FilingExport]:
        """Every artefact for a filing, without its bytes.

        The content column is deferred by omission: the listing screen
        wants formats, sizes and checksums, and shipping three documents
        into memory to render a table of three rows would be careless on
        a page somebody refreshes.
        """
        rows = await self._session.execute(
            select(
                FilingExport.id,
                FilingExport.filing_id,
                FilingExport.template_version_id,
                FilingExport.export_format,
                FilingExport.byte_size,
                FilingExport.content_sha256,
                FilingExport.substitutions,
                FilingExport.rendered_by,
                FilingExport.rendered_at,
            )
            .where(FilingExport.filing_id == filing_id)
            .order_by(FilingExport.export_format)
        )
        return [
            FilingExport(
                id=row.id,
                filing_id=row.filing_id,
                template_version_id=row.template_version_id,
                export_format=row.export_format,
                content=b"",
                byte_size=row.byte_size,
                content_sha256=row.content_sha256,
                substitutions=list(row.substitutions),
                rendered_by=row.rendered_by,
                rendered_at=row.rendered_at,
            )
            for row in rows
        ]

    async def add_export(self, export: FilingExport) -> FilingExport:
        self._session.add(export)
        await self._session.flush()
        await self._session.refresh(export)
        return export
