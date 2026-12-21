"""Export templates and the artefacts they produced.

Three tables. The ``filings`` table itself lives in ``alerts`` — it was
there before this module and its maker-checker constraints are part of
the alert domain — so nothing here duplicates it.

``filing_templates``
    One template per (filing type, export format). Not a list of
    competing templates per format: at export time the system has to
    answer "which template produced this document?" with one row, and a
    choice between two active templates for the same obligation is a
    choice somebody makes differently on a Friday. Evolution is handled
    by versions, which is also what makes the answer stay true for a
    document exported last year.

``filing_template_versions``
    The same lifecycle as a watchlist version and for the same reason:
    authored by one person, put in force by another, never deleted once
    it has produced an artefact. A version carries the half-open interval
    ``[valid_from, valid_to)`` it was in force, so "which template
    produced the March filing" is answerable from the data rather than
    from a deployment log.

``filing_exports``
    The rendered bytes, stored. This is the table that makes "the
    document we submitted" a fact rather than a re-render: a filing's
    export is written once per format and never replaced, carries the
    SHA-256 of its own bytes, and names the template version that
    produced it.

Why the bytes are stored rather than re-rendered on demand
----------------------------------------------------------
Re-rendering is cheap and almost always produces identical bytes — the
renderers are deterministic for exactly this reason. Almost is the
problem. A template fix, a KYC correction or a narrative regeneration
would all change the re-rendered document while the filing reference the
regulator holds stays the same, and the institution would have no copy of
what it actually sent. Storing the artefact costs a few kilobytes per
filing and removes the word "almost".

``bytea``, not an object store
------------------------------
A filing export is small, is written once, and is read in the same
transaction-consistent breath as the row that describes it. Putting it in
PostgreSQL keeps the artefact, its checksum and its approval trail in one
backup and one restore. An object store would add a second consistency
boundary — a row pointing at a key that may or may not exist — for a
payload measured in kilobytes.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY, ENUM, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.alerts.constants import FilingType
from src.database import Base, HashColumn, TimestampColumn, TimestampMixin, uuid_pk
from src.filing.constants import ExportFormat, TemplateStatus

if TYPE_CHECKING:  # pragma: no cover — import cycle at runtime, types only
    from src.alerts.filing_models import Filing

__all__ = ["FilingExport", "FilingTemplate", "FilingTemplateVersion"]


def _enum(enum_type: type, name: str) -> ENUM:
    """ENUM bound by *value*, not by member name.

    The same trap documented on the watchlist and rule tables: without
    ``values_callable`` SQLAlchemy writes ``XML`` where the database holds
    ``xml``, and every read of a seeded row fails.
    """
    return ENUM(
        enum_type,
        name=name,
        create_type=False,
        values_callable=lambda enum: [member.value for member in enum],
    )


class FilingTemplate(Base, TimestampMixin):
    """One export template: a filing type rendered in one format."""

    __tablename__ = "filing_templates"
    __table_args__ = (
        # The constraint that makes "which template produced this?"
        # answerable. See the module docstring.
        UniqueConstraint("filing_type", "export_format", name="uq_filing_templates_type_format"),
        Index("ix_filing_templates_enabled", "is_enabled"),
    )

    id: Mapped[str] = uuid_pk()

    #: Stable identifier quoted in an export's provenance and in the UI.
    #: Upper-case and pattern-checked, like a watchlist code, because it
    #: outlives the screen it was typed into.
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")

    filing_type: Mapped[FilingType] = mapped_column(
        _enum(FilingType, "filing_type"), nullable=False
    )
    export_format: Mapped[ExportFormat] = mapped_column(
        _enum(ExportFormat, "filing_export_format"), nullable=False
    )

    #: A disabled template renders nothing. Exports already produced by it
    #: stay readable — disabling is not deletion, and a filing that cites
    #: a template must keep being able to show it.
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    #: 0 until a version has been activated: the template exports nothing.
    #: The same convention as a watchlist, so the two screens read alike.
    current_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    versions: Mapped[list[FilingTemplateVersion]] = relationship(
        back_populates="template",
        lazy="raise_on_sql",
        cascade="all, delete-orphan",
        order_by="desc(FilingTemplateVersion.version)",
    )


class FilingTemplateVersion(Base):
    """One authored revision of a template, and its term in force."""

    __tablename__ = "filing_template_versions"
    __table_args__ = (
        UniqueConstraint("template_id", "version", name="uq_filing_template_versions_number"),
        Index("ix_filing_template_versions_status", "template_id", "status"),
        # Resolution by time: the index the export path reads.
        Index("ix_filing_template_versions_validity", "template_id", "valid_from", "valid_to"),
        # Maker-checker, in the schema rather than only in the service.
        # The service checks it first to return a clear error; this is
        # what holds for a migration, a support script or a psql session.
        CheckConstraint(
            "activated_by IS NULL OR activated_by <> authored_by",
            name="template_maker_checker_distinct",
        ),
        # A decision needs both its actor and its timestamp, or neither.
        CheckConstraint(
            "(activated_by IS NULL) = (decided_at IS NULL)",
            name="template_decision_fields_consistent",
        ),
        # A rejection must say why. The same rule the filings table has:
        # "who rejected this" is answerable from the audit log, "why" is
        # not.
        CheckConstraint(
            "status <> 'rejected' OR decision_reason <> ''",
            name="template_rejection_requires_reason",
        ),
        # Only an active or superseded version has ever been in force.
        CheckConstraint(
            "(valid_from IS NOT NULL) = (status IN ('active', 'superseded'))",
            name="template_validity_matches_status",
        ),
        CheckConstraint("version >= 1", name="template_version_positive"),
    )

    id: Mapped[str] = uuid_pk()

    template_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("filing_templates.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[TemplateStatus] = mapped_column(
        _enum(TemplateStatus, "filing_template_status"),
        nullable=False,
        default=TemplateStatus.PENDING,
    )

    #: The template itself — sections, fields and options. Validated
    #: against the field catalogue before it is stored and again before it
    #: is activated.
    body: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    #: SHA-256 over the body's canonical JSON. Lets an examiner check that
    #: an exported document came from the template they were shown.
    checksum: Mapped[HashColumn] = mapped_column(nullable=False)
    #: What the author wants the approver to know.
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")

    authored_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    activated_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    decided_at: Mapped[TimestampColumn | None] = mapped_column(nullable=True)
    decision_reason: Mapped[str] = mapped_column(Text, nullable=False, default="")

    #: ``[valid_from, valid_to)``. Null while pending — resolution is by
    #: interval, not by status, so a superseded version still answers for
    #: the documents it produced.
    valid_from: Mapped[TimestampColumn | None] = mapped_column(nullable=True)
    valid_to: Mapped[TimestampColumn | None] = mapped_column(nullable=True)

    created_at: Mapped[TimestampColumn] = mapped_column(nullable=False)

    template: Mapped[FilingTemplate] = relationship(back_populates="versions", lazy="raise_on_sql")


class FilingExport(Base):
    """A rendered document, exactly as it was produced."""

    __tablename__ = "filing_exports"
    __table_args__ = (
        # One artefact per filing per format, written once. A second
        # render of the same format returns this row rather than
        # replacing it — a regulator holds the first one.
        UniqueConstraint("filing_id", "export_format", name="uq_filing_exports_filing_format"),
        Index("ix_filing_exports_rendered", "rendered_at"),
        CheckConstraint("byte_size > 0", name="export_not_empty"),
    )

    id: Mapped[str] = uuid_pk()

    filing_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("filings.id", ondelete="CASCADE"), nullable=False
    )
    #: The version that produced it. ``RESTRICT``: a template version that
    #: has produced a document must stay, or the document's provenance
    #: becomes a dangling id.
    template_version_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("filing_template_versions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    export_format: Mapped[ExportFormat] = mapped_column(
        _enum(ExportFormat, "filing_export_format"), nullable=False
    )

    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    #: SHA-256 of ``content``. Checked on read in the verification path,
    #: so corruption in storage is detected rather than served.
    content_sha256: Mapped[HashColumn] = mapped_column(nullable=False)

    #: Fields whose characters the format could not represent. Only ever
    #: non-empty for PDF, and recorded rather than discarded: a reader of
    #: the document needs to know which fields to read elsewhere.
    substitutions: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)

    rendered_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    rendered_at: Mapped[TimestampColumn] = mapped_column(nullable=False)

    filing: Mapped[Filing] = relationship(lazy="raise_on_sql")
    template_version: Mapped[FilingTemplateVersion] = relationship(lazy="raise_on_sql")
