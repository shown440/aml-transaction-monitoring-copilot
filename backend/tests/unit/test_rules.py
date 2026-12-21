"""Rule engine tests. These must pass 100% of the time.

No LLM, no network, no randomness, no wall clock. If any of these fail,
the system is not fit for a compliance context.

Boundaries get a test each, deliberately
----------------------------------------
``>=`` versus ``>`` on a reporting threshold is a one-character change
that produces a missed regulatory filing — and a missed filing is a
finding against the institution, not a bug report. So every threshold is
tested at the value itself, one unit below, and one unit above.

"One unit" means **one paisa**, not one taka. A test at ``999999`` would
pass even if the engine compared floats; a test at ``999999.99`` is the
one that catches it.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from src.common.hashing import canonical_json
from src.constants import RiskLevel, Typology
from src.screening.constants import TxnType
from src.screening.rules import all_rules, get_rule, rule_catalogue, rule_ids
from src.screening.typology import from_rule_hits
from src.watchlist.constants import EntityType
from src.watchlist.matching import WatchlistSnapshot, snapshots_for
from tests.conftest import ACCOUNT, AS_OF, CUSTOMER

# ══════════════════════════════════════════════════════════════════════
#  Registry
# ══════════════════════════════════════════════════════════════════════


class TestRegistry:
    def test_every_rule_is_registered(self):
        """An explicit list, not a derived one.

        A rule whose module stopped being imported would still satisfy a
        test that compared the registry with itself. This list is the
        detection gap made visible.
        """
        assert rule_ids() == (
            "R001",
            "R002",
            "R003",
            "R004",
            "R005",
            "R006",
            "R007",
            "R008",
            "R009",
            "R010",
            "R011",
        )

    def test_registry_order_is_deterministic(self):
        """Hit order feeds the evidence hash, so it must never vary."""
        assert [rule.rule_id for rule in all_rules()] == sorted(rule_ids())

    def test_every_rule_carries_a_regulation_reference(self):
        """An alert an auditor cannot trace back to a clause is indefensible."""
        for rule in all_rules():
            assert rule.regulation_ref, f"{rule.rule_id} has no regulation_ref"
            assert rule.description, f"{rule.rule_id} has no description"

    def test_catalogue_reports_live_thresholds(self, settings):
        """``GET /rules`` must describe the thresholds actually enforced."""
        catalogue = {rule.rule_id: rule for rule in rule_catalogue(settings)}
        assert "1,000,000.00" in catalogue["R001"].threshold_summary
        assert catalogue["R001"].parameters["ctr_threshold"] == "1000000.00"

    def test_unknown_rule_id_returns_none(self):
        assert get_rule("R999") is None


# ══════════════════════════════════════════════════════════════════════
#  R001 — CTR threshold
# ══════════════════════════════════════════════════════════════════════


class TestR001CtrThreshold:
    def test_fires_at_exactly_the_threshold(self, screen, txn, settings):
        """Inclusive boundary. ``>`` here is a missed filing."""
        alert = screen([txn(settings.ctr_threshold)])
        assert alert is not None
        assert "R001" in alert.rule_ids

    def test_silent_one_paisa_below_the_threshold(self, screen, txn):
        """One paisa, not one taka — this is the float-safety test."""
        assert screen([txn("999999.99")]) is None

    def test_fires_one_paisa_above_the_threshold(self, screen, txn):
        alert = screen([txn("1000000.01")])
        assert alert is not None and "R001" in alert.rule_ids

    def test_ignores_non_cash_instruments(self, screen, txn, settings):
        """A large wire is not a *cash* transaction report event.

        Including wires here would over-file, which buries real alerts as
        surely as under-filing misses them.
        """
        alert = screen([txn(settings.ctr_threshold * 5, TxnType.WIRE_IN)])
        assert alert is None or "R001" not in alert.rule_ids

    def test_fires_on_cash_withdrawal_as_well_as_deposit(self, screen, txn, settings):
        alert = screen([txn(settings.ctr_threshold, TxnType.CASH_WITHDRAWAL)])
        assert alert is not None and "R001" in alert.rule_ids

    def test_one_hit_per_breaching_transaction(self, screen, txn):
        """Each breach is its own filing obligation, so each gets a hit."""
        alert = screen([txn("2000000.00", hours_ago=h, txn_id=f"B{h}") for h in (10, 20, 30)])
        assert alert is not None
        assert alert.hit_counts["R001"] == 3

    def test_repeated_breaches_do_not_inflate_the_score(self, screen, txn, settings):
        """Four legitimate large cash deposits must not reach CRITICAL.

        The score is per *rule*, not per *hit*. Summing hits would make an
        account with four routine — and merely reportable — deposits score
        4 x 25 = 100 and arrive as CRITICAL, crowding out genuinely
        suspicious cases.
        """
        alert = screen(
            [txn("2000000.00", hours_ago=h, txn_id=f"B{h}") for h in (100, 80, 60, 40)],
            income="500000.00",
        )
        assert alert is not None
        assert alert.score_breakdown["R001"] == settings.ctr_score
        assert alert.hit_counts["R001"] == 4

    def test_evidence_carries_amount_and_threshold_as_exact_strings(self, screen, txn):
        alert = screen([txn("2500000.00")])
        evidence = next(h.evidence for h in alert.rule_hits if h.rule_id == "R001")
        assert evidence["amount"] == "2500000.00"
        assert evidence["threshold"] == "1000000.00"
        assert evidence["excess_over_threshold"] == "1500000.00"
        # Never a float: this payload is hashed and shown to a model.
        assert not any(isinstance(v, float) for v in evidence.values())

    def test_ctr_flag_set_without_str(self, screen, txn, settings):
        """A threshold breach is reportable without being suspicious.

        Collapsing CTR and STR is the most common modelling error in this
        domain; it produces either over-filing or under-filing.
        """
        alert = screen([txn(settings.ctr_threshold * Decimal("1.2"))], income="500000.00")
        assert alert is not None
        assert alert.requires_ctr is True
        assert alert.requires_str is False
        assert alert.risk_level is RiskLevel.MEDIUM


# ══════════════════════════════════════════════════════════════════════
#  R002 — Structuring
# ══════════════════════════════════════════════════════════════════════


class TestR002Structuring:
    def test_fires_on_the_classic_pattern(self, screen, txn):
        """Four deposits at 95% of the threshold, 9h apart, inside 48h."""
        transactions = [txn("950000.00", hours_ago=h, txn_id=f"S{h}") for h in (36, 27, 18, 9)]
        alert = screen(transactions)
        assert alert is not None
        hit = next(h for h in alert.rule_hits if h.rule_id == "R002")
        assert hit.severity is RiskLevel.HIGH
        assert hit.evidence["txn_count"] == 4
        assert hit.evidence["aggregate_amount"] == "3800000.00"
        # The point of the typology, stated numerically.
        assert hit.evidence["aggregate_exceeds_threshold"] is True

    def test_silent_one_below_the_minimum_count(self, screen, txn, settings):
        count = settings.structuring_min_count - 1
        transactions = [txn("950000.00", hours_ago=h, txn_id=f"S{h}") for h in range(count)]
        alert = screen(transactions)
        assert alert is None or "R002" not in alert.rule_ids

    def test_fires_at_exactly_the_minimum_count(self, screen, txn, settings):
        transactions = [
            txn("950000.00", hours_ago=h * 6, txn_id=f"S{h}")
            for h in range(settings.structuring_min_count)
        ]
        alert = screen(transactions)
        assert alert is not None and "R002" in alert.rule_ids

    def test_silent_when_spread_beyond_the_window(self, screen, txn):
        """Same amounts over weeks is not structuring — it is just banking."""
        transactions = [txn("950000.00", hours_ago=h, txn_id=f"W{h}") for h in (0, 200, 400, 600)]
        alert = screen(transactions)
        assert alert is None or "R002" not in alert.rule_ids

    def test_fires_across_a_calendar_day_boundary(self, screen, txn):
        """A sliding window, not a daily bucket.

        23:00 and 01:00 are two calendar days and two hours apart. A
        fixed daily bucket would miss this, and depositing either side of
        midnight is the obvious way to defeat one.
        """
        transactions = [txn("950000.00", hours_ago=h, txn_id=f"M{h}") for h in (13, 12, 11)]
        alert = screen(transactions)
        assert alert is not None and "R002" in alert.rule_ids

    def test_silent_below_the_band_floor(self, screen, txn, settings):
        """Just under the band is ordinary activity, however frequent."""
        below = settings.structuring_floor - Decimal("1.00")
        transactions = [txn(below, hours_ago=h, txn_id=f"L{h}") for h in (30, 20, 10, 5)]
        alert = screen(transactions)
        assert alert is None or "R002" not in alert.rule_ids

    def test_fires_at_exactly_the_band_floor(self, screen, txn, settings):
        transactions = [
            txn(settings.structuring_floor, hours_ago=h, txn_id=f"F{h}") for h in (30, 20, 10)
        ]
        alert = screen(transactions)
        assert alert is not None and "R002" in alert.rule_ids

    def test_threshold_itself_is_excluded_from_the_band(self, screen, txn, settings):
        """An amount *at* the threshold is a CTR event, not structuring.

        If the band were closed at the top, one transaction would fire
        both rules and the account would be scored twice for one fact.
        """
        transactions = [
            txn(settings.ctr_threshold, hours_ago=h, txn_id=f"T{h}") for h in (30, 20, 10)
        ]
        alert = screen(transactions)
        assert alert is not None
        assert "R001" in alert.rule_ids
        assert "R002" not in alert.rule_ids

    def test_records_distinct_branches(self, screen, txn):
        """Splitting across branches is evidence of intent — capture it."""
        transactions = [
            txn("930000.00", hours_ago=h, branch=f"{i:04d}", txn_id=f"S{h}")
            for i, h in enumerate((30, 20, 10), start=1)
        ]
        alert = screen(transactions)
        hit = next(h for h in alert.rule_hits if h.rule_id == "R002")
        assert hit.evidence["distinct_branches"] == 3
        assert hit.evidence["branch_codes"] == ["0001", "0002", "0003"]

    def test_picks_the_densest_window(self, screen, txn):
        """With a sparse run and a dense one, the dense one is reported."""
        sparse = [txn("950000.00", hours_ago=h, txn_id=f"A{h}") for h in (600, 560)]
        dense = [txn("950000.00", hours_ago=h, txn_id=f"B{h}") for h in (30, 24, 18, 12, 6)]
        alert = screen(sparse + dense)
        hit = next(h for h in alert.rule_hits if h.rule_id == "R002")
        assert hit.evidence["txn_count"] == 5

    def test_evidence_span_is_an_exact_decimal_string(self, screen, txn):
        transactions = [txn("950000.00", hours_ago=h, txn_id=f"S{h}") for h in (36, 27, 18, 9)]
        alert = screen(transactions)
        hit = next(h for h in alert.rule_hits if h.rule_id == "R002")
        assert hit.evidence["observed_span_hours"] == "27.00"
        assert isinstance(hit.evidence["observed_span_hours"], str)


# ══════════════════════════════════════════════════════════════════════
#  R003 — High-risk jurisdiction
# ══════════════════════════════════════════════════════════════════════


class TestR003HighRiskJurisdiction:
    def test_fires_on_a_listed_country(self, screen, txn, settings):
        country = sorted(settings.high_risk_country_set)[0]
        alert = screen([txn("500000.00", TxnType.WIRE_OUT, country=country)])
        assert alert is not None
        hit = next(h for h in alert.rule_hits if h.rule_id == "R003")
        assert country in hit.evidence["countries"]

    def test_silent_on_domestic_activity(self, screen, txn):
        alert = screen([txn("500000.00", TxnType.WIRE_OUT, country="BD")])
        assert alert is None or "R003" not in alert.rule_ids

    def test_silent_on_an_unlisted_corridor(self, screen, txn):
        """A benign corridor must not fire — this is the false-positive guard."""
        alert = screen([txn("500000.00", TxnType.WIRE_IN, country="AE")])
        assert alert is None or "R003" not in alert.rule_ids

    def test_country_is_normalised_at_the_schema_boundary(self, screen, txn, settings):
        """Lower case must still match. The DTO upper-cases, so no rule does."""
        country = sorted(settings.high_risk_country_set)[0].lower()
        alert = screen([txn("500000.00", TxnType.WIRE_IN, country=country)])
        assert alert is not None and "R003" in alert.rule_ids

    def test_aggregates_rather_than_one_hit_per_wire(self, screen, txn, settings):
        """Exposure to a country is one investigative question, not ten."""
        country = sorted(settings.high_risk_country_set)[0]
        transactions = [
            txn("500000.00", TxnType.WIRE_OUT, country=country, hours_ago=h, txn_id=f"H{h}")
            for h in (10, 20, 30)
        ]
        alert = screen(transactions)
        assert alert.hit_counts["R003"] == 1
        hit = next(h for h in alert.rule_hits if h.rule_id == "R003")
        assert hit.evidence["txn_count"] == 3
        assert hit.evidence["aggregate_amount"] == "1500000.00"

    def test_splits_inbound_from_outbound(self, screen, txn, settings):
        """Funds leaving for a sanctioned country is a different question."""
        country = sorted(settings.high_risk_country_set)[0]
        alert = screen(
            [
                txn("500000.00", TxnType.WIRE_IN, country=country, txn_id="IN"),
                txn("300000.00", TxnType.WIRE_OUT, country=country, txn_id="OUT"),
            ]
        )
        hit = next(h for h in alert.rule_hits if h.rule_id == "R003")
        assert hit.evidence["inbound_count"] == 1
        assert hit.evidence["outbound_count"] == 1
        assert hit.evidence["outbound_amount"] == "300000.00"


# ══════════════════════════════════════════════════════════════════════
#  R004 — Rapid movement
# ══════════════════════════════════════════════════════════════════════


class TestR004RapidMovement:
    def test_fires_on_pass_through(self, screen, txn):
        alert = screen(
            [
                txn("3000000.00", TxnType.WIRE_IN, hours_ago=10, txn_id="IN"),
                txn("2900000.00", TxnType.CASH_WITHDRAWAL, hours_ago=5, txn_id="OUT"),
            ]
        )
        assert alert is not None
        hit = next(h for h in alert.rule_hits if h.rule_id == "R004")
        assert Decimal(hit.evidence["outflow_ratio"]) >= Decimal("0.85")
        assert hit.evidence["hours_to_first_outflow"] == "5.00"

    def test_silent_when_funds_are_retained(self, screen, txn):
        alert = screen(
            [
                txn("3000000.00", TxnType.WIRE_IN, hours_ago=10, txn_id="IN"),
                txn("200000.00", TxnType.CASH_WITHDRAWAL, hours_ago=5, txn_id="OUT"),
            ]
        )
        assert alert is None or "R004" not in alert.rule_ids

    def test_fires_at_exactly_the_outflow_ratio(self, screen, txn):
        """85% of 1,000,000 is 850,000 — inclusive boundary."""
        alert = screen(
            [
                txn("1000000.00", TxnType.WIRE_IN, hours_ago=10, txn_id="IN"),
                txn("850000.00", TxnType.WIRE_OUT, hours_ago=5, txn_id="OUT"),
            ]
        )
        assert alert is not None and "R004" in alert.rule_ids

    def test_silent_one_paisa_under_the_outflow_ratio(self, screen, txn):
        alert = screen(
            [
                txn("1000000.00", TxnType.WIRE_IN, hours_ago=10, txn_id="IN"),
                txn("849999.99", TxnType.WIRE_OUT, hours_ago=5, txn_id="OUT"),
            ]
        )
        assert alert is None or "R004" not in alert.rule_ids

    def test_silent_when_the_outflow_falls_outside_the_window(self, screen, txn):
        alert = screen(
            [
                txn("3000000.00", TxnType.WIRE_IN, hours_ago=50, txn_id="IN"),
                txn("2900000.00", TxnType.CASH_WITHDRAWAL, hours_ago=5, txn_id="OUT"),
            ]
        )
        assert alert is None or "R004" not in alert.rule_ids

    def test_fires_at_exactly_the_window_edge(self, screen, txn, settings):
        hours = settings.rapid_movement_window_hours
        alert = screen(
            [
                txn("3000000.00", TxnType.WIRE_IN, hours_ago=hours, txn_id="IN"),
                txn("2900000.00", TxnType.WIRE_OUT, hours_ago=0, txn_id="OUT"),
            ]
        )
        assert alert is not None and "R004" in alert.rule_ids

    def test_silent_below_the_materiality_floor(self, screen, txn):
        """Payday — salary in, bills out — must not fire this rule."""
        alert = screen(
            [
                txn("100000.00", TxnType.WIRE_IN, hours_ago=10, txn_id="IN"),
                txn("99000.00", TxnType.CASH_WITHDRAWAL, hours_ago=5, txn_id="OUT"),
            ]
        )
        assert alert is None or "R004" not in alert.rule_ids

    def test_ignores_a_debit_that_precedes_the_credit(self, screen, txn):
        """Money cannot be disbursed before it arrives."""
        alert = screen(
            [
                txn("3000000.00", TxnType.WIRE_IN, hours_ago=5, txn_id="IN"),
                txn("2900000.00", TxnType.WIRE_OUT, hours_ago=10, txn_id="OUT"),
            ]
        )
        assert alert is None or "R004" not in alert.rule_ids

    def test_reports_a_single_hit_for_overlapping_credits(self, screen, txn):
        """One episode, one hit — not one per qualifying pairing."""
        alert = screen(
            [
                txn("2000000.00", TxnType.WIRE_IN, hours_ago=20, txn_id="IN1"),
                txn("2000000.00", TxnType.WIRE_IN, hours_ago=19, txn_id="IN2"),
                txn("3900000.00", TxnType.WIRE_OUT, hours_ago=10, txn_id="OUT"),
            ]
        )
        assert alert.hit_counts["R004"] == 1

    def test_evidence_states_the_attribution_limit(self, screen, txn):
        """The rule must not imply it traced specific funds."""
        alert = screen(
            [
                txn("3000000.00", TxnType.WIRE_IN, hours_ago=10, txn_id="IN"),
                txn("2900000.00", TxnType.WIRE_OUT, hours_ago=5, txn_id="OUT"),
            ]
        )
        hit = next(h for h in alert.rule_hits if h.rule_id == "R004")
        assert "not traced" in hit.evidence["attribution_note"]


# ══════════════════════════════════════════════════════════════════════
#  R005 / R006 / R007
# ══════════════════════════════════════════════════════════════════════


class TestR005VelocitySpike:
    def test_silent_at_exactly_the_limit(self, screen, txn, settings):
        """A day at the limit is within policy. ``>=`` here over-fires."""
        transactions = [
            txn("50000.00", TxnType.TRANSFER, hours_ago=i * 0.5, txn_id=f"V{i}")
            for i in range(settings.velocity_max_txn_per_day)
        ]
        alert = screen(transactions)
        assert alert is None or "R005" not in alert.rule_ids

    def test_fires_one_above_the_limit(self, screen, txn, settings):
        transactions = [
            txn("50000.00", TxnType.TRANSFER, hours_ago=i * 0.5, txn_id=f"V{i}")
            for i in range(settings.velocity_max_txn_per_day + 1)
        ]
        alert = screen(transactions)
        assert alert is not None
        hit = next(h for h in alert.rule_hits if h.rule_id == "R005")
        assert hit.evidence["txn_count"] == settings.velocity_max_txn_per_day + 1
        assert hit.evidence["exceeded_by"] == 1

    def test_evidence_names_the_day_boundary(self, screen, txn, settings):
        """UTC bucketing is a real limitation, so the rule publishes it."""
        transactions = [
            txn("50000.00", TxnType.TRANSFER, hours_ago=i * 0.2, txn_id=f"V{i}")
            for i in range(settings.velocity_max_txn_per_day + 3)
        ]
        hit = next(h for h in screen(transactions).rule_hits if h.rule_id == "R005")
        assert hit.evidence["day_boundary"] == "UTC"
        assert hit.evidence["date"]


class TestR006RoundAmounts:
    def test_silent_one_below_the_minimum_count(self, screen, txn, settings):
        count = settings.round_amount_min_count - 1
        transactions = [txn("500000.00", hours_ago=h * 10, txn_id=f"R{h}") for h in range(count)]
        alert = screen(transactions)
        assert alert is None or "R006" not in alert.rule_ids

    def test_fires_at_exactly_the_minimum_count(self, screen, txn, settings):
        transactions = [
            txn("500000.00", hours_ago=h * 10, txn_id=f"R{h}")
            for h in range(settings.round_amount_min_count)
        ]
        alert = screen(transactions)
        assert alert is not None and "R006" in alert.rule_ids

    def test_silent_on_untidy_amounts(self, screen, txn):
        """Real commerce produces untidy numbers — invoices, taxes, freight."""
        transactions = [txn("513427.00", hours_ago=h * 10, txn_id=f"U{h}") for h in range(5)]
        alert = screen(transactions)
        assert alert is None or "R006" not in alert.rule_ids

    def test_silent_one_paisa_off_a_round_multiple(self, screen, txn):
        """The decimal-modulo test. A float ``%`` would not be reliable here."""
        transactions = [txn("500000.01", hours_ago=h * 10, txn_id=f"N{h}") for h in range(5)]
        alert = screen(transactions)
        assert alert is None or "R006" not in alert.rule_ids

    def test_scored_low_so_it_cannot_alert_alone(self, screen, txn, settings):
        """A corroborating signal, not a headline finding.

        Round amounts alone must stay below the MEDIUM band — plenty of
        legitimate behaviour is round.
        """
        transactions = [txn("500000.00", hours_ago=h * 10, txn_id=f"R{h}") for h in range(5)]
        alert = screen(transactions)
        assert alert is not None
        assert alert.rule_ids == ["R006"]
        assert alert.total_score < settings.risk_band_medium
        assert alert.risk_level is RiskLevel.LOW
        assert alert.requires_str is False

    def test_evidence_reports_the_share_of_activity(self, screen, txn):
        """A few round amounts among many is noise; a high share is signal."""
        rounds = [txn("500000.00", hours_ago=h * 10, txn_id=f"R{h}") for h in range(4)]
        untidy = [txn("137429.00", hours_ago=h * 7, txn_id=f"U{h}") for h in range(4)]
        hit = next(h for h in screen(rounds + untidy).rule_hits if h.rule_id == "R006")
        assert hit.evidence["share_of_account_activity_pct"] == "50.00"


class TestR007IncomeMismatch:
    def test_silent_when_income_is_unknown(self, screen, txn):
        """The rule's most important behaviour.

        A blank declared income must produce no hit. Treating it as zero
        would make every incomplete KYC record an infinite mismatch and
        flood the queue with data-quality problems instead of laundering.
        """
        alert = screen([txn("5000000.00", txn_id="BIG")], income="0.00")
        assert alert is None or "R007" not in alert.rule_ids

    def test_fires_when_turnover_dwarfs_income(self, screen, txn):
        transactions = [txn("5000000.00", hours_ago=h, txn_id=f"I{h}") for h in (2000, 1000, 1)]
        alert = screen(transactions, income="25000.00")
        assert alert is not None
        hit = next(h for h in alert.rule_hits if h.rule_id == "R007")
        assert Decimal(hit.evidence["ratio"]) >= 10

    def test_silent_when_consistent_with_income(self, screen, txn):
        transactions = [txn("200000.00", hours_ago=h, txn_id=f"C{h}") for h in (2000, 1000, 1)]
        alert = screen(transactions, income="900000.00")
        assert alert is None or "R007" not in alert.rule_ids

    def test_evidence_lets_an_analyst_redo_the_arithmetic(self, screen, txn):
        """The period is an approximation, so it is published, not hidden."""
        transactions = [txn("5000000.00", hours_ago=h, txn_id=f"I{h}") for h in (2000, 1000, 1)]
        hit = next(
            h for h in screen(transactions, income="25000.00").rule_hits if h.rule_id == "R007"
        )
        for key in (
            "observed_turnover",
            "declared_monthly_income",
            "period_months",
            "expected_turnover",
            "ratio",
            "multiplier_trigger",
            "days_per_month_assumed",
        ):
            assert key in hit.evidence
        # Quantised, not 28 digits of false precision.
        assert len(hit.evidence["period_months"].split(".")[-1]) <= 2

    def test_turnover_is_gross_not_net(self, screen, txn):
        """A conduit nets to zero while moving a fortune."""
        transactions = [
            txn("3000000.00", TxnType.WIRE_IN, hours_ago=100, txn_id="IN"),
            txn("3000000.00", TxnType.WIRE_OUT, hours_ago=1, txn_id="OUT"),
        ]
        alert = screen(transactions, income="20000.00")
        hit = next(h for h in alert.rule_hits if h.rule_id == "R007")
        assert hit.evidence["observed_turnover"] == "6000000.00"


# ══════════════════════════════════════════════════════════════════════
#  R008 — PEP material activity
# ══════════════════════════════════════════════════════════════════════


class TestR008PepExposure:
    """The rule the ``ix_customers_risk_pep`` index was built for.

    The load-bearing behaviour is what the rule *refuses* to do: PEP
    status alone is not a finding, and an absent KYC record is not a
    statement that the customer is not a PEP.
    """

    def test_silent_when_no_profile_was_supplied(self, screen, txn):
        """Unknown is not False.

        A batch screened without KYC records must not produce "not a
        politically exposed person" about a customer the engine has never
        seen. Silence is the honest answer; a negative finding would be a
        claim the inputs cannot support.
        """
        alert = screen([txn("5000000.00", txn_id="BIG")], profile=None)
        assert alert is None or "R008" not in alert.rule_ids

    def test_silent_for_a_pep_with_immaterial_cash(self, customer, screen, txn):
        """Holding public office is not a predicate offence."""
        profile = customer(income="200000.00", is_pep=True)
        transactions = [txn("50000.00", hours_ago=h, txn_id=f"S{h}") for h in (100, 200, 300)]
        alert = screen(transactions, profile=profile)
        assert alert is None or "R008" not in alert.rule_ids

    def test_silent_for_a_non_pep_moving_the_same_cash(self, customer, screen, txn):
        """The amplifier is the status; without it the activity is not this rule's."""
        profile = customer(income="5000000.00", is_pep=False)
        transactions = [txn("400000.00", hours_ago=h, txn_id=f"N{h}") for h in (10, 20, 30)]
        alert = screen(transactions, profile=profile)
        assert alert is None or "R008" not in alert.rule_ids

    def test_fires_at_exactly_the_floor(self, customer, screen, txn):
        """The boundary itself is material.

        One paisa, not one taka: a test at 999,999 would pass even if the
        engine compared floats.
        """
        profile = customer(income="5000000.00", is_pep=True)
        at_floor = [
            txn("500000.00", hours_ago=10, txn_id="P1"),
            txn("500000.00", TxnType.CASH_WITHDRAWAL, hours_ago=5, txn_id="P2"),
        ]
        alert = screen(at_floor, profile=profile)
        assert alert is not None
        assert "R008" in alert.rule_ids

    def test_silent_one_paisa_below_the_floor(self, customer, screen, txn):
        profile = customer(income="5000000.00", is_pep=True)
        below = [
            txn("500000.00", hours_ago=10, txn_id="B1"),
            txn("499999.99", TxnType.CASH_WITHDRAWAL, hours_ago=5, txn_id="B2"),
        ]
        alert = screen(below, profile=profile)
        assert alert is None or "R008" not in alert.rule_ids

    def test_only_cash_counts(self, customer, screen, txn):
        """A wire is visible downstream; cash is what EDD is about."""
        profile = customer(income="9000000.00", is_pep=True)
        wires = [
            txn("4000000.00", TxnType.WIRE_IN, hours_ago=50, txn_id="W1"),
            txn("4000000.00", TxnType.WIRE_OUT, hours_ago=20, txn_id="W2"),
        ]
        alert = screen(wires, profile=profile)
        assert alert is None or "R008" not in alert.rule_ids

    def test_activity_outside_the_window_is_excluded(self, customer, screen, txn):
        """A sliding window, anchored on ``as_of``, not a calendar month."""
        profile = customer(income="5000000.00", is_pep=True)
        # 720h is the default window; 800 hours ago is outside it.
        stale = [txn("2000000.00", hours_ago=800, txn_id="OLD")]
        alert = screen(stale, profile=profile)
        assert alert is None or "R008" not in alert.rule_ids

    def test_evidence_names_the_relationship_and_the_arithmetic(self, customer, screen, txn):
        """An analyst must not have to open the KYC record separately."""
        profile = customer(income="5000000.00", is_pep=True, kyc_risk_rating=RiskLevel.HIGH)
        transactions = [
            txn("700000.00", hours_ago=30, txn_id="E1"),
            txn("600000.00", TxnType.CASH_WITHDRAWAL, hours_ago=10, txn_id="E2"),
        ]
        hit = next(
            h for h in screen(transactions, profile=profile).rule_hits if h.rule_id == "R008"
        )
        for key in (
            "is_pep",
            "occupation",
            "kyc_risk_rating",
            "window_hours",
            "cash_moved",
            "activity_floor",
            "exceeded_by",
            "cash_deposited",
            "cash_withdrawn",
            "txn_ids",
        ):
            assert key in hit.evidence
        assert hit.evidence["cash_moved"] == "1300000.00"
        assert hit.evidence["exceeded_by"] == "300000.00"
        assert hit.evidence["kyc_risk_rating"] == "high"

    def test_evidence_carries_no_float(self, customer, screen, txn):
        """Every figure must survive canonical JSON, which refuses floats."""
        from src.common.hashing import canonical_json

        profile = customer(income="5000000.00", is_pep=True)
        transactions = [
            txn("700000.00", hours_ago=30, txn_id="F1"),
            txn("600000.00", TxnType.CASH_WITHDRAWAL, hours_ago=10, txn_id="F2"),
        ]
        hit = next(
            h for h in screen(transactions, profile=profile).rule_hits if h.rule_id == "R008"
        )
        canonical_json(hit.evidence)


