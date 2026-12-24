"""Turning a template plus a filing into bytes.

Three renderers behind one function. Each takes the same resolved field
values — so the three documents cannot disagree about what the filing
says — and differs only in how they are laid out.

Byte-identical output, and why it is not a nicety
-------------------------------------------------
Rendering the same filing with the same template version twice produces
the same bytes, and the export row stores their SHA-256. That is what
makes "this is the document we submitted" a checkable claim rather than
an assurance. It costs three specific disciplines:

* No wall clock anywhere in this module. Every timestamp in a rendered
  document comes from the filing, the alert or a transaction.
* Timestamps are truncated to the second, in ``fields.apply_transform``.
* The PDF is written with reportlab's ``invariant`` flag, which stops it
  embedding a creation date and a random document id.

Required fields are checked before anything renders
---------------------------------------------------
A field the template marked required and the data cannot supply raises
``FilingRenderError`` naming the field, before a single byte is written.
Half a document plus an exception is the one outcome worse than a clean
refusal: it is the outcome somebody retries until it succeeds.

Text that a PDF font cannot carry
---------------------------------
The core PDF fonts are Latin-1. The template validator already refuses
the Bengali summary in a PDF template, but a Bengali *customer name* or a
narration can still arrive in any field, and reportlab writes those as
blanks without complaining. So the PDF renderer substitutes and
**counts**: every replaced character is reported in a note printed in the
document itself, directing the reader to the XML export. A silently
blank field in a regulatory document is the failure this avoids.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from typing import Final
from xml.sax.saxutils import escape, quoteattr

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

from src.filing.constants import PDF_PAGE_SIZES, ExportFormat
from src.filing.exceptions import FilingRenderError
from src.filing.fields import FilingContext, TransactionFacts, apply_transform, resolve
from src.filing.template import LITERAL_SOURCE, TemplateBody, TemplateField

__all__ = ["RenderedDocument", "render"]

#: Helvetica everywhere. A PDF that embeds no font is a PDF every reader
#: can open, and the alternative — bundling a Unicode font to cover
#: Bengali — would still not shape Indic conjuncts correctly, so it would
#: buy a 400 KB binary and a wrong-looking document.
_FONT = "Helvetica"
_FONT_BOLD = "Helvetica-Bold"
_BODY_SIZE = 8.5
_LABEL_SIZE = 8.5
_TITLE_SIZE = 13.0
_MARGIN = 42.0
_LINE = 12.0


@dataclass(frozen=True, slots=True)
class RenderedDocument:
    """What a render produced."""

    content: bytes
    media_type: str
    #: Characters the format could not represent, by field key. Empty for
    #: XML and CSV, which are UTF-8 and can carry anything.
    substitutions: tuple[str, ...] = ()


def render(
    body: TemplateBody,
    export_format: ExportFormat,
    context: FilingContext,
) -> RenderedDocument:
    """Render one filing. The only entry point this module exposes."""
    header = _resolve_header(body, context)
    rows = _resolve_rows(body, context)

    match export_format:
        case ExportFormat.XML:
            return _render_xml(body, header, rows)
        case ExportFormat.CSV:
            return _render_csv(body, header, rows)
        case ExportFormat.PDF:
            return _render_pdf(body, header, rows, context)


# ══════════════════════════════════════════════════════════════════════
#  Resolution
# ══════════════════════════════════════════════════════════════════════


def _value(field: TemplateField, context: FilingContext, txn: TransactionFacts | None) -> str:
    """One field's text, or a refusal naming it."""
    if field.source == LITERAL_SOURCE:
        return apply_transform(field.literal, field.transform)

    try:
        raw = resolve(field.source, context, txn)
    except (KeyError, ValueError) as error:
        # An unknown or misplaced source means a template that was stored
        # before this validation existed, or a catalogue key that was
        # removed. Either way the document must not be produced.
        msg = f"{field.key}: {error}"
        raise FilingRenderError(msg) from error

    text = apply_transform(raw, field.transform)
    if field.required and not text:
        where = "" if txn is None else f" (transaction {txn.txn_id})"
        msg = (
            f"{field.key}{where} is required by the template and this filing "
            f"has no value for {field.source}."
        )
        raise FilingRenderError(msg)
    return text


def _resolve_header(body: TemplateBody, context: FilingContext) -> tuple[tuple[str, str, str], ...]:
    """``(key, label, text)`` per header field, in template order."""
    return tuple(
        (field.key, field.label or field.key, _value(field, context, None)) for field in body.header
    )


def _resolve_rows(
    body: TemplateBody, context: FilingContext
) -> tuple[tuple[tuple[str, str, str], ...], ...]:
    """One resolved tuple per transaction, in the order the alert holds."""
    if not body.rows:
        return ()
    return tuple(
        tuple(
            (field.key, field.label or field.key, _value(field, context, txn))
            for field in body.rows
        )
        for txn in context.transactions
    )


