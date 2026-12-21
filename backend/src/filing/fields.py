"""What a filing template is allowed to say, and how a value becomes text.

A template is data an administrator edits from a screen. That makes it
the one place where somebody outside the development team decides what
goes into a document the institution sends to its regulator, so the
question "what can a template reach?" has to have an exact answer rather
than a convention.

The answer is this module. A template field names a **source** from the
catalogue below and nothing else. There is no expression language, no
dotted traversal of live objects, no filter chain — because each of those
needs a parser, a sandbox and an injection story, and a filing template
is not worth any of the three. A catalogue entry is a key, a scope, a
type and a documented resolver function; a source outside it is a
validation error at authoring time, long before anything renders.

Scope is the second half of the guarantee
-----------------------------------------
Every source belongs to exactly one scope. ``REPORT`` sources resolve
once per filing (the institution, the alert, the customer, the
narrative). ``TRANSACTION`` sources resolve once per transaction in the
alert's scope. A template that put ``txn.amount`` in its header section
would be asking for "the amount" of an alert covering nine transactions,
and the honest answer to that is not a number — so it is refused at
authoring rather than resolved to the first row and quietly believed.

Money never becomes a float here
--------------------------------
Amounts arrive as ``Decimal`` from ``NUMERIC(20,2)`` and leave as exact
decimal strings. ``MONEY_GROUPED`` exists for a human reader of the PDF
and is refused for XML by the template validator: a regulator's parser
reads ``1,000,000.00`` as malformed, not as a million.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum, unique
from typing import Final

from src.filing.constants import FieldTransform

__all__ = [
    "CATALOGUE",
    "AlertFacts",
    "CustomerFacts",
    "FieldScope",
    "FieldSource",
    "FilingContext",
    "FilingFacts",
    "InstitutionFacts",
    "NarrativeFacts",
    "RuleHitFacts",
    "TransactionFacts",
    "ValueType",
    "apply_transform",
    "catalogue_for",
    "resolve",
]


@unique
class FieldScope(StrEnum):
    """Whether a source resolves once per filing or once per transaction."""

    REPORT = "report"
    TRANSACTION = "transaction"


@unique
class ValueType(StrEnum):
    """What kind of value a source yields.

    Carried so the template validator can refuse a transform that makes
    no sense for the value — ``DATE`` on a name, ``MONEY_GROUPED`` on an
    account number — instead of producing a field that is wrong only in
    the rendered output, where nobody reads it until a regulator does.
    """

    TEXT = "text"
    LONG_TEXT = "long_text"
    MONEY = "money"
    INTEGER = "integer"
    TIMESTAMP = "timestamp"
    BOOLEAN = "boolean"
    CODE = "code"


# ══════════════════════════════════════════════════════════════════════
#  The facts a filing is rendered from
# ══════════════════════════════════════════════════════════════════════
#
#  Frozen snapshots, assembled once by the service and handed to the
#  renderer. The renderer never touches a SQLAlchemy object: a lazy load
#  inside a template render would be an implicit query in a code path
#  whose whole purpose is to be reproducible, and an object that can
#  still change is not a snapshot.


@dataclass(frozen=True, slots=True)
class InstitutionFacts:
    """The reporting entity. Configuration, not a database row."""

    name: str
    short_name: str
    branch_code: str
    jurisdiction: str
    regulator: str
    regulator_long_name: str
    currency_code: str
    contact_email: str


@dataclass(frozen=True, slots=True)
class FilingFacts:
    """The filing row itself."""

    filing_ref: str
    filing_type: str
    status: str
    drafted_at: datetime
    drafted_by_name: str
    approved_at: datetime | None
    approved_by_name: str | None
    submitted_at: datetime | None
    regulator_ack_ref: str | None
    evidence_hash: str


@dataclass(frozen=True, slots=True)
class AlertFacts:
    """The deterministic verdict the filing reports."""

    alert_id: str
    account_no: str
    customer_id: str
    as_of: datetime
    total_score: int
    risk_level: str
    rule_ids: tuple[str, ...]
    requires_ctr: bool
    requires_str: bool
    evidence_hash: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class CustomerFacts:
    """The KYC record, where one exists.

    Every field is optional because a filing may have to be drafted on an
    account whose KYC record is incomplete — which is itself reportable
    information. A missing field renders as the empty string and, if the
    template marked it required, blocks the export with a named reason.
    """

    customer_id: str
    full_name: str
    national_id: str | None
    date_of_birth: str | None
    occupation: str
    declared_monthly_income: Decimal | None
    kyc_risk_rating: str
    is_pep: bool
    country: str
    branch_code: str
    account_opened_at: datetime | None


@dataclass(frozen=True, slots=True)
class NarrativeFacts:
    """The narrative snapshot the filing carries.

    ``text`` is the filing's own stored narrative — the copy taken when
    the filing was drafted, not a live read of ``narratives``. The other
    fields come from the narrative record for provenance, and are empty
    when the filing was drafted from a template narrative.
    """

    text: str
    summary_en: str
    summary_bn: str
    typology: str
    model_used: str
    status: str
    recommended_actions: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RuleHitFacts:
    """One rule firing, flattened for a template."""

    rule_id: str
    rule_name: str
    severity: str
    score: int
    typology: str
    regulation_ref: str


@dataclass(frozen=True, slots=True)
class TransactionFacts:
    """One transaction in the alert's scope."""

    txn_id: str
    occurred_at: datetime
    amount: Decimal
    #: Filled from configuration, not from the row: the transaction feed
    #: this system ingests is single-currency, and every FIU schema has a
    #: mandatory currency element. Carrying it per transaction keeps the
    #: template honest the day a second currency arrives.
    currency: str
    txn_type: str
    channel: str
    counterparty_name: str
    counterparty_country: str
    branch_code: str
    narration: str
    is_debit: bool


