"""Reads behind threshold tuning, and the writes for a stored proposal.

Three questions, answered in SQL rather than in Python, because the
alternative is loading every alert of the last quarter into memory to
count them:

1. **How is each rule performing?** One grouped query over ``rule_hits``
   joined to the latest disposition per alert.
2. **What figures did the confirmed cases carry?** One query per rule,
   pulling the declared evidence keys straight out of the JSONB column.
3. **How many rules fired on each of those alerts?** One grouped count, so
   the recommender can tell an alert that would disappear from one that
   would merely lose a hit.

The window is on the alert's own creation time, not on the disposition's
---------------------------------------------------------------------
An alert is the thing a threshold produced, and the threshold it was
compared against is the one in force when it was raised. Windowing on the
verdict's date instead would mix alerts raised under different thresholds
into one average and call the result the rule's precision.

Only the latest disposition counts
----------------------------------
An alert can be dispositioned more than once as a case moves — reopened,
re-judged, escalated. The newest verdict is the team's current view, and
counting all of them would let one contested alert outvote ten
uncontested ones.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import Select, case, distinct, func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from src.alerts.constants import DispositionOutcome
from src.alerts.models import Alert, Disposition, RuleHitRecord
from src.tuning.constants import RecommendationStatus
from src.tuning.models import TuningRecommendation

__all__ = ["HitRow", "RulePerformance", "TuningRepository"]


@dataclass(frozen=True, slots=True)
class RulePerformance:
    """Disposition counts for one rule over one window."""

    rule_id: str
    alerts: int
    dispositioned: int
    true_positives: int
    false_positives: int
    needs_more_info: int


@dataclass(frozen=True, slots=True)
class HitRow:
    """One dispositioned hit, with the evidence figures asked for."""

    alert_id: str
    outcome: DispositionOutcome
    evidence: dict[str, Any]
    rules_on_alert: int


class TuningRepository:
    """Data access for rule performance and stored recommendations."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ── Performance ──────────────────────────────────────────────────

    async def performance(self, *, since: datetime, until: datetime) -> list[RulePerformance]:
        """Alert and verdict counts per rule, for alerts raised in the window."""
        latest = self._latest_dispositions()
        outcome = latest.c.outcome

        statement: Select[Any] = (
            select(
                RuleHitRecord.rule_id,
                func.count(distinct(RuleHitRecord.alert_id)).label("alerts"),
                self._alerts_where(outcome.is_not(None)).label("dispositioned"),
                self._alerts_where(outcome == DispositionOutcome.TRUE_POSITIVE).label("tp"),
                self._alerts_where(outcome == DispositionOutcome.FALSE_POSITIVE).label("fp"),
                self._alerts_where(outcome == DispositionOutcome.NEEDS_MORE_INFO).label("nmi"),
            )
            .select_from(RuleHitRecord)
            .join(Alert, Alert.id == RuleHitRecord.alert_id)
            .outerjoin(latest, latest.c.alert_id == RuleHitRecord.alert_id)
            .where(Alert.created_at >= since, Alert.created_at < until)
            .group_by(RuleHitRecord.rule_id)
            .order_by(RuleHitRecord.rule_id)
        )
        rows = (await self._session.execute(statement)).all()
        return [
            RulePerformance(
                rule_id=row.rule_id,
                alerts=row.alerts,
                dispositioned=row.dispositioned,
                true_positives=row.tp,
                false_positives=row.fp,
                needs_more_info=row.nmi,
            )
            for row in rows
        ]

    async def judged_hits(self, *, rule_id: str, since: datetime, until: datetime) -> list[HitRow]:
        """Every dispositioned hit of one rule, with its evidence.

        The whole evidence object is returned rather than a projection of
        named keys: which keys matter is the template's declaration, and
        pushing that list into SQL would put rule metadata in two places.
        """
        latest = self._latest_dispositions()
        statement: Select[Any] = (
            select(
                RuleHitRecord.alert_id,
                RuleHitRecord.evidence,
                latest.c.outcome,
            )
            .select_from(RuleHitRecord)
            .join(Alert, Alert.id == RuleHitRecord.alert_id)
            .join(latest, latest.c.alert_id == RuleHitRecord.alert_id)
            .where(
                RuleHitRecord.rule_id == rule_id,
                Alert.created_at >= since,
                Alert.created_at < until,
            )
            .order_by(RuleHitRecord.alert_id, RuleHitRecord.id)
        )
        rows = (await self._session.execute(statement)).all()
        if not rows:
            return []

        breadth = await self._rules_per_alert([row.alert_id for row in rows])
        return [
            HitRow(
                alert_id=row.alert_id,
                outcome=row.outcome,
                evidence=dict(row.evidence or {}),
                rules_on_alert=breadth.get(row.alert_id, 1),
            )
            for row in rows
        ]

    async def _rules_per_alert(self, alert_ids: Sequence[str]) -> dict[str, int]:
        """How many distinct rules fired on each of these alerts."""
        statement = (
            select(
                RuleHitRecord.alert_id,
                func.count(distinct(RuleHitRecord.rule_id)).label("rules"),
            )
            .where(RuleHitRecord.alert_id.in_(set(alert_ids)))
            .group_by(RuleHitRecord.alert_id)
        )
        return {row.alert_id: row.rules for row in (await self._session.execute(statement)).all()}

    # ── Recommendations ──────────────────────────────────────────────

    async def create(self, **fields: Any) -> TuningRecommendation:
        recommendation = TuningRecommendation(**fields)
        self._session.add(recommendation)
        await self._session.flush()
        await self._session.refresh(recommendation)
        return recommendation

    async def get(self, recommendation_id: str) -> TuningRecommendation | None:
        return await self._session.get(TuningRecommendation, recommendation_id)

    async def listing(
        self,
        *,
        status: RecommendationStatus | None = None,
        rule_id: str | None = None,
        limit: int = 100,
    ) -> list[TuningRecommendation]:
        statement = select(TuningRecommendation).order_by(
            TuningRecommendation.created_at.desc(), TuningRecommendation.id.desc()
        )
        if status is not None:
            statement = statement.where(TuningRecommendation.status == status)
        if rule_id is not None:
            statement = statement.where(TuningRecommendation.rule_id == rule_id)
        return list((await self._session.scalars(statement.limit(limit))).all())

    async def open_for_rule(self, rule_id: str) -> TuningRecommendation | None:
        statement = (
            select(TuningRecommendation)
            .where(
                TuningRecommendation.rule_id == rule_id,
                TuningRecommendation.status == RecommendationStatus.OPEN,
            )
            .order_by(TuningRecommendation.created_at.desc())
            .limit(1)
        )
        return (await self._session.scalars(statement)).first()

    async def supersede_open(self, rule_id: str, *, except_id: str | None = None) -> int:
        """Close any open recommendation for a rule, returning how many.

        Called when a newer one is generated or the rule itself moves. A
        second open proposal for the same rule would let two people apply
        overlapping arithmetic to one threshold.
        """
        statement = select(TuningRecommendation).where(
            TuningRecommendation.rule_id == rule_id,
            TuningRecommendation.status == RecommendationStatus.OPEN,
        )
        if except_id is not None:
            statement = statement.where(TuningRecommendation.id != except_id)

        superseded = list((await self._session.scalars(statement)).all())
        for recommendation in superseded:
            recommendation.status = RecommendationStatus.SUPERSEDED
        await self._session.flush()
        return len(superseded)

    async def save(self, recommendation: TuningRecommendation) -> TuningRecommendation:
        await self._session.flush()
        await self._session.refresh(recommendation)
        return recommendation

    # ── Helpers ──────────────────────────────────────────────────────

    def _latest_dispositions(self) -> Any:
        """Subquery: the newest disposition per alert.

        ``DISTINCT ON`` is PostgreSQL's own answer to "the latest row per
        group" and reads as what it is. The id is the tiebreaker, so two
        dispositions written in the same microsecond still resolve to one.

        Applied through ``.ext(distinct_on(...))`` rather than
        ``.distinct(column)``: SQLAlchemy 2.1 deprecated passing an
        expression to ``distinct()``, and this project runs its test suite
        with deprecation warnings raised as errors.
        """
        return (
            select(Disposition.alert_id, Disposition.outcome)
            .ext(distinct_on(Disposition.alert_id))
            .order_by(
                Disposition.alert_id,
                Disposition.created_at.desc(),
                Disposition.id.desc(),
            )
            .subquery()
        )

    @staticmethod
    def _alerts_where(condition: Any) -> Any:
        """Count distinct alerts satisfying a condition on the verdict."""
        return func.count(distinct(case((condition, RuleHitRecord.alert_id))))