# ══════════════════════════════════════════════════════════════════════
#  XML
# ══════════════════════════════════════════════════════════════════════


def _render_xml(
    body: TemplateBody,
    header: tuple[tuple[str, str, str], ...],
    rows: tuple[tuple[tuple[str, str, str], ...], ...],
) -> RenderedDocument:
    """A goAML-shaped document: a header element, then repeating records.

    Written by hand rather than through ``ElementTree`` for two reasons
    that both matter here. Element order is the template's order, exactly,
    and the output has to be stable to the byte — ``ElementTree``'s
    attribute handling and self-closing behaviour have changed between
    Python releases, and an export checksum cannot depend on that.

    Escaping goes through ``xml.sax.saxutils``, which is the standard
    library's own, rather than a hand-rolled ``replace`` chain. Writing
    XML by hand is a decision about structure, not a licence to escape by
    hand.
    """
    options = body.options
    out: list[str] = ['<?xml version="1.0" encoding="UTF-8"?>']

    root_open = f"<{options.xml_root}"
    if options.xml_namespace:
        root_open += f" xmlns={quoteattr(options.xml_namespace)}"
    out.append(root_open + ">")

    if header:
        out.append(f"  <{options.xml_header_element}>")
        out.extend(f"    <{key}>{escape(text)}</{key}>" for key, _label, text in header)
        out.append(f"  </{options.xml_header_element}>")

    for row in rows:
        out.append(f"  <{options.xml_record_element}>")
        out.extend(f"    <{key}>{escape(text)}</{key}>" for key, _label, text in row)
        out.append(f"  </{options.xml_record_element}>")

    out.append(f"</{options.xml_root}>")
    # Trailing newline: a file without one annoys every text tool that
    # reads it, and a submission channel that strips it changes no bytes
    # that matter.
    document = "\n".join(out) + "\n"
    return RenderedDocument(
        content=document.encode("utf-8"),
        media_type=ExportFormat.XML.media_type,
    )


# ══════════════════════════════════════════════════════════════════════
#  CSV
# ══════════════════════════════════════════════════════════════════════


def _render_csv(
    body: TemplateBody,
    header: tuple[tuple[str, str, str], ...],
    rows: tuple[tuple[tuple[str, str, str], ...], ...],
) -> RenderedDocument:
    """A flat file: header columns repeated on every transaction row.

    Repeating the filing-level columns rather than writing a two-section
    file is deliberate. The reader is a spreadsheet or an intake tool, and
    both want one rectangle: a reconciliation that has to join a header
    block to a detail block by line position is a reconciliation that
    silently mis-joins the day somebody sorts the file.

    When the template has no row fields — or the alert has no
    transactions — exactly one row is written, so a filing always appears
    in a reconciliation rather than vanishing from it.
    """
    options = body.options
    buffer = io.StringIO(newline="")
    # CRLF, because that is what the CSV standard says and what the tools
    # at the other end of a regulator's intake expect. ``csv`` handles the
    # quoting, including a delimiter or a newline inside a narration.
    writer = csv.writer(buffer, delimiter=options.csv_delimiter, lineterminator="\r\n")

    header_keys = [key for key, _label, _text in header]
    row_keys = [key for key, _label, _text in rows[0]] if rows else [f.key for f in body.rows]

    if options.csv_include_header:
        writer.writerow([*header_keys, *row_keys])

    header_values = [text for _key, _label, text in header]
    if rows:
        for row in rows:
            writer.writerow([*header_values, *[text for _key, _label, text in row]])
    else:
        writer.writerow([*header_values, *["" for _ in row_keys]])

    return RenderedDocument(
        # UTF-8 with a BOM: without one, Excel on Windows reads a Bengali
        # name as mojibake, and the compliance team that opens this file
        # is the audience. Every other reader tolerates the BOM.
        content=buffer.getvalue().encode("utf-8-sig"),
        media_type=ExportFormat.CSV.media_type,
    )


# ══════════════════════════════════════════════════════════════════════
#  PDF
# ══════════════════════════════════════════════════════════════════════


#: Characters outside Latin-1 that have an exact, uncontroversial
#: equivalent inside it. These are not losses and must not be reported as
#: such: an em dash printed as a hyphen says the same thing, while a
#: substitution notice naming every field that contains one would bury the
#: notice that matters. The currency sign is here because the regulator's
#: own code — BDT — is what a submitted document should carry anyway.
_PDF_EQUIVALENTS: Final[dict[str, str]] = {
    "\u2014": "-",  # em dash, as used in every regulation reference
    "\u2013": "-",  # en dash
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u2026": "...",
    "\u00a0": " ",  # non-breaking space
    "\u2009": " ",  # thin space
    "\u09f3": "BDT ",  # Bengali taka sign
}


