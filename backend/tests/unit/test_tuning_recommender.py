"""The tuning arithmetic, with no database anywhere near it.

The property every test here circles is the one that matters: a proposal
may never exclude a confirmed true positive. Everything else — the step
size, the comparison operator, the bounds — exists to make that property
exact rather than approximately true.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from src.alerts.constants import DispositionOutcome
from src.screening.rules.base import ParamDirection, ParamKind
from src.screening.rules.registry import get_template
from src.tuning.constants import NoProposalReason
from src.tuning.recommender import Judgement, assess_rule, minor_unit

TP = DispositionOutcome.TRUE_POSITIVE
FP = DispositionOutcome.FALSE_POSITIVE
NMI = DispositionOutcome.NEEDS_MORE_INFO


def judgement(alert: str, outcome: DispositionOutcome, value: str, rules: int = 1) -> Judgement:
    return Judgement(alert_id=alert, outcome=outcome, value=Decimal(value), rules_on_alert=rules)


def assess(
    *,
    template_id: str = "cash_threshold",
    rule_id: str = "R001",
    parameters: dict[str, str] | None = None,
    judgements: dict[str, list[Judgement]] | None = None,
    dispositioned: int = 20,
    true_positives: int = 10,
    false_positives: int = 10,
    needs_more_info: int = 0,
    min_dispositions: int = 10,
    min_false_positives: int = 3,
):
    """Assess one rule, with the boring arguments defaulted."""
    template = get_template(template_id)
    assert template is not None, template_id
    return assess_rule(
        template=template,
        rule_id=rule_id,
        parameters={
            name: Decimal(value)
            for name, value in (parameters or {"ctr_threshold": "1000000.00"}).items()
        },
        judgements_by_parameter=judgements or {},
        alerts=dispositioned,
        dispositioned=dispositioned,
        true_positives=true_positives,
        false_positives=false_positives,
        needs_more_info=needs_more_info,
        min_dispositions=min_dispositions,
        min_false_positives=min_false_positives,
    )


def reasons(assessment, parameter: str | None = None) -> set[str]:
    """The refusal reasons, optionally for one parameter only.

    A template declaring four observations refuses three of them whenever
    a test supplies one parameter, which is correct and uninteresting —
    so a test about one parameter asks about that parameter.
    """
    return {
        entry["reason"]
        for entry in assessment.no_proposal
        if parameter is None or entry["parameter"] == parameter
    }


def proposal_for(assessment, parameter: str):
    return next(p for p in assessment.proposals if p.parameter == parameter)


# ══════════════════════════════════════════════════════════════════════
#  The safety property
# ══════════════════════════════════════════════════════════════════════


class TestNoTruePositiveIsEverExcluded:
    def test_a_separating_threshold_is_proposed(self):
        """False positives below, true positives above: the clean case."""
        assessment = assess(
            judgements={
                "ctr_threshold": [
                    judgement("A1", FP, "1000000.00"),
                    judgement("A2", FP, "1050000.00"),
                    judgement("A3", FP, "1100000.00"),
                    judgement("A4", TP, "4000000.00"),
                    judgement("A5", TP, "9000000.00"),
                ]
            }
        )
        assert assessment.has_proposal
        proposal = assessment.proposals[0]
        # One paisa above the worst false positive — the rule fires at
        # ``>=``, so the threshold must clear it, not equal it.
        assert proposal.proposed == Decimal("1100000.01")
        assert proposal.true_positives_retained == 2

    def test_an_overlap_produces_no_proposal_and_says_so(self):
        """A true positive *below* a false positive admits no threshold."""
        assessment = assess(
            judgements={
                "ctr_threshold": [
                    judgement("A1", FP, "5000000.00"),
                    judgement("A2", FP, "5100000.00"),
                    judgement("A3", FP, "5200000.00"),
                    judgement("A4", TP, "1200000.00"),
                ]
            }
        )
        assert not assessment.has_proposal
        assert reasons(assessment) == {NoProposalReason.NO_SEPARATING_VALUE.value}
        detail = assessment.no_proposal[0]
        assert detail["false_positive_range"] == {
            "lowest": "5000000.00",
            "highest": "5200000.00",
        }
        assert detail["true_positive_range"] == {"lowest": "1200000.00", "highest": "1200000.00"}

    def test_the_boundary_case_is_the_true_positive_one_paisa_above(self):
        """The tightest safe value, exactly."""
        assessment = assess(
            judgements={
                "ctr_threshold": [
                    judgement("A1", FP, "1000000.00"),
                    judgement("A2", FP, "1000000.00"),
                    judgement("A3", FP, "1000000.00"),
                    judgement("A4", TP, "1000000.01"),
                ]
            }
        )
        proposal = assessment.proposals[0]
        assert proposal.proposed == Decimal("1000000.01")
        assert proposal.true_positives_retained == 1

    def test_one_paisa_closer_and_the_proposal_is_refused(self):
        """Move the true positive onto the false positives and it stops."""
        assessment = assess(
            judgements={
                "ctr_threshold": [
                    judgement("A1", FP, "1000000.00"),
                    judgement("A2", FP, "1000000.00"),
                    judgement("A3", FP, "1000000.00"),
                    judgement("A4", TP, "1000000.00"),
                ]
            }
        )
        assert not assessment.has_proposal
        assert reasons(assessment) == {NoProposalReason.NO_SEPARATING_VALUE.value}


# ══════════════════════════════════════════════════════════════════════
#  The comparison operator
# ══════════════════════════════════════════════════════════════════════


class TestTheOperatorChangesTheAnswer:
    def test_a_strictly_greater_rule_needs_no_extra_step(self):
        """R005 fires at ``count > limit``, so the limit equals the worst FP."""
        assessment = assess(
            template_id="velocity_spike",
            rule_id="R005",
            parameters={"velocity_max_txn_per_day": "15"},
            judgements={
                "velocity_max_txn_per_day": [
                    judgement("A1", FP, "16"),
                    judgement("A2", FP, "18"),
                    judgement("A3", FP, "20"),
                    judgement("A4", TP, "40"),
                ]
            },
        )
        proposal = assessment.proposals[0]
        # A limit of 20 no longer fires on 20, because the rule needs
        # *more* than the limit.
        assert proposal.proposed == Decimal(20)
        assert proposal.hits_excluded == 3

    def test_an_at_or_below_parameter_moves_downwards(self):
        """R010's fan-out ceiling fires at ``destinations <= max``."""
        assessment = assess(
            template_id="funnel_account",
            rule_id="R010",
            parameters={"network_max_fan_out": "2"},
            judgements={
                "network_max_fan_out": [
                    judgement("A1", FP, "2"),
                    judgement("A2", FP, "2"),
                    judgement("A3", FP, "2"),
                    judgement("A4", TP, "1"),
                ]
            },
        )
        proposal = proposal_for(assessment, "network_max_fan_out")
        assert proposal.proposed == Decimal(1)
        assert proposal.true_positives_retained == 1

    def test_an_at_or_below_parameter_refuses_to_cut_a_true_positive(self):
        assessment = assess(
            template_id="funnel_account",
            rule_id="R010",
            parameters={"network_max_fan_out": "2"},
            judgements={
                "network_max_fan_out": [
                    judgement("A1", FP, "1"),
                    judgement("A2", FP, "1"),
                    judgement("A3", FP, "1"),
                    judgement("A4", TP, "2"),
                ]
            },
        )
        assert not assessment.has_proposal
        assert reasons(assessment, "network_max_fan_out") == {
            NoProposalReason.NO_SEPARATING_VALUE.value
        }


