"""The aggregate reads behind the business gauges.

One module, one job: turn the state of the system of record into numbers
a scrape can carry. Every query here is an aggregate over an indexed
column and returns one small row set — nothing in this file loads an
entity, because a metrics scrape must never be able to pull a megabyte of
rows into memory.

Why these numbers and not others
--------------------------------
Each gauge answers a question an operator would otherwise have to ask a
human:

* Is anything actually being screened? (`watchlists_screening`, and the
  timestamp of the last run.)
* Is work piling up where a second signature is needed? (Alerts by
  status, filings by status, pending rule changes, pending exemptions.)
* Is a reporting deadline quietly being missed? (The age of the oldest
  approved filing nobody has recorded as sent.)
* Is the trail still growing, and is anybody locked out?

A count that nobody would act on was left out. A dashboard panel with no
decision behind it is a panel people learn to scroll past.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.alerts.constants import AcknowledgementState, FilingStatus
from src.alerts.filing_models import Filing
from src.alerts.models import Alert
from src.audit.models import AuditEntry
from src.auth.models import User
from src.casework.models import CaseAttachment
from src.common.clock import utc_now
from src.config import get_settings
from src.notifications.constants import DeliveryStatus
from src.notifications.models import NotificationChannel, NotificationDelivery
from src.screening.models import ScreeningRun
from src.screening.partitions import PartitionMaintenance
from src.screening.rule_constants import ChangeStatus
from src.screening.rule_models import RuleChangeRequest, RuleDefinition
from src.tuning.constants import RecommendationStatus
from src.tuning.models import TuningRecommendation
from src.watchlist.constants import VersionStatus
from src.watchlist.models import Watchlist, WatchlistExemption, WatchlistVersion

__all__ = ["ObservabilityRepository", "SystemCounts"]


@dataclass(frozen=True, slots=True)
class SystemCounts:
    """What one pass over the database found."""

    watchlists_screening: int
    watchlist_entries: int
    watchlist_exemptions_pending: int
    alerts_by_status: dict[str, int]
    filings_by_status: dict[tuple[str, str], int]
    oldest_approved_unsent_age_seconds: float
    rule_change_requests_pending: int
    tuning_recommendations_open: int
    notification_channels_enabled: int
    notification_outbox_pending: int
    notification_deliveries_dead: int
    filings_by_ack_state: dict[str, int]
    oldest_unacknowledged_filing_age_seconds: float
    case_attachment_bytes_stored: int
    rules_enabled: int
    audit_entries: int
    locked_users: int
    transaction_partitions_ahead: int
    transaction_default_partition_rows: int
    last_screening_run: float | None


class ObservabilityRepository:
    """Read-only aggregates for the metrics endpoint."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def counts(self) -> SystemCounts:
        """Every gauge value, in one pass.

        Sequential awaits rather than `asyncio.gather`: these share one
        session, and a SQLAlchemy `AsyncSession` is not safe to use
        concurrently. The queries are small aggregates, so the saving
        would be a few milliseconds against the certainty of a
        `InterfaceError` under load.
        """
        now = utc_now()

        screening_lists = await self._scalar(
            select(func.count())
            .select_from(Watchlist)
            .where(Watchlist.is_enabled.is_(True), Watchlist.current_version > 0)
        )

        # Sum of the active versions' own counts, not a join onto entries:
        # `entry_count` is maintained when a version is built, and counting
        # rows on every scrape would scan the largest table in the schema.
        entries = await self._scalar(
            select(func.coalesce(func.sum(WatchlistVersion.entry_count), 0)).where(
                WatchlistVersion.status == VersionStatus.ACTIVE
            )
        )

        exemptions_pending = await self._scalar(
            select(func.count())
            .select_from(WatchlistExemption)
            .where(WatchlistExemption.is_active.is_(False))
        )

        alerts_by_status = {
            str(status): int(count)
            for status, count in await self._pairs(
                select(Alert.status, func.count()).group_by(Alert.status)
            )
        }

        filings_by_status = {
            (str(filing_type), str(status)): int(count)
            for filing_type, status, count in await self._triples(
                select(Filing.filing_type, Filing.status, func.count()).group_by(
                    Filing.filing_type, Filing.status
                )
            )
        }

        # The one number that is a deadline rather than a backlog: an
        # approved filing nobody transmitted. Reported as an age so a
        # single alert rule covers it however many there are.
        oldest_approved = await self._scalar_or_none(
            select(func.min(Filing.approved_at)).where(
                Filing.status == FilingStatus.APPROVED, Filing.submitted_at.is_(None)
            )
        )
        oldest_age = 0.0 if oldest_approved is None else (now - oldest_approved).total_seconds()

        pending_changes = await self._scalar(
            select(func.count())
            .select_from(RuleChangeRequest)
            .where(RuleChangeRequest.status == ChangeStatus.PENDING)
        )

        # A recommendation nobody has decided on. Not a backlog of work
        # the system is doing — a backlog of judgements it is waiting for.
        open_recommendations = await self._scalar(
            select(func.count())
            .select_from(TuningRecommendation)
            .where(TuningRecommendation.status == RecommendationStatus.OPEN)
        )

        channels_enabled = await self._scalar(
            select(func.count())
            .select_from(NotificationChannel)
            .where(NotificationChannel.enabled.is_(True))
        )

        # Both outbox depths in one grouped read rather than two counts:
        # the rows are the same rows, and a scrape should not query the
        # same table twice to ask about two of its statuses.
        outbox = await self._session.execute(
            select(NotificationDelivery.status, func.count())
            .where(NotificationDelivery.status.in_([DeliveryStatus.PENDING, DeliveryStatus.DEAD]))
            .group_by(NotificationDelivery.status)
        )
        outbox_depth = {status: int(count) for status, count in outbox.all()}

        # Every state, not only the open ones. One read answers "how many
        # are we still waiting on?" and "how many has the regulator
        # refused?", and the second question has no series at all if the
        # answered rows are filtered out here.
        ack_rows = await self._session.execute(
            select(Filing.ack_state, func.count())
            .where(Filing.ack_state.is_not(None))
            .group_by(Filing.ack_state)
        )
        by_ack_state = {
            state.value: int(count) for state, count in ack_rows.all() if state is not None
        }

        # The oldest *submission* among the unanswered, not the oldest
        # row: the age the alert rule cares about is how long the
        # regulator has had it, which is measured from when it was sent.
        oldest_unanswered = await self._scalar_or_none(
            select(func.min(Filing.submitted_at)).where(
                Filing.ack_state.in_([AcknowledgementState.AWAITING, AcknowledgementState.QUERIED])
            )
        )

        # Summed rather than counted: the operational question about
        # keeping documents in PostgreSQL is how many bytes, not how many
        # files. ``coalesce`` because a database with no case documents
        # must report zero rather than nothing.
        attachment_bytes = await self._scalar(
            select(func.coalesce(func.sum(CaseAttachment.byte_size), 0)).where(
                CaseAttachment.withdrawn_at.is_(None)
            )
        )

        rules_enabled = await self._scalar(
            select(func.count())
            .select_from(RuleDefinition)
            .where(RuleDefinition.is_enabled.is_(True))
        )

        # `max(sequence)` rather than `count(*)`: the sequence is the
        # primary key, so this is an index-only lookup whatever the
        # table's size, and the chain's length *is* its head sequence.
        audit_entries = await self._scalar(select(func.coalesce(func.max(AuditEntry.sequence), 0)))

        locked = await self._scalar(
            select(func.count()).select_from(User).where(User.locked_until > now)
        )

        last_run = await self._scalar_or_none(select(func.max(ScreeningRun.finished_at)))

        # Read through the same object the maintenance job uses, so the
        # dashboard and the job can never disagree about what "months of
        # runway" means.
        calendar = await PartitionMaintenance(
            self._session, schema=get_settings().postgres_schema
        ).calendar(as_of=now)

        return SystemCounts(
            watchlists_screening=screening_lists,
            watchlist_entries=entries,
            watchlist_exemptions_pending=exemptions_pending,
            alerts_by_status=alerts_by_status,
            filings_by_status=filings_by_status,
            oldest_approved_unsent_age_seconds=oldest_age,
            rule_change_requests_pending=pending_changes,
            tuning_recommendations_open=open_recommendations,
            notification_channels_enabled=channels_enabled,
            notification_outbox_pending=outbox_depth.get(DeliveryStatus.PENDING, 0),
            notification_deliveries_dead=outbox_depth.get(DeliveryStatus.DEAD, 0),
            filings_by_ack_state=by_ack_state,
            oldest_unacknowledged_filing_age_seconds=(
                0.0 if oldest_unanswered is None else (now - oldest_unanswered).total_seconds()
            ),
            case_attachment_bytes_stored=attachment_bytes,
            rules_enabled=rules_enabled,
            audit_entries=audit_entries,
            locked_users=locked,
            transaction_partitions_ahead=calendar.months_ahead,
            transaction_default_partition_rows=calendar.default_partition_rows,
            last_screening_run=None if last_run is None else last_run.timestamp(),
        )

    # ── Small helpers, so the method above reads as a list of questions ──

    async def _scalar(self, statement: Select[tuple[int]]) -> int:
        result = await self._session.execute(statement)
        return int(result.scalar_one())

    async def _scalar_or_none(self, statement: Select[tuple[object]]) -> object | None:
        result = await self._session.execute(statement)
        return result.scalar_one_or_none()

    async def _pairs(self, statement: Select[tuple[object, int]]) -> list[tuple[object, int]]:
        result = await self._session.execute(statement)
        return [(row[0], row[1]) for row in result.all()]

    async def _triples(
        self, statement: Select[tuple[object, object, int]]
    ) -> list[tuple[object, object, int]]:
        result = await self._session.execute(statement)
        return [(row[0], row[1], row[2]) for row in result.all()]
