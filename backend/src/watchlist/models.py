"""Watchlists as versioned data, with an approval step before they screen.

Four tables, and the reason for each
------------------------------------
``watchlists``
    One row per list an institution screens against — OFAC SDN, the UN
    consolidated list, a domestic order, an internal list of discounted
    relationships. The code is the stable identifier that reaches an
    alert's evidence and, through it, a filing.

``watchlist_versions``
    Every upload, with the half-open interval ``[valid_from, valid_to)``
    it was in force. A list is not configuration: it is evidence. An
    alert raised in March matched the version of the list that existed in
    March, and an examiner will ask which one that was. Replacing entries
    in place would destroy the only answer.

``watchlist_entries``
    The names. Immutable once their version is uploaded — a correction is
    a new version, never an edit, for the same reason a transaction is
    never rewritten.

``watchlist_exemptions``
    A named customer discounted against a named entry, with a reason and
    a second signature. Every real screening programme has these: a
    customer who shares a name with a listed person cannot be re-reviewed
    every single day forever. The dangerous version of this feature is a
    silent one, so an exemption is scoped to one customer and one entry,
    carries an expiry, and is approved by someone other than its author.

Why the entry text is stored twice
----------------------------------
``full_name`` is the name as the list publishes it, and it is what an
analyst reads. ``normalised_name`` is the comparison form: casefolded,
accent-stripped, punctuation removed. Storing both costs a little space
and buys two things — a trigram index that can prefilter candidates in
SQL for the admin's name-test screen, and a guarantee that screening and
display can never disagree about what the list said.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import (
    ARRAY,
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ENUM
from sqlalchemy.orm import Mapped, mapped_column

from src.database import Base, TimestampColumn, TimestampMixin, uuid_pk
from src.watchlist.constants import EntityType, VersionStatus, WatchlistSource


def _enum(enum_type: type, name: str) -> ENUM:
    """ENUM bound by *value*, not by member name.

    Without ``values_callable`` SQLAlchemy writes ``PERSON`` where the
    database holds ``person``, and every read of a seeded row fails. The
    same trap is documented on the rule tables; it is repeated here
    because it is invisible until a row exists.
    """
    return ENUM(
        enum_type,
        name=name,
        create_type=False,
        values_callable=lambda enum: [member.value for member in enum],
    )


class Watchlist(Base, TimestampMixin):
    """One list the institution screens against."""

    __tablename__ = "watchlists"
    __table_args__ = (
        CheckConstraint(r"code ~ '^[A-Z0-9][A-Z0-9_-]{1,31}$'", name="code_format"),
        CheckConstraint("current_version >= 0", name="version_non_negative"),
        Index("ix_watchlists_enabled", "is_enabled"),
        {"comment": "Sanctions and watchlist sources, one row per list"},
    )

    id: Mapped[str] = uuid_pk()

    #: Reaches the evidence of every match, so it is upper-case and
    #: pattern-checked: ``OFAC-SDN`` reads the same in a filing years
    #: later, ``ofac sdn 2`` does not.
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    source: Mapped[WatchlistSource] = mapped_column(
        _enum(WatchlistSource, "watchlist_source"), nullable=False
    )
    description: Mapped[str] = mapped_column(String(600), nullable=False, default="")

    #: Switching a list off is a detection change and goes through the
    #: same approval path as disabling a rule.
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    #: 0 until a version has been activated. A list with no active
    #: version screens nothing, which is the correct state for a list
    #: whose first upload is still awaiting approval.
    current_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    created_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )


class WatchlistVersion(Base):
    """One upload of one list, and the window it screened in."""

    __tablename__ = "watchlist_versions"
    __table_args__ = (
        UniqueConstraint("watchlist_id", "version", name="uq_watchlist_version"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint("entry_count >= 0", name="entry_count_non_negative"),
        CheckConstraint(
            "valid_to IS NULL OR valid_to > valid_from", name="validity_interval_ordered"
        ),
        # Activation is maker-checker, enforced here rather than only in
        # the service: a code path that forgets the check is a bug, and a
        # constraint that forgets it is impossible.
        CheckConstraint(
            "activated_by IS NULL OR activated_by <> uploaded_by",
            name="activation_needs_a_second_person",
        ),
        CheckConstraint(
            """
            (status = 'pending'    AND activated_by IS NULL AND valid_from IS NULL)
         OR (status = 'rejected'  AND valid_from IS NULL)
         OR (status IN ('active', 'superseded') AND valid_from IS NOT NULL)
            """,
            name="status_matches_lifecycle",
        ),
        Index("ix_watchlist_versions_status", "watchlist_id", "status"),
        Index("ix_watchlist_versions_validity", "watchlist_id", "valid_from", "valid_to"),
        {"comment": "Immutable history of uploaded list versions"},
    )

    id: Mapped[str] = uuid_pk()
    watchlist_id: Mapped[str] = mapped_column(
        ForeignKey("watchlists.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[VersionStatus] = mapped_column(
        _enum(VersionStatus, "watchlist_version_status"),
        nullable=False,
        default=VersionStatus.PENDING,
    )

    entry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    #: How this version differs from the one before it. Computed at upload
    #: and stored, because an approver's real question is "what changed?"
    #: and recomputing a diff across two large versions on screen load is
    #: a query nobody wants to wait for.
    added_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    removed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    #: SHA-256 over the canonical form of every entry. Two uploads of the
    #: same file produce the same checksum, which is how a re-upload is
    #: recognised as a no-op rather than queued as a change.
    checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    source_filename: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    source_format: Mapped[str] = mapped_column(String(16), nullable=False, default="csv")

    uploaded_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    activated_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    decided_at: Mapped[TimestampColumn | None] = mapped_column(nullable=True)
    decision_reason: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    upload_notes: Mapped[str] = mapped_column(String(500), nullable=False, default="")

    valid_from: Mapped[TimestampColumn | None] = mapped_column(nullable=True)
    valid_to: Mapped[TimestampColumn | None] = mapped_column(nullable=True)

    created_at: Mapped[TimestampColumn] = mapped_column(
        nullable=False, server_default=text("now()")
    )


class WatchlistEntry(Base):
    """One listed name, immutable within its version."""

    __tablename__ = "watchlist_entries"
    __table_args__ = (
        UniqueConstraint("version_id", "external_id", name="uq_entry_per_version"),
        CheckConstraint("char_length(normalised_name) > 0", name="normalised_name_present"),
        CheckConstraint("country IS NULL OR char_length(country) = 2", name="country_iso2"),
        Index("ix_watchlist_entries_version", "version_id"),
        # Trigram index on the comparison form. The engine screens from an
        # in-memory snapshot and never touches this, but the admin's
        # name-test screen queries it directly, and without the index a
        # similarity search over 17,000 names is a sequential scan on
        # every keystroke.
        Index(
            "ix_watchlist_entries_name_trgm",
            "normalised_name",
            postgresql_using="gin",
            postgresql_ops={"normalised_name": "gin_trgm_ops"},
        ),
        {"comment": "Names belonging to one uploaded list version"},
    )

    id: Mapped[str] = uuid_pk()
    version_id: Mapped[str] = mapped_column(
        ForeignKey("watchlist_versions.id", ondelete="CASCADE"), nullable=False
    )

    #: The publisher's own identifier — an OFAC UID, a UN reference. Kept
    #: so a match can be traced back to the source record, and so two
    #: versions of the same list can be diffed by identity rather than by
    #: name.
    external_id: Mapped[str] = mapped_column(String(64), nullable=False)

    full_name: Mapped[str] = mapped_column(String(300), nullable=False)
    #: Casefolded, accent-stripped, punctuation removed. What comparison
    #: and the trigram index both use.
    normalised_name: Mapped[str] = mapped_column(String(300), nullable=False)
    #: Space-joined phonetic keys, one per token. Stored so an admin
    #: screen can explain *why* a name was a candidate.
    phonetic_keys: Mapped[str] = mapped_column(String(300), nullable=False, default="")

    entity_type: Mapped[EntityType] = mapped_column(
        _enum(EntityType, "watchlist_entity_type"), nullable=False, default=EntityType.UNKNOWN
    )
    country: Mapped[str | None] = mapped_column(String(2), nullable=True)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)

    #: Sanctions programmes the entry belongs to, verbatim from the list.
    programs: Mapped[list[str]] = mapped_column(
        ARRAY(String(64)), nullable=False, server_default=text("'{}'::varchar[]")
    )
    remarks: Mapped[str] = mapped_column(String(1000), nullable=False, default="")
    #: Alternate spellings the publisher supplies. Indexed as separate
    #: screening names at load time: an alias is the whole point of a
    #: sanctions list.
    aliases: Mapped[list[str]] = mapped_column(
        ARRAY(String(300)), nullable=False, server_default=text("'{}'::varchar[]")
    )


class WatchlistExemption(Base, TimestampMixin):
    """A customer discounted against one listed name, with two signatures."""

    __tablename__ = "watchlist_exemptions"
    __table_args__ = (
        UniqueConstraint("customer_id", "entry_external_id", "watchlist_code", name="uq_exemption"),
        CheckConstraint("char_length(reason) >= 8", name="reason_substantive"),
        CheckConstraint(
            "approved_by IS NULL OR approved_by <> requested_by",
            name="approval_needs_a_second_person",
        ),
        CheckConstraint(
            "expires_at IS NULL OR approved_at IS NULL OR expires_at > approved_at",
            name="expiry_after_approval",
        ),
        Index("ix_watchlist_exemptions_customer", "customer_id", "is_active"),
        {"comment": "Discounted name matches: one customer, one listed entry"},
    )

    id: Mapped[str] = uuid_pk()

    customer_id: Mapped[str] = mapped_column(String(64), nullable=False)
    #: Scoped by the publisher's id and the list code rather than by the
    #: entry row. Entry rows belong to a version and a new upload replaces
    #: them; an exemption must survive that, or every list refresh would
    #: resurrect every cleared match.
    entry_external_id: Mapped[str] = mapped_column(String(64), nullable=False)
    watchlist_code: Mapped[str] = mapped_column(String(32), nullable=False)
    listed_name: Mapped[str] = mapped_column(String(300), nullable=False, default="")

    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    requested_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    approved_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    approved_at: Mapped[TimestampColumn | None] = mapped_column(nullable=True)
    #: An exemption without an end date is a permanent blind spot. The
    #: service defaults it rather than leaving it to a form.
    expires_at: Mapped[TimestampColumn | None] = mapped_column(nullable=True)