# ══════════════════════════════════════════════════════════════════════
#  Scoring
# ══════════════════════════════════════════════════════════════════════


class TestScoring:
    @pytest.mark.parametrize(
        ("score", "expected"),
        [
            (0, RiskLevel.LOW),
            (24, RiskLevel.LOW),
            (25, RiskLevel.MEDIUM),
            (49, RiskLevel.MEDIUM),
            (50, RiskLevel.HIGH),
            (79, RiskLevel.HIGH),
            (80, RiskLevel.CRITICAL),
            (100, RiskLevel.CRITICAL),
        ],
    )
    def test_band_boundaries(self, settings, score, expected):
        from src.screening.scoring import risk_level_for

        assert risk_level_for(score, settings) is expected

    def test_score_is_capped_at_the_scale_ceiling(self, screen, txn, settings):
        structuring = [txn("950000.00", hours_ago=h, txn_id=f"M{h}") for h in (36, 27, 18, 9)]
        extra = [
            txn("3000000.00", hours_ago=5, txn_id="BIG"),
            txn("2000000.00", TxnType.WIRE_OUT, hours_ago=2, country="IR", txn_id="HR"),
        ]
        alert = screen(structuring + extra, income="25000.00")
        assert alert is not None
        assert alert.total_score == settings.risk_score_cap
        assert alert.risk_level is RiskLevel.CRITICAL

    def test_breakdown_sums_to_the_total(self, screen, txn):
        structuring = [txn("950000.00", hours_ago=h, txn_id=f"S{h}") for h in (30, 20, 10)]
        alert = screen(structuring, income="25000.00")
        assert sum(alert.score_breakdown.values()) == alert.total_score

    def test_returns_none_for_a_clean_account(self, screen, txn):
        """A clean account is not a finding, so no alert is raised."""
        transactions = [txn("5000.00", hours_ago=h * 100, txn_id=f"C{h}") for h in range(4)]
        assert screen(transactions, income="50000.00") is None

    def test_empty_history_returns_none(self, screen):
        assert screen([]) is None


