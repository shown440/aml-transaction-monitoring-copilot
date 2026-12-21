"""The template validator: what an administrator is prevented from shipping.

A filing template is data somebody edits in a browser, and the document it
produces goes to a regulator. Every test here is a mistake that would
otherwise be discovered by the regulator's intake rejecting the file —
which, for an STR with a deadline, is discovered too late.

The last class checks the six shipped templates. A default that does not
validate would be a migration that installs a template nobody can
activate.
"""

from __future__ import annotations

import pytest

from src.alerts.constants import FilingType
from src.filing.constants import ExportFormat, FieldTransform
from src.filing.fields import CATALOGUE, FieldScope, catalogue_for
from src.filing.template import (
    LITERAL_SOURCE,
    TemplateBody,
    TemplateField,
    TemplateOptions,
    body_checksum,
    validate_body,
)
from src.filing.template_seed import DEFAULT_TEMPLATES, default_body


def field(key: str, source: str, **kwargs: object) -> TemplateField:
    return TemplateField(key=key, source=source, **kwargs)  # type: ignore[arg-type]


def problems_for(
    body: TemplateBody, export_format: ExportFormat = ExportFormat.XML
) -> tuple[str, ...]:
    return validate_body(body, export_format)


class TestTheFieldCatalogue:
    def test_every_source_has_a_resolver_for_its_own_scope(self):
        """A catalogue entry with no resolver is a field that renders nothing.

        Checked here rather than trusted, because the two are set by
        different helpers and a copy-paste between them would produce an
        entry that validates, stores, activates and then raises on the
        first export.
        """
        for source in CATALOGUE.values():
            if source.scope is FieldScope.REPORT:
                assert source.report_value is not None, source.key
                assert source.txn_value is None, source.key
            else:
                assert source.txn_value is not None, source.key
                assert source.report_value is None, source.key

    def test_keys_are_namespaced_by_what_they_read(self):
        """``alert.``, ``txn.`` and the rest. The editor groups on this."""
        for key in CATALOGUE:
            assert "." in key, key

    def test_both_scopes_are_populated(self):
        assert len(catalogue_for(FieldScope.REPORT)) > 20
        assert len(catalogue_for(FieldScope.TRANSACTION)) > 5


class TestScope:
    def test_a_transaction_field_in_the_header_is_refused(self):
        """ "The amount" of an alert covering nine transactions is not a number.

        Resolving it to the first row and believing it is exactly the
        quiet wrong answer this check exists to prevent.
        """
        body = TemplateBody(header=(field("amount", "txn.amount"),))
        assert any("belongs in the rows section" in problem for problem in problems_for(body))

    def test_a_report_field_in_the_rows_is_refused(self):
        body = TemplateBody(rows=(field("ref", "filing.ref"),))
        assert any("belongs in the header section" in problem for problem in problems_for(body))

    def test_a_field_in_its_own_scope_passes(self):
        body = TemplateBody(
            header=(field("ref", "filing.ref"),), rows=(field("amount", "txn.amount"),)
        )
        assert problems_for(body) == ()


class TestUnknownSources:
    def test_a_source_outside_the_catalogue_is_named(self):
        body = TemplateBody(header=(field("x", "customer.secret_score"),))
        problems = problems_for(body)
        assert len(problems) == 1
        assert "customer.secret_score" in problems[0]

    def test_a_removed_field_does_not_silently_render_blank(self):
        """The point of the previous test, stated as the failure mode.

        A template naming a field a release removed must fail validation,
        not produce an empty element that reads as "this customer has no
        name".
        """
        body = TemplateBody(header=(field("client_name", "customer.maiden_name"),))
        assert problems_for(body) != ()


