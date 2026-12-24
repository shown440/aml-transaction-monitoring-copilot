"""Reading and writing rule definitions.

The interesting method is :meth:`RuleRepository.bindings_in_force`, which
answers "which rules, with which parameters, were in force at this
instant?". Everything about replay rests on it: screen a batch with last
March's ``as_of`` and you get last March's rules, so a stored alert
reproduces its own ``evidence_hash`` even after a threshold has moved.

The write path is deliberately narrow — create, update, set-enabled — and
every one of them goes through :meth:`_write_version`, so there is exactly
one place that can fail to record history.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.common.clock import utc_now
from src.constants import RiskLevel, Typology
from src.screening.rule_constants import ChangeKind, ChangeStatus
from src.screening.rule_models import RuleChangeRequest, RuleDefinition, RuleDefinitionVersion
from src.screening.rules.base import RuleBinding

__all__ = ["RuleRepository", "binding_from_snapshot", "snapshot_of"]


def snapshot_of(definition: RuleDefinition) -> dict[str, Any]:
    """The definition as a plain JSON document.

    Used for the version row, for the change-request payload and for the
    audit entry, so all three describe a rule in identical terms. Values
    are stored exactly as they are enforced: a monetary parameter is a
    decimal string, never a JSON number.
    """
    return {
        "rule_id": definition.rule_id,
        "template_id": definition.template_id,
        "rule_name": definition.rule_name,
        "description": definition.description,
        "regulation_ref": definition.regulation_ref,
        "severity": definition.severity.value,
        "typology": definition.typology.value,
        "score": definition.score,
        "parameters": dict(definition.parameters),
        "is_enabled": definition.is_enabled,
        "is_builtin": definition.is_builtin,
        "version": definition.current_version,
    }


def binding_from_snapshot(snapshot: dict[str, Any]) -> RuleBinding:
    """Rebuild the binding the engine evaluates from a stored snapshot."""
    return RuleBinding(
        rule_id=str(snapshot["rule_id"]),
        template_id=str(snapshot["template_id"]),
        rule_name=str(snapshot["rule_name"]),
        severity=RiskLevel(snapshot["severity"]),
        typology=Typology(snapshot["typology"]),
        regulation_ref=str(snapshot["regulation_ref"]),
        description=str(snapshot.get("description", "")),
        params=_typed_params(snapshot.get("parameters", {})),
        version=int(snapshot.get("version", 1)),
    )


def _typed_params(raw: dict[str, Any]) -> dict[str, Any]:
    """Turn stored JSON values back into what the settings fields expect.

    Money was stored as a decimal string precisely so it would survive the
    round trip; this is where it becomes a ``Decimal`` again rather than
    reaching a threshold comparison as text.
    """
    typed: dict[str, Any] = {}
    for name, value in raw.items():
        if isinstance(value, str) and _looks_decimal(value):
            typed[name] = Decimal(value)
        else:
            typed[name] = value
    return typed


def _looks_decimal(value: str) -> bool:
    candidate = value.strip()
    if not candidate or candidate.count(".") > 1:
        return False
    return candidate.replace(".", "").replace("-", "", 1).isdigit() and any(
        ch.isdigit() for ch in candidate
    )


class RuleRepository:
    """Data access for rule definitions, versions and change requests."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ── Reads ────────────────────────────────────────────────────────

    async def by_rule_id(self, rule_id: str) -> RuleDefinition | None:
        result = await self._session.execute(
            select(RuleDefinition).where(RuleDefinition.rule_id == rule_id.upper())
        )
        return result.scalar_one_or_none()

    async def all_definitions(self) -> list[RuleDefinition]:
        """Every rule, enabled or not, ordered by id.

        Ordering is not cosmetic: rule hits are appended in rule order and
        ``evidence_hash`` is computed over the result, so an unordered read
        would make the hash depend on whatever order the database felt
        like returning.
        """
        result = await self._session.execute(
            select(RuleDefinition).order_by(RuleDefinition.rule_id)
        )
        return list(result.scalars().all())

    async def bindings_in_force(self, as_of: datetime) -> list[RuleBinding]:
        """The enabled rules that were in force at ``as_of``.

        Reads the version table rather than the current state, because
        "what is enforced now" and "what was enforced then" are different
        questions and only the second one makes a replay meaningful.

        The interval is half-open — ``valid_from <= as_of < valid_to`` —
        which is the same convention the rules themselves use for time
        windows, and it guarantees that two adjacent versions can never
        both match one instant.
        """
        result = await self._session.execute(
            select(RuleDefinitionVersion)
            .where(
                and_(
                    RuleDefinitionVersion.valid_from <= as_of,
                    or_(
                        RuleDefinitionVersion.valid_to.is_(None),
                        RuleDefinitionVersion.valid_to > as_of,
                    ),
                )
            )
            .order_by(RuleDefinitionVersion.rule_id)
        )
        bindings: list[RuleBinding] = []
        for version in result.scalars().all():
            snapshot = dict(version.snapshot)
            if not snapshot.get("is_enabled", True):
                # A disabled rule is still versioned — the history has to
                # show when it stopped — but it does not evaluate.
                continue
            bindings.append(binding_from_snapshot(snapshot))
        return bindings

    async def versions_of(self, rule_id: str) -> list[RuleDefinitionVersion]:
        result = await self._session.execute(
            select(RuleDefinitionVersion)
            .where(RuleDefinitionVersion.rule_id == rule_id.upper())
            .order_by(RuleDefinitionVersion.version.desc())
        )
        return list(result.scalars().all())

    async def next_custom_rule_id(self) -> str:
        """The lowest free id at or above ``R100``.

        Reuses a gap rather than always taking max+1, so deleting is never
        needed to keep the numbering tidy — and since ids are never
        deleted, a gap only appears if one was skipped.
        """
        result = await self._session.execute(select(RuleDefinition.rule_id))
        taken = set(result.scalars().all())
        for number in range(100, 1000):
            candidate = f"R{number:03d}"
            if candidate not in taken:
                return candidate
        raise ValueError("No rule id is free below R999.")

    # ── Writes ───────────────────────────────────────────────────────

    async def create(
        self,
        *,
        rule_id: str,
        template_id: str,
        rule_name: str,
        description: str,
        regulation_ref: str,
        severity: RiskLevel,
        typology: Typology,
        score: int,
        parameters: dict[str, Any],
        actor_id: str | None,
        reason: str,
        check_report: dict[str, Any] | None,
        is_builtin: bool = False,
        effective_from: datetime | None = None,
    ) -> RuleDefinition:
        definition = RuleDefinition(
            rule_id=rule_id.upper(),
            template_id=template_id,
            rule_name=rule_name,
            description=description,
            regulation_ref=regulation_ref,
            severity=severity,
            typology=typology,
            score=score,
            parameters=parameters,
            is_enabled=True,
            is_builtin=is_builtin,
            current_version=1,
            created_by=actor_id,
        )
        self._session.add(definition)
        await self._session.flush()
        await self._write_version(
            definition,
            actor_id=actor_id,
            reason=reason,
            check_report=check_report,
            effective_from=effective_from,
        )
        return definition

    async def update(
        self,
        definition: RuleDefinition,
        *,
        changes: dict[str, Any],
        actor_id: str | None,
        reason: str,
        check_report: dict[str, Any] | None,
        approved_by: str | None = None,
        effective_from: datetime | None = None,
    ) -> RuleDefinition:
        """Apply a change and open a new version.

        Takes a dictionary of already-validated attributes rather than
        keyword arguments per field: the caller has validated them against
        the template's parameter specs, and spelling the fields out twice
        would be a second place for the two to disagree.
        """
        for attribute, value in changes.items():
            setattr(definition, attribute, value)
        definition.current_version += 1
        await self._session.flush()
        # ``updated_at`` is maintained by the database, so the UPDATE
        # leaves it expired. Reading it afterwards would then need IO from
        # a plain attribute access, which under asyncio raises
        # ``MissingGreenlet`` rather than quietly issuing a query — so the
        # refresh happens here, once, where it can be awaited.
        await self._session.refresh(definition)
        await self._write_version(
            definition,
            actor_id=actor_id,
            reason=reason,
            check_report=check_report,
            approved_by=approved_by,
            effective_from=effective_from,
        )
        return definition

    async def _write_version(
        self,
        definition: RuleDefinition,
        *,
        actor_id: str | None,
        reason: str,
        check_report: dict[str, Any] | None,
        approved_by: str | None = None,
        effective_from: datetime | None = None,
    ) -> RuleDefinitionVersion:
        """Close the open version and record the new one.

        The single write path for history. Closing the previous row before
        inserting the new one is what keeps the validity intervals
        non-overlapping, which ``bindings_in_force`` relies on to return
        exactly one version per rule.
        """
        now = effective_from or utc_now()

        open_versions = await self._session.execute(
            select(RuleDefinitionVersion).where(
                and_(
                    RuleDefinitionVersion.rule_id == definition.rule_id,
                    RuleDefinitionVersion.valid_to.is_(None),
                )
            )
        )
        for previous in open_versions.scalars().all():
            # A zero-length interval would violate the ordering check and
            # means two versions were written in the same instant.
            previous.valid_to = max(now, previous.valid_from)

        version = RuleDefinitionVersion(
            rule_id=definition.rule_id,
            version=definition.current_version,
            snapshot=snapshot_of(definition),
            valid_from=now,
            valid_to=None,
            changed_by=actor_id,
            change_reason=reason,
            check_report=check_report,
            approved_by=approved_by,
            approved_at=now if approved_by else None,
        )
        self._session.add(version)
        await self._session.flush()
        return version

    # ── Change requests ──────────────────────────────────────────────

    async def open_change_request(
        self,
        *,
        rule_id: str,
        kind: ChangeKind,
        proposed: dict[str, Any],
        current: dict[str, Any] | None,
        loosenings: list[dict[str, Any]],
        check_report: dict[str, Any] | None,
        requested_by: str,
        reason: str,
    ) -> RuleChangeRequest:
        request = RuleChangeRequest(
            rule_id=rule_id.upper(),
            kind=kind,
            status=ChangeStatus.PENDING,
            proposed=proposed,
            current=current,
            loosenings=loosenings,
            check_report=check_report,
            requested_by=requested_by,
            request_reason=reason,
        )
        self._session.add(request)
        await self._session.flush()
        return request

    async def change_request(self, request_id: str) -> RuleChangeRequest | None:
        result = await self._session.execute(
            select(RuleChangeRequest).where(RuleChangeRequest.id == request_id)
        )
        return result.scalar_one_or_none()

    async def change_requests(
        self, *, status: ChangeStatus | None = None, limit: int = 50, offset: int = 0
    ) -> tuple[list[RuleChangeRequest], int]:
        query = select(RuleChangeRequest)
        count_query = select(func.count()).select_from(RuleChangeRequest)
        if status is not None:
            query = query.where(RuleChangeRequest.status == status)
            count_query = count_query.where(RuleChangeRequest.status == status)

        # Counted in the database, not by reading the rows: the total is
        # for the pager, and fetching every matching row to call len() on
        # it defeats the point of paging.
        total = await self._session.scalar(count_query)
        rows = await self._session.execute(
            query.order_by(RuleChangeRequest.created_at.desc()).limit(limit).offset(offset)
        )
        return list(rows.scalars().all()), int(total or 0)

    async def pending_for_rule(self, rule_id: str) -> RuleChangeRequest | None:
        """A rule may have only one change in flight.

        Two pending changes to the same rule would be approved in an order
        nobody chose, and the second would silently overwrite the first.
        """
        result = await self._session.execute(
            select(RuleChangeRequest).where(
                and_(
                    RuleChangeRequest.rule_id == rule_id.upper(),
                    RuleChangeRequest.status == ChangeStatus.PENDING,
                )
            )
        )
        return result.scalars().first()
