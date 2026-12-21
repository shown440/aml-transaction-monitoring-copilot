"""Rule definitions as data: what an administrator may change, and its history.

The engine's *logic* stays in code — one reviewed, unit-tested class per
template. What lives here is the part a bank needs to change without a
deploy: which instances of those templates exist, what parameters each
carries, and whether it is switched on.

Three tables, and the reason for each
-------------------------------------
``rule_definitions``
    The current state of every rule, built-ins included. Built-ins are
    seeded from the settings they already read, so turning this on changes
    no behaviour on day one — a property worth more than it sounds, since
    it means the migration cannot alter a single historical verdict.

``rule_definition_versions``
    Every state a rule has ever been in, with the half-open validity
    interval ``[valid_from, valid_to)`` it held. This is what keeps
    deterministic replay true. An alert raised in March must replay with
    March's thresholds; resolving rules "as they are now" would make the
    engine disagree with its own audit trail the first time a threshold
    moved, and the project's central claim — same inputs, same verdict —
    would quietly become false.

``rule_change_requests``
    A change that reduces detection is staged here until a second person
    approves it. Disabling a rule or loosening a threshold is the one
    administrative act that can silently stop filings from ever being
    raised, and an audit entry written afterwards tells you who did it
    but not in time to prevent it. Tightening and creating do not queue:
    they can only produce more alerts, and making analysts wait for a
    second signature to *increase* vigilance would teach everyone to
    route around the control.

Why no delete
-------------
Alerts, dispositions and filings reference a rule id. Deleting the
definition leaves those records pointing at nothing — the same hole the
user table avoids by deactivating rather than deleting. A rule is switched
off; its history stays readable forever.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ENUM, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.constants import RiskLevel, Typology
from src.database import Base, JsonbColumn, TimestampColumn, TimestampMixin, uuid_pk
from src.screening.rule_constants import ChangeKind, ChangeStatus


class RuleDefinition(Base, TimestampMixin):
    """One rule, as it stands right now.

    A projection of the newest row in :class:`RuleDefinitionVersion` —
    denormalised deliberately, because every screening run reads the rule
    set and walking a version table on the hot path would make the engine
    pay for the audit trail.
    """

    __tablename__ = "rule_definitions"
    __table_args__ = (
        # Mirrors the pattern on ``RuleHit.rule_id``. A rule id outside it
        # would be accepted here and then rejected when the rule fires,
        # which is a failure at the worst possible moment.
        CheckConstraint(r"rule_id ~ '^R[0-9]{3}$'", name="rule_id_format"),
        CheckConstraint("score >= 0 AND score <= 100", name="score_range"),
        CheckConstraint("current_version >= 1", name="version_positive"),
        Index("ix_rule_definitions_enabled", "is_enabled"),
        {"comment": "Administrator-managed rule instances, logic lives in code"},
    )

    id: Mapped[str] = uuid_pk()

    #: ``R001``–``R099`` are built-ins shipped with the engine;
    #: ``R100`` upward are created by administrators. Splitting the ranges
    #: means a reader can tell at a glance whether a rule in an audit entry
    #: came from the repository or from this screen.
    rule_id: Mapped[str] = mapped_column(String(8), nullable=False, unique=True, index=True)

    #: Which code template evaluates this rule. Not a foreign key: the
    #: templates are code, and a row naming a template that no longer
    #: exists must be a loud resolution error rather than a silent cascade.
    template_id: Mapped[str] = mapped_column(String(64), nullable=False)

    rule_name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(String(600), nullable=False, default="")
    regulation_ref: Mapped[str] = mapped_column(String(240), nullable=False)

    # ``values_callable`` is not optional here. Without it SQLAlchemy binds
    # and reads these columns by enum *member name* (``MEDIUM``) while the
    # database holds the *value* (``medium``), and every read of a seeded
    # row fails with "'medium' is not among the defined enum values".
    severity: Mapped[RiskLevel] = mapped_column(
        ENUM(
            RiskLevel,
            name="risk_level",
            create_type=False,
            values_callable=lambda enum: [member.value for member in enum],
        ),
        nullable=False,
    )
    typology: Mapped[Typology] = mapped_column(
        ENUM(
            Typology,
            name="typology",
            create_type=False,
            values_callable=lambda enum: [member.value for member in enum],
        ),
        nullable=False,
    )
    score: Mapped[int] = mapped_column(Integer, nullable=False)

    #: Settings-field name → value, validated against the template's
    #: ``parameters_spec`` before it is ever written. Money is stored as an
    #: exact decimal *string*, never a JSON number: a float threshold is a
    #: missed filing waiting to happen.
    parameters: Mapped[JsonbColumn] = mapped_column(nullable=False, default=dict)

    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    #: True for the seven rules shipped in code. A built-in may be retuned
    #: and switched off, but its id and template are fixed.
    is_builtin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    current_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )


class RuleDefinitionVersion(Base):
    """One historical state of one rule, with the window it was in force.

    Append-only in practice: a change closes the previous row by setting
    ``valid_to`` and inserts a new one. ``valid_to IS NULL`` marks the
    version in force now.
    """

    __tablename__ = "rule_definition_versions"
    __table_args__ = (
        UniqueConstraint("rule_id", "version", name="uq_rule_version"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint(
            "valid_to IS NULL OR valid_to > valid_from", name="validity_interval_ordered"
        ),
        # The as-of resolution query filters on exactly these two columns.
        Index("ix_rule_versions_validity", "rule_id", "valid_from", "valid_to"),
        {"comment": "Immutable history of every rule definition, for as-of replay"},
    )

    id: Mapped[str] = uuid_pk()
    rule_id: Mapped[str] = mapped_column(String(8), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)

    #: The whole definition as it stood, not a diff. A diff chain has to be
    #: replayed to answer "what was in force in March?", and a single
    #: corrupt link makes every later answer wrong.
    snapshot: Mapped[JsonbColumn] = mapped_column(nullable=False)

    valid_from: Mapped[TimestampColumn] = mapped_column(nullable=False)
    valid_to: Mapped[TimestampColumn | None] = mapped_column(nullable=True)

    changed_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    #: Required of a human-made change. An audit entry that says *what*
    #: changed and not *why* is the one an examiner asks about.
    change_reason: Mapped[str] = mapped_column(String(500), nullable=False, default="")

    #: The automatic pre-activation check: generated conformance and
    #: boundary assertions, plus the backtest. Stored, not just logged, so
    #: every live rule can show the evidence it was checked.
    check_report: Mapped[JsonbColumn | None] = mapped_column(nullable=True)

    approved_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    approved_at: Mapped[TimestampColumn | None] = mapped_column(nullable=True)


class RuleChangeRequest(Base, TimestampMixin):
    """A detection-reducing change, waiting for a second pair of eyes."""

    __tablename__ = "rule_change_requests"
    __table_args__ = (
        # The same guarantee the filings table makes, for the same reason:
        # "two user ids" must mean "two people".
        CheckConstraint(
            "decided_by IS NULL OR decided_by <> requested_by",
            name="approver_is_not_requester",
        ),
        CheckConstraint(
            "(status = 'pending') = (decided_by IS NULL)",
            name="decision_matches_status",
        ),
        Index("ix_rule_change_requests_status", "status", "created_at"),
        {"comment": "Maker-checker queue for rule changes that reduce detection"},
    )

    id: Mapped[str] = uuid_pk()
    rule_id: Mapped[str] = mapped_column(String(8), nullable=False, index=True)
    kind: Mapped[ChangeKind] = mapped_column(
        ENUM(
            ChangeKind,
            name="rule_change_kind",
            create_type=False,
            values_callable=lambda enum: [member.value for member in enum],
        ),
        nullable=False,
    )
    status: Mapped[ChangeStatus] = mapped_column(
        ENUM(
            ChangeStatus,
            name="rule_change_status",
            create_type=False,
            values_callable=lambda enum: [member.value for member in enum],
        ),
        nullable=False,
        default=ChangeStatus.PENDING,
    )

    #: The definition that would result. Held here rather than applied, so
    #: a pending change has no effect on any screening run.
    proposed: Mapped[JsonbColumn] = mapped_column(nullable=False)
    #: What it would replace, for a reviewer to compare against.
    current: Mapped[JsonbColumn | None] = mapped_column(nullable=True)
    #: Which parameters move in the detection-reducing direction, and how.
    loosenings: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    check_report: Mapped[JsonbColumn | None] = mapped_column(nullable=True)

    requested_by: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    request_reason: Mapped[str] = mapped_column(String(500), nullable=False)

    decided_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    decided_at: Mapped[TimestampColumn | None] = mapped_column(nullable=True)
    decision_reason: Mapped[str] = mapped_column(String(500), nullable=False, default="")
