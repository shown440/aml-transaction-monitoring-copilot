"""What the regulator said, and what is still outstanding.

Separate from ``FilingService`` because it is the other side of the
conversation. That service governs the institution's own lifecycle —
drafted, approved, submitted — and its work is finished at the moment the
document leaves. This one records what came back, and the two halves have
different actors, different states and different failure modes.

The decisions in this module, in the order they matter.

**The log is append-only; a correction is another row.** The regulator
does not amend a letter, they send a second one, and a correspondence
record that can be rewritten cannot answer "what did they tell us, and
when?". There is no update endpoint and no delete endpoint.

**``received_at`` is the regulator's timestamp, not ours.** A letter dated
the 3rd that somebody logs on the 9th was received on the 3rd. Measuring
the deadline against the logging date would quietly flatter every late
response, so both timestamps are stored and the SLA is measured against
theirs.

**A rejection is not the same as a rejection.** ``FilingStatus.REJECTED``
means the institution's own checker refused a draft, which never reached
anybody. ``AcknowledgementState.REJECTED`` means the regulator refused a
filing that *was* transmitted, which is a live, unmet obligation. Those
are opposite facts and never share a column.

**Nothing here changes the filing's status.** A rejected filing stays
``submitted``, because it was submitted; what changes is ``ack_state``.
Re-filing produces a new filing, so the record of what was originally sent
stays intact.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from src.alerts.constants import AcknowledgementState, FilingStatus
from src.alerts.filing_models import Filing, FilingAcknowledgement
from src.audit.constants import AuditAction
from src.audit.service import AuditService
from src.auth.constants import UserRole
from src.auth.models import User
from src.common.clock import utc_now
from src.config import Settings
from src.exceptions import AuthorizationError, NotFoundError, ValidationError
from src.filing.exceptions import FilingLifecycleError
from src.filing.repository import FilingRepository
from src.notifications.constants import NotificationEvent
from src.notifications.emitter import NotificationEmitter

__all__ = ["AcknowledgementService", "OutstandingFiling", "ack_due_at"]

#: Reading the correspondence is analyst work — an analyst asked to rework
#: a queried filing has to see what was asked.
READ_ROLE = UserRole.ANALYST
#: Recording a response is the officer's: they are the counterparty to the
#: regulator and the person accountable for the answer being right.
RECORD_ROLE = UserRole.COMPLIANCE_OFFICER

#: A query must say what was asked; the database enforces the same floor.
MIN_NOTE_LENGTH = 10


def ack_due_at(submitted_at: datetime, settings: Settings) -> datetime:
    """When a response is expected, from the SLA in force at submission.

    Computed once and stored on the filing rather than derived on read:
    changing ``FILING_ACK_SLA_DAYS`` must not retroactively make last
    month's filings late, or on time.
    """
    return submitted_at + timedelta(days=settings.filing_ack_sla_days)


@dataclass(frozen=True, slots=True)
class OutstandingFiling:
    """A filing that was sent and has not been answered."""

    filing: Filing
    #: Whole days since it was submitted. Days, not seconds: the SLA is
    #: expressed in days and a figure in seconds invites false precision
    #: about a deadline nobody measures to the minute.
    days_waiting: int
    overdue: bool


class AcknowledgementService:
    """The regulator's replies, and the question "what is outstanding?"."""

    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        audit: AuditService,
        emitter: NotificationEmitter | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._audit = audit
        self._repo = FilingRepository(session)
        # Nullable for the same reason the filing service's is: a
        # benchmark or a unit test builds this without a notification
        # surface, and nothing it does should page anybody.
        self._emitter = emitter

    # ── Reading ──────────────────────────────────────────────────────

    async def thread(self, filing_id: str, actor: User) -> Sequence[FilingAcknowledgement]:
        """Every response about one filing, oldest first."""
        _require(actor, READ_ROLE, "Reading regulator correspondence")
        await self._require_filing(filing_id)
        return await self._repo.acknowledgements(filing_id)

    async def outstanding(
        self, actor: User, *, overdue_only: bool = False
    ) -> list[OutstandingFiling]:
        """What has been reported and not answered.

        The question the whole feature exists for. Answered from the
        denormalised ``ack_state`` on the filing, so it is an index scan
        rather than a join against the log for every row.
        """
        _require(actor, READ_ROLE, "Reading outstanding filings")
        now = utc_now()
        rows = await self._repo.outstanding_filings(now=now, overdue_only=overdue_only)
        return [self._outstanding(filing, now) for filing in rows]

    # ── Writing ──────────────────────────────────────────────────────

    async def record(
        self,
        *,
        filing_id: str,
        actor: User,
        state: AcknowledgementState,
        received_at: datetime,
        reference: str = "",
        note: str = "",
    ) -> FilingAcknowledgement:
        """Log one response from the regulator.

        The row and the filing's denormalised state are written in the
        same transaction, so the log and the column cannot disagree — the
        column is an index over the log, and an index that drifts from
        what it indexes is worse than no index.
        """
        _require(actor, RECORD_ROLE, "Recording a regulator response")

        filing = await self._locked(filing_id)
        self._check_submitted(filing)
        self._check_not_closed(filing)

        cleaned_reference = reference.strip()
        cleaned_note = note.strip()
        self._check_payload(state, cleaned_reference, cleaned_note)
        self._check_received_at(filing, received_at)

        row = FilingAcknowledgement(
            filing_id=filing.id,
            state=state,
            reference=cleaned_reference or None,
            note=cleaned_note,
            received_at=received_at,
            recorded_at=utc_now(),
            recorded_by=actor.id,
        )
        self._repo.add_acknowledgement(row)

        filing.ack_state = state
        if cleaned_reference:
            filing.regulator_ack_ref = cleaned_reference
        # Only an acknowledgement sets the acknowledged timestamp. A query
        # and a rejection are responses, not confirmations, and treating
        # them as "acknowledged at" would make the one column that answers
        # "when did they accept this?" answer something else.
        filing.acknowledged_at = received_at if state is AcknowledgementState.ACKNOWLEDGED else None

        await self._repo.flush_and_refresh(filing, row)

        await self._audit.record(
            action=AuditAction.FILING_ACKNOWLEDGEMENT_RECORDED,
            entity_type="filing",
            entity_id=filing.id,
            actor_id=actor.id,
            actor_email=actor.email,
            actor_role=actor.role.value,
            payload={
                "filing_ref": filing.filing_ref,
                "state": state.value,
                "reference": cleaned_reference,
                "received_at": received_at.isoformat(),
                # The days between their date and ours. A response logged
                # three weeks after it arrived is a control weakness of a
                # different kind, and this is where it becomes visible.
                "logged_after_days": max((utc_now() - received_at).days, 0),
            },
        )

        if state is AcknowledgementState.REJECTED and self._emitter is not None:
            await self._emitter.emit(
                event=NotificationEvent.FILING_REGULATOR_REJECTED,
                entity_type="filing",
                entity_id=filing.id,
                detail={
                    "filing_ref": filing.filing_ref,
                    "filing_type": filing.filing_type.value,
                    # The reference, not the reason: the reason is the
                    # regulator's words about a customer's case, and a
                    # notification carries a pointer, never the case.
                    "reference": cleaned_reference,
                },
                dedupe_suffix=f"rejected-{received_at.date().isoformat()}",
            )
        return row

    async def raise_overdue(self) -> int:
        """Tell somebody about every filing past its deadline.

        Called by a daily job, not by a request, because *nothing
        happening* is not an event any request can notice — and a filing
        that was sent and never answered is precisely nothing happening.

        Returns how many were raised. Repeated runs are harmless: the
        dedupe key carries the date, so one filing produces one
        notification per day rather than one per run.
        """
        if self._emitter is None:
            return 0

        now = utc_now()
        overdue = await self._repo.outstanding_filings(now=now, overdue_only=True)
        for filing in overdue:
            await self._emitter.emit(
                event=NotificationEvent.FILING_ACK_OVERDUE,
                entity_type="filing",
                entity_id=filing.id,
                detail={
                    "filing_ref": filing.filing_ref,
                    "filing_type": filing.filing_type.value,
                    "state": filing.ack_state.value if filing.ack_state else "",
                    "days_waiting": self._days_waiting(filing, now),
                },
                dedupe_suffix=f"overdue-{now.date().isoformat()}",
            )
        return len(overdue)

    # ── Checks ───────────────────────────────────────────────────────

    @staticmethod
    def _check_submitted(filing: Filing) -> None:
        if filing.status is not FilingStatus.SUBMITTED:
            raise FilingLifecycleError(
                f"{filing.filing_ref} is {filing.status.value}; a regulator cannot "
                "have responded to a filing that was never sent."
            )

    @staticmethod
    def _check_not_closed(filing: Filing) -> None:
        """A rejected filing takes no further responses.

        Terminal on purpose: a refused report is re-filed as a new one, so
        the record of what was originally sent stays exactly as sent. An
        acknowledgement or a query, by contrast, can be followed by more
        correspondence, because in practice it is.
        """
        if filing.ack_state is AcknowledgementState.REJECTED:
            raise FilingLifecycleError(
                f"{filing.filing_ref} was rejected by the regulator. Re-file it as a "
                "new report rather than adding to the refused one."
            )

    @staticmethod
    def _check_payload(state: AcknowledgementState, reference: str, note: str) -> None:
        needs_reference = state in {
            AcknowledgementState.ACKNOWLEDGED,
            AcknowledgementState.REJECTED,
        }
        if needs_reference and not reference:
            raise ValidationError(f"A {state.value} response must carry the regulator's reference.")
        if state is AcknowledgementState.QUERIED and len(note) < MIN_NOTE_LENGTH:
            raise ValidationError(
                f"A query must record what was asked, in at least {MIN_NOTE_LENGTH} characters."
            )
        if state is AcknowledgementState.AWAITING:
            # "Awaiting" is the state a submission puts the filing into.
            # Logging it as a response would be recording that the
            # regulator told us they had not replied.
            raise ValidationError("'awaiting' is the state a submission starts in, not a response.")

    @staticmethod
    def _check_received_at(filing: Filing, received_at: datetime) -> None:
        now = utc_now()
        if received_at > now:
            raise ValidationError("A response cannot have been received in the future.")
        if filing.submitted_at is not None and received_at < filing.submitted_at:
            raise ValidationError(
                f"A response cannot predate the submission. {filing.filing_ref} was sent "
                f"on {filing.submitted_at.date().isoformat()}."
            )

    # ── Helpers ──────────────────────────────────────────────────────

    def _outstanding(self, filing: Filing, now: datetime) -> OutstandingFiling:
        return OutstandingFiling(
            filing=filing,
            days_waiting=self._days_waiting(filing, now),
            overdue=filing.ack_due_at is not None and filing.ack_due_at < now,
        )

    @staticmethod
    def _days_waiting(filing: Filing, now: datetime) -> int:
        if filing.submitted_at is None:  # pragma: no cover - guarded by the query
            return 0
        return max((now - filing.submitted_at).days, 0)

    async def _require_filing(self, filing_id: str) -> Filing:
        filing = await self._repo.filing(filing_id)
        if filing is None:
            raise NotFoundError(f"Filing {filing_id} does not exist.")
        return filing

    async def _locked(self, filing_id: str) -> Filing:
        """Row-locked, because two responses logged at once would both read
        the same ``ack_state`` and the later write would win silently."""
        filing = await self._repo.filing(filing_id, for_update=True)
        if filing is None:
            raise NotFoundError(f"Filing {filing_id} does not exist.")
        return filing


def _require(actor: User, floor: UserRole, act: str) -> None:
    if not actor.role.at_least(floor):
        raise AuthorizationError(f"{act} needs {floor.value.replace('_', ' ')} or above.")
