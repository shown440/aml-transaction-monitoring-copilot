"""Rendering a filing: the document, byte for byte.

Three properties matter more than the layout, and each has its own class.

**Determinism.** The same filing and the same template produce the same
bytes, every time. The export table stores a SHA-256 of those bytes, and
"this is the document we submitted" is only a checkable claim while that
holds — so the PDF is checked too, not just the text formats.

**Refusal.** A required field the data cannot supply stops the render
before a byte is written, naming the field. Half a document plus an
exception is the one outcome worse than a clean refusal, because it is
the outcome somebody retries until it works.

**Accounting for what was lost.** The core PDF fonts are Latin-1 and
reportlab writes anything else as a blank without complaining. The
renderer substitutes visibly and reports which fields it did that to.
"""

from __future__ import annotations

import csv
import hashlib
import io
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree

import pytest

from src.alerts.constants import FilingType
from src.config import Settings
from src.filing import renderers
from src.filing.constants import ExportFormat, FieldTransform
from src.filing.exceptions import FilingRenderError
from src.filing.fields import (
    AlertFacts,
    CustomerFacts,
    FilingContext,
    FilingFacts,
    InstitutionFacts,
    NarrativeFacts,
    RuleHitFacts,
    TransactionFacts,
    apply_transform,
)
from src.filing.renderers import render
from src.filing.sample import sample_context
from src.filing.template import TemplateBody, TemplateField, TemplateOptions
from src.filing.template_seed import default_body

AT = datetime(2026, 6, 1, 10, 30, 45, 123456, tzinfo=UTC)


def _institution() -> InstitutionFacts:
    return InstitutionFacts(
        name="Demo Commercial Bank",
        short_name="DCB",
        branch_code="0001",
        jurisdiction="Bangladesh",
        regulator="BFIU",
        regulator_long_name="Bangladesh Financial Intelligence Unit",
        currency_code="BDT",
        contact_email="compliance@example.com",
    )


def _transaction(index: int = 1, **overrides: object) -> TransactionFacts:
    defaults: dict[str, object] = {
        "txn_id": f"TXN-{index:05d}",
        "occurred_at": AT,
        "amount": Decimal("950000.00"),
        "currency": "BDT",
        "txn_type": "cash_deposit",
        "channel": "branch",
        "counterparty_name": "Padma Traders",
        "counterparty_country": "BD",
        "branch_code": "0004",
        "narration": "Cash deposit",
        "is_debit": False,
    }
    defaults.update(overrides)
    return TransactionFacts(**defaults)  # type: ignore[arg-type]


#: Distinguishes "no customer record" from "use the default fixture".
_DEFAULT = object()


def context(
    *,
    customer: CustomerFacts | object | None = _DEFAULT,
    transactions: tuple[TransactionFacts, ...] | None = None,
    narrative: NarrativeFacts | None = None,
) -> FilingContext:
    return FilingContext(
        institution=_institution(),
        filing=FilingFacts(
            filing_ref="STR-2026-000012",
            filing_type="str",
            status="approved",
            drafted_at=AT,
            drafted_by_name="A. Analyst",
            approved_at=AT,
            approved_by_name="C. Officer",
            submitted_at=None,
            regulator_ack_ref=None,
            evidence_hash="a" * 64,
        ),
        alert=AlertFacts(
            alert_id="ALT0123456789",
            account_no="ACC-000074",
            customer_id="CUS-000074",
            as_of=AT,
            total_score=85,
            risk_level="critical",
            rule_ids=("R002", "R009"),
            requires_ctr=True,
            requires_str=True,
            evidence_hash="b" * 64,
            created_at=AT,
        ),
        customer=customer  # type: ignore[arg-type]
        if customer is not _DEFAULT
        else CustomerFacts(
            customer_id="CUS-000074",
            full_name="Rahim Uddin Ahmed",
            national_id="SYN1234567890",
            date_of_birth="1985-02-11",
            occupation="Trader",
            declared_monthly_income=Decimal("50000.00"),
            kyc_risk_rating="high",
            is_pep=False,
            country="BD",
            branch_code="0004",
            account_opened_at=AT,
        ),
        narrative=narrative
        if narrative is not None
        else NarrativeFacts(
            text="Three sub-threshold cash deposits across three days.",
            summary_en="Structuring pattern.",
            summary_bn="গঠনমূলক ধাঁচ শনাক্ত হয়েছে।",
            typology="structuring",
            model_used="llama3.1:8b",
            status="generated",
            recommended_actions=("Interview the customer", "Review six months of activity"),
        ),
        transactions=transactions if transactions is not None else (_transaction(1),),
        rule_hits=(
            RuleHitFacts(
                rule_id="R002",
                rule_name="Structuring",
                severity="high",
                score=45,
                typology="structuring",
                regulation_ref="BFIU Circular — structuring",
            ),
        ),
    )