@dataclass(frozen=True, slots=True)
class FilingContext:
    """Everything a template may reach, and nothing else."""

    institution: InstitutionFacts
    filing: FilingFacts
    alert: AlertFacts
    customer: CustomerFacts | None
    narrative: NarrativeFacts
    rule_hits: tuple[RuleHitFacts, ...]
    transactions: tuple[TransactionFacts, ...]

    @property
    def total_amount(self) -> Decimal:
        """Sum of the transactions in scope, exact.

        Computed here rather than read from the alert: the alert stores a
        score, not a total, and a filing that quotes a total has to be
        able to show the rows it came from.
        """
        return sum((txn.amount for txn in self.transactions), Decimal("0.00"))


# ══════════════════════════════════════════════════════════════════════
#  The catalogue
# ══════════════════════════════════════════════════════════════════════


@dataclass(frozen=True, slots=True)
class FieldSource:
    """One thing a template may name."""

    #: The key a template stores. Stable: renaming one would silently
    #: change every template that used it, so a rename is a new key and a
    #: migration, never an edit.
    key: str
    label: str
    scope: FieldScope
    value_type: ValueType
    help_text: str
    #: Resolver. Report-scope sources take the context; transaction-scope
    #: sources take one transaction. Kept as a function rather than a
    #: dotted path so the type checker verifies every entry.
    report_value: Callable[[FilingContext], object] | None = None
    txn_value: Callable[[TransactionFacts], object] | None = None


def _customer(context: FilingContext, read: Callable[[CustomerFacts], object]) -> object:
    """Read a KYC field, or nothing when there is no KYC record.

    ``None`` rather than a placeholder string: the renderer turns it into
    the empty string, and a required field turns it into a blocked export
    with the field named. A placeholder would travel to the regulator.
    """
    customer = context.customer
    return None if customer is None else read(customer)


def _report(
    key: str,
    label: str,
    value_type: ValueType,
    help_text: str,
    read: Callable[[FilingContext], object],
) -> FieldSource:
    return FieldSource(
        key=key,
        label=label,
        scope=FieldScope.REPORT,
        value_type=value_type,
        help_text=help_text,
        report_value=read,
    )


