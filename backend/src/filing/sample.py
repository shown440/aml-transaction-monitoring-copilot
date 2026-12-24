"""A fixed, fictional filing, for previewing a template.

An administrator editing a template needs to see what it produces before
a second person puts it in force. Previewing against a real filing is
offered too — it is the more useful of the two once filings exist — but a
fresh deployment has none, and the first template edit must not require
somebody to raise an alert first.

Everything here is invented and says so. Names are fictional, the account
and customer ids carry a ``SAMPLE`` prefix, and the narrative states in
its own text that it is a sample, so a preview that escapes into an email
cannot be mistaken for a filing. The values are constant rather than
generated: a preview that changed between two renders would make a
template author doubt the template rather than the preview.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from functools import cache

from src.config import Settings
from src.filing.fields import (
    AlertFacts,
    CustomerFacts,
    FilingContext,
    FilingFacts,
    InstitutionFacts,
    NarrativeFacts,
    RuleHitFacts,
    TransactionFacts,
)

__all__ = ["SAMPLE_PREFIX", "sample_context"]

#: Every identifier in the sample carries this, so a rendered preview is
#: recognisable as one at a glance and greppable in a log.
SAMPLE_PREFIX = "SAMPLE"

_AT = datetime(2026, 6, 1, 9, 15, tzinfo=UTC)


def institution_facts(settings: Settings) -> InstitutionFacts:
    """The reporting entity, read from configuration.

    Shared with the real export path: the institution is configuration in
    both, and a preview that showed a different entity name from the one
    a filing would carry is a preview of nothing.
    """
    return InstitutionFacts(
        name=settings.org_name,
        short_name=settings.org_short_name,
        branch_code=settings.org_branch_default,
        jurisdiction=settings.jurisdiction,
        regulator=settings.regulator_name,
        regulator_long_name=settings.regulator_long_name,
        currency_code=settings.currency_code,
        contact_email=settings.support_email,
    )


@cache
def _transactions(currency: str) -> tuple[TransactionFacts, ...]:
    """Three deposits just under a reporting threshold — a structuring shape.

    Chosen so the preview exercises what a template actually has to
    handle: several rows, an amount with decimal places, a counterparty
    name, and a narration long enough to need clipping in a PDF column.
    """
    return tuple(
        TransactionFacts(
            txn_id=f"{SAMPLE_PREFIX}-TXN-{index:03d}",
            occurred_at=datetime(2026, 5, 28 + index, 10 + index, 5, tzinfo=UTC),
            amount=Decimal("920000.00") + Decimal(index) * Decimal("15000.00"),
            currency=currency,
            txn_type="cash_deposit",
            channel="branch",
            counterparty_name="Padma Traders (sample counterparty)",
            counterparty_country="BD",
            branch_code="0004",
            narration="Cash deposit against invoice settlement, sample record for template preview",
            is_debit=False,
        )
        for index in (1, 2, 3)
    )


def sample_context(settings: Settings) -> FilingContext:
    """The preview filing. Constant for a given configuration."""
    return FilingContext(
        institution=institution_facts(settings),
        filing=FilingFacts(
            filing_ref=f"{SAMPLE_PREFIX}-STR-2026-000001",
            filing_type="str",
            status="approved",
            drafted_at=_AT,
            drafted_by_name="A. Analyst (sample)",
            approved_at=_AT,
            approved_by_name="C. Officer (sample)",
            submitted_at=None,
            regulator_ack_ref=None,
            evidence_hash="0" * 64,
        ),
        alert=AlertFacts(
            alert_id=f"{SAMPLE_PREFIX}ALT000001",
            account_no=f"{SAMPLE_PREFIX}-ACC-000001",
            customer_id=f"{SAMPLE_PREFIX}-CUS-000001",
            as_of=_AT,
            total_score=70,
            risk_level="high",
            rule_ids=("R001", "R002"),
            requires_ctr=True,
            requires_str=True,
            evidence_hash="0" * 64,
            created_at=_AT,
        ),
        customer=CustomerFacts(
            customer_id=f"{SAMPLE_PREFIX}-CUS-000001",
            full_name="Nasrin Akter (sample customer)",
            national_id="SYN1234567890",
            date_of_birth="1984-03-17",
            occupation="Wholesale trader",
            declared_monthly_income=Decimal("120000.00"),
            kyc_risk_rating="medium",
            is_pep=False,
            country="BD",
            branch_code="0004",
            account_opened_at=datetime(2021, 2, 9, tzinfo=UTC),
        ),
        narrative=NarrativeFacts(
            text=(
                "SAMPLE NARRATIVE — not a real filing. Three cash deposits totalling "
                "2,805,000.00 were made across consecutive days, each individually below "
                "the reporting threshold and together above it. The pattern is consistent "
                "with structuring as described by rule R002."
            ),
            summary_en="Sample summary: three sub-threshold cash deposits across three days.",
            summary_bn="নমুনা সারসংক্ষেপ: পরপর তিন দিনে সীমার নিচে তিনটি নগদ জমা।",
            typology="structuring",
            model_used="sample",
            status="generated",
            recommended_actions=(
                "Interview the customer about the source of funds",
                "Review the preceding six months of activity",
            ),
        ),
        rule_hits=(
            RuleHitFacts(
                rule_id="R001",
                rule_name="CTR Threshold Breach",
                severity="medium",
                score=25,
                typology="threshold_breach",
                regulation_ref="BFIU Circular — CTR",
            ),
            RuleHitFacts(
                rule_id="R002",
                rule_name="Structuring",
                severity="high",
                score=45,
                typology="structuring",
                regulation_ref="BFIU Circular — structuring",
            ),
        ),
        transactions=_transactions(settings.currency_code),
    )