def _latin1(text: str) -> tuple[str, int]:
    """Text the core PDF fonts can carry, and how much was genuinely lost.

    Faithful equivalents are applied first and never counted. What the
    count reports is text the font cannot represent at all — Bengali,
    most obviously — which is the only case a reader needs telling about.
    """
    for source, replacement in _PDF_EQUIVALENTS.items():
        if source in text:
            text = text.replace(source, replacement)

    replaced = 0
    out: list[str] = []
    for char in text:
        try:
            char.encode("latin-1")
        except UnicodeEncodeError:
            replaced += 1
            out.append("?")
        else:
            out.append(char)
    return "".join(out), replaced


class _Page:
    """A page cursor: wraps text, breaks pages, keeps the footer on.

    Small and local rather than a reportlab ``Platypus`` document,
    because the layout here is two shapes — a label/value block and a
    table — and the flowable machinery would add a dependency on frame
    behaviour for no gain. The one thing it must get right is never
    writing off the bottom of a page, which is a single comparison.
    """

    def __init__(self, canvas: Canvas, width: float, height: float, footer: str) -> None:
        self._canvas = canvas
        self._width = width
        self._height = height
        self._footer = footer
        self._y = height - _MARGIN
        self._page = 1
        self._draw_footer()

    @property
    def usable_width(self) -> float:
        return self._width - 2 * _MARGIN

    def space(self, points: float) -> None:
        self._y -= points

    def _ensure(self, needed: float) -> None:
        if self._y - needed >= _MARGIN + _LINE * 2:
            return
        self._canvas.showPage()
        self._page += 1
        self._y = self._height - _MARGIN
        self._draw_footer()

    def _draw_footer(self) -> None:
        self._canvas.setFont(_FONT, 7)
        text, _ = _latin1(self._footer)
        if text:
            self._canvas.drawString(_MARGIN, _MARGIN - 14, text)
        self._canvas.drawRightString(self._width - _MARGIN, _MARGIN - 14, f"Page {self._page}")
        self._canvas.setFont(_FONT, _BODY_SIZE)

    def title(self, text: str) -> None:
        self._ensure(_LINE * 2)
        self._canvas.setFont(_FONT_BOLD, _TITLE_SIZE)
        self._canvas.drawString(_MARGIN, self._y, text)
        self._y -= _LINE * 1.6
        self._canvas.setFont(_FONT, _BODY_SIZE)

    def heading(self, text: str) -> None:
        self._ensure(_LINE * 2)
        self._y -= _LINE * 0.4
        self._canvas.setFont(_FONT_BOLD, _LABEL_SIZE)
        self._canvas.drawString(_MARGIN, self._y, text)
        self._y -= _LINE
        self._canvas.setFont(_FONT, _BODY_SIZE)

    def labelled(self, label: str, value: str, label_width: float) -> None:
        """One ``label: value`` line, wrapping the value under itself."""
        lines = _wrap(value, self.usable_width - label_width, _FONT, _BODY_SIZE) or [""]
        self._ensure(_LINE * len(lines))
        self._canvas.setFont(_FONT_BOLD, _LABEL_SIZE)
        self._canvas.drawString(_MARGIN, self._y, label)
        self._canvas.setFont(_FONT, _BODY_SIZE)
        for line in lines:
            self._canvas.drawString(_MARGIN + label_width, self._y, line)
            self._y -= _LINE
            self._ensure(_LINE)

    def table_row(self, cells: list[str], widths: list[float], *, bold: bool = False) -> None:
        """One table row, each cell clipped to its column.

        Clipped rather than wrapped: a transaction table whose rows have
        different heights is unreadable, and a narration long enough to
        need wrapping belongs in the narrative, which has its own block.
        """
        self._ensure(_LINE)
        self._canvas.setFont(_FONT_BOLD if bold else _FONT, _BODY_SIZE)
        x = _MARGIN
        for cell, width in zip(cells, widths, strict=True):
            self._canvas.drawString(x, self._y, _clip(cell, width - 4, _FONT, _BODY_SIZE))
            x += width
        self._y -= _LINE
        self._canvas.setFont(_FONT, _BODY_SIZE)

    def rule(self) -> None:
        self._ensure(_LINE * 0.6)
        self._canvas.setLineWidth(0.4)
        self._canvas.line(_MARGIN, self._y + 7, self._width - _MARGIN, self._y + 7)
        self._y -= 3