def _txn(
    key: str,
    label: str,
    value_type: ValueType,
    help_text: str,
    read: Callable[[TransactionFacts], object],
) -> FieldSource:
    return FieldSource(
        key=key,
        label=label,
        scope=FieldScope.TRANSACTION,
        value_type=value_type,
        help_text=help_text,
        txn_value=read,
    )


_SOURCES: Final[tuple[FieldSource, ...]] = (
    # ── The reporting entity ──────────────────────────────────────────
    _report(
        "institution.name",
        "Reporting entity name",
        ValueType.TEXT,
        "The institution submitting the report, from configuration.",
        lambda c: c.institution.name,
    ),
    _report(
        "institution.short_name",
        "Reporting entity code",
        ValueType.CODE,
        "Short code a regulator's schema usually calls the entity id.",
        lambda c: c.institution.short_name,
    ),
    _report(
        "institution.branch_code",
        "Reporting branch",
        ValueType.CODE,
        "Default branch code for the institution.",
        lambda c: c.institution.branch_code,
    ),
    _report(
        "institution.jurisdiction",
        "Jurisdiction",
        ValueType.TEXT,
        "Country the report is filed in.",
        lambda c: c.institution.jurisdiction,
    ),
    _report(
        "institution.regulator",
        "Regulator",
        ValueType.CODE,
        "Short name of the receiving financial intelligence unit.",
        lambda c: c.institution.regulator,
    ),
    _report(
        "institution.regulator_long_name",
        "Regulator, full name",
        ValueType.TEXT,
        "Full name of the receiving unit, for a letterhead or a cover page.",
        lambda c: c.institution.regulator_long_name,
    ),
    _report(
        "institution.currency",
        "Reporting currency",
        ValueType.CODE,
        "ISO 4217 code every amount in the report is denominated in.",
        lambda c: c.institution.currency_code,
    ),
    _report(
        "institution.contact_email",
        "Contact address",
        ValueType.TEXT,
        "Where the regulator replies.",
        lambda c: c.institution.contact_email,
    ),
    # ── The filing ────────────────────────────────────────────────────
    _report(
        "filing.ref",
        "Filing reference",
        ValueType.CODE,
        "The institution's own reference, quoted in correspondence.",
        lambda c: c.filing.filing_ref,
    ),
    _report(
        "filing.type",
        "Filing type",
        ValueType.CODE,
        "ctr or str. Separate obligations, never interchangeable.",
        lambda c: c.filing.filing_type,
    ),
    _report(
        "filing.status",
        "Filing status",
        ValueType.CODE,
        "Where the filing sits in its approval lifecycle.",
        lambda c: c.filing.status,
    ),
    _report(
        "filing.drafted_at",
        "Drafted at",
        ValueType.TIMESTAMP,
        "When the maker drafted the filing.",
        lambda c: c.filing.drafted_at,
    ),
    _report(
        "filing.drafted_by",
        "Drafted by",
        ValueType.TEXT,
        "Name of the person who drafted it.",
        lambda c: c.filing.drafted_by_name,
    ),
    _report(
        "filing.approved_at",
        "Approved at",
        ValueType.TIMESTAMP,
        "When the checker approved it. Empty until then.",
        lambda c: c.filing.approved_at,
    ),
    _report(
        "filing.approved_by",
        "Approved by",
        ValueType.TEXT,
        "Name of the approver — never the same person as the maker.",
        lambda c: c.filing.approved_by_name,
    ),
    _report(
        "filing.submitted_at",
        "Submitted at",
        ValueType.TIMESTAMP,
        "When the filing was transmitted. Empty until then.",
        lambda c: c.filing.submitted_at,
    ),
    _report(
        "filing.regulator_ack_ref",
        "Regulator acknowledgement",
        ValueType.CODE,
        "Reference the regulator returned on receipt, once it exists.",
        lambda c: c.filing.regulator_ack_ref,
    ),
    _report(
        "filing.evidence_hash",
        "Evidence hash",
        ValueType.CODE,
        "SHA-256 over the canonical evidence the filing was based on.",
        lambda c: c.filing.evidence_hash,
    ),
    # ── The alert ─────────────────────────────────────────────────────
    _report(
        "alert.id",
        "Alert id",
        ValueType.CODE,
        "Derived from the evidence hash, so it is reproducible.",
        lambda c: c.alert.alert_id,
    ),
    _report(
        "alert.account_no",
        "Account number",
        ValueType.CODE,
        "The account the alert was raised on.",
        lambda c: c.alert.account_no,
    ),
    _report(
        "alert.customer_id",
        "Customer id",
        ValueType.CODE,
        "The customer the account belongs to.",
        lambda c: c.alert.customer_id,
    ),
    _report(
        "alert.as_of",
        "Screening reference time",
        ValueType.TIMESTAMP,
        "The as_of the engine screened at — not the time it ran.",
        lambda c: c.alert.as_of,
    ),
    _report(
        "alert.created_at",
        "Alert raised at",
        ValueType.TIMESTAMP,
        "When the alert was first persisted.",
        lambda c: c.alert.created_at,
    ),
    _report(
        "alert.total_score",
        "Risk score",
        ValueType.INTEGER,
        "Sum of the contributing rules, capped.",
        lambda c: c.alert.total_score,
    ),
    _report(
        "alert.risk_level",
        "Risk level",
        ValueType.CODE,
        "low, medium, high or critical, derived from the score.",
        lambda c: c.alert.risk_level,
    ),
    _report(
        "alert.rule_ids",
        "Rules fired",
        ValueType.TEXT,
        "Comma-separated rule ids behind the alert.",
        lambda c: ", ".join(c.alert.rule_ids),
    ),
    _report(
        "alert.rule_names",
        "Rules fired, by name",
        ValueType.TEXT,
        "The same rules, written out for a human reader.",
        lambda c: ", ".join(hit.rule_name for hit in c.rule_hits),
    ),
    _report(
        "alert.regulation_refs",
        "Regulatory references",
        ValueType.LONG_TEXT,
        "The regulation each contributing rule cites.",
        lambda c: "; ".join(dict.fromkeys(hit.regulation_ref for hit in c.rule_hits)),
    ),
    _report(
        "alert.requires_ctr",
        "CTR required",
        ValueType.BOOLEAN,
        "Mechanical threshold fact, independent of suspicion.",
        lambda c: c.alert.requires_ctr,
    ),
    _report(
        "alert.requires_str",
        "STR required",
        ValueType.BOOLEAN,
        "Suspicion judgement, independent of the threshold.",
        lambda c: c.alert.requires_str,
    ),
    _report(
        "alert.evidence_hash",
        "Alert evidence hash",
        ValueType.CODE,
        "The alert's own evidence hash, for replay.",
        lambda c: c.alert.evidence_hash,
    ),
    _report(
        "alert.txn_count",
        "Transactions in scope",
        ValueType.INTEGER,
        "How many transactions the alert covers.",
        lambda c: len(c.transactions),
    ),
    _report(
        "alert.total_amount",
        "Total amount in scope",
        ValueType.MONEY,
        "Exact sum of the transactions in scope.",
        lambda c: c.total_amount,
    ),
    # ── The customer ──────────────────────────────────────────────────
    _report(
        "customer.full_name",
        "Customer name",
        ValueType.TEXT,
        "As recorded in KYC. Empty when no KYC record exists.",
        lambda c: _customer(c, lambda k: k.full_name),
    ),
    _report(
        "customer.national_id",
        "National identity number",
        ValueType.CODE,
        "NID as recorded. Empty when absent — never invented.",
        lambda c: _customer(c, lambda k: k.national_id),
    ),
    _report(
        "customer.date_of_birth",
        "Date of birth",
        ValueType.TEXT,
        "ISO date as recorded in KYC.",
        lambda c: _customer(c, lambda k: k.date_of_birth),
    ),
    _report(
        "customer.occupation",
        "Occupation",
        ValueType.TEXT,
        "Declared occupation.",
        lambda c: _customer(c, lambda k: k.occupation),
    ),
    _report(
        "customer.declared_monthly_income",
        "Declared monthly income",
        ValueType.MONEY,
        "As declared at onboarding. Empty when not collected.",
        lambda c: _customer(c, lambda k: k.declared_monthly_income),
    ),
    _report(
        "customer.kyc_risk_rating",
        "KYC risk rating",
        ValueType.CODE,
        "The rating held on the customer, not the alert's score.",
        lambda c: _customer(c, lambda k: k.kyc_risk_rating),
    ),
    _report(
        "customer.is_pep",
        "Politically exposed",
        ValueType.BOOLEAN,
        "Whether KYC marks the customer as a PEP.",
        lambda c: _customer(c, lambda k: k.is_pep),
    ),
    _report(
        "customer.country",
        "Customer country",
        ValueType.CODE,
        "ISO 3166-1 alpha-2 country of residence.",
        lambda c: _customer(c, lambda k: k.country),
    ),
    _report(
        "customer.branch_code",
        "Customer branch",
        ValueType.CODE,
        "Branch holding the relationship.",
        lambda c: _customer(c, lambda k: k.branch_code),
    ),
    _report(
        "customer.account_opened_at",
        "Relationship opened",
        ValueType.TIMESTAMP,
        "When the account was opened.",
        lambda c: _customer(c, lambda k: k.account_opened_at),
    ),
    # ── The narrative ─────────────────────────────────────────────────
    _report(
        "narrative.text",
        "Filing narrative",
        ValueType.LONG_TEXT,
        "The narrative stored on the filing — the text as drafted, not a "
        "live read of the narrative table.",
        lambda c: c.narrative.text,
    ),
    _report(
        "narrative.summary_en",
        "Summary, English",
        ValueType.LONG_TEXT,
        "Short English summary from the narrative record.",
        lambda c: c.narrative.summary_en,
    ),
    _report(
        "narrative.summary_bn",
        "Summary, Bengali",
        ValueType.LONG_TEXT,
        "Bengali summary. Carried by XML and CSV; the PDF font has no "
        "Bengali glyphs, so a PDF template including it is refused.",
        lambda c: c.narrative.summary_bn,
    ),
    _report(
        "narrative.typology",
        "Typology",
        ValueType.CODE,
        "The typology label, decided by rule precedence and not by the model.",
        lambda c: c.narrative.typology,
    ),
    _report(
        "narrative.model_used",
        "Drafting model",
        ValueType.TEXT,
        "Which model drafted the narrative, or the template fallback.",
        lambda c: c.narrative.model_used,
    ),
    _report(
        "narrative.status",
        "Narrative status",
        ValueType.CODE,
        "generated, fallback, guardrail_rejected or failed.",
        lambda c: c.narrative.status,
    ),
    _report(
        "narrative.recommended_actions",
        "Recommended actions",
        ValueType.LONG_TEXT,
        "The drafted next actions, one per line.",
        lambda c: "\n".join(c.narrative.recommended_actions),
    ),
    # ── Per transaction ───────────────────────────────────────────────
    _txn(
        "txn.id",
        "Transaction id",
        ValueType.CODE,
        "The institution's transaction reference.",
        lambda t: t.txn_id,
    ),
    _txn(
        "txn.occurred_at",
        "Transaction time",
        ValueType.TIMESTAMP,
        "When the transaction was booked, UTC.",
        lambda t: t.occurred_at,
    ),
    _txn(
        "txn.amount",
        "Amount",
        ValueType.MONEY,
        "Exact amount. Never rounded, never a float.",
        lambda t: t.amount,
    ),
    _txn(
        "txn.currency",
        "Currency",
        ValueType.CODE,
        "ISO 4217 code of the amount.",
        lambda t: t.currency,
    ),
    _txn(
        "txn.type",
        "Transaction type",
        ValueType.CODE,
        "cash_deposit, wire_in, transfer and the rest.",
        lambda t: t.txn_type,
    ),
    _txn(
        "txn.channel",
        "Channel",
        ValueType.CODE,
        "branch, atm, online, agent.",
        lambda t: t.channel,
    ),
    _txn(
        "txn.direction",
        "Direction",
        ValueType.CODE,
        "debit or credit, derived from the transaction type.",
        lambda t: "debit" if t.is_debit else "credit",
    ),
    _txn(
        "txn.counterparty_name",
        "Counterparty name",
        ValueType.TEXT,
        "As it reached the institution. Empty when the feed carried none.",
        lambda t: t.counterparty_name,
    ),
    _txn(
        "txn.counterparty_country",
        "Counterparty country",
        ValueType.CODE,
        "ISO 3166-1 alpha-2 country on the other side.",
        lambda t: t.counterparty_country,
    ),
    _txn(
        "txn.branch_code",
        "Transaction branch",
        ValueType.CODE,
        "Branch the transaction was booked at.",
        lambda t: t.branch_code,
    ),
    _txn(
        "txn.narration",
        "Narration",
        ValueType.LONG_TEXT,
        "Free text from the payment instruction.",
        lambda t: t.narration,
    ),
)

