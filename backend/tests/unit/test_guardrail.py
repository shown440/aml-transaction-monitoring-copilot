"""Narrative guardrail tests.

The guardrail's job: no monetary figure reaches a filing unless the rule
evidence contains it, or it is derivable from it.

Both directions are tested, and the second matters as much as the first.
A guardrail that rejects correct drafts gets switched off, and a switched-
off control is worse than none — so the tolerances have tests too.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from src.constants import RiskLevel, Typology
from src.guardrails.service import (
    check_narrative,
    collect_evidence_figures,
    extract_figures,
)
from src.screening.schemas import RuleHit


def hit(evidence: dict) -> RuleHit:
    return RuleHit(
        rule_id="R002",
        rule_name="Structuring / Smurfing Pattern",
        severity=RiskLevel.HIGH,
        score=45,
        typology=Typology.STRUCTURING,
        evidence=evidence,
        regulation_ref="BFIU — STR, structuring",
    )


STRUCTURING_EVIDENCE = {
    "txn_count": 4,
    "aggregate_amount": "3800000.00",
    "individual_amounts": ["950000.00", "960000.00", "940000.00", "950000.00"],
    "threshold": "1000000.00",
    "distinct_branches": 3,
    "window_hours": 48,
}


class TestRejection:
    def test_rejects_an_invented_amount(self):
        """The failure mode this control exists for."""
        verdict = check_narrative(
            text="The account received a deposit of 7,500,000.00 from an unknown source.",
            hits=[hit(STRUCTURING_EVIDENCE)],
        )
        assert verdict.passed is False
        assert any("7,500,000.00" in note for note in verdict.notes)

    def test_rejects_a_plausible_but_absent_figure(self):
        """Close to the real figures but not one of them — the subtle case."""
        verdict = check_narrative(
            text="Four cash deposits totalling 3,850,000.00 were identified.",
            hits=[hit(STRUCTURING_EVIDENCE)],
        )
        assert verdict.passed is False

    def test_notes_name_the_offending_figure(self):
        """An analyst must be told what was wrong, not just that it failed."""
        verdict = check_narrative(
            text="A transfer of 4,200,000.00 was observed.",
            hits=[hit(STRUCTURING_EVIDENCE)],
        )
        assert verdict.notes
        assert "4,200,000.00" in verdict.notes[0]


class TestAcceptance:
    def test_accepts_figures_present_in_the_evidence(self):
        verdict = check_narrative(
            text=(
                "Four cash deposits totalling 3800000.00 were made, each below the "
                "1000000.00 reporting threshold, across 3 branches within 48 hours."
            ),
            hits=[hit(STRUCTURING_EVIDENCE)],
        )
        assert verdict.passed is True

    def test_accepts_comma_formatted_figures(self):
        """Prose formats numbers; the evidence does not."""
        verdict = check_narrative(
            text="Deposits totalling 38,00,000.00 were identified.",
            hits=[hit(STRUCTURING_EVIDENCE)],
        )
        assert verdict.passed is True

    def test_accepts_written_scale_amounts(self):
        """ "10 lakh" is 1,000,000 — standard in South Asian reporting."""
        verdict = check_narrative(
            text="Each deposit was just below the 10 lakh reporting threshold.",
            hits=[hit(STRUCTURING_EVIDENCE)],
        )
        assert verdict.passed is True

    def test_accepts_a_sum_the_model_was_asked_to_compute(self):
        """Aggregates are explicitly requested, so they are not inventions."""
        two_deposits = {"individual_amounts": ["950000.00", "960000.00"]}
        verdict = check_narrative(
            text="Two deposits totalling 1910000.00 were made.",
            hits=[hit(two_deposits)],
        )
        assert verdict.passed is True

    def test_counts_and_percentages_are_not_treated_as_money(self):
        """Otherwise "four deposits within 48 hours" would be rejected."""
        verdict = check_narrative(
            text=(
                "The 4 deposits occurred within 48 hours across 3 branches, "
                "representing 95 percent of activity."
            ),
            hits=[hit(STRUCTURING_EVIDENCE)],
        )
        assert verdict.passed is True

    def test_tolerates_prose_rounding(self):
        """ "approximately 38,00,000" must not be rejected as invented."""
        verdict = check_narrative(
            text="Deposits totalling approximately 3799000.00 were identified.",
            hits=[hit(STRUCTURING_EVIDENCE)],
        )
        assert verdict.passed is True

    def test_prose_with_no_figures_passes(self):
        verdict = check_narrative(
            text="The pattern is consistent with structuring to evade reporting.",
            hits=[hit(STRUCTURING_EVIDENCE)],
        )
        assert verdict.passed is True


class TestConfiguration:
    def test_disabled_guardrail_passes_without_checking(self):
        """Switchable for debugging — but never silently."""
        verdict = check_narrative(
            text="A deposit of 99,999,999.00 was observed.",
            hits=[hit(STRUCTURING_EVIDENCE)],
            enabled=False,
        )
        assert verdict.passed is True
        assert verdict.checked_figures == 0


class TestExtraction:
    def test_collects_nested_evidence_figures(self):
        """Amounts live at several depths in an evidence payload."""
        figures = collect_evidence_figures(
            [hit({"aggregate_amount": "3800000.00", "transactions": [{"amount": "950000.00"}]})]
        )
        assert any(f == 3_800_000 for f in figures)
        assert any(f == 950_000 for f in figures)

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("1000000.00", 1_000_000),
            ("10,00,000", 1_000_000),
            ("1,000,000", 1_000_000),
            ("10 lakh", 1_000_000),
            ("2 crore", 20_000_000),
            ("1.5 million", 1_500_000),
        ],
    )
    def test_recognises_number_formats(self, text, expected):
        assert any(value == expected for _, value in extract_figures(text))

    def test_small_numbers_are_not_extracted_as_money(self):
        assert extract_figures("4 deposits over 48 hours across 3 branches") == []


class TestDatesAreNotAmounts:
    """A year is not a monetary figure.

    Evidence payloads carry ISO-8601 timestamps, so a correct narrative
    says "on 2026-05-30". An earlier version checked `2026` against the
    evidence as if it were money and rejected the draft — found by the
    model benchmark, which is exactly the false-rejection failure that
    gets a control switched off.
    """

    def test_a_bare_year_is_not_checked(self):
        verdict = check_narrative(
            text="The deposits occurred during 2026 and were reviewed in 2027.",
            hits=[hit(STRUCTURING_EVIDENCE)],
        )
        assert verdict.passed is True

    def test_an_iso_date_is_not_checked(self):
        verdict = check_narrative(
            text="Four deposits between 2026-05-28T09:15:00 and 2026-05-30 11:00 were identified.",
            hits=[hit(STRUCTURING_EVIDENCE)],
        )
        assert verdict.passed is True

    def test_an_iso_date_with_offset_is_not_checked(self):
        verdict = check_narrative(
            text="Recorded at 2026-05-30T10:00:00+06:00 by the branch.",
            hits=[hit(STRUCTURING_EVIDENCE)],
        )
        assert verdict.passed is True

    def test_a_real_amount_is_still_checked_alongside_a_date(self):
        """Stripping dates must not create a hole for invented amounts."""
        verdict = check_narrative(
            text="On 2026-05-30 a transfer of 7,500,000.00 was observed.",
            hits=[hit(STRUCTURING_EVIDENCE)],
        )
        assert verdict.passed is False
        assert any("7,500,000.00" in note for note in verdict.notes)

    def test_a_decimal_figure_in_the_year_range_is_still_checked(self):
        """``2026.50`` carries a decimal part, so it reads as money.

        This is the hole the date exclusion must not open: the year
        pattern only matches a *bare* four-digit integer, so an amount
        that happens to fall in the year range is still verified against
        the evidence.
        """
        verdict = check_narrative(
            text="A residual balance of 2026.50 remained.",
            hits=[hit({"individual_amounts": ["950000.00"]})],
        )
        assert verdict.passed is False
        assert any("2026.50" in note for note in verdict.notes)


class TestBengaliNumerals:
    """The Bengali summary may carry figures in Bengali-script digits.

    The prompt asks for Western digits so figures stay machine-checkable,
    and some models ignore that — `mistral:7b` did, in the model
    benchmark. The guardrail must therefore verify Bengali numerals too:
    accept a correct one, reject an invented one. Anything else means the
    control is either blind to half the document or rejects every
    correct Bengali summary.
    """

    def test_a_correct_figure_in_bengali_digits_is_accepted(self):
        verdict = check_narrative(
            text="মোট ৩৮,০০,০০০ টাকা চারটি নগদ জমায় শনাক্ত হয়েছে।",
            hits=[hit(STRUCTURING_EVIDENCE)],
        )
        assert verdict.passed is True

    def test_an_invented_figure_in_bengali_digits_is_rejected(self):
        verdict = check_narrative(
            text="একটি ৭,৫০,০০,০০০ টাকার লেনদেন পাওয়া গেছে।",
            hits=[hit(STRUCTURING_EVIDENCE)],
        )
        assert verdict.passed is False

    def test_both_scripts_resolve_to_the_same_value(self):
        western = extract_figures("38,00,000")
        bengali = extract_figures("৩৮,০০,০০০")
        assert [v for _, v in western] == [v for _, v in bengali]

    def test_a_year_in_bengali_digits_is_not_read_as_an_amount(self):
        """Found live, against a real model, not by a test.

        The date pattern anchored its year on a literal ``19`` or ``20``,
        so ``2026`` was stripped and ``২০২৬`` was not — the Bengali summary
        of an alert was rejected for mentioning the year the alert happened
        in, while the English draft of the same alert passed. A guardrail
        that fails only in one script is worse than one that fails in both:
        nobody looks for it.
        """
        assert extract_figures("২০২৬ সালে অ্যাকাউন্টটি খোলা হয়") == []

    def test_an_iso_date_in_bengali_digits_is_not_read_as_an_amount(self):
        assert extract_figures("২০২৬-০৫-৩০ তারিখের লেনদেন") == []

    def test_a_bengali_summary_quoting_a_date_and_a_correct_figure_passes(self):
        verdict = check_narrative(
            text="২০২৬ সালের ৩০ মে চারটি নগদ জমা, মোট ৩৮,০০,০০০ টাকা।",
            hits=[hit(STRUCTURING_EVIDENCE)],
        )
        assert verdict.passed is True

    def test_a_rejected_bengali_figure_is_reported_in_the_script_it_was_written_in(self):
        """The note goes to a human, so it quotes what the model wrote."""
        verdict = check_narrative(
            text="একটি ৭,৫০,০০,০০০ টাকার লেনদেন পাওয়া গেছে।",
            hits=[hit(STRUCTURING_EVIDENCE)],
        )
        assert verdict.passed is False
        assert verdict.unsupported_figures == ("৭,৫০,০০,০০০",)

    def test_the_same_amount_twice_is_reported_twice(self):
        """Blanking a matched figure by value would erase both copies."""
        figures = extract_figures("BDT 9,50,000 then BDT 9,50,000")
        assert [raw for raw, _ in figures] == ["9,50,000", "9,50,000"]


class TestIdentifiersAreNotMoney:
    """An identifier's digits look exactly like an amount. They are not.

    This was a real defect, and a severe one. ``extract_figures`` scanned
    for digit groups, so the account number ``ACC-003149`` yielded the
    figure ``3149`` — above the money floor, checked against the rule
    evidence, not found there, and so a narrative whose every genuine
    figure was correct got rejected. Measured over 528 alerts, 71.40% of
    perfectly accurate drafts were refused.

    The original three-case benchmark passed it only by accident:
    ``ACC-000136`` yields ``136``, which falls below the floor. Whether
    the control worked depended on how large an account's serial number
    happened to be — not a property anyone would think to test for, which
    is exactly why it is tested here now.

    Both directions again: identifiers must be invisible to the figure
    scanner, and real money sitting next to one must still be seen.
    """

    @pytest.mark.parametrize(
        "identifier",
        [
            "ACC-003149",  # the account number that triggered the defect
            "ACC-000136",  # the one that hid it, by landing under the floor
            "ALT3AE04EC5FEA0",  # alert id: letters and digits, no separator
            "CUST-874512",  # customer id
            "TXN-20260115-004417",  # txn id, with a date-like middle section
            "R002",  # rule id
        ],
    )
    def test_an_identifier_yields_no_figure(self, identifier: str):
        assert extract_figures(identifier) == []

    def test_money_beside_an_identifier_is_still_extracted(self):
        found = extract_figures("Account ACC-003149 received BDT 2,500,000.00")
        assert [v for _, v in found] == [Decimal("2500000.00")]

    def test_a_correct_narrative_citing_accounts_is_accepted(self):
        """The end-to-end shape of the defect: correct figures, real ids."""
        verdict = check_narrative(
            text=(
                "Account ACC-003149 (customer CUST-874512) made four cash "
                "deposits totalling BDT 3,800,000.00, flagged by rule R002 "
                "as alert ALT3AE04EC5FEA0."
            ),
            hits=[hit(STRUCTURING_EVIDENCE)],
        )
        assert verdict.passed is True

    def test_an_invented_figure_beside_identifiers_is_still_rejected(self):
        """Stripping ids must not become a hole the check falls through."""
        verdict = check_narrative(
            text=("Account ACC-003149 moved BDT 75,000,000.00 through alert ALT3AE04EC5FEA0."),
            hits=[hit(STRUCTURING_EVIDENCE)],
        )
        assert verdict.passed is False
