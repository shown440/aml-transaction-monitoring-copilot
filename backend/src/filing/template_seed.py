"""The templates the system ships with.

Six: CTR and STR, each in XML, CSV and PDF. They exist so a fresh
deployment can export a filing on day one rather than requiring somebody
to author six templates from an empty screen before the feature does
anything.

The XML shape follows goAML
---------------------------
goAML is the UNODC reporting package that BFIU and most financial
intelligence units run, and its element names are the ones used here:
``rentity_id``, ``submission_code``, ``report_code``, ``transactionnumber``,
``date_transaction``, ``amount_local``. The structure is deliberately
goAML-*shaped* rather than goAML-*certified*: no XSD ships with this
repository, nothing here has been validated against a regulator's
schema, and the guide says so in the same breath as it says the format
is XML. A template an administrator can edit is exactly how the gap
between "shaped like" and "accepted by" gets closed, in the one place a
second person has to approve.

Why the defaults are authored by nobody
---------------------------------------
A seeded version carries no author and no approver: the institution's
own staff did not write it, and recording a user id would make the audit
trail claim they did. The maker-checker path applies from the first
human edit onwards, which is the point at which there is an actual maker
to name.
"""

from __future__ import annotations

from typing import Any

from src.alerts.constants import FilingType
from src.filing.constants import ExportFormat, FieldTransform
from src.filing.template import TemplateBody, TemplateField, TemplateOptions

__all__ = ["DEFAULT_TEMPLATES", "SeedTemplate", "default_body"]


def _field(
    key: str,
    source: str,
    *,
    label: str = "",
    transform: FieldTransform = FieldTransform.NONE,
    literal: str = "",
    required: bool = False,
) -> TemplateField:
    return TemplateField(
        key=key,
        label=label,
        source=source,
        literal=literal,
        transform=transform,
        required=required,
    )


# ── goAML-shaped XML ──────────────────────────────────────────────────
#
# Required flags mirror what a goAML intake rejects on rather than what
# would be nice to have: the reporting entity, the report code, the
# submission date, the subject's account, and each transaction's number,
# date and amount. Marking an optional element required would turn a
# missing nicety into a failed filing, which is the failure mode that
# makes people disable controls.

_XML_HEADER = (
    _field("rentity_id", "institution.short_name", label="Reporting entity", required=True),
    _field("rentity_branch", "institution.branch_code", label="Reporting branch"),
    _field("submission_code", "literal", literal="E", label="Submission code", required=True),
    _field(
        "report_code",
        "filing.type",
        label="Report code",
        transform=FieldTransform.UPPER,
        required=True,
    ),
    _field("entity_reference", "filing.ref", label="Entity reference", required=True),
    _field(
        "submission_date",
        "filing.drafted_at",
        label="Submission date",
        transform=FieldTransform.DATETIME,
        required=True,
    ),
    _field("currency_code", "institution.currency", label="Currency", required=True),
    _field(
        "reason",
        "narrative.text",
        label="Reason for reporting",
        transform=FieldTransform.ONE_LINE,
        required=True,
    ),
    _field(
        "action",
        "narrative.recommended_actions",
        label="Action taken",
        transform=FieldTransform.ONE_LINE,
    ),
    # ── The subject ──
    _field("account_number", "alert.account_no", label="Account", required=True),
    _field("client_number", "alert.customer_id", label="Client number", required=True),
    _field("client_name", "customer.full_name", label="Client name"),
    _field("client_id_number", "customer.national_id", label="Identity number"),
    _field("client_birthdate", "customer.date_of_birth", label="Date of birth"),
    _field("client_occupation", "customer.occupation", label="Occupation"),
    _field("client_country", "customer.country", label="Country"),
    _field("client_is_pep", "customer.is_pep", label="Politically exposed"),
    # ── The institution's own assessment ──
    _field("risk_score", "alert.total_score", label="Risk score"),
    _field("risk_level", "alert.risk_level", label="Risk level"),
    _field("indicators", "alert.rule_ids", label="Indicators", required=True),
    _field("regulation_refs", "alert.regulation_refs", label="Regulatory basis"),
    _field("typology", "narrative.typology", label="Typology"),
    _field("evidence_hash", "filing.evidence_hash", label="Evidence hash"),
    _field(
        "summary_bn",
        "narrative.summary_bn",
        label="Summary (Bengali)",
        transform=FieldTransform.ONE_LINE,
    ),
)