#: Every source, by key. The lookup the validator and renderer both use.
CATALOGUE: Final[dict[str, FieldSource]] = {source.key: source for source in _SOURCES}


def catalogue_for(scope: FieldScope) -> tuple[FieldSource, ...]:
    """Sources a section of that scope may use, in catalogue order."""
    return tuple(source for source in _SOURCES if source.scope is scope)


# ══════════════════════════════════════════════════════════════════════
#  Resolution and presentation
# ══════════════════════════════════════════════════════════════════════

_TRUNCATE_AT: Final = 200


def resolve(
    source_key: str,
    context: FilingContext,
    transaction: TransactionFacts | None = None,
) -> object:
    """The raw value a source yields, before any transform.

    Raises ``KeyError`` for an unknown key rather than returning a blank:
    an unknown source means a template that validation did not see, and a
    blank field in a regulatory document is indistinguishable from a field
    that was legitimately empty.
    """
    source = CATALOGUE[source_key]
    if source.scope is FieldScope.TRANSACTION:
        if transaction is None or source.txn_value is None:
            msg = f"{source_key} is a transaction field and needs a transaction"
            raise ValueError(msg)
        return source.txn_value(transaction)
    if source.report_value is None:  # pragma: no cover — construction guarantees it
        msg = f"{source_key} has no resolver"
        raise ValueError(msg)
    return source.report_value(context)