def field(key: str, source: str, **kwargs: object) -> TemplateField:
    return TemplateField(key=key, source=source, **kwargs)  # type: ignore[arg-type]


# ══════════════════════════════════════════════════════════════════════
#  Determinism
# ══════════════════════════════════════════════════════════════════════


class TestDeterminism:
    @pytest.mark.parametrize("export_format", list(ExportFormat))
    def test_the_same_filing_renders_the_same_bytes(self, export_format: ExportFormat):
        """The claim the export checksum rests on, for all three formats.

        The PDF is the one at risk: reportlab embeds a creation timestamp
        and a random document id unless told not to. If this test fails,
        every stored export's checksum has become a timestamp.
        """
        body = default_body(FilingType.STR, export_format)
        facts = context()
        first = render(body, export_format, facts).content
        second = render(body, export_format, facts).content
        assert hashlib.sha256(first).hexdigest() == hashlib.sha256(second).hexdigest()

    def test_the_renderers_never_read_a_clock(self):
        """Structural, because the symptom is invisible in one render.

        A renderer that stamped "now" into a document would still be
        self-consistent within a single render and would only break the
        checksum a day later. Reading the module's own source is blunt and
        catches it at the point it is introduced.
        """
        source = Path(renderers.__file__).read_text(encoding="utf-8")
        for forbidden in ("datetime.now", "utc_now(", "time.time"):
            assert forbidden not in source, forbidden

    def test_the_sample_preview_is_stable(self):
        """Two previews of one template must agree, or an author doubts the template."""
        body = default_body(FilingType.STR, ExportFormat.PDF)
        settings = Settings(_env_file=None)  # type: ignore[call-arg]
        facts = sample_context(settings)
        assert render(body, ExportFormat.PDF, facts).content == (
            render(body, ExportFormat.PDF, facts).content
        )

    def test_microseconds_are_dropped(self):
        """Sub-second precision differs between renders of the same row.

        No regulator's schema carries it, and keeping it would make the
        byte-identical guarantee depend on how a driver rounded.
        """
        rendered = apply_transform(AT, FieldTransform.DATETIME)
        assert rendered == "2026-06-01T10:30:45Z"


# ══════════════════════════════════════════════════════════════════════
#  XML
# ══════════════════════════════════════════════════════════════════════


class TestXml:
    def test_the_document_parses(self):
        body = default_body(FilingType.STR, ExportFormat.XML)
        document = render(body, ExportFormat.XML, context()).content
        root = ElementTree.fromstring(document)  # noqa: S314 — our own output
        assert root.tag == "report"
        assert root.find("report_header/rentity_id").text == "DCB"

    def test_one_record_element_per_transaction(self):
        body = default_body(FilingType.STR, ExportFormat.XML)
        facts = context(transactions=(_transaction(1), _transaction(2), _transaction(3)))
        root = ElementTree.fromstring(render(body, ExportFormat.XML, facts).content)  # noqa: S314
        assert len(root.findall("transaction")) == 3

    def test_element_order_follows_the_template(self):
        """Element order is the template's order. Some schemas are sequences."""
        body = TemplateBody(
            header=(
                field("second", "filing.type"),
                field("first", "filing.ref"),
            )
        )
        root = ElementTree.fromstring(render(body, ExportFormat.XML, context()).content)  # noqa: S314
        header = root.find("report_header")
        assert [child.tag for child in header] == ["second", "first"]

    def test_text_is_escaped(self):
        """A counterparty called ``A & B <Ltd>`` must not break the document."""
        facts = context(transactions=(_transaction(1, counterparty_name="A & B <Ltd>"),))
        body = TemplateBody(rows=(field("cp", "txn.counterparty_name"),))
        document = render(body, ExportFormat.XML, facts).content
        assert b"&amp;" in document and b"&lt;Ltd&gt;" in document
        root = ElementTree.fromstring(document)  # noqa: S314
        assert root.find("transaction/cp").text == "A & B <Ltd>"

    def test_bengali_survives_intact(self):
        """UTF-8 all the way through: the Bengali summary is filed as filed."""
        body = TemplateBody(header=(field("summary_bn", "narrative.summary_bn"),))
        root = ElementTree.fromstring(render(body, ExportFormat.XML, context()).content)  # noqa: S314
        assert root.find("report_header/summary_bn").text == "গঠনমূলক ধাঁচ শনাক্ত হয়েছে।"

    def test_money_is_an_exact_decimal_string(self):
        body = TemplateBody(rows=(field("amount_local", "txn.amount"),))
        root = ElementTree.fromstring(render(body, ExportFormat.XML, context()).content)  # noqa: S314
        assert root.find("transaction/amount_local").text == "950000.00"

    def test_a_namespace_is_emitted_when_configured(self):
        body = TemplateBody(
            header=(field("ref", "filing.ref"),),
            options=TemplateOptions(xml_namespace="http://www.unodc.org/goaml"),
        )
        document = render(body, ExportFormat.XML, context()).content
        assert b'xmlns="http://www.unodc.org/goaml"' in document


