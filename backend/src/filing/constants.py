"""Vocabulary for filing export.

A filing is the only artefact in this system that leaves the institution.
Everything here describes the *shape* of that artefact — the formats, the
template lifecycle, and the limits a template may not exceed. Which
fields go in which element is not here: that is the template, and the
template is data an administrator edits.
"""

from __future__ import annotations

from enum import StrEnum, unique

__all__ = [
    "CSV_DELIMITERS",
    "MAX_FIELDS_PER_SECTION",
    "MAX_LABEL_LENGTH",
    "MAX_LITERAL_LENGTH",
    "MAX_TEMPLATE_BYTES",
    "PDF_PAGE_SIZES",
    "ExportFormat",
    "FieldTransform",
    "TemplateStatus",
]


@unique
class ExportFormat(StrEnum):
    """How a filing is rendered.

    Three formats because three different readers exist, and a single
    format for all of them serves none properly.

    ``XML``
        The regulator's own channel. goAML — the UNODC package BFIU and
        most FIUs run — ingests XML, so this is the format that is
        actually *submitted*.
    ``CSV``
        Reconciliation. A compliance team counts its own filings against
        what the regulator acknowledges, and that is a spreadsheet job.
    ``PDF``
        The case file and the correspondence pack. A regulator's query
        six months later is answered with the document as it read, not
        with a re-rendered view of mutable rows.
    """

    XML = "xml"
    CSV = "csv"
    PDF = "pdf"

    @property
    def media_type(self) -> str:
        """The MIME type to serve this format as."""
        return {
            ExportFormat.XML: "application/xml",
            ExportFormat.CSV: "text/csv",
            ExportFormat.PDF: "application/pdf",
        }[self]

    @property
    def is_text(self) -> bool:
        """Whether the rendered bytes are human-readable UTF-8 text.

        The preview endpoint returns text inline for these and base64 for
        the rest, rather than guessing from the bytes.
        """
        return self is not ExportFormat.PDF


@unique
class TemplateStatus(StrEnum):
    """The lifecycle of one template version.

    Deliberately the same four states as a watchlist version, because it
    is the same control: authored by one person, put into force by
    another, never deleted once it has produced an artefact. A filing
    exported in March names the template version that produced it, and
    that row has to stay readable.
    """

    PENDING = "pending"
    ACTIVE = "active"
    SUPERSEDED = "superseded"
    REJECTED = "rejected"


@unique
class FieldTransform(StrEnum):
    """How a resolved value is turned into text.

    A transform is presentation only and may never change the value's
    meaning. There is no arithmetic here and no rounding: money is
    already an exact decimal string by the time it arrives, and a
    transform that re-formatted it would be a second opinion on an amount
    the evidence has already fixed.
    """

    #: As resolved. The default, and the only one for money.
    NONE = "none"
    #: Upper-case, for codes a regulator's schema insists on.
    UPPER = "upper"
    #: ``2026-12-19`` — the date part of a timestamp, UTC.
    DATE = "date"
    #: ``2026-12-19T04:15:00Z`` — RFC 3339, UTC, seconds precision.
    DATETIME = "datetime"
    #: Thousands separators for a human reader. **Never** for XML: a
    #: regulator's parser reads ``1,000,000.00`` as a parse error.
    MONEY_GROUPED = "money_grouped"
    #: The first 200 characters, with an ellipsis. For a narrative in a
    #: field a schema length-caps.
    TRUNCATE_200 = "truncate_200"
    #: Collapse all whitespace to single spaces. For prose going into an
    #: XML element where a newline would be significant.
    ONE_LINE = "one_line"


#: Delimiters a CSV template may choose. Semicolon is not decoration:
#: several European FIU intake tools expect it, and an amount written
#: ``1,000,000.00`` cannot coexist with a comma delimiter.
CSV_DELIMITERS: tuple[str, ...] = (",", ";", "\t", "|")

#: Page sizes a PDF template may choose, as (width, height) in points.
PDF_PAGE_SIZES: dict[str, tuple[float, float]] = {
    "a4": (595.27, 841.89),
    "letter": (612.0, 792.0),
}

#: A template is configuration, not a document. A thousand fields is a
#: sign somebody is modelling their whole schema in one section, and the
#: preview would be unreadable long before that.
MAX_FIELDS_PER_SECTION = 120

#: Long enough for a regulator's own wording, short enough to stay a
#: label rather than becoming prose.
MAX_LABEL_LENGTH = 120

#: A literal is for a constant a schema requires — a report code, a
#: country, a fixed "Y". Anything longer is content, and content belongs
#: in the narrative where the guardrail can see it.
MAX_LITERAL_LENGTH = 200

#: Serialised template body ceiling. Guards the request, the column and
#: the preview renderer in one number.
MAX_TEMPLATE_BYTES = 256 * 1024
