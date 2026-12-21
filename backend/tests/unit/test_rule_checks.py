"""Tests for the pre-activation checks.

These are tests *of the test generator*, which is the only thing standing
between an administrator's form submission and a rule that decides
whether a customer gets reported. A check runner that passes everything
is worse than no check runner at all: it converts an unverified rule into
one labelled "verified". So the cases below are mostly negative — each
one breaks something deliberately and asserts the runner notices.
"""

from __future__ import annotations

import dataclasses
from decimal import Decimal

import pytest

from src.config import Settings
from src.screening.rule_checks import run_checks
from src.screening.rules import get_rule
from src.screening.rules.base import ParamKind, RuleBinding

# Small portfolios: these tests assert the runner's behaviour, not
# detection quality, and a 60-account portfolio screened seven times over
# would dominate the suite's runtime for no added assurance.
PORTFOLIO = {"portfolio_customers": 30, "suspicious_accounts": 4}


def binding_for(rule_id: str, settings: Settings, **overrides: object) -> RuleBinding:
    """A binding that reproduces a built-in rule's current configuration.

    Parameters are stringified exactly as the JSONB column stores them, so
    these tests exercise the same coercion path a rule loaded from the
    database takes. Passing typed values here would test a path that never
    runs in production.
    """
    template = get_rule(rule_id)
    params: dict[str, object] = {}
    for spec in template.parameters_spec:
        value = overrides.get(spec.name, getattr(settings, spec.name))
        params[spec.name] = str(value) if isinstance(value, Decimal) else value
    return RuleBinding(
        rule_id=rule_id,
        template_id=template.template_id,
        rule_name=template.rule_name,
        severity=template.severity,
        typology=template.typology,
        regulation_ref=template.regulation_ref,
        description=template.description,
        params=params,
        version=1,
    )


# ══════════════════════════════════════════════════════════════════════
#  Every built-in passes its own generated checks
# ══════════════════════════════════════════════════════════════════════


class TestBuiltInsConform:
    """The seven reviewed rules must pass the generated checks.

    This is the calibration test for the whole module. The built-ins are
    known-good — they carry hand-written suites — so a generated check
    that fails one of them is a false alarm in the generator, and an
    administrator who hits a false alarm learns to ignore the report.
    """

    @pytest.mark.parametrize("rule_id", ["R001", "R002", "R003", "R004", "R005", "R006", "R007"])
    def test_built_in_rule_passes(self, rule_id: str, settings: Settings):
        report = run_checks(binding_for(rule_id, settings), settings=settings, **PORTFOLIO)
        assert report.passed, [f"{outcome.name}: {outcome.detail}" for outcome in report.failures]

    def test_report_records_what_it_checked(self, settings: Settings):
        """A stored report must be readable on its own, months later."""
        report = run_checks(binding_for("R001", settings), settings=settings, **PORTFOLIO)
        payload = report.to_payload()
        assert payload["rule_id"] == "R001"
        assert payload["template_id"] == "cash_threshold"
        assert payload["passed"] is True
        assert payload["checked_at"]
        assert {outcome["category"] for outcome in payload["outcomes"]} == {
            "conformance",
            "boundary",
            "backtest",
        }

    def test_every_outcome_carries_a_detail(self, settings: Settings):
        """ "Passed" with no explanation is not evidence of anything."""
        report = run_checks(binding_for("R002", settings), settings=settings, **PORTFOLIO)
        assert all(outcome.detail.strip() for outcome in report.outcomes)


# ══════════════════════════════════════════════════════════════════════
#  The runner refuses what it cannot build
# ══════════════════════════════════════════════════════════════════════


class TestUnbuildableDefinitions:
    def test_unknown_template_fails_rather_than_raising(self, settings: Settings):
        """A bad template id must be a failed check, not a 500.

        The runner is called from inside the request that creates a rule.
        An exception there would show the administrator a server error in
        place of the reason their definition was rejected.
        """
        binding = dataclasses.replace(binding_for("R001", settings), template_id="no_such_template")
        report = run_checks(binding, settings=settings, **PORTFOLIO)
        assert not report.passed
        assert report.failures[0].name == "The definition resolves to a rule"
        # Nothing else ran: the remaining checks all depend on the rule.
        assert len(report.outcomes) == 1

    def test_undeclared_parameter_is_refused(self, settings: Settings):
        """A parameter the template never declared must not reach settings.

        Without this, a stored row naming ``database_url`` would have its
        value laid over the real setting.
        """
        binding = binding_for("R001", settings)
        poisoned = dataclasses.replace(
            binding, params={**binding.params, "database_url": "postgresql://evil/db"}
        )
        report = run_checks(poisoned, settings=settings, **PORTFOLIO)
        assert not report.passed
        assert "database_url" in report.failures[0].detail

    def test_out_of_bounds_parameter_is_refused(self, settings: Settings):
        """Bounds declared on the spec are enforced on the way in."""
        report = run_checks(
            binding_for("R001", settings, ctr_threshold=Decimal("-5.00")),
            settings=settings,
            **PORTFOLIO,
        )
        assert not report.passed

    def test_money_parameter_rejects_a_json_float(self, settings: Settings):
        """Money never arrives as a float, including from a JSON body.

        ``Decimal(1000000.01)`` carries the float's representation error
        into a regulatory threshold. The spec refuses the type outright.
        """
        binding = binding_for("R001", settings)
        floated = dataclasses.replace(
            binding, params={**binding.params, "ctr_threshold": 1000000.01}
        )
        report = run_checks(floated, settings=settings, **PORTFOLIO)
        assert not report.passed