# ══════════════════════════════════════════════════════════════════════
#  CSV
# ══════════════════════════════════════════════════════════════════════


class TestCsv:
    def _rows(self, content: bytes, delimiter: str = ",") -> list[list[str]]:
        text = content.decode("utf-8-sig")
        return list(csv.reader(io.StringIO(text), delimiter=delimiter))

    def test_header_columns_repeat_on_every_transaction_row(self):
        """One rectangle, because the reader is a spreadsheet.

        A file that needs a header block joined to a detail block by line
        position mis-joins the first time somebody sorts it.
        """
        body = TemplateBody(
            header=(field("filing_ref", "filing.ref"),),
            rows=(field("txn_id", "txn.id"),),
        )
        facts = context(transactions=(_transaction(1), _transaction(2)))
        rows = self._rows(render(body, ExportFormat.CSV, facts).content)
        assert rows[0] == ["filing_ref", "txn_id"]
        assert rows[1] == ["STR-2026-000012", "TXN-00001"]
        assert rows[2] == ["STR-2026-000012", "TXN-00002"]

    def test_a_filing_with_no_transactions_still_produces_a_row(self):
        """A filing that vanishes from a reconciliation is worse than a sparse one."""
        body = TemplateBody(
            header=(field("filing_ref", "filing.ref"),),
            rows=(field("txn_id", "txn.id"),),
        )
        rows = self._rows(render(body, ExportFormat.CSV, context(transactions=())).content)
        assert len(rows) == 2
        assert rows[1] == ["STR-2026-000012", ""]

    def test_a_delimiter_inside_a_value_is_quoted(self):
        facts = context(transactions=(_transaction(1, narration="Deposit, cash, counter 3"),))
        body = TemplateBody(rows=(field("narration", "txn.narration"),))
        rows = self._rows(render(body, ExportFormat.CSV, facts).content)
        assert rows[1] == ["Deposit, cash, counter 3"]

    def test_a_semicolon_delimiter_is_honoured(self):
        body = TemplateBody(
            header=(field("ref", "filing.ref"), field("type", "filing.type")),
            options=TemplateOptions(csv_delimiter=";"),
        )
        rows = self._rows(render(body, ExportFormat.CSV, context()).content, delimiter=";")
        assert rows[1] == ["STR-2026-000012", "str"]

    def test_the_file_starts_with_a_utf8_bom(self):
        """Without it Excel on Windows renders a Bengali name as mojibake."""
        body = TemplateBody(header=(field("ref", "filing.ref"),))
        assert render(body, ExportFormat.CSV, context()).content.startswith(b"\xef\xbb\xbf")

    def test_the_header_row_can_be_suppressed(self):
        body = TemplateBody(
            header=(field("ref", "filing.ref"),),
            options=TemplateOptions(csv_include_header=False),
        )
        rows = self._rows(render(body, ExportFormat.CSV, context()).content)
        assert rows[0] == ["STR-2026-000012"]


# ══════════════════════════════════════════════════════════════════════
#  PDF
# ══════════════════════════════════════════════════════════════════════


class TestPdf:
    def test_it_is_a_pdf(self):
        body = default_body(FilingType.STR, ExportFormat.PDF)
        content = render(body, ExportFormat.PDF, context()).content
        assert content.startswith(b"%PDF-")
        assert content.rstrip().endswith(b"%%EOF")

    def test_bengali_is_substituted_and_the_field_is_reported(self):
        """Not silently blank. The whole reason this accounting exists.

        A regulator reading a document with a gap where a name should be
        has no way to know a gap is what happened.
        """
        narrative = NarrativeFacts(
            text="Narrative.",
            summary_en="",
            summary_bn="",
            typology="structuring",
            model_used="m",
            status="generated",
            recommended_actions=(),
        )
        customer = CustomerFacts(
            customer_id="CUS-1",
            full_name="মোহাম্মদ খালেদ হোসেন",
            national_id=None,
            date_of_birth=None,
            occupation="Trader",
            declared_monthly_income=None,
            kyc_risk_rating="high",
            is_pep=False,
            country="BD",
            branch_code="0004",
            account_opened_at=AT,
        )
        body = TemplateBody(header=(field("Customer", "customer.full_name"),))
        document = render(body, ExportFormat.PDF, context(customer=customer, narrative=narrative))
        assert document.substitutions == ("Customer",)

    def test_latin_text_needs_no_substitution(self):
        body = default_body(FilingType.STR, ExportFormat.PDF)
        assert render(body, ExportFormat.PDF, context()).substitutions == ()

    def test_many_transactions_paginate_rather_than_overflow(self):
        """Forty rows do not fit on one page, and must not be written off it."""
        facts = context(transactions=tuple(_transaction(index) for index in range(1, 41)))
        body = default_body(FilingType.STR, ExportFormat.PDF)
        content = render(body, ExportFormat.PDF, facts).content
        assert content.count(b"/Type /Page\n") >= 2 or content.count(b"/Type /Page") >= 2