# ══════════════════════════════════════════════════════════════════════
#  Determinism — the property the whole design exists to guarantee
# ══════════════════════════════════════════════════════════════════════


class TestDeterminism:
    def test_identical_input_produces_identical_output(self, screen, txn):
        transactions = [txn("950000.00", hours_ago=h, txn_id=f"D{h}") for h in (36, 27, 18, 9)]
        first = screen(transactions, income="25000.00")
        second = screen(transactions, income="25000.00")
        assert first.evidence_hash == second.evidence_hash
        assert first.alert_id == second.alert_id
        assert first.total_score == second.total_score
        assert [h.evidence for h in first.rule_hits] == [h.evidence for h in second.rule_hits]

    def test_input_order_does_not_affect_the_outcome(self, screen, txn):
        """The context sorts once, so the caller's ordering is irrelevant."""
        transactions = [txn("950000.00", hours_ago=h, txn_id=f"D{h}") for h in (36, 27, 18, 9)]
        forward = screen(transactions, income="25000.00")
        reversed_ = screen(list(reversed(transactions)), income="25000.00")
        assert forward.evidence_hash == reversed_.evidence_hash
        assert forward.alert_id == reversed_.alert_id

    def test_alert_id_derives_from_the_evidence(self, screen, txn):
        """Re-screening unchanged activity must not queue a duplicate case."""
        transactions = [txn("2500000.00", txn_id="X1")]
        alert = screen(transactions)
        from src.common.hashing import derive_alert_id

        assert alert.alert_id == derive_alert_id(ACCOUNT, alert.evidence_hash)

    def test_different_evidence_yields_a_different_alert_id(self, screen, txn):
        one = screen([txn("2500000.00", txn_id="X1")])
        two = screen([txn("2600000.00", txn_id="X2")])
        assert one.alert_id != two.alert_id
        assert one.evidence_hash != two.evidence_hash

    def test_evidence_contains_no_floats_anywhere(self, screen, txn, settings):
        """A float in a hashed payload makes the hash platform-dependent."""
        structuring = [txn("950000.00", hours_ago=h, txn_id=f"S{h}") for h in (30, 20, 10)]
        country = sorted(settings.high_risk_country_set)[0]
        extra = [
            txn("3000000.00", TxnType.WIRE_IN, hours_ago=10, txn_id="IN"),
            txn("2900000.00", TxnType.WIRE_OUT, hours_ago=5, txn_id="OUT"),
            txn("600000.00", TxnType.WIRE_OUT, hours_ago=2, country=country, txn_id="HR"),
            *[txn("500000.00", hours_ago=h * 30, txn_id=f"R{h}") for h in range(4)],
        ]
        alert = screen(structuring + extra, income="25000.00")

        def assert_no_floats(node, path=""):
            if isinstance(node, float):
                raise AssertionError(f"float found at {path}")
            if isinstance(node, dict):
                for key, value in node.items():
                    assert_no_floats(value, f"{path}.{key}")
            elif isinstance(node, list):
                for index, value in enumerate(node):
                    assert_no_floats(value, f"{path}[{index}]")

        for hit in alert.rule_hits:
            assert_no_floats(hit.evidence, hit.rule_id)

    def test_replay_verifies(self, engine, screen, txn):
        transactions = [txn("950000.00", hours_ago=h, txn_id=f"D{h}") for h in (36, 27, 18, 9)]
        stored = screen(transactions, income="25000.00")
        matches, replayed = engine.verify_reproducible(
            stored=stored,
            transactions=transactions,
            declared_monthly_income=Decimal("25000.00"),
        )
        assert matches is True
        assert replayed.alert_id == stored.alert_id


