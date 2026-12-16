"""Alert persistence, the analyst queue, and the case-transition guard.

The upsert
----------
``alert_id`` is derived from the evidence hash, so persisting an alert is
an upsert on that id. Re-screening an unchanged account touches nothing.
Crucially the update clause leaves ``status`` and ``assigned_to`` alone: a
nightly re-screen must never reopen a case an analyst has already closed
or snatch it out of their name.

The transition guard
--------------------
``ALERT_FLOW`` declares which status moves are legal and the minimum role
for each. :meth:`AlertRepository.transition` is the only writer of
``status``, so an illegal move has no path into the database — the
workflow is a control rather than a convention.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import func, literal_column, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.alerts.constants import ALERT_FLOW, AlertStatus
from src.alerts.models import Alert, RuleHitRecord
from src.auth.constants import UserRole
from src.common.clock import utc_now
from src.common.logging import get_logger
from src.constants import RiskLevel
from src.exceptions import (
    AuthorizationError,
    InvalidStateTransitionError,
    NotFoundError,
)
from src.screening.schemas import AlertOut, RuleHit

log = get_logger(__name__)


class AlertRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ── Write ────────────────────────────────────────────────────────

    async def upsert_many(
        self, alerts: Sequence[AlertOut], *, run_id: str | None = None
    ) -> tuple[int, int]:
        """Persist alerts and their rule hits.

        :returns: ``(created, unchanged)``.
        """
        if not alerts:
            return 0, 0

        created = 0
        for alert in alerts:
            statement = (
                pg_insert(Alert)
                .values(
                    id=alert.alert_id,
                    run_id=run_id,
                    account_no=alert.account_no,
                    customer_id=alert.customer_id,
                    as_of=alert.as_of,
                    txn_ids=alert.txn_ids,
                    rule_ids=sorted(set(alert.rule_ids)),
                    total_score=alert.total_score,
                    risk_level=alert.risk_level,
                    requires_ctr=alert.requires_ctr,
                    requires_str=alert.requires_str,
                    evidence_hash=alert.evidence_hash,
                    status=alert.status,
                )
                .on_conflict_do_update(
                    index_elements=["id"],
                    set_={
                        # Only the run attribution is refreshed. Case state
                        # is the analyst's, not the engine's — see the
                        # module docstring.
                        "run_id": run_id,
                        "updated_at": func.now(),
                    },
                )
                # ``xmax = 0`` is the standard way to tell an INSERT from an
                # ON CONFLICT UPDATE. Comparing created_at to updated_at
                # looks equivalent and is not: PostgreSQL's ``now()`` is
                # fixed for the whole transaction, so a row inserted and a
                # row updated in the same transaction carry identical
                # timestamps and every upsert would report as new — which
                # would then try to insert its rule hits a second time.
                .returning(Alert.id, literal_column("xmax = 0").label("was_inserted"))
            )
            row = (await self._session.execute(statement)).one()
            if row.was_inserted:
                created += 1
                await self._insert_hits(alert.alert_id, alert.rule_hits)

        await self._session.flush()
        return created, len(alerts) - created

    async def _insert_hits(self, alert_id: str, hits: Sequence[RuleHit]) -> None:
        """Rule hits for a newly created alert.

        Written only on creation. An existing alert has the same
        ``evidence_hash`` by definition, so its hits are already identical
        and rewriting them would be pure churn.
        """
        if not hits:
            return
        self._session.add_all(
            [
                RuleHitRecord(
                    alert_id=alert_id,
                    rule_id=hit.rule_id,
                    rule_name=hit.rule_name,
                    severity=hit.severity,
                    score=hit.score,
                    typology=hit.typology,
                    evidence=hit.evidence,
                    regulation_ref=hit.regulation_ref,
                )
                for hit in hits
            ]
        )

    async def transition(
        self,
        *,
        alert_id: str,
        next_status: AlertStatus,
        actor_role: UserRole,
    ) -> Alert:
        """Move a case to ``next_status``, if the workflow permits it.

        :raises NotFoundError: no such alert.
        :raises InvalidStateTransitionError: the move is not in ``ALERT_FLOW``.
        :raises AuthorizationError: the role is below the required level.
        """
        alert = await self.get(alert_id, for_update=True)
        if alert is None:
            raise NotFoundError("Alert", alert_id)

        allowed = ALERT_FLOW.get(alert.status, {})
        if next_status not in allowed:
            raise InvalidStateTransitionError(
                current=alert.status.value,
                requested=next_status.value,
                allowed=sorted(status.value for status in allowed),
            )

        required = allowed[next_status]
        if not actor_role.at_least(required):
            raise AuthorizationError(
                f"Moving an alert to '{next_status.value}' requires the "
                f"{required.value} role or above.",
            )

        alert.status = next_status
        if next_status.is_terminal:
            alert.closed_at = utc_now()
        await self._session.flush()
        return alert

    async def assign(self, *, alert_id: str, user_id: str | None) -> Alert:
        alert = await self.get(alert_id, for_update=True)
        if alert is None:
            raise NotFoundError("Alert", alert_id)
        alert.assigned_to = user_id
        await self._session.flush()
        return alert

    # ── Read ─────────────────────────────────────────────────────────

    async def get(self, alert_id: str, *, for_update: bool = False) -> Alert | None:
        statement = select(Alert).where(Alert.id == alert_id)
        if for_update:
            # Serialises concurrent transitions on one case: two analysts
            # clicking at once must not both succeed from the same state.
            statement = statement.with_for_update()
        return (await self._session.execute(statement)).scalar_one_or_none()

    async def queue(
        self,
        *,
        statuses: Sequence[AlertStatus] | None = None,
        risk_levels: Sequence[RiskLevel] | None = None,
        rule_id: str | None = None,
        account_no: str | None = None,
        assigned_to: str | None = None,
        requires_ctr: bool | None = None,
        requires_str: bool | None = None,
        created_after: datetime | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> tuple[list[Alert], int]:
        """The analyst queue: filtered, paged, worst case first.

        Server-side pagination, always. An AML queue reaches tens of
        thousands of open cases, and shipping that to a browser to filter
        there is how a dashboard becomes unusable in month two.
        """
        filters = []
        if statuses:
            filters.append(Alert.status.in_(statuses))
        if risk_levels:
            filters.append(Alert.risk_level.in_(risk_levels))
        if rule_id:
            # Array containment, served by the denormalised rule_ids
            # column — no join to rule_hits for a queue filter.
            #
            # ``contains`` and not ``any``: both are correct, but they
            # compile to different operators. ``any`` emits
            # ``'R002' = ANY(rule_ids)``, which PostgreSQL can only answer
            # with a sequential scan, so the GIN index on this column
            # would sit unused. ``contains`` emits ``rule_ids @> ARRAY[…]``
            # and ``@>`` is precisely the operator GIN indexes.
            filters.append(Alert.rule_ids.contains([rule_id.upper()]))
        if account_no:
            filters.append(Alert.account_no == account_no)
        if assigned_to:
            filters.append(Alert.assigned_to == assigned_to)
        if requires_ctr is not None:
            filters.append(Alert.requires_ctr.is_(requires_ctr))
        if requires_str is not None:
            filters.append(Alert.requires_str.is_(requires_str))
        if created_after:
            filters.append(Alert.created_at >= created_after)

        total = await self._session.scalar(select(func.count()).select_from(Alert).where(*filters))
        rows = await self._session.scalars(
            select(Alert)
            .where(*filters)
            .order_by(Alert.total_score.desc(), Alert.created_at.desc(), Alert.id)
            .limit(limit)
            .offset(offset)
        )
        return list(rows), int(total or 0)

    async def dashboard_stats(self) -> dict[str, object]:
        """Counts for the dashboard, in one round trip.

        ``FILTER`` clauses rather than several queries: one pass over the
        index instead of six.
        """
        row = (
            await self._session.execute(
                select(
                    func.count().label("total"),
                    func.count().filter(Alert.status == AlertStatus.OPEN).label("open"),
                    func.count().filter(Alert.status == AlertStatus.IN_REVIEW).label("in_review"),
                    func.count()
                    .filter(Alert.status == AlertStatus.PENDING_APPROVAL)
                    .label("pending_approval"),
                    func.count().filter(Alert.risk_level == RiskLevel.CRITICAL).label("critical"),
                    func.count().filter(Alert.risk_level == RiskLevel.HIGH).label("high"),
                    func.count().filter(Alert.requires_ctr.is_(True)).label("ctr_due"),
                    func.count().filter(Alert.requires_str.is_(True)).label("str_due"),
                    func.coalesce(func.avg(Alert.total_score), 0).label("avg_score"),
                ).select_from(Alert)
            )
        ).one()
        return {
            "total_alerts": int(row.total),
            "open": int(row.open),
            "in_review": int(row.in_review),
            "pending_approval": int(row.pending_approval),
            "critical": int(row.critical),
            "high": int(row.high),
            "ctr_required": int(row.ctr_due),
            "str_required": int(row.str_due),
            "average_score": round(float(row.avg_score), 1),
        }

    async def rule_effectiveness(self) -> list[dict[str, object]]:
        """Hits per rule, joined to analyst dispositions.

        The number that drives threshold tuning. A rule firing constantly
        and dispositioned false-positive almost every time is costing
        analyst hours and hiding real alerts — and this query is the
        evidence for changing it, rather than someone's impression.
        """
        from src.alerts.constants import DispositionOutcome
        from src.alerts.models import Disposition

        rows = await self._session.execute(
            select(
                RuleHitRecord.rule_id,
                RuleHitRecord.rule_name,
                func.count(func.distinct(RuleHitRecord.alert_id)).label("alerts"),
                func.count(func.distinct(Disposition.id))
                .filter(Disposition.outcome == DispositionOutcome.TRUE_POSITIVE)
                .label("true_positives"),
                func.count(func.distinct(Disposition.id))
                .filter(Disposition.outcome == DispositionOutcome.FALSE_POSITIVE)
                .label("false_positives"),
            )
            .outerjoin(Disposition, Disposition.alert_id == RuleHitRecord.alert_id)
            .group_by(RuleHitRecord.rule_id, RuleHitRecord.rule_name)
            .order_by(RuleHitRecord.rule_id)
        )
        output: list[dict[str, object]] = []
        for row in rows:
            dispositioned = row.true_positives + row.false_positives
            output.append(
                {
                    "rule_id": row.rule_id,
                    "rule_name": row.rule_name,
                    "alerts": int(row.alerts),
                    "true_positives": int(row.true_positives),
                    "false_positives": int(row.false_positives),
                    # None, not 0, when nothing has been dispositioned yet.
                    # A 0% precision reading on zero reviews would be a
                    # fabricated statistic.
                    "precision": (
                        round(row.true_positives / dispositioned, 3) if dispositioned else None
                    ),
                }
            )
        return output
