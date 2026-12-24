"""Case-management vocabulary for the alerts domain.

Statuses, the declared state machine, disposition outcomes and filing
types. ``ALERT_FLOW`` is the whole case lifecycle as data."""

from __future__ import annotations

from enum import StrEnum, unique

from src.auth.constants import UserRole


@unique
class AlertStatus(StrEnum):
    """Case lifecycle. Legal transitions are declared in ``ALERT_FLOW``."""

    OPEN = "open"
    IN_REVIEW = "in_review"
    ESCALATED = "escalated"
    PENDING_APPROVAL = "pending_approval"
    FILED = "filed"
    CLOSED_FALSE_POSITIVE = "closed_false_positive"
    CLOSED_NO_ACTION = "closed_no_action"

    @property
    def is_terminal(self) -> bool:
        return self in _TERMINAL_STATUSES


_TERMINAL_STATUSES = frozenset(
    {
        AlertStatus.FILED,
        AlertStatus.CLOSED_FALSE_POSITIVE,
        AlertStatus.CLOSED_NO_ACTION,
    }
)

#: Allowed status transitions, and the minimum role that may perform each.
#: Encoding the workflow as data keeps it testable and auditable — a reviewer
#: can read the whole case lifecycle without reading any logic.
ALERT_FLOW: dict[AlertStatus, dict[AlertStatus, UserRole]] = {
    AlertStatus.OPEN: {
        AlertStatus.IN_REVIEW: UserRole.ANALYST,
        AlertStatus.CLOSED_FALSE_POSITIVE: UserRole.SUPERVISOR,
        AlertStatus.CLOSED_NO_ACTION: UserRole.SUPERVISOR,
    },
    AlertStatus.IN_REVIEW: {
        AlertStatus.ESCALATED: UserRole.ANALYST,
        AlertStatus.CLOSED_FALSE_POSITIVE: UserRole.SUPERVISOR,
        AlertStatus.CLOSED_NO_ACTION: UserRole.SUPERVISOR,
    },
    AlertStatus.ESCALATED: {
        AlertStatus.PENDING_APPROVAL: UserRole.ANALYST,
        AlertStatus.IN_REVIEW: UserRole.SUPERVISOR,
        AlertStatus.CLOSED_FALSE_POSITIVE: UserRole.SUPERVISOR,
    },
    AlertStatus.PENDING_APPROVAL: {
        # Only a compliance officer transmits to the regulator.
        AlertStatus.FILED: UserRole.COMPLIANCE_OFFICER,
        # A supervisor may send a draft back for rework.
        AlertStatus.ESCALATED: UserRole.SUPERVISOR,
        AlertStatus.CLOSED_FALSE_POSITIVE: UserRole.SUPERVISOR,
    },
    # Terminal states have no outbound transitions; reopening is a new case.
    AlertStatus.FILED: {},
    AlertStatus.CLOSED_FALSE_POSITIVE: {},
    AlertStatus.CLOSED_NO_ACTION: {},
}


@unique
class DispositionOutcome(StrEnum):
    """What the analyst concluded. Feeds the rule-tuning feedback loop."""

    TRUE_POSITIVE = "true_positive"
    FALSE_POSITIVE = "false_positive"
    NEEDS_MORE_INFO = "needs_more_info"


@unique
class FilingType(StrEnum):
    """CTR and STR are independent.

    A threshold breach is mandatorily *reportable* without being
    *suspicious*. Collapsing the two produces either over-filing or
    under-filing, and is the most common modelling error in this domain.
    """

    CTR = "ctr"
    STR = "str"


@unique
class FilingStatus(StrEnum):
    DRAFT = "draft"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    SUBMITTED = "submitted"


@unique
class AcknowledgementState(StrEnum):
    """What the regulator has said about a filing that was sent.

    Kept separate from :class:`FilingStatus` on purpose. ``FilingStatus``
    is the **institution's** lifecycle — drafted, approved, rejected by
    its own checker, submitted — and it ends at the moment the document
    leaves. This is the **regulator's** side of the same filing, and the
    two must not be merged: a filing rejected by the compliance officer
    never reached anybody, while a filing rejected by the regulator was
    transmitted, is on record as having been transmitted, and is now a
    different and more urgent problem. One enum covering both would make
    "was this reported?" unanswerable from the status column.
    """

    #: Sent, nothing heard back. Every submission starts here.
    AWAITING = "awaiting"
    #: The regulator confirmed receipt and gave a reference.
    ACKNOWLEDGED = "acknowledged"
    #: The regulator came back asking for more. Not a failure — a query
    #: is ordinary correspondence — but it is an open obligation and must
    #: not read as "acknowledged, done".
    QUERIED = "queried"
    #: The regulator refused the filing. Terminal for this filing: a
    #: refused report is re-filed as a new one, so the record of what was
    #: originally sent stays intact.
    REJECTED = "rejected"

    @property
    def label(self) -> str:
        return _ACK_LABELS[self]

    @property
    def is_outstanding(self) -> bool:
        """Whether the institution still owes the regulator something."""
        return self in {AcknowledgementState.AWAITING, AcknowledgementState.QUERIED}


_ACK_LABELS: dict[AcknowledgementState, str] = {
    AcknowledgementState.AWAITING: "Awaiting acknowledgement",
    AcknowledgementState.ACKNOWLEDGED: "Acknowledged",
    AcknowledgementState.QUERIED: "Queried by the regulator",
    AcknowledgementState.REJECTED: "Rejected by the regulator",
}


@unique
class NarrativeStatus(StrEnum):
    """Lifecycle of the LLM-drafted narrative.

    ``FALLBACK`` is a first-class outcome, not an error: when the model is
    unreachable the alert still carries a template narrative built from the
    rule evidence, and the analyst is told which one they are reading.
    """

    PENDING = "pending"
    GENERATED = "generated"
    FALLBACK = "fallback"
    GUARDRAIL_REJECTED = "guardrail_rejected"
    FAILED = "failed"