# ══════════════════════════════════════════════════════════════════════
#  Refusal
# ══════════════════════════════════════════════════════════════════════


class TestRequiredFields:
    def test_a_missing_required_field_refuses_the_whole_document(self):
        customer = CustomerFacts(
            customer_id="CUS-1",
            full_name="Rahim Uddin",
            national_id=None,  # the gap under test
            date_of_birth=None,
            occupation="",
            declared_monthly_income=None,
            kyc_risk_rating="low",
            is_pep=False,
            country="BD",
            branch_code="0001",
            account_opened_at=AT,
        )
        body = TemplateBody(
            header=(field("client_id_number", "customer.national_id", required=True),)
        )
        with pytest.raises(FilingRenderError) as error:
            render(body, ExportFormat.XML, context(customer=customer))
        assert "client_id_number" in str(error.value)
        assert "customer.national_id" in str(error.value)

    def test_an_optional_missing_field_renders_empty(self):
        customer = CustomerFacts(
            customer_id="CUS-1",
            full_name="Rahim Uddin",
            national_id=None,
            date_of_birth=None,
            occupation="",
            declared_monthly_income=None,
            kyc_risk_rating="low",
            is_pep=False,
            country="BD",
            branch_code="0001",
            account_opened_at=AT,
        )
        body = TemplateBody(header=(field("client_id_number", "customer.national_id"),))
        root = ElementTree.fromstring(  # noqa: S314
            render(body, ExportFormat.XML, context(customer=customer)).content
        )
        assert root.find("report_header/client_id_number").text is None

    def test_a_required_transaction_field_names_the_transaction(self):
        """Which row is missing it, not just which column."""
        facts = context(transactions=(_transaction(7, counterparty_name=""),))
        body = TemplateBody(rows=(field("cp", "txn.counterparty_name", required=True),))
        with pytest.raises(FilingRenderError) as error:
            render(body, ExportFormat.CSV, facts)
        assert "TXN-00007" in str(error.value)

    def test_no_customer_record_is_not_a_blank_customer_record(self):
        """``None`` for the whole record renders empty, and says why.

        An alert on an account with no KYC record is a real state, and a
        filing has to be able to report it rather than refusing to exist.
        """
        body = TemplateBody(header=(field("client_name", "customer.full_name"),))
        document = render(body, ExportFormat.XML, context(customer=None)).content
        root = ElementTree.fromstring(document)  # noqa: S314
        assert root.find("report_header/client_name").text is None


class TestDerivedValues:
    def test_the_total_is_the_exact_sum_of_the_rows(self):
        facts = context(
            transactions=(
                _transaction(1, amount=Decimal("920000.00")),
                _transaction(2, amount=Decimal("935000.50")),
                _transaction(3, amount=Decimal("950000.25")),
            )
        )
        body = TemplateBody(header=(field("total", "alert.total_amount"),))
        root = ElementTree.fromstring(render(body, ExportFormat.XML, facts).content)  # noqa: S314
        assert root.find("report_header/total").text == "2805000.75"

    def test_direction_is_derived_from_the_transaction_type(self):
        facts = context(transactions=(_transaction(1, is_debit=True),))
        body = TemplateBody(rows=(field("direction", "txn.direction"),))
        root = ElementTree.fromstring(render(body, ExportFormat.XML, facts).content)  # noqa: S314
        assert root.find("transaction/direction").text == "debit"

    def test_booleans_read_as_words(self):
        body = TemplateBody(header=(field("is_pep", "customer.is_pep"),))
        root = ElementTree.fromstring(render(body, ExportFormat.XML, context()).content)  # noqa: S314
        assert root.find("report_header/is_pep").text == "false"

    def test_grouped_money_formats_for_a_human_reader(self):
        assert apply_transform(Decimal("2805000.75"), FieldTransform.MONEY_GROUPED) == (
            "2,805,000.75"
        )

    def test_one_line_collapses_a_multi_line_narrative(self):
        assert apply_transform("a\n\nb  c", FieldTransform.ONE_LINE) == "a b c"

    def test_truncation_marks_what_it_cut(self):
        long_text = "x" * 400
        shortened = apply_transform(long_text, FieldTransform.TRUNCATE_200)
        assert len(shortened) == 200
        assert shortened.endswith("…")