def apply_transform(value: object, transform: FieldTransform) -> str:
    """Turn a resolved value into the text that goes in the document.

    ``None`` becomes the empty string for every transform. The decision
    about whether an empty value is acceptable belongs to the template's
    ``required`` flag, which is checked before rendering and names the
    field; deciding it here would mean every renderer re-deciding it.
    """
    if value is None:
        return ""

    if isinstance(value, bool):
        # Before the int branch: bool is an int in Python, and "True"
        # reads better than "1" in every one of these documents.
        text = "true" if value else "false"
    elif isinstance(value, Decimal):
        text = f"{value:,.2f}" if transform is FieldTransform.MONEY_GROUPED else str(value)
    elif isinstance(value, datetime):
        text = _format_timestamp(value, transform)
    else:
        text = str(value)

    match transform:
        case FieldTransform.UPPER:
            return text.upper()
        case FieldTransform.TRUNCATE_200:
            return text if len(text) <= _TRUNCATE_AT else text[: _TRUNCATE_AT - 1] + "…"
        case FieldTransform.ONE_LINE:
            return " ".join(text.split())
        case _:
            return text


def _format_timestamp(value: datetime, transform: FieldTransform) -> str:
    """Timestamps in UTC, to the second.

    Sub-second precision is dropped deliberately: no regulator's schema
    carries it, and a microsecond that differs between two renders of the
    same filing would break the byte-identical guarantee the export
    checksum rests on.
    """
    if transform is FieldTransform.DATE:
        return value.date().isoformat()
    return value.replace(microsecond=0).isoformat().replace("+00:00", "Z")