class TestLiterals:
    def test_a_literal_needs_its_text(self):
        body = TemplateBody(header=(field("report_code", LITERAL_SOURCE),))
        assert any("needs its literal text" in problem for problem in problems_for(body))

    def test_a_literal_with_text_passes(self):
        body = TemplateBody(header=(field("report_code", LITERAL_SOURCE, literal="STR"),))
        assert problems_for(body) == ()

    def test_literal_text_on_a_system_field_is_refused(self):
        """One or the other. A field that has both is ambiguous.

        Which one wins is a question nobody should have to read the
        renderer to answer.
        """
        body = TemplateBody(header=(field("ref", "filing.ref", literal="hardcoded"),))
        assert any("Clear one of them" in problem for problem in problems_for(body))


class TestTransforms:
    def test_a_date_transform_on_a_name_is_refused(self):
        body = TemplateBody(
            header=(field("name", "customer.full_name", transform=FieldTransform.DATE),)
        )
        assert any("needs a timestamp" in problem for problem in problems_for(body))

    def test_grouped_money_is_refused_in_xml(self):
        """``1,000,000.00`` is a parse error to a regulator's parser."""
        body = TemplateBody(
            header=(field("total", "alert.total_amount", transform=FieldTransform.MONEY_GROUPED),)
        )
        assert any("malformed" in problem for problem in problems_for(body))

    def test_grouped_money_is_refused_in_csv(self):
        body = TemplateBody(
            header=(field("total", "alert.total_amount", transform=FieldTransform.MONEY_GROUPED),)
        )
        problems = problems_for(body, ExportFormat.CSV)
        assert any("CSV cell" in problem for problem in problems)

    def test_grouped_money_is_allowed_in_a_pdf(self):
        """The PDF's reader is a person, and a person reads the separators."""
        body = TemplateBody(
            header=(field("Total", "alert.total_amount", transform=FieldTransform.MONEY_GROUPED),)
        )
        assert problems_for(body, ExportFormat.PDF) == ()

    def test_grouped_money_on_a_non_amount_is_refused(self):
        body = TemplateBody(
            header=(field("score", "alert.total_score", transform=FieldTransform.MONEY_GROUPED),)
        )
        assert any("needs an amount" in problem for problem in problems_for(body, ExportFormat.PDF))


class TestXmlNames:
    @pytest.mark.parametrize("key", ["has space", "1starts-with-digit", "has/slash", "a:b"])
    def test_an_invalid_element_name_is_refused(self, key: str):
        body = TemplateBody(header=(field(key, "filing.ref"),))
        assert any("valid XML element name" in problem for problem in problems_for(body))

    @pytest.mark.parametrize("key", ["rentity_id", "_private", "a.b", "a-b", "T1"])
    def test_a_valid_element_name_passes(self, key: str):
        body = TemplateBody(header=(field(key, "filing.ref"),))
        assert problems_for(body) == ()

    def test_the_same_key_is_fine_in_csv(self):
        """A CSV column header has no naming rules to break."""
        body = TemplateBody(header=(field("total amount", "alert.total_amount"),))
        assert problems_for(body, ExportFormat.CSV) == ()

    def test_the_root_element_is_checked_too(self):
        body = TemplateBody(
            header=(field("ref", "filing.ref"),),
            options=TemplateOptions(xml_root="not a name"),
        )
        assert any("options.xml_root" in problem for problem in problems_for(body))


class TestDuplicatesAndLimits:
    def test_a_duplicate_key_in_one_section_is_refused(self):
        body = TemplateBody(
            header=(field("ref", "filing.ref"), field("ref", "filing.type")),
        )
        assert any("duplicate key" in problem for problem in problems_for(body))

    def test_the_same_key_in_both_sections_is_allowed(self):
        """They land in different XML elements and different CSV columns."""
        body = TemplateBody(
            header=(field("amount", "alert.total_amount"),),
            rows=(field("amount", "txn.amount"),),
        )
        assert problems_for(body) == ()

    def test_an_empty_template_is_refused(self):
        assert any("empty document" in problem for problem in problems_for(TemplateBody()))