_XML_ROWS = (
    _field("transactionnumber", "txn.id", label="Transaction number", required=True),
    _field(
        "date_transaction",
        "txn.occurred_at",
        label="Transaction date",
        transform=FieldTransform.DATETIME,
        required=True,
    ),
    _field("amount_local", "txn.amount", label="Amount", required=True),
    _field("transmode_code", "txn.type", label="Transaction type", required=True),
    _field("conducted_channel", "txn.channel", label="Channel"),
    _field("funds_direction", "txn.direction", label="Direction"),
    _field("t_from_my_client", "txn.counterparty_name", label="Counterparty"),
    _field("country_code", "txn.counterparty_country", label="Counterparty country"),
    _field("branch", "txn.branch_code", label="Branch"),
    _field("comments", "txn.narration", label="Narration", transform=FieldTransform.ONE_LINE),
)

# ── Reconciliation CSV ────────────────────────────────────────────────
#
# Narrower on purpose. The reader is a compliance team counting its own
# filings against the regulator's acknowledgements, and a spreadsheet with
# twenty-four header columns repeated on every transaction row is a
# spreadsheet nobody scrolls.

_CSV_HEADER = (
    _field("filing_ref", "filing.ref", label="Filing reference", required=True),
    _field("filing_type", "filing.type", label="Type", transform=FieldTransform.UPPER),
    _field("filing_status", "filing.status", label="Status"),
    _field("drafted_at", "filing.drafted_at", label="Drafted", transform=FieldTransform.DATE),
    _field("approved_at", "filing.approved_at", label="Approved", transform=FieldTransform.DATE),
    _field("submitted_at", "filing.submitted_at", label="Submitted", transform=FieldTransform.DATE),
    _field("regulator_ack_ref", "filing.regulator_ack_ref", label="Acknowledgement"),
    _field("alert_id", "alert.id", label="Alert"),
    _field("account_no", "alert.account_no", label="Account"),
    _field("customer_id", "alert.customer_id", label="Customer"),
    _field("customer_name", "customer.full_name", label="Customer name"),
    _field("risk_score", "alert.total_score", label="Score"),
    _field("risk_level", "alert.risk_level", label="Risk"),
    _field("rules", "alert.rule_ids", label="Rules"),
    _field("typology", "narrative.typology", label="Typology"),
    _field("txn_count", "alert.txn_count", label="Transactions"),
    _field("total_amount", "alert.total_amount", label="Total amount"),
    _field("currency", "institution.currency", label="Currency"),
)

_CSV_ROWS = (
    _field("txn_id", "txn.id", label="Transaction"),
    _field("txn_time", "txn.occurred_at", label="When", transform=FieldTransform.DATETIME),
    _field("txn_amount", "txn.amount", label="Amount"),
    _field("txn_type", "txn.type", label="Type"),
    _field("txn_direction", "txn.direction", label="Direction"),
    _field("txn_channel", "txn.channel", label="Channel"),
    _field("txn_counterparty", "txn.counterparty_name", label="Counterparty"),
    _field("txn_country", "txn.counterparty_country", label="Country"),
)

# ── Case-file PDF ─────────────────────────────────────────────────────
#
# Labelled lines, then a transaction table. No Bengali summary: the core
# PDF fonts carry no Bengali glyphs, which the template validator refuses
# outright rather than letting it render blank.

_PDF_HEADER = (
    _field("Filing reference", "filing.ref", label="Filing reference", required=True),
    _field("Report type", "filing.type", label="Report type", transform=FieldTransform.UPPER),
    _field("Reporting entity", "institution.name", label="Reporting entity"),
    _field("Regulator", "institution.regulator_long_name", label="Regulator"),
    _field("Drafted", "filing.drafted_at", label="Drafted", transform=FieldTransform.DATETIME),
    _field("Drafted by", "filing.drafted_by", label="Drafted by"),
    _field("Approved", "filing.approved_at", label="Approved", transform=FieldTransform.DATETIME),
    _field("Approved by", "filing.approved_by", label="Approved by"),
    _field("Account", "alert.account_no", label="Account"),
    _field("Customer", "alert.customer_id", label="Customer"),
    _field("Customer name", "customer.full_name", label="Customer name"),
    _field("Identity number", "customer.national_id", label="Identity number"),
    _field("Occupation", "customer.occupation", label="Occupation"),
    _field("Politically exposed", "customer.is_pep", label="Politically exposed"),
    _field("Risk score", "alert.total_score", label="Risk score"),
    _field("Risk level", "alert.risk_level", label="Risk level"),
    _field("Rules fired", "alert.rule_names", label="Rules fired"),
    _field("Regulatory basis", "alert.regulation_refs", label="Regulatory basis"),
    _field("Typology", "narrative.typology", label="Typology"),
    _field("Transactions", "alert.txn_count", label="Transactions"),
    _field(
        "Total amount",
        "alert.total_amount",
        label="Total amount",
        transform=FieldTransform.MONEY_GROUPED,
    ),
    _field("Evidence hash", "filing.evidence_hash", label="Evidence hash"),
    _field("Narrative", "narrative.text", label="Narrative"),
    _field("Recommended actions", "narrative.recommended_actions", label="Recommended actions"),
)