# ══════════════════════════════════════════════════════════════════════
#  Evidence thresholds
# ══════════════════════════════════════════════════════════════════════


class TestItRefusesToGuess:
    def test_too_few_dispositions_is_reported_not_silently_skipped(self):
        assessment = assess(dispositioned=4, true_positives=2, false_positives=2)
        assert not assessment.has_proposal
        assert reasons(assessment) == {NoProposalReason.TOO_FEW_DISPOSITIONS.value}
        assert assessment.no_proposal[0]["required"] == 10

    def test_too_few_false_positives_is_its_own_reason(self):
        assessment = assess(dispositioned=20, true_positives=19, false_positives=1)
        assert reasons(assessment) == {NoProposalReason.TOO_FEW_FALSE_POSITIVES.value}

    def test_a_rule_with_no_observable_parameter_says_so(self):
        """R003's parameter is a country list; no figure separates it."""
        assessment = assess(
            template_id="high_risk_jurisdiction",
            rule_id="R003",
            parameters={"high_risk_score": "40"},
        )
        assert reasons(assessment) == {NoProposalReason.NO_OBSERVABLE_PARAMETER.value}

    def test_evidence_without_the_declared_key_is_not_defaulted_to_zero(self):
        """An alert raised before the figure was published is skipped."""
        assessment = assess(judgements={})
        assert not assessment.has_proposal
        assert reasons(assessment) == {NoProposalReason.OBSERVATION_NOT_IN_EVIDENCE.value}

    def test_a_separating_value_outside_the_bounds_is_refused(self):
        """The parameter's own ceiling wins over the evidence."""
        assessment = assess(
            judgements={
                "ctr_threshold": [
                    judgement("A1", FP, "1000000000.00"),
                    judgement("A2", FP, "1000000000.00"),
                    judgement("A3", FP, "1000000000.00"),
                ]
            },
            true_positives=0,
            false_positives=20,
        )
        assert reasons(assessment) == {NoProposalReason.OUTSIDE_PARAMETER_BOUNDS.value}
        assert assessment.no_proposal[0]["maximum"] == "1000000000.00"

    def test_the_value_already_in_force_is_not_proposed_again(self):
        assessment = assess(
            parameters={"ctr_threshold": "1100000.01"},
            judgements={
                "ctr_threshold": [
                    judgement("A1", FP, "1000000.00"),
                    judgement("A2", FP, "1050000.00"),
                    judgement("A3", FP, "1100000.00"),
                ]
            },
            true_positives=0,
            false_positives=20,
        )
        assert not assessment.has_proposal
        assert reasons(assessment) == {NoProposalReason.NO_SEPARATING_VALUE.value}


