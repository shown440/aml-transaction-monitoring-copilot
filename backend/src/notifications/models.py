"""The two tables delivery needs: a channel, and an outbox.

Why an outbox and not "send it from the request"
-----------------------------------------------
The event that a notification describes is a database change — an alert
raised, a filing approved, a rule change staged. Sending from the request
handler means the send and the change can disagree in both directions: a
request that commits and then fails to POST has told nobody, and a request
that POSTs and then rolls back has told everybody about something that did
not happen. The second is worse, and no amount of ordering fixes it,
because the HTTP call cannot participate in the transaction.

So the notification is *written* in the same transaction as the change it
describes. If the change rolls back, the notification goes with it. A
worker then reads the committed rows and sends them. Delivery becomes
at-least-once, which is the strongest guarantee available to anything that
talks to somebody else's HTTP endpoint, and the receiver is told how to
deduplicate: every payload carries a stable `delivery_id`.

Why channels are disabled rather than deleted
---------------------------------------------
A channel is the answer to "who was told, and where". Deleting it makes
every historical delivery row point at nothing, so the audit question
"was anybody notified when this filing was approved?" becomes
unanswerable. Channels are therefore disabled, which stops delivery and
keeps the record — the same decision the watchlist tables already make.
"""

from __future__ import annotations

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import ENUM
from sqlalchemy.orm import Mapped, mapped_column

from src.database import Base, JsonbColumn, TimestampColumn, TimestampMixin, uuid_pk
from src.notifications.constants import ChannelKind, DeliveryStatus, NotificationEvent


class NotificationChannel(Base, TimestampMixin):
    """One configured destination, and which events it wants."""

    __tablename__ = "notification_channels"
    __table_args__ = (
        # A channel is referred to by name in conversation ("the SOC
        # webhook"), so two channels with one name is a support incident
        # waiting to happen.
        Index("uq_notification_channels_name", "name", unique=True),
        # A channel subscribed to nothing is configuration that looks
        # complete and does nothing. Enforced in the database because the
        # list is edited by PATCH, where "no events" is one empty array
        # away.
        CheckConstraint("jsonb_array_length(events) > 0", name="events_not_empty"),
        # The common read in the delivery path: the enabled channels.
        Index(
            "ix_notification_channels_enabled",
            "enabled",
            postgresql_where="enabled",
        ),
        {"comment": "Webhook and email destinations, configured in the console"},
    )

    id: Mapped[str] = uuid_pk()
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    kind: Mapped[ChannelKind] = mapped_column(
        ENUM(
            ChannelKind,
            name="notification_channel_kind",
            create_type=False,
            values_callable=lambda enum: [member.value for member in enum],
        ),
        nullable=False,
    )

    #: Off by default, always. A channel is created with credentials that
    #: have not yet been proven to work, and a compliance tool whose first
    #: act on a new destination is to start sending to it is a tool that
    #: pages the wrong people at three in the morning.
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    #: The events this channel subscribes to, as a JSON array of
    #: ``NotificationEvent`` values. JSONB rather than a join table: the
    #: list is read whole, written whole, and never queried across
    #: channels, so a second table would add a join to every read and buy
    #: referential integrity over six constant strings.
    events: Mapped[JsonbColumn] = mapped_column(nullable=False, default=list)

    #: Kind-specific configuration. Secret values inside it
    #: (``secret``, ``password``) are stored encrypted and never leave the
    #: API — see ``src/notifications/crypto.py``.
    config: Mapped[JsonbColumn] = mapped_column(nullable=False, default=dict)

    #: ``RESTRICT``: the person who configured a destination must remain
    #: identifiable for as long as the destination exists.
    created_by: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    updated_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )

    #: Operational state, maintained by the worker. Kept on the channel as
    #: well as on each delivery so "is this destination healthy?" is one
    #: row rather than an aggregate over the outbox.
    last_success_at: Mapped[TimestampColumn | None] = mapped_column(nullable=True)
    last_failure_at: Mapped[TimestampColumn | None] = mapped_column(nullable=True)
    last_error: Mapped[str] = mapped_column(Text, nullable=False, default="")


class NotificationDelivery(Base, TimestampMixin):
    """One notification owed to one channel: the outbox row."""

    __tablename__ = "notification_deliveries"
    __table_args__ = (
        # The deduplication key. Written by the producer as
        # channel + event + entity + discriminator, so the same event
        # enqueued twice — a retried request, a re-run screening — is one
        # row and one notification rather than two.
        Index("uq_notification_deliveries_dedupe", "dedupe_key", unique=True),
        # The drain query: due rows, oldest first. Partial, because the
        # delivered rows are the overwhelming majority and the worker
        # never looks at them.
        Index(
            "ix_notification_deliveries_due",
            "next_attempt_at",
            postgresql_where="status = 'pending'",
        ),
        Index("ix_notification_deliveries_channel", "channel_id", "created_at"),
        # A delivered row must say when, and an undelivered one must not
        # claim a time it never had.
        CheckConstraint(
            "(status = 'delivered') = (delivered_at IS NOT NULL)",
            name="delivered_has_a_time",
        ),
        # A row that has never been attempted cannot have failed, and the
        # attempt counter cannot run backwards.
        CheckConstraint("attempts >= 0", name="attempts_not_negative"),
        {"comment": "Durable notification outbox; written with the change it describes"},
    )

    id: Mapped[str] = uuid_pk()
    #: ``RESTRICT``: see the module docstring. Channels are disabled, not
    #: deleted, precisely so this reference stays answerable.
    channel_id: Mapped[str] = mapped_column(
        ForeignKey("notification_channels.id", ondelete="RESTRICT"), nullable=False
    )

    event: Mapped[NotificationEvent] = mapped_column(
        ENUM(
            NotificationEvent,
            name="notification_event",
            create_type=False,
            values_callable=lambda enum: [member.value for member in enum],
        ),
        nullable=False,
    )

    #: What the event is about, in the same vocabulary the audit trail
    #: uses, so a delivery can be lined up against the audit entry for the
    #: change that produced it.
    entity_type: Mapped[str] = mapped_column(String(40), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False)

    #: The rendered payload, stored as it will be sent. Stored rather than
    #: rebuilt at send time: a retry three hours later must deliver the
    #: notification for the state that existed when the event happened,
    #: not for the state the database has reached since.
    payload: Mapped[JsonbColumn] = mapped_column(nullable=False, default=dict)
    dedupe_key: Mapped[str] = mapped_column(String(160), nullable=False)

    status: Mapped[DeliveryStatus] = mapped_column(
        ENUM(
            DeliveryStatus,
            name="notification_delivery_status",
            create_type=False,
            values_callable=lambda enum: [member.value for member in enum],
        ),
        nullable=False,
        default=DeliveryStatus.PENDING,
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    #: When this row next becomes due. Set on insert to "now", and pushed
    #: forward by the backoff on every failure, so the drain query needs
    #: no notion of retry state beyond a timestamp comparison.
    next_attempt_at: Mapped[TimestampColumn] = mapped_column(nullable=False)
    delivered_at: Mapped[TimestampColumn | None] = mapped_column(nullable=True)
    #: The last failure, truncated. Kept on the row because "it failed" is
    #: not an operational answer; "connection refused" is.
    last_error: Mapped[str] = mapped_column(Text, nullable=False, default="")


__all__ = ["NotificationChannel", "NotificationDelivery"]