# ══════════════════════════════════════════════════════════════════════
#  R009 — sanctions and watchlist name match
# ══════════════════════════════════════════════════════════════════════


LISTED = "Mohammad Khaled Hossain"
LISTED_VARIANT = "Md Khalid Hussain"
UNLISTED = "Rahim Uddin Ahmed"


def _surface(exemptions: frozenset[tuple[str, str, str]] = frozenset()) -> WatchlistSnapshot:
    """A one-entry list, built the way the engine builds one."""
    entries = snapshots_for(
        watchlist_code="TEST-SDN",
        watchlist_name="Test Designated Persons",
        version=3,
        external_id="SYN-0001",
        full_name=LISTED,
        aliases=("Mohd Khaleed Hosain",),
        entity_type=EntityType.PERSON,
        country="BD",
        programs=("SYN-DEMO",),
    )
    return WatchlistSnapshot.of(AS_OF, entries, exemptions=exemptions)


class TestR009WatchlistMatch:
    """Identity, not behaviour — which is why this rule is different.

    The load-bearing behaviours are the refusals: no list consulted is not
    a clean result, a counterparty is screened as well as the customer,
    and an exemption suppresses exactly one pairing and says so.
    """

    def test_silent_when_no_list_was_consulted(self, screen, txn):
        """An unconsulted list is unknown, not "no sanctioned name found".

        Those two outcomes would be indistinguishable in the evidence, and
        the second one is a control failure rather than a clean screen.
        """
        alert = screen([txn("50000.00", TxnType.TRANSFER, counterparty=LISTED)], watchlist=None)
        assert alert is None or "R009" not in alert.rule_ids

    def test_silent_when_the_active_list_is_empty(self, screen, txn):
        alert = screen(
            [txn("50000.00", TxnType.TRANSFER, counterparty=LISTED)],
            watchlist=WatchlistSnapshot.empty(AS_OF),
        )
        assert alert is None or "R009" not in alert.rule_ids

    def test_fires_on_a_listed_counterparty(self, screen, txn):
        """The party nobody at the bank has screened."""
        alert = screen(
            [txn("50000.00", TxnType.TRANSFER, counterparty=LISTED, txn_id="CP1")],
            watchlist=_surface(),
        )
        assert alert is not None
        hit = next(h for h in alert.rule_hits if h.rule_id == "R009")
        assert hit.evidence["screened_role"] == "counterparty"
        assert hit.evidence["best_basis"] == "exact"
        assert hit.evidence["txn_ids"] == ["CP1"]

    def test_fires_on_a_transliterated_variant(self, screen, txn):
        """What the matcher exists for, asserted through the rule."""
        alert = screen(
            [txn("50000.00", TxnType.TRANSFER, counterparty=LISTED_VARIANT)],
            watchlist=_surface(),
        )
        assert alert is not None
        hit = next(h for h in alert.rule_hits if h.rule_id == "R009")
        assert Decimal(hit.evidence["best_score"]) >= Decimal(hit.evidence["match_threshold"])

    def test_silent_on_an_unrelated_counterparty(self, screen, txn):
        """Precision. Both are ordinary Bangladeshi names."""
        alert = screen(
            [txn("50000.00", TxnType.TRANSFER, counterparty=UNLISTED)], watchlist=_surface()
        )
        assert alert is None or "R009" not in alert.rule_ids

    def test_screens_the_account_holder_too(self, customer, screen, txn):
        alert = screen(
            [txn("50000.00", TxnType.TRANSFER, txn_id="OWN1")],
            profile=customer(full_name=LISTED),
            watchlist=_surface(),
        )
        assert alert is not None
        hit = next(h for h in alert.rule_hits if h.rule_id == "R009")
        assert hit.evidence["screened_role"] == "customer"

    def test_one_counterparty_across_several_transactions_is_one_finding(self, screen, txn):
        """Six transfers from one remitter are one investigation."""
        transactions = [
            txn("50000.00", TxnType.TRANSFER, counterparty=LISTED, hours_ago=h, txn_id=f"R{h}")
            for h in (1, 2, 3)
        ]
        alert = screen(transactions, watchlist=_surface())
        assert alert is not None
        hits = [h for h in alert.rule_hits if h.rule_id == "R009"]
        assert len(hits) == 1
        assert hits[0].evidence["txn_count"] == 3

    def test_an_approved_exemption_suppresses_the_match(self, screen, txn):
        """And only that pairing: one customer, one listed id."""
        exempt = frozenset({(CUSTOMER, "TEST-SDN", "SYN-0001")})
        alert = screen(
            [txn("50000.00", TxnType.TRANSFER, counterparty=LISTED)],
            watchlist=_surface(exemptions=exempt),
        )
        assert alert is None or "R009" not in alert.rule_ids

    def test_a_suppressed_match_is_still_named_when_something_else_matches(self, screen, txn):
        """An exemption on one entry never hides a different entry."""
        other = frozenset({(CUSTOMER, "TEST-SDN", "SOMETHING-ELSE")})
        alert = screen(
            [txn("50000.00", TxnType.TRANSFER, counterparty=LISTED)],
            watchlist=_surface(exemptions=other),
        )
        assert alert is not None
        assert "R009" in alert.rule_ids

    def test_a_too_short_name_is_not_screened(self, screen, txn):
        """A match on "A" is not a finding."""
        alert = screen([txn("50000.00", TxnType.TRANSFER, counterparty="A")], watchlist=_surface())
        assert alert is None or "R009" not in alert.rule_ids

    def test_evidence_names_the_list_version_it_screened(self, screen, txn):
        """A filing cites the list; an examiner asks which version."""
        alert = screen(
            [txn("50000.00", TxnType.TRANSFER, counterparty=LISTED)], watchlist=_surface()
        )
        assert alert is not None
        hit = next(h for h in alert.rule_hits if h.rule_id == "R009")
        assert hit.evidence["lists_screened"] == ["TEST-SDN@v3"]
        assert hit.evidence["matches"][0]["list_version"] == 3

    def test_evidence_carries_no_float(self, screen, txn):
        """Scores are hashed, and canonical JSON refuses floats."""
        alert = screen(
            [txn("50000.00", TxnType.TRANSFER, counterparty=LISTED_VARIANT)],
            watchlist=_surface(),
        )
        assert alert is not None
        hit = next(h for h in alert.rule_hits if h.rule_id == "R009")
        canonical_json(hit.evidence)

    def test_a_sanctions_match_outranks_a_behavioural_finding(self, screen, txn):
        """The obligation attaches to the identity, not to the pattern."""
        transactions = [
            txn("2500000.00", txn_id="CTR1"),
            txn("50000.00", TxnType.TRANSFER, counterparty=LISTED, txn_id="CP1"),
        ]
        alert = screen(transactions, watchlist=_surface())
        assert alert is not None
        assert {"R001", "R009"} <= set(alert.rule_ids)
        # The label an analyst reads first, derived from the precedence
        # table rather than from whichever rule happened to score highest.
        assert from_rule_hits(alert.rule_hits) is Typology.SANCTIONS_MATCH


