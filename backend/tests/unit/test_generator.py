"""Generator tests — the test fixture must itself be trustworthy.

Two properties are being protected.

**Reproducibility.** The documented figures come from this generator. If
the same seed produces a different portfolio tomorrow, every number in
the README silently becomes false. A fixed seed is necessary and not
sufficient: timestamps must also derive from a fixed anchor, or the
dataset drifts a day at a time.

**Honesty of the benchmark.** The planted typologies must be detectable
and the benign traffic must stay clean, or precision and recall measure
the generator's politeness rather than the engine's selectivity.
"""

from __future__ import annotations

from collections import Counter

from src.constants import Typology
from src.screening.generator import DEFAULT_ANCHOR, SyntheticDataGenerator
from src.screening.rules import RuleEngine


class TestReproducibility:
    def test_same_seed_produces_an_identical_portfolio(self, settings):
        first = SyntheticDataGenerator(settings, seed=7).build(customers=40, suspicious_accounts=6)
        second = SyntheticDataGenerator(settings, seed=7).build(customers=40, suspicious_accounts=6)

        assert [t.txn_id for t in first.transactions] == [t.txn_id for t in second.transactions]
        assert [t.amount for t in first.transactions] == [t.amount for t in second.transactions]
        assert first.ground_truth == second.ground_truth

    def test_different_seeds_produce_different_portfolios(self, settings):
        first = SyntheticDataGenerator(settings, seed=1).build(customers=40, suspicious_accounts=6)
        second = SyntheticDataGenerator(settings, seed=2).build(customers=40, suspicious_accounts=6)
        assert [t.amount for t in first.transactions] != [t.amount for t in second.transactions]

    def test_timestamps_derive_from_a_fixed_anchor(self, settings):
        """Not ``utc_now()``.

        Generating relative to the current time produces a different
        dataset every day even under a fixed seed — the amounts repeat,
        the dates slide, and the documented figures stop matching.
        """
        portfolio = SyntheticDataGenerator(settings).build(customers=20, suspicious_accounts=3)
        assert portfolio.as_of == DEFAULT_ANCHOR
        assert all(t.occurred_at <= DEFAULT_ANCHOR for t in portfolio.transactions)

    def test_transaction_ids_are_sequential_not_random(self, settings):
        """A ``uuid4`` would break reproducibility: ids reach the hash."""
        portfolio = SyntheticDataGenerator(settings, seed=3).build(
            customers=10, suspicious_accounts=2
        )
        ids = {t.txn_id for t in portfolio.transactions}
        assert len(ids) == len(portfolio.transactions)
        assert all(t.txn_id.startswith("TXN") for t in portfolio.transactions)

    def test_screening_the_portfolio_is_reproducible(self, settings):
        """End to end: same seed in, same alert ids and hashes out."""
        engine = RuleEngine(settings)
        results = []
        for _ in range(2):
            portfolio = SyntheticDataGenerator(settings, seed=11).build(
                customers=60, suspicious_accounts=10
            )
            alerts = engine.screen_portfolio(
                portfolio.transactions,
                profiles=portfolio.profiles,
                as_of=portfolio.as_of,
                watchlist=portfolio.watchlist,
            )
            results.append([(a.alert_id, a.evidence_hash) for a in alerts])
        assert results[0] == results[1]


class TestGroundTruth:
    def test_ground_truth_is_recorded_for_every_planted_account(self, settings):
        portfolio = SyntheticDataGenerator(settings).build(customers=60, suspicious_accounts=12)
        assert len(portfolio.ground_truth) == 12
        assert all(isinstance(v, Typology) for v in portfolio.ground_truth.values())

    def test_every_typology_is_represented(self, settings):
        """Round-robin, not random selection.

        Random choice can leave a typology absent from a small run, and
        recall against zero instances is undefined rather than perfect.
        """
        portfolio = SyntheticDataGenerator(settings).build(customers=60, suspicious_accounts=12)
        planted = Counter(portfolio.ground_truth.values())
        assert len(planted) >= 6

    def test_near_miss_accounts_are_excluded_from_ground_truth(self, settings):
        """A hit on one of these is a genuine false positive."""
        portfolio = SyntheticDataGenerator(settings).build(
            customers=60, suspicious_accounts=12, near_miss_accounts=6
        )
        assert len(portfolio.near_miss_accounts) == 6
        assert not set(portfolio.near_miss_accounts) & set(portfolio.ground_truth)