def _wrap(text: str, width: float, font: str, size: float) -> list[str]:
    """Greedy word wrap on measured widths, not on character counts."""
    lines: list[str] = []
    for paragraph in text.split("\n"):
        words = paragraph.split()
        if not words:
            lines.append("")
            continue
        current = words[0]
        for word in words[1:]:
            candidate = f"{current} {word}"
            if stringWidth(candidate, font, size) <= width:
                current = candidate
            else:
                lines.append(current)
                current = word
        lines.append(current)
    return lines


def _clip(text: str, width: float, font: str, size: float) -> str:
    """Shorten to fit, with an ellipsis, so a cell never overlaps the next."""
    if stringWidth(text, font, size) <= width:
        return text
    ellipsis = "..."
    budget = width - stringWidth(ellipsis, font, size)
    out = ""
    for char in text:
        if stringWidth(out + char, font, size) > budget:
            break
        out += char
    return out + ellipsis


def _render_pdf(
    body: TemplateBody,
    header: tuple[tuple[str, str, str], ...],
    rows: tuple[tuple[tuple[str, str, str], ...], ...],
    context: FilingContext,
) -> RenderedDocument:
    """The case-file document: a details block, then a transaction table."""
    options = body.options
    page_size = PDF_PAGE_SIZES.get(options.pdf_page_size, A4)
    width, height = page_size

    buffer = io.BytesIO()
    # ``invariant=1`` is the whole reason this export can be checksummed:
    # without it reportlab embeds a creation timestamp and a random
    # document id, so two renders of the same filing differ.
    canvas = Canvas(buffer, pagesize=page_size, invariant=1)
    canvas.setTitle(_latin1(options.pdf_title or f"{context.filing.filing_type.upper()} filing")[0])
    canvas.setAuthor(_latin1(context.institution.name)[0])
    canvas.setSubject(_latin1(f"Filing {context.filing.filing_ref}")[0])
    canvas.setCreator(_latin1(context.institution.short_name)[0])

    substitutions: list[str] = []

    def safe(text: str, field_key: str) -> str:
        clean, replaced = _latin1(text)
        if replaced:
            substitutions.append(field_key)
        return clean

    footer = safe(options.pdf_footer, "options.pdf_footer")
    page = _Page(canvas, width, height, footer)

    # A hyphen, not an em dash: the dash is outside Latin-1, so the
    # default title would itself trip the substitution notice.
    title = options.pdf_title or (
        f"{context.filing.filing_type.upper()} - {context.filing.filing_ref}"
    )
    page.title(safe(title, "options.pdf_title"))
    page.rule()

    if header:
        label_width = min(
            200.0,
            max(
                (stringWidth(label, _FONT_BOLD, _LABEL_SIZE) for _k, label, _t in header),
                default=100.0,
            )
            + 14.0,
        )
        for key, label, text in header:
            page.labelled(safe(label, key), safe(text, key), label_width)

    if rows:
        page.space(_LINE * 0.6)
        page.heading(f"Transactions in scope ({len(rows)})")
        labels = [label for _key, label, _text in rows[0]]
        keys = [key for _key, _label, _text in rows[0]]
        widths = _column_widths(labels, rows, page.usable_width)
        page.table_row(
            [safe(label, key) for label, key in zip(labels, keys, strict=True)], widths, bold=True
        )
        page.rule()
        for row in rows:
            page.table_row(
                [safe(text, key) for key, _label, text in row],
                widths,
            )

    if substitutions:
        unique = sorted(set(substitutions))
        page.space(_LINE)
        page.heading("Characters this document could not represent")
        page.labelled(
            "Fields:",
            ", ".join(unique) + " — these contain characters outside the PDF font's repertoire "
            "and appear as '?'. The XML and CSV exports of this filing carry "
            "the full text.",
            50.0,
        )

    canvas.showPage()
    canvas.save()
    return RenderedDocument(
        content=buffer.getvalue(),
        media_type=ExportFormat.PDF.media_type,
        substitutions=tuple(sorted(set(substitutions))),
    )


def _column_widths(
    labels: list[str],
    rows: tuple[tuple[tuple[str, str, str], ...], ...],
    usable: float,
) -> list[float]:
    """Columns proportional to their widest content, scaled to the page.

    Measured rather than equal: an amount column and a narration column
    have nothing in common, and equal columns waste half the page on the
    short one while clipping the long one.
    """
    natural: list[float] = []
    for index, label in enumerate(labels):
        widest = stringWidth(label, _FONT_BOLD, _BODY_SIZE)
        for row in rows:
            widest = max(widest, stringWidth(_latin1(row[index][2])[0], _FONT, _BODY_SIZE))
        natural.append(widest + 10.0)

    total = sum(natural)
    if total <= usable:
        return natural
    scale = usable / total
    return [width * scale for width in natural]
