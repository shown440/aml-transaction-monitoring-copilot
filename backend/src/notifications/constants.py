"""The closed vocabularies notification delivery is built on.

Three of them, and each is closed for the same reason: every value here
ends up in a database enum, a metric label, or a payload that leaves the
institution. A vocabulary that grows from user input grows the cardinality
of the metrics and the attack surface of the payload at the same time.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Final


class ChannelKind(StrEnum):
    """How a notification leaves the system.

    Two, deliberately. A webhook covers every integration that can accept
    an HTTP POST — Slack, Teams, PagerDuty, a case-management system, an
    internal bus — without this codebase learning any of their APIs. Email
    covers the people who are not behind an integration. Anything beyond
    those two is a vendor adapter, and a vendor adapter in a compliance
    tool is a dependency on somebody else's uptime.
    """

    WEBHOOK = "webhook"
    EMAIL = "email"


class DeliveryStatus(StrEnum):
    """Where one queued notification has got to.

    ``PENDING`` covers both "never tried" and "tried, failed, waiting to
    try again": the difference is ``attempts`` and ``next_attempt_at``, and
    a separate ``retrying`` status would be a second place to keep the same
    fact true. ``DEAD`` means the attempt budget is spent — the row stays,
    because a notification nobody ever received is exactly the thing an
    operator needs to see.
    """

    PENDING = "pending"
    DELIVERED = "delivered"
    DEAD = "dead"

    @property
    def is_final(self) -> bool:
        return self in {DeliveryStatus.DELIVERED, DeliveryStatus.DEAD}


class NotificationEvent(StrEnum):
    """What the system is willing to tell anybody about.

    Every member is something a human is expected to *act* on, which is
    the test for whether it belongs here. "A screening run finished" is
    not: nobody does anything about it, and a channel that carries routine
    traffic is a channel whose alerts get muted.
    """

    #: A CRITICAL alert was raised. The one event that is about detection
    #: rather than about a queue.
    ALERT_CRITICAL = "alert.critical"
    #: A filing is drafted and waiting for a second person to approve it.
    FILING_PENDING_APPROVAL = "filing.pending_approval"
    #: A filing was submitted to the regulator.
    FILING_SUBMITTED = "filing.submitted"
    #: The regulator refused a filing that was already transmitted. The
    #: most urgent of these after a critical alert: the obligation is
    #: still outstanding, and somebody believes it was met.
    FILING_REGULATOR_REJECTED = "filing.regulator_rejected"
    #: A submitted filing passed its acknowledgement deadline with no
    #: response. Raised by a daily job rather than by a request, because
    #: nothing happening is not an event any request can notice.
    FILING_ACK_OVERDUE = "filing.acknowledgement_overdue"
    #: A rule change is staged and waiting for approval — which means the
    #: engine is still running the old threshold.
    RULE_CHANGE_PENDING = "rule_change.pending"
    #: A watchlist version is uploaded and waiting for activation, so the
    #: names in it are not being screened against yet.
    WATCHLIST_VERSION_PENDING = "watchlist_version.pending"
    #: A match exemption is waiting for a second signature.
    EXEMPTION_PENDING = "exemption.pending"

    @property
    def label(self) -> str:
        """A short human phrase, used in email subjects and in the console."""
        return _EVENT_LABELS[self]


_EVENT_LABELS: Final[dict[NotificationEvent, str]] = {
    NotificationEvent.ALERT_CRITICAL: "Critical alert raised",
    NotificationEvent.FILING_PENDING_APPROVAL: "Filing awaiting approval",
    NotificationEvent.FILING_SUBMITTED: "Filing submitted",
    NotificationEvent.FILING_REGULATOR_REJECTED: "Filing rejected by the regulator",
    NotificationEvent.FILING_ACK_OVERDUE: "Filing unacknowledged past its deadline",
    NotificationEvent.RULE_CHANGE_PENDING: "Rule change awaiting approval",
    NotificationEvent.WATCHLIST_VERSION_PENDING: "Watchlist version awaiting activation",
    NotificationEvent.EXEMPTION_PENDING: "Match exemption awaiting approval",
}

#: Every event, in the order the console lists them. A tuple rather than
#: ``list(NotificationEvent)`` so the order is a decision, not an accident
#: of how the enum happens to be written.
ALL_EVENTS: Final[tuple[NotificationEvent, ...]] = (
    NotificationEvent.ALERT_CRITICAL,
    NotificationEvent.FILING_PENDING_APPROVAL,
    NotificationEvent.FILING_SUBMITTED,
    NotificationEvent.FILING_REGULATOR_REJECTED,
    NotificationEvent.FILING_ACK_OVERDUE,
    NotificationEvent.RULE_CHANGE_PENDING,
    NotificationEvent.WATCHLIST_VERSION_PENDING,
    NotificationEvent.EXEMPTION_PENDING,
)

#: The header carrying the HMAC signature of a webhook body.
SIGNATURE_HEADER: Final[str] = "X-AML-Signature"
#: The header carrying the timestamp the signature covers, so a receiver
#: can reject a replayed body without keeping state.
SIGNATURE_TIMESTAMP_HEADER: Final[str] = "X-AML-Timestamp"
#: The header naming the event, so a receiver can route without parsing.
EVENT_HEADER: Final[str] = "X-AML-Event"
#: The signature scheme, stated in the signature itself so it can be
#: rotated without the receiver guessing.
SIGNATURE_SCHEME: Final[str] = "sha256"

#: What a channel's stored configuration may contain, per kind. Anything
#: else is rejected at the service boundary rather than stored and
#: ignored — a configuration key that does nothing is a support call.
WEBHOOK_KEYS: Final[frozenset[str]] = frozenset({"url", "secret", "headers"})
EMAIL_KEYS: Final[frozenset[str]] = frozenset(
    {"host", "port", "use_tls", "use_starttls", "username", "password", "sender", "recipients"}
)

#: Configuration values that are secrets: never returned by the API, and
#: encrypted before they reach a disk.
SECRET_KEYS: Final[frozenset[str]] = frozenset({"secret", "password"})

#: The most critical alerts one screening run will notify about. A run
#: that raises hundreds is a data-quality event or a first run over a
#: backlog, and three hundred messages to a chat channel is how a channel
#: gets muted — which loses the next genuine one. Past the cap the run
#: logs how many it suppressed, and the console still shows every alert.
NOTIFY_MAX_ALERTS_PER_RUN: Final[int] = 25

#: The longest a single delivery attempt may take. Shorter than the worker
#: job timeout on purpose: a hung receiver must not consume the whole
#: drain cycle.
MAX_BODY_BYTES: Final[int] = 64 * 1024

__all__ = [
    "ALL_EVENTS",
    "EMAIL_KEYS",
    "EVENT_HEADER",
    "MAX_BODY_BYTES",
    "NOTIFY_MAX_ALERTS_PER_RUN",
    "SECRET_KEYS",
    "SIGNATURE_HEADER",
    "SIGNATURE_SCHEME",
    "SIGNATURE_TIMESTAMP_HEADER",
    "WEBHOOK_KEYS",
    "ChannelKind",
    "DeliveryStatus",
    "NotificationEvent",
]