class TestDetectionQuality:
    def test_every_planted_typology_is_detected(self, settings):
        """Recall. The load-bearing measurement."""
        portfolio = SyntheticDataGenerator(settings).build(customers=200, suspicious_accounts=25)
        alerts = RuleEngine(settings).screen_portfolio(
            portfolio.transactions,
            profiles=portfolio.profiles,
            as_of=portfolio.as_of,
            # The surface the portfolio was planted against. Screening
            # without it would leave the planted sanctions case
            # undetected, and the recall figure would be measuring the
            # caller rather than the engine.
            watchlist=portfolio.watchlist,
        )
        flagged = {a.account_no for a in alerts}
        missed = set(portfolio.ground_truth) - flagged
        assert not missed, f"undetected planted typologies: {missed}"

    def test_near_miss_accounts_stay_clean(self, settings):
        """Precision, measured against activity that *looks* suspicious.

        These accounts sit just outside every boundary — below the
        structuring band, inside the velocity limit, outflow after the
        window, untidy large amounts, a benign corridor. Any alert here is
        a real false positive, which is what makes the precision figure
        worth quoting at all.
        """
        portfolio = SyntheticDataGenerator(settings).build(customers=200, suspicious_accounts=25)
        alerts = RuleEngine(settings).screen_portfolio(
            portfolio.transactions,
            profiles=portfolio.profiles,
            as_of=portfolio.as_of,
            # The surface the portfolio was planted against. Screening
            # without it would leave the planted sanctions case
            # undetected, and the recall figure would be measuring the
            # caller rather than the engine.
            watchlist=portfolio.watchlist,
        )
        flagged = {a.account_no for a in alerts}
        false_positives = flagged & set(portfolio.near_miss_accounts)
        assert not false_positives, f"near-miss accounts flagged: {false_positives}"

    def test_benign_traffic_has_a_low_flag_rate(self, settings):
        """Guards against a generator that makes everything look suspicious."""
        generator = SyntheticDataGenerator(settings, seed=5)
        customers = generator.make_customers(100)
        transactions = generator.make_normal_transactions(customers)
        alerts = RuleEngine(settings).screen_portfolio(
            transactions,
            profiles={c.customer_id: c for c in customers},
            as_of=DEFAULT_ANCHOR,
        )
        assert len(alerts) / len(customers) < 0.10

    def test_benign_wires_avoid_listed_jurisdictions(self, settings):
        """Clean data must not accidentally trip R003."""
        generator = SyntheticDataGenerator(settings, seed=9)
        customers = generator.make_customers(60)
        transactions = generator.make_normal_transactions(customers)
        listed = settings.high_risk_country_set
        assert not any(t.counterparty_country in listed for t in transactions)


class TestInjectors:
    def test_structuring_is_detected_by_r002(self, settings):
        generator = SyntheticDataGenerator(settings, seed=1)
        customer = generator.make_customers(1)[0]
        transactions = generator.inject_structuring(customer)
        alert = RuleEngine(settings).screen_account(
            account_no=transactions[0].account_no,
            customer_id=customer.customer_id,
            transactions=transactions,
            as_of=DEFAULT_ANCHOR,
        )
        assert alert is not None and "R002" in alert.rule_ids

    def test_rapid_movement_is_detected_by_r004(self, settings):
        generator = SyntheticDataGenerator(settings, seed=2)
        customer = generator.make_customers(1)[0]
        transactions = generator.inject_rapid_movement(customer)
        alert = RuleEngine(settings).screen_account(
            account_no=transactions[0].account_no,
            customer_id=customer.customer_id,
            transactions=transactions,
            as_of=DEFAULT_ANCHOR,
        )
        assert alert is not None and "R004" in alert.rule_ids

    def test_threshold_breach_is_reportable_but_not_suspicious(self, settings):
        """The distinction the dataset exists to preserve.

        Without a plain threshold breach in the data, "reportable" and
        "suspicious" collapse together and the measured precision becomes
        flattering nonsense.
        """
        generator = SyntheticDataGenerator(settings, seed=4)
        customer = generator.make_customers(1)[0]
        transactions = generator.inject_threshold_breach(customer)
        alert = RuleEngine(settings).screen_account(
            account_no=transactions[0].account_no,
            customer_id=customer.customer_id,
            transactions=transactions,
            declared_monthly_income=customer.declared_monthly_income,
            as_of=DEFAULT_ANCHOR,
        )
        assert alert is not None
        assert alert.requires_ctr is True

    def test_near_miss_customer_income_is_raised_to_match_volume(self, settings):
        """Otherwise the account is an income mismatch, not a near miss.

        Moving BDT 80 lakh on a declared BDT 15,000 a month genuinely *is*
        a mismatch, and counting that correct detection as a false
        positive would understate the engine's precision.
        """
        generator = SyntheticDataGenerator(settings, seed=6)
        original = generator.make_customers(1)[0]
        revised, transactions = generator.inject_near_miss(original)
        gross = sum((t.amount for t in transactions), start=type(transactions[0].amount)("0"))
        assert revised.declared_monthly_income > original.declared_monthly_income
        # Comfortably inside the R007 multiplier over a ~3 month window.
        assert revised.declared_monthly_income * 3 * settings.income_mismatch_multiplier > gross