# ══════════════════════════════════════════════════════════════════════
#  What the proposal says about itself
# ══════════════════════════════════════════════════════════════════════


class TestTheReportedEffect:
    def test_an_alert_keeps_the_rule_while_any_of_its_hits_still_fires(self):
        """R001 raises one hit per breaching transaction.

        The undecided alert is the case that makes this visible: its hits
        do not constrain the threshold, so some of them survive it. An
        alert is only reported as losing the rule when *every* one of its
        hits would stop firing.
        """
        assessment = assess(
            judgements={
                "ctr_threshold": [
                    judgement("A1", FP, "1000000.00"),
                    judgement("A2", FP, "1050000.00"),
                    judgement("A3", FP, "1100000.00"),
                    judgement("A4", NMI, "1000000.00"),
                    judgement("A4", NMI, "9000000.00"),
                    judgement("A5", TP, "9000000.00"),
                ]
            },
            dispositioned=20,
            true_positives=9,
            false_positives=10,
            needs_more_info=1,
        )
        proposal = proposal_for(assessment, "ctr_threshold")
        assert proposal.proposed == Decimal("1100000.01")
        # A4 keeps the rule: its larger transaction still breaches.
        assert proposal.alerts_losing_the_rule == ("A1", "A2", "A3")
        assert proposal.hits_excluded == 4

    def test_an_alert_with_another_rule_on_it_would_still_exist(self):
        assessment = assess(
            judgements={
                "ctr_threshold": [
                    judgement("A1", FP, "1000000.00", rules=2),
                    judgement("A2", FP, "1000000.00", rules=1),
                    judgement("A3", FP, "1000000.00", rules=1),
                ]
            },
            true_positives=0,
            false_positives=20,
        )
        proposal = assessment.proposals[0]
        assert proposal.alerts_losing_the_rule == ("A1", "A2", "A3")
        assert proposal.alerts_that_would_not_exist == ("A2", "A3")

    def test_raising_a_threshold_is_declared_as_reducing_detection(self):
        """The direction comes from the spec, never from the sign."""
        assessment = assess(
            judgements={
                "ctr_threshold": [
                    judgement("A1", FP, "1000000.00"),
                    judgement("A2", FP, "1000000.00"),
                    judgement("A3", FP, "1000000.00"),
                ]
            },
            true_positives=0,
            false_positives=20,
        )
        proposal = assessment.proposals[0]
        assert proposal.direction is ParamDirection.HIGHER_IS_LOOSER
        assert proposal.reduces_detection is True

    def test_needs_more_info_is_counted_but_never_weighed(self):
        """An analyst's "I could not tell" is not a verdict."""
        assessment = assess(
            judgements={
                "ctr_threshold": [
                    judgement("A1", FP, "1000000.00"),
                    judgement("A2", FP, "1000000.00"),
                    judgement("A3", FP, "1000000.00"),
                    judgement("A4", NMI, "9000000.00"),
                    judgement("A5", TP, "9000000.00"),
                ]
            },
            dispositioned=20,
            true_positives=10,
            false_positives=9,
            needs_more_info=1,
        )
        proposal = assessment.proposals[0]
        assert proposal.basis["true_positives_considered"] == 1
        assert proposal.basis["false_positives_considered"] == 3
        # Precision ignores the undecided case entirely.
        assert assessment.precision == Decimal("0.5263")

    def test_precision_is_unknown_rather_than_zero_without_a_verdict(self):
        assessment = assess(dispositioned=0, true_positives=0, false_positives=0)
        assert assessment.precision is None


class TestStepSizes:
    @pytest.mark.parametrize(
        ("kind", "expected"),
        [
            (ParamKind.MONEY, Decimal("0.01")),
            (ParamKind.INTEGER, Decimal(1)),
            (ParamKind.HOURS, Decimal(1)),
            (ParamKind.RATIO, Decimal("0.0001")),
            (ParamKind.SIMILARITY, Decimal("0.0001")),
        ],
    )
    def test_each_kind_moves_in_its_own_unit(self, kind: ParamKind, expected: Decimal):
        assert minor_unit(kind) == expected

    def test_a_country_list_has_no_step(self):
        with pytest.raises(KeyError):
            minor_unit(ParamKind.COUNTRY_LIST)

    def test_a_ratio_proposal_is_quantised_to_the_published_precision(self):
        assessment = assess(
            template_id="rapid_movement",
            rule_id="R004",
            parameters={
                "rapid_movement_min_credit": "500000.00",
                "rapid_movement_outflow_ratio": "0.85",
            },
            judgements={
                "rapid_movement_outflow_ratio": [
                    judgement("A1", FP, "0.8500"),
                    judgement("A2", FP, "0.8700"),
                    judgement("A3", FP, "0.9000"),
                    judgement("A4", TP, "0.9900"),
                ]
            },
            true_positives=10,
            false_positives=10,
        )
        ratio = next(
            p for p in assessment.proposals if p.parameter == "rapid_movement_outflow_ratio"
        )
        assert ratio.proposed == Decimal("0.9001")
