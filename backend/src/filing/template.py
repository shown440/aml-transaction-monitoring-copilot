"""The template itself: its shape, its rules, and its fingerprint.

A template says *which* system field goes in *which* element or column,
in what order, under what label. It never says how a value is computed —
that is the field catalogue, which is code — and it carries no logic, so
there is nothing in it to execute.

Two sections, because every one of the three formats needs the same two
and no more:

``header``
    Fields that resolve once per filing. The reporting entity, the
    filing reference, the customer, the narrative.
``rows``
    Fields that resolve once per transaction in the alert's scope.

That is enough to express a goAML-style report (a header element plus a
repeating transaction element), a reconciliation CSV (header columns
repeated on each transaction row) and a PDF (a label/value block followed
by a table). A third section would be a feature nobody has asked for and
one more thing a template author can get wrong.

Validation runs at authoring time, not at render time
----------------------------------------------------
Every rule in ``validate_body`` is checked when a version is authored and
again before it is activated. The reason is the same one the rule module
gives for its pre-activation checks: the first time anybody discovers
that a template produces malformed XML must not be the submission
deadline. ``validate_body`` returns *every* problem it finds rather than
raising on the first, because an author fixing a template one error per
round trip is an author who stops reading the errors.
"""

from __future__ import annotations

import re
from typing import Final

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.common.hashing import sha256_hex
from src.filing.constants import (
    CSV_DELIMITERS,
    MAX_FIELDS_PER_SECTION,
    MAX_LABEL_LENGTH,
    MAX_LITERAL_LENGTH,
    PDF_PAGE_SIZES,
    ExportFormat,
    FieldTransform,
)
from src.filing.fields import CATALOGUE, FieldScope, ValueType

__all__ = [
    "LITERAL_SOURCE",
    "TemplateBody",
    "TemplateField",
    "TemplateOptions",
    "body_checksum",
    "validate_body",
]

#: The one source that is not a catalogue key. A schema that insists on a
#: constant — a report code, a fixed "Y", the regulator's own entity id —
#: should not need a code change, and a literal is auditable because it is
#: stored in the version everybody approves.
LITERAL_SOURCE: Final = "literal"

#: XML element names. A regulator's parser rejects anything else, and a
#: key containing a space produces a document that is not XML at all.
_NCNAME: Final = re.compile(r"^[A-Za-z_][\w.\-]*$")

#: Transforms that only make sense for a timestamp.
_TIMESTAMP_ONLY: Final = frozenset({FieldTransform.DATE, FieldTransform.DATETIME})

#: Bengali text in a PDF. The core PDF fonts carry no Bengali glyphs and
#: reportlab does not shape Indic scripts, so a Bengali summary in a PDF
#: is silently dropped glyph by glyph. A regulator reading a document with
#: a blank where the summary should be is worse than one reading an XML
#: export that has it, so the combination is refused outright.
_PDF_FORBIDDEN_SOURCES: Final = frozenset({"narrative.summary_bn"})


class TemplateField(BaseModel):
    """One element, column or labelled line in the rendered document."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    #: The XML element name or CSV column header. Also the PDF's fallback
    #: label when ``label`` is blank.
    key: str = Field(min_length=1, max_length=64)
    #: What a human reader is shown. The regulator's own wording usually.
    label: str = Field(default="", max_length=MAX_LABEL_LENGTH)
    #: A catalogue key, or ``literal``.
    source: str = Field(min_length=1, max_length=64)
    #: Used only when ``source`` is ``literal``.
    literal: str = Field(default="", max_length=MAX_LITERAL_LENGTH)
    transform: FieldTransform = FieldTransform.NONE
    #: When true, an empty value blocks the export and names this field.
    #: The regulator's mandatory elements, and nothing else: marking an
    #: optional field required turns a missing nicety into a failed
    #: filing.
    required: bool = False

    @field_validator("key")
    @classmethod
    def _strip_key(cls, value: str) -> str:
        return value.strip()


class TemplateOptions(BaseModel):
    """Per-format settings a template author controls."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    # ── XML ──
    xml_root: str = Field(default="report", min_length=1, max_length=64)
    xml_header_element: str = Field(default="report_header", min_length=1, max_length=64)
    xml_record_element: str = Field(default="transaction", min_length=1, max_length=64)
    #: Emitted as the default namespace when set. Empty means no
    #: namespace, which is what goAML's own samples use.
    xml_namespace: str = Field(default="", max_length=200)

    # ── CSV ──
    csv_delimiter: str = Field(default=",", min_length=1, max_length=1)
    csv_include_header: bool = True

    # ── PDF ──
    pdf_page_size: str = Field(default="a4", min_length=1, max_length=16)
    pdf_title: str = Field(default="", max_length=MAX_LABEL_LENGTH)
    #: Printed at the foot of every page. A classification marking, or
    #: the institution's own handling instruction.
    pdf_footer: str = Field(default="", max_length=MAX_LABEL_LENGTH)


