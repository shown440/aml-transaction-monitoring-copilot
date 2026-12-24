"""The case file: notes and attachments hanging off an alert.

Why this is not columns on ``alerts``
-------------------------------------
An alert is a deterministic verdict with a stable evidence hash. A case
file is an append-only human record that grows for as long as the case is
open. Putting the second inside the first would make the alert row mutable
by analysts, and the alert row is the thing whose hash is supposed to mean
something.

Nothing here is ever updated in place
-------------------------------------
A note cannot be edited and an attachment cannot be replaced. A mistake is
corrected by *retracting* the note — which keeps the original text and adds
who reversed it and why — or by *withdrawing* the document. That is the
difference between a case file and a wiki: a regulator reading this three
years from now must see what the institution believed at the time,
including what it got wrong.

Why the bytes live in their own table
-------------------------------------
``case_attachments`` holds the metadata; ``case_attachment_blobs`` holds
the ``bytea``. One row each, one-to-one, and the split is not tidiness. A
five-megabyte ``bytea`` is stored out of line in TOAST, but the planner
still has to be told not to fetch it, and every ``SELECT *`` written in a
hurry — by an ORM default, a repository helper or a psql session — fetches
it. With the bytes in a separate table, listing a case file *cannot*
accidentally read twenty documents into memory, because the column is not
in the table being read.

The split has a second effect that matters more than performance:
withdrawing a document deletes a row from the blob table and leaves the
metadata row untouched. The bytes can be destroyed; the record that they
existed, who uploaded them and who destroyed them, cannot.
"""

from __future__ import annotations

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import ENUM
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.casework.constants import (
    MAX_FILENAME_LENGTH,
    MAX_NOTE_LENGTH,
    MIN_NOTE_LENGTH,
    MIN_REASON_LENGTH,
    AttachmentKind,
    NoteKind,
)
from src.database import Base, HashColumn, TimestampColumn, TimestampMixin, uuid_pk

__all__ = ["CaseAttachment", "CaseAttachmentBlob", "CaseNote"]


def _enum(python_enum: type, name: str) -> ENUM:
    """Native PostgreSQL enum, created by the migration rather than here."""
    return ENUM(
        python_enum,
        name=name,
        create_type=False,
        values_callable=lambda e: [member.value for member in e],
    )