# ══════════════════════════════════════════════════════════════════════
#  The boundary probe
# ══════════════════════════════════════════════════════════════════════


class TestBoundaryProbe:
    def test_exclusive_comparison_is_caught(self, settings: Settings, monkeypatch):
        """The generated stand-in for the hand-written boundary test.

        A rule comparing with ``>`` where the policy says "or more" is
        silent on a transaction of exactly the reporting limit — the one
        amount a customer depositing to the limit will choose. Simulated
        here by shifting the rule's threshold up a single paisa, which is
        behaviourally identical to the one-character source bug.
        """
        rule_class = type(get_rule("R001"))
        original = rule_class.evaluate

        def exclusive(self, ctx):  # type: ignore[no-untyped-def]
            bumped = ctx.settings.model_copy(
                update={"ctr_threshold": ctx.settings.ctr_threshold + Decimal("0.01")}
            )
            return original(self, dataclasses.replace(ctx, settings=bumped))

        monkeypatch.setattr(rule_class, "evaluate", exclusive)
        report = run_checks(binding_for("R001", settings), settings=settings, **PORTFOLIO)

        assert not report.passed
        assert any(
            outcome.category == "boundary" and "fires at exactly" in outcome.name
            for outcome in report.failures
        )

    def test_pattern_templates_are_reported_not_failed(self, settings: Settings):
        """A multi-transaction rule must not fail a single-transaction probe.

        R004 needs a credit *and* an outgoing transfer; R006 needs four
        transactions. Neither can fire on the one probe transaction, and
        failing them for that would be the generator being wrong, not the
        rule.
        """
        for rule_id in ("R004", "R006"):
            report = run_checks(binding_for(rule_id, settings), settings=settings, **PORTFOLIO)
            probes = [
                outcome
                for outcome in report.outcomes
                if outcome.category == "boundary" and "single-transaction probe" in outcome.name
            ]
            assert probes, rule_id
            assert all(outcome.passed for outcome in probes)
            assert all("needs a pattern" in outcome.detail for outcome in probes)

    def test_rules_without_money_parameters_say_so(self, settings: Settings):
        """R005 counts transactions; there is no amount to probe."""
        report = run_checks(binding_for("R005", settings), settings=settings, **PORTFOLIO)
        boundary = [o for o in report.outcomes if o.category == "boundary"]
        assert len(boundary) == 1
        assert "no monetary threshold" in boundary[0].detail
        assert not any(spec.kind is ParamKind.MONEY for spec in get_rule("R005").parameters_spec)


# ══════════════════════════════════════════════════════════════════════
#  The backtest
# ══════════════════════════════════════════════════════════════════════


class TestBacktest:
    def test_backtest_reports_measured_figures(self, settings: Settings):
        report = run_checks(binding_for("R001", settings), settings=settings, **PORTFOLIO)
        backtest = report.backtest
        assert backtest["accounts_screened"] > 0
        assert backtest["transactions_screened"] > 0
        # An exact decimal string, never a float: this figure is hashed.
        assert Decimal("0") <= Decimal(backtest["flag_rate_pct"]) <= Decimal("100")
        assert backtest["accounts_flagged"] <= backtest["accounts_screened"]

    def test_loosening_a_threshold_shows_up_as_more_alerts(self, settings: Settings):
        """The number an administrator is actually reading the report for.

        A threshold dropped by two orders of magnitude is not a syntax
        error and passes every conformance check. The only thing that
        reveals it before analysts drown is the flag rate.
        """
        strict = run_checks(binding_for("R001", settings), settings=settings, **PORTFOLIO)
        loose = run_checks(
            binding_for("R001", settings, ctr_threshold=Decimal("10000.00")),
            settings=settings,
            **PORTFOLIO,
        )
        assert loose.passed, "a loose rule is still a valid rule"
        assert loose.backtest["accounts_flagged"] > strict.backtest["accounts_flagged"]

    def test_samples_are_capped_and_carry_evidence(self, settings: Settings):
        """Samples exist to be read, so they are bounded and specific."""
        report = run_checks(
            binding_for("R001", settings, ctr_threshold=Decimal("10000.00")),
            settings=settings,
            **PORTFOLIO,
        )
        samples = report.backtest["samples"]
        assert 0 < len(samples) <= 5
        for sample in samples:
            assert sample["account_no"]
            assert sample["hits"] >= 1
            assert isinstance(sample["evidence"], dict)

    def test_the_same_definition_backtests_identically(self, settings: Settings):
        """A fixed seed and a pure engine mean a repeatable figure.

        If the backtest drifted between runs, the figure stored on the
        version row would not be the figure the approver saw.
        """
        first = run_checks(binding_for("R003", settings), settings=settings, **PORTFOLIO)
        second = run_checks(binding_for("R003", settings), settings=settings, **PORTFOLIO)
        assert first.backtest == second.backtest