class TestFormatOptions:
    def test_an_unsupported_csv_delimiter_is_refused(self):
        body = TemplateBody(
            header=(field("ref", "filing.ref"),),
            options=TemplateOptions(csv_delimiter="~"),
        )
        assert any("csv_delimiter" in problem for problem in problems_for(body, ExportFormat.CSV))

    def test_an_unsupported_page_size_is_refused(self):
        body = TemplateBody(
            header=(field("Ref", "filing.ref"),),
            options=TemplateOptions(pdf_page_size="a3"),
        )
        assert any("pdf_page_size" in problem for problem in problems_for(body, ExportFormat.PDF))

    def test_xml_options_are_not_checked_for_a_csv_template(self):
        """A CSV template's unused XML options must not block it.

        One body type serves three formats, so every template carries all
        the options. Validating the irrelevant ones would make a perfectly
        good CSV template unapprovable.
        """
        body = TemplateBody(
            header=(field("ref", "filing.ref"),),
            options=TemplateOptions(xml_root="not a name"),
        )
        assert problems_for(body, ExportFormat.CSV) == ()


class TestBengaliInAPdf:
    def test_the_bengali_summary_is_refused_in_a_pdf_template(self):
        """The core PDF fonts carry no Bengali glyphs: it renders blank.

        Blocked at the template rather than at render time, because a
        blank where a summary should be is the kind of defect that is only
        noticed by the person it was sent to.
        """
        body = TemplateBody(header=(field("Summary", "narrative.summary_bn"),))
        problems = problems_for(body, ExportFormat.PDF)
        assert any("Bengali" in problem for problem in problems)

    @pytest.mark.parametrize("export_format", [ExportFormat.XML, ExportFormat.CSV])
    def test_it_is_allowed_in_the_utf8_formats(self, export_format: ExportFormat):
        body = TemplateBody(header=(field("summary_bn", "narrative.summary_bn"),))
        assert problems_for(body, export_format) == ()


class TestChecksum:
    def test_the_same_body_hashes_the_same(self):
        first = TemplateBody(header=(field("ref", "filing.ref"),))
        second = TemplateBody(header=(field("ref", "filing.ref"),))
        assert body_checksum(first) == body_checksum(second)

    def test_a_reordered_field_changes_the_hash(self):
        """Order is part of the template: element order is the document."""
        first = TemplateBody(
            header=(field("a", "filing.ref"), field("b", "filing.type")),
        )
        second = TemplateBody(
            header=(field("b", "filing.type"), field("a", "filing.ref")),
        )
        assert body_checksum(first) != body_checksum(second)

    def test_a_changed_label_changes_the_hash(self):
        """A label is what a reader sees, so it is part of the document."""
        plain = TemplateBody(header=(field("ref", "filing.ref"),))
        labelled = TemplateBody(header=(field("ref", "filing.ref", label="Reference"),))
        assert body_checksum(plain) != body_checksum(labelled)


class TestTheShippedTemplates:
    def test_there_is_one_for_every_type_and_format(self):
        assert len(DEFAULT_TEMPLATES) == len(FilingType) * len(ExportFormat)
        pairs = {(seed.filing_type, seed.export_format) for seed in DEFAULT_TEMPLATES}
        assert len(pairs) == len(DEFAULT_TEMPLATES)

    def test_every_shipped_template_validates(self):
        """A default that cannot be activated is a migration that installs rubbish."""
        for seed in DEFAULT_TEMPLATES:
            body = default_body(seed.filing_type, seed.export_format)
            assert validate_body(body, seed.export_format) == (), seed.code

    def test_the_xml_default_marks_the_mandatory_elements_required(self):
        body = default_body(FilingType.STR, ExportFormat.XML)
        required = {item.key for item in body.header if item.required}
        assert {"rentity_id", "report_code", "submission_date", "account_number"} <= required

    def test_the_xml_default_has_no_grouped_money(self):
        body = default_body(FilingType.STR, ExportFormat.XML)
        for item in (*body.header, *body.rows):
            assert item.transform is not FieldTransform.MONEY_GROUPED, item.key