class TemplateBody(BaseModel):
    """A complete template, as stored on a version row."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    header: tuple[TemplateField, ...] = ()
    rows: tuple[TemplateField, ...] = ()
    options: TemplateOptions = TemplateOptions()


def validate_body(body: TemplateBody, export_format: ExportFormat) -> tuple[str, ...]:
    """Every problem with this template for this format, in reading order.

    An empty tuple means the template is renderable. It does not mean the
    *document* satisfies the regulator's schema — no code here has the
    regulator's XSD — and the service says so when it reports a clean
    validation, because "valid" is a word that would otherwise be read as
    "accepted".
    """
    problems: list[str] = []
    problems.extend(_check_sections(body, export_format))
    problems.extend(_check_options(body.options, export_format))
    if not body.header and not body.rows:
        problems.append("A template with no fields renders an empty document.")
    return tuple(problems)


def _check_sections(body: TemplateBody, export_format: ExportFormat) -> list[str]:
    problems: list[str] = []
    for section, fields, scope in (
        ("header", body.header, FieldScope.REPORT),
        ("rows", body.rows, FieldScope.TRANSACTION),
    ):
        if len(fields) > MAX_FIELDS_PER_SECTION:
            problems.append(
                f"{section}: {len(fields)} fields exceeds the maximum of {MAX_FIELDS_PER_SECTION}."
            )
        seen: set[str] = set()
        for index, field in enumerate(fields, start=1):
            where = f"{section}[{index}] {field.key or '(no key)'}"
            if field.key in seen:
                problems.append(f"{where}: duplicate key in the same section.")
            seen.add(field.key)
            problems.extend(_check_field(field, where, scope, export_format))
    return problems


def _check_field(
    field: TemplateField,
    where: str,
    scope: FieldScope,
    export_format: ExportFormat,
) -> list[str]:
    problems: list[str] = []

    if export_format is ExportFormat.XML and not _NCNAME.match(field.key):
        problems.append(
            f"{where}: not a valid XML element name. Use letters, digits, "
            "underscore, hyphen or dot, starting with a letter or underscore."
        )

    if field.source == LITERAL_SOURCE:
        if not field.literal:
            problems.append(f"{where}: a literal field needs its literal text.")
        if field.transform in _TIMESTAMP_ONLY:
            problems.append(f"{where}: {field.transform.value} cannot apply to a literal.")
        return problems

    if field.literal:
        problems.append(
            f"{where}: literal text is set but the source is '{field.source}'. "
            "Clear one of them — a field reads either a system value or a constant."
        )

    source = CATALOGUE.get(field.source)
    if source is None:
        problems.append(f"{where}: '{field.source}' is not a field this system can supply.")
        return problems

    if source.scope is not scope:
        other = "rows" if scope is FieldScope.REPORT else "header"
        problems.append(
            f"{where}: '{field.source}' resolves once per "
            f"{source.scope.value}, so it belongs in the {other} section."
        )

    problems.extend(_check_transform(field, where, source.value_type, export_format))

    if export_format is ExportFormat.PDF and field.source in _PDF_FORBIDDEN_SOURCES:
        problems.append(
            f"{where}: '{field.source}' is Bengali text and the PDF fonts carry "
            "no Bengali glyphs — it would render blank. Put it in the XML or "
            "CSV template instead."
        )

    return problems


def _check_transform(
    field: TemplateField,
    where: str,
    value_type: ValueType,
    export_format: ExportFormat,
) -> list[str]:
    problems: list[str] = []
    transform = field.transform

    if transform in _TIMESTAMP_ONLY and value_type is not ValueType.TIMESTAMP:
        problems.append(
            f"{where}: {transform.value} needs a timestamp, and "
            f"'{field.source}' is {value_type.value}."
        )

    if transform is FieldTransform.MONEY_GROUPED:
        if value_type is not ValueType.MONEY:
            problems.append(
                f"{where}: money_grouped needs an amount, and "
                f"'{field.source}' is {value_type.value}."
            )
        if export_format is ExportFormat.XML:
            problems.append(
                f"{where}: money_grouped writes 1,000,000.00, which a "
                "regulator's XML parser reads as malformed. Use none."
            )
        if export_format is ExportFormat.CSV:
            problems.append(
                f"{where}: money_grouped embeds the thousands separator in a "
                "CSV cell. Use none and let the spreadsheet format it."
            )

    return problems


def _check_options(options: TemplateOptions, export_format: ExportFormat) -> list[str]:
    problems: list[str] = []

    if export_format is ExportFormat.XML:
        for name, value in (
            ("xml_root", options.xml_root),
            ("xml_header_element", options.xml_header_element),
            ("xml_record_element", options.xml_record_element),
        ):
            if not _NCNAME.match(value):
                problems.append(f"options.{name}: '{value}' is not a valid XML element name.")

    if export_format is ExportFormat.CSV and options.csv_delimiter not in CSV_DELIMITERS:
        allowed = ", ".join(repr(delimiter) for delimiter in CSV_DELIMITERS)
        problems.append(f"options.csv_delimiter: must be one of {allowed}.")

    if export_format is ExportFormat.PDF and options.pdf_page_size not in PDF_PAGE_SIZES:
        allowed = ", ".join(sorted(PDF_PAGE_SIZES))
        problems.append(f"options.pdf_page_size: must be one of {allowed}.")

    return problems


def body_checksum(body: TemplateBody) -> str:
    """SHA-256 over the template's canonical JSON.

    The same fingerprint discipline the rules and the audit chain use. It
    answers the question an examiner asks about an exported document —
    "was this produced by the template you showed me?" — without anybody
    having to diff two JSON blobs by eye. ``canonical_json`` refuses
    floats, which a template cannot contain anyway; relying on the same
    serialiser means it never grows the ability to.
    """
    return sha256_hex(body.model_dump(mode="json"))
