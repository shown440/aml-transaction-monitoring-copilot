"""Stored threshold recommendations — one table, and why it exists.

A recommendation could be recomputed on every page load, and for a while
that looks like the simpler design. It is not, for three reasons.

**It is evidence with a date on it.** A proposal made in March was derived
from the dispositions that existed in March. Recomputing it in June
answers a different question, and if the thresholds moved in between the
June answer cannot explain the March decision.

**Somebody decides about it.** Dismissing a recommendation is a judgement
— "we accept this noise, and here is why" — and that judgement is exactly
what an examiner asks about when the same rule keeps producing false
positives. A recomputed suggestion has nowhere to record it.

**Applying it must be traceable both ways.** When an administrator acts on
a proposal, the resulting rule version or change request has to be
reachable from the evidence that prompted it, and the evidence from the
change. One foreign-key-less reference in each direction would be a
broken promise the first time anybody audited it.

What this table deliberately does not hold
------------------------------------------
Any power to change a rule. There is no "auto-apply" column and no
scheduler that reads this table. A recommendation reaches the engine only
by an administrator posting it through the ordinary rule-administration
path, where the pre-activation checks and the maker-checker control are
already waiting for it.
"""

from __future__ import annotations

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import ENUM
from sqlalchemy.orm import Mapped, mapped_column

from src.database import Base, JsonbColumn, TimestampColumn, TimestampMixin, uuid_pk
from src.tuning.constants import RecommendationStatus


class TuningRecommendation(Base, TimestampMixin):
    """One proposal about one rule, with the evidence it was derived from."""

    __tablename__ = "tuning_recommendations"
    __table_args__ = (
        # Mirrors ``rule_definitions.rule_id_format``. A recommendation
        # about a rule id the engine could never hold is a data error, and
        # it would surface as an empty screen rather than a loud failure.
        CheckConstraint(r"rule_id ~ '^R[0-9]{3}$'", name="rule_id_format"),
        # A *decided* recommendation must say who decided it, and an
        # undecided one must not pretend somebody did. "Decided" means
        # applied or dismissed — a person acted. ``superseded`` is neither:
        # the rule moved, or a newer recommendation replaced this one, and
        # no human decided anything. Naming an actor for that would put a
        # person's name against a transition they never made, which is
        # worse than the gap the constraint exists to close.
        CheckConstraint(
            "(status IN ('applied', 'dismissed')) = (decided_by IS NOT NULL)",
            name="decision_matches_status",
        ),
        CheckConstraint(
            "status <> 'dismissed' OR length(decision_reason) >= 10",
            name="dismissal_is_explained",
        ),
        # The common read: the open recommendations, newest first.
        Index("ix_tuning_recommendations_status", "status", "created_at"),
        Index("ix_tuning_recommendations_rule", "rule_id", "status"),
        {"comment": "Disposition-derived threshold proposals; advisory only"},
    )

    id: Mapped[str] = uuid_pk()
    rule_id: Mapped[str] = mapped_column(String(8), nullable=False)

    status: Mapped[RecommendationStatus] = mapped_column(
        ENUM(
            RecommendationStatus,
            name="tuning_recommendation_status",
            create_type=False,
            values_callable=lambda enum: [member.value for member in enum],
        ),
        nullable=False,
        default=RecommendationStatus.OPEN,
    )

    #: The reference time the dispositions were read at, and the window
    #: behind it. Stored because "the last 90 days" means nothing without
    #: the day it was said on.
    as_of: Mapped[TimestampColumn] = mapped_column(nullable=False)
    window_days: Mapped[int] = mapped_column(Integer, nullable=False)

    #: The rule version the proposal was computed against. A proposal is
    #: arithmetic on a specific threshold; if the rule has moved since,
    #: the arithmetic is about a rule that no longer exists.
    rule_version: Mapped[int] = mapped_column(Integer, nullable=False)

    #: Parameter name → exact decimal string, for the values proposed.
    proposed_parameters: Mapped[JsonbColumn] = mapped_column(nullable=False, default=dict)
    #: The counts, ranges and comparison the proposal rests on, exactly as
    #: the recommender computed them.
    basis: Mapped[JsonbColumn] = mapped_column(nullable=False, default=dict)
    #: What the proposed values would have done to the alerts already
    #: dispositioned — never a forecast of future volume.
    expected_effect: Mapped[JsonbColumn] = mapped_column(nullable=False, default=dict)

    #: Set when an administrator acted on this proposal. Exactly one of the
    #: two is populated: a tightening applies immediately and produces a
    #: version; a loosening is staged and produces a change request.
    applied_change_request_id: Mapped[str | None] = mapped_column(
        ForeignKey("rule_change_requests.id", ondelete="SET NULL"), nullable=True
    )
    applied_version: Mapped[int | None] = mapped_column(Integer, nullable=True)

    #: ``RESTRICT``: a decision must always name the person who made it.
    decided_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    decided_at: Mapped[TimestampColumn | None] = mapped_column(nullable=True)
    decision_reason: Mapped[str] = mapped_column(Text, nullable=False, default="")


__all__ = ["TuningRecommendation"]
