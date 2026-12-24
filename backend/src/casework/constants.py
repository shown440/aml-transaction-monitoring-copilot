"""Vocabularies and limits for the case file.

Two things in here are policy rather than plumbing, and both are worth
reading before the models.

**The note kinds are a closed list.** A free-text "type" field would turn
into twelve spellings of "called the customer" within a month, and the
one question this table exists to answer — *what did the institution
actually do about this case* — is answered by grouping, not by reading.

**The accepted content types are an allowlist, not a denylist.** A
denylist is a promise to have thought of every dangerous format, and the
list of dangerous formats grows without anybody updating the code. The
allowlist is five entries because those five are what an AML case file
genuinely contains: a statement, a scanned form, a photograph of a
document, a transaction extract, and a plain note from another system.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Final

__all__ = [
    "ALLOWED_CONTENT_TYPES",
    "ATTACHMENT_DISPOSITION",
    "MAX_ATTACHMENTS_PER_CASE",
    "MAX_FILENAME_LENGTH",
    "MAX_NOTE_LENGTH",
    "MIN_NOTE_LENGTH",
    "MIN_REASON_LENGTH",
    "NOSNIFF_HEADER",
    "AttachmentKind",
    "NoteKind",
]


class NoteKind(StrEnum):
    """What a note records.

    The four are the distinct *acts* an institution performs around an
    alert. They are not severities and not categories of suspicion: the
    suspicion is in the rule evidence and the disposition, and duplicating
    it here would create a second place for it to disagree with itself.
    """

    #: What the analyst saw in the data that the evidence does not state.
    OBSERVATION = "observation"
    #: A call, a visit or a branch enquiry — the institution speaking to
    #: the customer or to the relationship manager.
    CUSTOMER_CONTACT = "customer_contact"
    #: Handed upward: to a supervisor, a committee or the MLRO.
    INTERNAL_ESCALATION = "internal_escalation"
    #: Correspondence with the regulator or the financial intelligence
    #: unit. Kept apart from the other three because an examiner asks for
    #: exactly this subset and nothing else.
    REGULATOR_CORRESPONDENCE = "regulator_correspondence"

    @property
    def label(self) -> str:
        return _NOTE_LABELS[self]


_NOTE_LABELS: Final[dict[NoteKind, str]] = {
    NoteKind.OBSERVATION: "Observation",
    NoteKind.CUSTOMER_CONTACT: "Customer contact",
    NoteKind.INTERNAL_ESCALATION: "Internal escalation",
    NoteKind.REGULATOR_CORRESPONDENCE: "Regulator correspondence",
}


class AttachmentKind(StrEnum):
    """What the uploaded document *is*, as declared by the uploader.

    Separate from the MIME type on purpose: a PDF can be a bank statement
    or a letter from the regulator, and "which statements do we hold for
    this case" is not a question ``application/pdf`` can answer.
    """

    STATEMENT = "statement"
    IDENTITY_DOCUMENT = "identity_document"
    CORRESPONDENCE = "correspondence"
    TRANSACTION_EXTRACT = "transaction_extract"
    OTHER = "other"

    @property
    def label(self) -> str:
        return _ATTACHMENT_LABELS[self]


_ATTACHMENT_LABELS: Final[dict[AttachmentKind, str]] = {
    AttachmentKind.STATEMENT: "Account statement",
    AttachmentKind.IDENTITY_DOCUMENT: "Identity document",
    AttachmentKind.CORRESPONDENCE: "Correspondence",
    AttachmentKind.TRANSACTION_EXTRACT: "Transaction extract",
    AttachmentKind.OTHER: "Other",
}


#: Accepted MIME types, each mapped to the extensions a browser will have
#: produced for it. The mapping is used to check that the name and the
#: declared type agree — a file called ``statement.pdf`` arriving as
#: ``image/png`` is either a mistake or an attempt, and neither should be
#: stored silently.
ALLOWED_CONTENT_TYPES: Final[dict[str, tuple[str, ...]]] = {
    "application/pdf": (".pdf",),
    "image/png": (".png",),
    "image/jpeg": (".jpg", ".jpeg"),
    "text/csv": (".csv",),
    "text/plain": (".txt", ".log"),
}

#: Hard ceiling on how many documents one case may hold. The bytes live
#: in the same database as the cases, so an unbounded case file is an
#: unbounded table: the cap turns "the database grew" into a 409 that
#: names the limit.
MAX_ATTACHMENTS_PER_CASE: Final = 20

#: A filename is display text here, never a path. Capped because it is
#: rendered in a table and echoed in a ``Content-Disposition`` header.
MAX_FILENAME_LENGTH: Final = 180

#: "Spoke to customer" is not a case note. The floor is enforced in the
#: database as well, because the database is the only place an insert
#: from a script also passes through.
MIN_NOTE_LENGTH: Final = 15
#: A ceiling as well, so one paste of an entire email thread cannot make
#: the case timeline unreadable. Long material belongs in an attachment.
MAX_NOTE_LENGTH: Final = 4000
#: Retracting a note and withdrawing a document are both reversals of a
#: record, and a reversal without a stated reason is indistinguishable
#: from a cover-up.
MIN_REASON_LENGTH: Final = 10

#: Served on every attachment download, and the reason the route returns
#: ``application/octet-stream`` rather than the stored content type: a
#: browser that sniffs an uploaded file into ``text/html`` and renders it
#: on the application's own origin turns an attachment into stored XSS.
NOSNIFF_HEADER: Final = "X-Content-Type-Options"
ATTACHMENT_DISPOSITION: Final = "Content-Disposition"