_PDF_ROWS = (
    _field("Transaction", "txn.id", label="Transaction"),
    _field("Date", "txn.occurred_at", label="Date", transform=FieldTransform.DATETIME),
    _field("Amount", "txn.amount", label="Amount", transform=FieldTransform.MONEY_GROUPED),
    _field("Type", "txn.type", label="Type"),
    _field("Dir", "txn.direction", label="Dir"),
    _field("Counterparty", "txn.counterparty_name", label="Counterparty"),
    _field("Country", "txn.counterparty_country", label="Country"),
)


class SeedTemplate:
    """One shipped template: its identity and the body it starts with."""

    __slots__ = ("code", "description", "export_format", "filing_type", "name")

    def __init__(
        self,
        *,
        code: str,
        name: str,
        description: str,
        filing_type: FilingType,
        export_format: ExportFormat,
    ) -> None:
        self.code = code
        self.name = name
        self.description = description
        self.filing_type = filing_type
        self.export_format = export_format


def default_body(filing_type: FilingType, export_format: ExportFormat) -> TemplateBody:
    """The starting template for one (type, format) pair.

    CTR and STR share their field lists and differ in their options —
    the XML ``report_code`` resolves from ``filing.type``, so the same
    header serves both and cannot drift apart. What differs is what the
    document is *called*, which is a label rather than a mapping.
    """
    title = (
        "Cash Transaction Report"
        if filing_type is FilingType.CTR
        else ("Suspicious Transaction Report")
    )
    match export_format:
        case ExportFormat.XML:
            return TemplateBody(
                header=_XML_HEADER,
                rows=_XML_ROWS,
                options=TemplateOptions(
                    xml_root="report",
                    xml_header_element="report_header",
                    xml_record_element="transaction",
                ),
            )
        case ExportFormat.CSV:
            return TemplateBody(
                header=_CSV_HEADER,
                rows=_CSV_ROWS,
                options=TemplateOptions(csv_delimiter=",", csv_include_header=True),
            )
        case ExportFormat.PDF:
            return TemplateBody(
                header=_PDF_HEADER,
                rows=_PDF_ROWS,
                options=TemplateOptions(
                    pdf_page_size="a4",
                    pdf_title=title,
                    pdf_footer="Confidential - regulatory filing",
                ),
            )


def _seed(filing_type: FilingType, export_format: ExportFormat) -> SeedTemplate:
    kind = filing_type.value.upper()
    readable = {
        ExportFormat.XML: "goAML-shaped XML for submission",
        ExportFormat.CSV: "Flat file for reconciliation",
        ExportFormat.PDF: "Case-file document",
    }[export_format]
    return SeedTemplate(
        code=f"{kind}-{export_format.value.upper()}",
        name=f"{kind} — {readable}",
        description=(
            f"Shipped default for a {kind} rendered as {export_format.value.upper()}. "
            "Edit it from the console: every change is versioned and needs a "
            "second person to put it in force."
        ),
        filing_type=filing_type,
        export_format=export_format,
    )


#: Every template a fresh deployment starts with.
DEFAULT_TEMPLATES: tuple[SeedTemplate, ...] = tuple(
    _seed(filing_type, export_format)
    for filing_type in (FilingType.CTR, FilingType.STR)
    for export_format in (ExportFormat.XML, ExportFormat.CSV, ExportFormat.PDF)
)


def seed_payloads() -> tuple[dict[str, Any], ...]:
    """Template rows plus their first version body, for a migration.

    Returned as plain dictionaries so the migration does not import the
    ORM models. A migration that builds ORM objects breaks the day a
    column is added to those models, because the revision then describes
    a schema it did not create.
    """
    return tuple(
        {
            "code": seed.code,
            "name": seed.name,
            "description": seed.description,
            "filing_type": seed.filing_type.value,
            "export_format": seed.export_format.value,
            "body": default_body(seed.filing_type, seed.export_format).model_dump(mode="json"),
        }
        for seed in DEFAULT_TEMPLATES
    )