# ══════════════════════════════════════════════════════════════════════
#  Portfolio screening
# ══════════════════════════════════════════════════════════════════════


class TestPortfolioScreening:
    def test_groups_by_account_not_customer(self, engine, txn):
        """One customer with two accounts gets two alerts.

        A filing references account numbers, so an alert is about an
        account's activity.
        """
        transactions = [
            txn("2500000.00", txn_id="A1", account_no="ACC-A"),
            txn("2500000.00", txn_id="B1", account_no="ACC-B"),
        ]
        alerts = engine.screen_portfolio(transactions, as_of=AS_OF)
        assert len(alerts) == 2
        assert {a.account_no for a in alerts} == {"ACC-A", "ACC-B"}

    def test_ordered_worst_first(self, engine, txn):
        transactions = [
            txn("2500000.00", txn_id="LOW1", account_no="ACC-LOW"),
            *[
                txn("950000.00", hours_ago=h, txn_id=f"HI{h}", account_no="ACC-HIGH")
                for h in (30, 20, 10)
            ],
        ]
        alerts = engine.screen_portfolio(transactions, as_of=AS_OF)
        scores = [a.total_score for a in alerts]
        assert scores == sorted(scores, reverse=True)

    def test_ordering_is_total_so_runs_are_comparable(self, engine, txn):
        """Equal scores break on alert id, so two runs cannot differ."""
        transactions = [txn("2500000.00", txn_id=f"T{i}", account_no=f"ACC-{i}") for i in range(6)]
        first = [a.alert_id for a in engine.screen_portfolio(transactions, as_of=AS_OF)]
        second = [
            a.alert_id for a in engine.screen_portfolio(list(reversed(transactions)), as_of=AS_OF)
        ]
        assert first == second
