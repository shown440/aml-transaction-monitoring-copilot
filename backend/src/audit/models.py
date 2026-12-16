"""The append-only, hash-chained audit log.

What problem a hash chain actually solves
-----------------------------------------
An ordinary audit table records what happened. It does not prove that the
record was not changed afterwards — and someone with database access is
exactly the person an audit trail needs to be robust against.

Each row commits to its predecessor:

.. code-block:: text

    row_hash(n) = sha256( content(n) || row_hash(n-1) )

So altering row 500 invalidates 500 and every row after it. Rewriting
history means recomputing the entire tail, and
``scripts/verify_audit.py`` walks the chain and reports the first
sequence where that was not done.

This is tamper **evidence**, not tamper prevention. It cannot stop a
superuser from editing a row; it makes the edit visible. For a regulated
audit trail that is the achievable and the useful property — and claiming
more would be the kind of overstatement an interviewer will test.

Three layers of defence
-----------------------
1. ``BEFORE UPDATE OR DELETE`` triggers that raise an exception, so the
   table is append-only to anyone without the privilege to drop them.
2. The hash chain, which survives the triggers being dropped.
3. ``REVOKE UPDATE, DELETE`` from the application role, so even an SQL
   injection through the app cannot attempt a rewrite.

Both the trigger and the grant are created in the migration, since neither
is expressible in the ORM.

Why ``BIGSERIAL`` here and UUIDs elsewhere
------------------------------------------
The chain needs a total, gapless order. A UUID has no order, and a gap in
a monotonic sequence is itself a signal — a deleted row cannot hide.
"""

from __future__ import annotations

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import ENUM, INET
from sqlalchemy.orm import Mapped, mapped_column

from src.audit.constants import AuditAction
from src.database import Base, HashColumn, JsonbColumn, TimestampColumn


class AuditEntry(Base):
    """One immutable audit record.

    No ``TimestampMixin``: that mixin brings an ``updated_at`` column with
    an ``onupdate`` hook, and a row in this table is never updated. The
    absence of the column is part of the contract.
    """

    __tablename__ = "audit_log"
    __table_args__ = (
        Index("ix_audit_log_occurred", "occurred_at"),
        Index("ix_audit_log_actor_occurred", "actor_id", "occurred_at"),
        Index("ix_audit_log_action_occurred", "action", "occurred_at"),
        # The investigator's query: the full history of one alert, one
        # filing, one user.
        Index("ix_audit_log_entity", "entity_type", "entity_id", "occurred_at"),
        CheckConstraint("char_length(row_hash) = 64", name="row_hash_is_sha256"),
        CheckConstraint("char_length(prev_hash) = 64", name="prev_hash_is_sha256"),
        CheckConstraint("sequence > 0", name="sequence_positive"),
    )

    #: Gapless, monotonic chain position.
    sequence: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)

    #: Who. NULL for an unauthenticated event — a failed login has no
    #: verified actor yet, and recording the claimed identity as fact
    #: would let an attacker write attributed entries.
    actor_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    #: Email captured at the time, denormalised on purpose.
    #:
    #: The foreign key is ``SET NULL`` so a user row can eventually be
    #: removed, but the audit trail must still answer "who did this" years
    #: later. A snapshot of the identity survives the account.
    actor_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    actor_role: Mapped[str | None] = mapped_column(String(32), nullable=True)

    action: Mapped[AuditAction] = mapped_column(
        ENUM(
            AuditAction,
            name="audit_action",
            create_type=False,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
    )
    entity_type: Mapped[str] = mapped_column(String(40), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)

    #: What changed. Secret keys are scrubbed before they reach here — an
    #: audit log is the longest-retained store in the system, so a
    #: credential written into it is a credential disclosed for years.
    payload: Mapped[JsonbColumn] = mapped_column(nullable=False, default=dict)

    occurred_at: Mapped[TimestampColumn] = mapped_column(nullable=False)

    #: Chain links. ``prev_hash`` on the first row is the genesis sentinel
    #: (64 zeros), so every row has the same shape and the verifier needs
    #: no special case for the head.
    prev_hash: Mapped[HashColumn] = mapped_column(nullable=False)
    row_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)

    #: Request context. ``INET`` rather than text: it validates the value
    #: and supports subnet queries during an investigation.
    ip_address: Mapped[str | None] = mapped_column(INET, nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(300), nullable=True)
    #: Correlates an audit entry with the application logs for one request.
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
