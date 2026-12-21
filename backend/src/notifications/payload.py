"""What a notification is allowed to say.

The rule, stated once
---------------------
**A notification is a pointer, not a disclosure.** It carries the event,
the kind and id of the thing it happened to, a classification, and a link
to the console. It does not carry a customer name, an account number, an
amount, a national id, a counterparty, an analyst's rationale or any part
of a narrative.

That is a stricter line than it first appears, and it is drawn here rather
than per call site, because of where these payloads go. A webhook is
usually a chat workspace: a message posted there is readable by everyone
in the channel, retained by a vendor, indexed by their search, and
replicated to every member's phone. Email is worse — it leaves the
institution's own systems entirely, and a mail server's spam filter reads
bodies. Neither is a place to put "BDT 4,250,000 moved by Rahim Uddin,
account 0123456789".

What is lost is real: the recipient cannot triage from the message and has
to open the console. That is the intended cost. The console is where
authentication, role checks and the audit trail are, and those three are
the reason a compliance system can be trusted with the detail in the first
place.

An alert id is the one borderline value, and it is included: without it the
notification cannot be acted on at all. It is an opaque identifier that
discloses nothing by itself and resolves only behind authentication —
which is why `/metrics` is allowed to count alerts but not to label them
with ids, and a notification is allowed to name exactly one.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Final

from src.notifications.constants import NotificationEvent

#: Path in the console for each entity type a notification can point at.
#: A dict rather than an f-string at each call site: a link that 404s is
#: the kind of defect nobody notices until an incident.
_ENTITY_PATHS: Final[dict[str, str]] = {
    "alert": "/alerts/{id}",
    "filing": "/filings/{id}",
    "rule_change_request": "/rules",
    "watchlist_version": "/watchlists",
    "watchlist_exemption": "/watchlists",
}


def console_link(base_url: str, entity_type: str, entity_id: str) -> str:
    """Build the console URL for one entity, or the console root.

    An unknown entity type yields the root rather than a broken path. A
    notification with a slightly unhelpful link is better than one whose
    link produces an error page, because the second reads as "the system
    is broken" at the exact moment somebody is being asked to trust it.
    """
    path = _ENTITY_PATHS.get(entity_type, "")
    return base_url.rstrip("/") + path.format(id=entity_id)


def build_payload(
    *,
    event: NotificationEvent,
    entity_type: str,
    entity_id: str,
    occurred_at: datetime,
    detail: dict[str, Any],
    environment: str,
    console_url: str,
) -> dict[str, Any]:
    """Assemble the body that will be stored and later sent.

    ``detail`` is whatever the producing domain considered safe to state
    in the clear — a risk level, a rule id, a count. It is passed through
    rather than filtered here, because the producer is the only code that
    knows what a field means; the producers are a handful of call sites in
    this module's sibling service, each reviewed against the rule above.
    """
    return {
        "source": "aml-transaction-monitoring-copilot",
        "environment": environment,
        "event": event.value,
        "event_label": event.label,
        # UTC with an explicit offset. A timestamp without a zone in a
        # payload crossing a system boundary is read in local time by at
        # least one of the two sides.
        "occurred_at": occurred_at.isoformat(),
        "entity": {"type": entity_type, "id": entity_id},
        "detail": detail,
        "link": console_url,
    }


def build_test_payload(
    *,
    environment: str,
    console_url: str,
    channel_id: str,
    occurred_at: datetime,
) -> dict[str, Any]:
    """The body sent by "test this channel".

    Shaped exactly like a real notification, with an event value that is
    not a member of ``NotificationEvent`` — because it is not one. A test
    must be recognisable as a test by the receiver, and it must never be
    storable in the outbox, where the column is an enum that would accept
    it only if somebody had added it. The type system and the schema say
    the same thing here, which is the point.
    """
    return {
        "source": "aml-transaction-monitoring-copilot",
        "environment": environment,
        "event": "channel.test",
        "event_label": "Channel test",
        "occurred_at": occurred_at.isoformat(),
        "entity": {"type": "notification_channel", "id": channel_id},
        "detail": {
            "test": True,
            "note": "Delivery test. No compliance event has occurred.",
        },
        "link": console_url,
    }


def dedupe_key(channel_id: str, event: NotificationEvent, entity_id: str, suffix: str = "") -> str:
    """The uniqueness key for one notification to one channel.

    The suffix exists for events that can legitimately recur for the same
    entity — a filing can be sent back and re-submitted for approval — and
    is the discriminator that makes the second occurrence a new
    notification rather than a suppressed duplicate. Without it, "we
    already told them about this filing" would silence the message about
    the second approval cycle, which is the one that matters.
    """
    parts = [channel_id, event.value, entity_id]
    if suffix:
        parts.append(suffix)
    return ":".join(parts)[:160]


__all__ = ["build_payload", "build_test_payload", "console_link", "dedupe_key"]