class CaseNote(Base, TimestampMixin):
    """One dated entry in a case's human record."""

    __tablename__ = "case_notes"
    __table_args__ = (
        # The only read that matters: one case's timeline, newest first.
        Index("ix_case_notes_alert_created", "alert_id", "created_at"),
        # "Show me every regulator contact this quarter" — the subset an
        # examiner asks for, answered without scanning the rest.
        Index("ix_case_notes_kind_created", "kind", "created_at"),
        CheckConstraint(
            f"length(body) >= {MIN_NOTE_LENGTH} AND length(body) <= {MAX_NOTE_LENGTH}",
            name="note_body_length",
        ),
        CheckConstraint(
            f"length(retraction_reason) >= {MIN_REASON_LENGTH}",
            name="note_retraction_reason_substantive",
        ),
        # A retraction is three facts that are only meaningful together.
        # Written as one constraint rather than three nullable columns and
        # a hope, because a row with a reason but no reverser is a row
        # nobody can interpret.
        CheckConstraint(
            "(retracted_at IS NULL) = (retracted_by IS NULL) "
            "AND (retracted_at IS NULL) = (retraction_reason IS NULL)",
            name="note_retraction_complete",
        ),
    )

    id: Mapped[str] = uuid_pk()

    #: ``CASCADE``: a case file has no meaning without its case. Alerts
    #: are not deleted in normal operation — this is the behaviour for a
    #: purge, where leaving orphaned notes about a deleted case would be
    #: the worse outcome.
    alert_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("alerts.id", ondelete="CASCADE"), nullable=False
    )

    #: ``RESTRICT``: a note must always name its author. Deleting the user
    #: would orphan a statement somebody is accountable for.
    author_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )

    kind: Mapped[NoteKind] = mapped_column(_enum(NoteKind, "case_note_kind"), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)

    #: Set when the note is reversed. The body is never cleared: a
    #: retracted note is struck through in the interface and still
    #: readable, because "we wrote this and then withdrew it" is itself a
    #: fact about the case.
    retracted_at: Mapped[TimestampColumn | None] = mapped_column(nullable=True)
    retracted_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    retraction_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class CaseAttachment(Base, TimestampMixin):
    """A document held against a case — metadata only."""

    __tablename__ = "case_attachments"
    __table_args__ = (
        Index("ix_case_attachments_alert_created", "alert_id", "created_at"),
        # The same document attached twice to the same case is a mistake,
        # not a second piece of evidence. Partial, so a document withdrawn
        # by accident can be uploaded again.
        Index(
            "uq_case_attachments_alert_digest",
            "alert_id",
            "content_sha256",
            unique=True,
            postgresql_where="withdrawn_at IS NULL",
        ),
        CheckConstraint("byte_size > 0", name="attachment_not_empty"),
        CheckConstraint(
            f"length(filename) > 0 AND length(filename) <= {MAX_FILENAME_LENGTH}",
            name="attachment_filename_length",
        ),
        CheckConstraint(
            f"length(withdrawal_reason) >= {MIN_REASON_LENGTH}",
            name="attachment_withdrawal_reason_substantive",
        ),
        CheckConstraint(
            "(withdrawn_at IS NULL) = (withdrawn_by IS NULL) "
            "AND (withdrawn_at IS NULL) = (withdrawal_reason IS NULL)",
            name="attachment_withdrawal_complete",
        ),
    )

    id: Mapped[str] = uuid_pk()

    alert_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("alerts.id", ondelete="CASCADE"), nullable=False
    )
    uploaded_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )

    kind: Mapped[AttachmentKind] = mapped_column(
        _enum(AttachmentKind, "case_attachment_kind"), nullable=False
    )
    #: As supplied by the browser, reduced to a basename and stripped of
    #: control characters. Display text: nothing in this system ever opens
    #: a path built from it.
    filename: Mapped[str] = mapped_column(String(MAX_FILENAME_LENGTH), nullable=False)
    #: The type the upload was *accepted* as, after the declared type, the
    #: extension and the file's own leading bytes were required to agree.
    #: Never echoed back as the response's content type — see the router.
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    #: SHA-256 of the stored bytes. Verified on download, so corruption in
    #: storage is reported rather than served into a filing.
    content_sha256: Mapped[HashColumn] = mapped_column(nullable=False)

    #: One line from the uploader about what the document shows. Optional,
    #: because requiring a description produces the word "attachment".
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")

    withdrawn_at: Mapped[TimestampColumn | None] = mapped_column(nullable=True)
    withdrawn_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    withdrawal_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    #: ``raise_on_sql`` rather than ``noload``: the blob must be asked for
    #: explicitly, and a path that forgot to must fail loudly instead of
    #: quietly answering "no content".
    blob: Mapped[CaseAttachmentBlob | None] = relationship(
        back_populates="attachment",
        lazy="raise_on_sql",
        cascade="all, delete-orphan",
        single_parent=True,
    )


class CaseAttachmentBlob(Base):
    """The stored bytes of one attachment, and nothing else.

    No timestamp mixin and no audit columns: every fact about the document
    lives on ``case_attachments``, and duplicating a single one here would
    create a second version of it to drift.
    """

    __tablename__ = "case_attachment_blobs"

    #: Primary key *and* foreign key: the one-to-one is enforced by the
    #: schema rather than by the application remembering to check.
    attachment_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("case_attachments.id", ondelete="CASCADE"),
        primary_key=True,
    )
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)

    attachment: Mapped[CaseAttachment] = relationship(back_populates="blob", lazy="raise_on_sql")
