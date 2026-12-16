"""Synthetic portfolio generator with injected, labelled typologies.

All data produced here is fabricated. No real customer, account or
transaction is used anywhere in this project.

Why injected labels change what this project is
-----------------------------------------------
Random data cannot validate a rule engine. If a rule stays silent you
cannot tell whether it is broken or whether there was genuinely nothing to
find. By injecting *known* patterns and recording ground truth, the engine
becomes measurable — real precision, recall and per-rule hit rates instead
of an assertion that it works.

That is the difference between a demo and an engineered system, and it is
the honest answer to "how do you know your rules work?".

Reproducibility: the anchor, not just the seed
----------------------------------------------
A fixed random seed is necessary and not sufficient. Generating timestamps
relative to ``now()`` produces a *different dataset every day* even under a
fixed seed — the amounts repeat, the dates slide, and the documented
figures stop matching. So every timestamp is derived from an explicit
``as_of`` anchor. Same seed plus same anchor gives a byte-identical
portfolio, today or next year.

The clean-data constraint
-------------------------
Benign transactions are sized against each customer's declared income, so
the portfolio is internally coherent: a garments worker on BDT 15,000 a
month does not casually move BDT 50 lakh. Without that, "normal" traffic
would trip the income-mismatch rule everywhere and the measured
false-positive rate would be meaningless.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from faker import Faker

from src.common.clock import ensure_utc
from src.common.money import Money, parse_money
from src.config import Settings
from src.constants import RiskLevel, Typology
from src.screening.constants import Channel, TxnType
from src.screening.schemas import CustomerIn, TransactionIn

#: Fixed anchor for the demo portfolio.
#:
#: A fixed date rather than ``utc_now()``, so a clone of this repository
#: reproduces the exact dataset — and therefore the exact figures — on any
#: day. Pass ``as_of`` explicitly to generate a portfolio ending elsewhere
#: in time; the seed still governs everything else.
DEFAULT_ANCHOR: datetime = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)

#: Occupations drawn from the Bangladeshi retail-banking population, so the
#: income bands and the activity profiles are plausible together.
_OCCUPATIONS: tuple[str, ...] = (
    "Garments Worker",
    "Small Trader",
    "Govt Officer",
    "School Teacher",
    "Rice Mill Owner",
    "Remittance Beneficiary",
    "Farmer",
    "Construction Contractor",
    "Pharmacy Owner",
    "Freelancer",
    "Textile Exporter",
    "Transport Operator",
)

#: Monthly declared income bands (BDT). Deliberately spread so R007 has
#: both low-income and high-income customers to reason about.
_INCOME_BANDS: tuple[str, ...] = (
    "15000.00",
    "25000.00",
    "40000.00",
    "75000.00",
    "150000.00",
    "400000.00",
    "900000.00",
)

#: Transaction mix for benign activity, weighted toward retail behaviour.
_NORMAL_TXN_WEIGHTS: dict[TxnType, int] = {
    TxnType.CASH_DEPOSIT: 22,
    TxnType.CASH_WITHDRAWAL: 24,
    TxnType.TRANSFER: 20,
    TxnType.ATM: 18,
    TxnType.WIRE_IN: 9,
    TxnType.WIRE_OUT: 7,
}

#: Benign cross-border corridors — none on the high-risk list, so clean
#: data cannot accidentally trip R003.
_BENIGN_CORRIDORS: tuple[str, ...] = ("AE", "SA", "MY", "SG", "GB", "US", "QA", "OM")


@dataclass(frozen=True, slots=True)
class SyntheticPortfolio:
    """A generated portfolio and the ground truth behind it."""

    customers: tuple[CustomerIn, ...]
    transactions: tuple[TransactionIn, ...]
    #: ``account_no`` → the typology deliberately injected into it.
    ground_truth: dict[str, Typology]
    #: Accounts carrying boundary-adjacent *benign* activity. Not in ground
    #: truth: a hit on one of these is a true false positive.
    near_miss_accounts: tuple[str, ...]
    as_of: datetime
    seed: int

    @property
    def income_by_customer(self) -> dict[str, Money]:
        return {c.customer_id: c.declared_monthly_income for c in self.customers}


class SyntheticDataGenerator:
    """Generates customers, benign activity and labelled suspicious patterns."""

    def __init__(
        self,
        settings: Settings,
        *,
        seed: int | None = None,
        as_of: datetime | None = None,
    ) -> None:
        self.settings = settings
        self.seed = seed if seed is not None else settings.synthetic_seed
        #: Anchor for every generated timestamp. See the module docstring.
        self.as_of = ensure_utc(as_of) if as_of else DEFAULT_ANCHOR
        # Instance-local RNG, not the module-level `random`. A global seed
        # would be reset by anything else in the process that seeds random,
        # silently breaking reproducibility.
        self._rng = random.Random(self.seed)
        self._faker = Faker()
        Faker.seed(self.seed)
        self._ground_truth: dict[str, Typology] = {}
        self._txn_counter = 0

    # ── Identifiers ──────────────────────────────────────────────────

    def _next_txn_id(self) -> str:
        """Sequential, not random.

        A ``uuid4`` here would make transaction ids differ between runs of
        the same seed, and the ids reach ``evidence_hash`` — so the
        portfolio would not be reproducible even with everything else fixed.
        """
        self._txn_counter += 1
        return f"TXN{self._txn_counter:010d}"

    @staticmethod
    def _account_no(customer_id: str) -> str:
        return f"ACC-{customer_id[-6:]}"

    def _at(self, *, days: float = 0, hours: float = 0) -> datetime:
        """A timestamp relative to the anchor, moving backwards in time."""
        return self.as_of - timedelta(days=days, hours=hours)

    def _amount(self, low: str, high: str, *, round_to: str = "1") -> Money:
        """A random amount in ``[low, high]``, rounded to a step.

        Works in integers and converts once, so no float ever touches a
        monetary value — the same discipline the production path follows.
        """
        step = int(Decimal(round_to))
        low_units, high_units = int(Decimal(low)), int(Decimal(high))
        picked = (
            self._rng.randrange(low_units, high_units + 1, step)
            if step > 1
            else self._rng.randint(low_units, high_units)
        )
        return parse_money(str(picked))

    # ── Customers ────────────────────────────────────────────────────

    def make_customers(self, count: int) -> list[CustomerIn]:
        customers: list[CustomerIn] = []
        for index in range(count):
            customer_id = f"CUST{index:06d}"
            customers.append(
                CustomerIn(
                    customer_id=customer_id,
                    full_name=self._faker.name(),
                    account_opened_at=self._at(days=self._rng.randint(30, 2190)),
                    kyc_risk_rating=self._rng.choices(
                        [RiskLevel.LOW, RiskLevel.MEDIUM, RiskLevel.HIGH],
                        weights=[70, 25, 5],
                    )[0],
                    occupation=self._rng.choice(_OCCUPATIONS),
                    declared_monthly_income=parse_money(self._rng.choice(_INCOME_BANDS)),
                    # ~2% PEP prevalence. An aggravating factor for an
                    # analyst, never a rule trigger on its own: being a
                    # public official is not a predicate offence.
                    is_pep=self._rng.random() < 0.02,
                    country="BD",
                )
            )
        return customers

    # ── Benign activity ──────────────────────────────────────────────

    def make_normal_transactions(
        self, customers: list[CustomerIn], per_customer: int | None = None
    ) -> list[TransactionIn]:
        """Benign traffic, sized against each customer's declared income."""
        cap = per_customer or self.settings.synthetic_txns_per_customer
        types = list(_NORMAL_TXN_WEIGHTS)
        weights = list(_NORMAL_TXN_WEIGHTS.values())
        out: list[TransactionIn] = []

        for customer in customers:
            account_no = self._account_no(customer.customer_id)
            income = customer.declared_monthly_income

            for _ in range(self._rng.randint(max(cap // 2, 1), cap)):
                # 2%–80% of monthly income. The ceiling is what keeps the
                # generated turnover under the R007 multiplier, so benign
                # customers do not all look like income mismatches.
                share = self._rng.randint(2, 80)
                amount = max((income * share) // 100, Decimal("100"))
                txn_type = self._rng.choices(types, weights=weights)[0]

                # A benign wire goes to a benign corridor only.
                country = (
                    self._rng.choice(_BENIGN_CORRIDORS)
                    if txn_type in {TxnType.WIRE_IN, TxnType.WIRE_OUT}
                    else "BD"
                )
                out.append(
                    TransactionIn(
                        txn_id=self._next_txn_id(),
                        account_no=account_no,
                        customer_id=customer.customer_id,
                        occurred_at=self._at(
                            days=self._rng.randint(0, 90), hours=self._rng.randint(0, 23)
                        ),
                        amount=parse_money(amount),
                        txn_type=txn_type,
                        counterparty_country=country,
                        counterparty_name=self._faker.company() if country != "BD" else None,
                        channel=self._rng.choice(list(Channel)),
                        branch_code=f"{self._rng.randint(1, 60):04d}",
                    )
                )
        return out

    # ── Injected typologies, each one labelled ───────────────────────

    def inject_structuring(self, customer: CustomerIn) -> list[TransactionIn]:
        """Cash deposits sized just under the threshold, inside the window.

        The classic evasion pattern, spread across branches because a
        customer avoiding attention avoids the same teller twice.
        """
        account_no = self._account_no(customer.customer_id)
        self._ground_truth[account_no] = Typology.STRUCTURING

        threshold = self.settings.ctr_threshold
        count = self.settings.structuring_min_count + self._rng.randint(1, 2)
        # Comfortably inside the band: 85%–98% of the threshold.
        low = str(int(threshold * 85 // 100))
        high = str(int(threshold * 98 // 100))
        # Spaced so the whole run fits in one window.
        spacing = max(self.settings.structuring_window_hours // (count + 1), 1)
        start_hours = self.settings.structuring_window_hours - 8

        return [
            TransactionIn(
                txn_id=self._next_txn_id(),
                account_no=account_no,
                customer_id=customer.customer_id,
                occurred_at=self._at(hours=start_hours - index * spacing),
                amount=self._amount(low, high, round_to="1000"),
                txn_type=TxnType.CASH_DEPOSIT,
                counterparty_country="BD",
                channel=self._rng.choice([Channel.BRANCH, Channel.AGENT]),
                branch_code=f"{self._rng.randint(1, 60):04d}",
                narration="Cash deposit",
            )
            for index in range(count)
        ]

    def inject_rapid_movement(self, customer: CustomerIn) -> list[TransactionIn]:
        """A large inbound wire, almost entirely withdrawn within hours."""
        account_no = self._account_no(customer.customer_id)
        self._ground_truth[account_no] = Typology.RAPID_MOVEMENT

        credit = self._amount("2500000", "8000000", round_to="1000")
        # 94%–98% out: above the configured ratio, with a plausible residual.
        out_share = self._rng.randint(94, 98)
        debit = parse_money((credit * out_share) // 100)

        return [
            TransactionIn(
                txn_id=self._next_txn_id(),
                account_no=account_no,
                customer_id=customer.customer_id,
                occurred_at=self._at(days=3),
                amount=credit,
                txn_type=TxnType.WIRE_IN,
                counterparty_country=self._rng.choice(("AE", "SG", "MY")),
                counterparty_name=self._faker.company(),
                channel=Channel.ONLINE,
                narration="Inward remittance",
            ),
            TransactionIn(
                txn_id=self._next_txn_id(),
                account_no=account_no,
                customer_id=customer.customer_id,
                occurred_at=self._at(days=3, hours=-5),
                amount=debit,
                txn_type=TxnType.CASH_WITHDRAWAL,
                counterparty_country="BD",
                channel=Channel.BRANCH,
                narration="Cash withdrawal",
            ),
        ]

    def inject_high_risk_jurisdiction(self, customer: CustomerIn) -> list[TransactionIn]:
        """Wires to or from a listed jurisdiction."""
        account_no = self._account_no(customer.customer_id)
        self._ground_truth[account_no] = Typology.HIGH_RISK_JURISDICTION
        # Sorted before choosing: iterating a set directly would make the
        # selection depend on hash order, not on the seed.
        country = self._rng.choice(sorted(self.settings.high_risk_country_set))

        return [
            TransactionIn(
                txn_id=self._next_txn_id(),
                account_no=account_no,
                customer_id=customer.customer_id,
                occurred_at=self._at(days=self._rng.randint(1, 20)),
                amount=self._amount("500000", "3000000", round_to="1000"),
                txn_type=self._rng.choice([TxnType.WIRE_IN, TxnType.WIRE_OUT]),
                counterparty_country=country,
                counterparty_name=self._faker.company(),
                channel=Channel.ONLINE,
                narration="Cross-border transfer",
            )
            for _ in range(self._rng.randint(1, 3))
        ]

    def inject_velocity_spike(self, customer: CustomerIn) -> list[TransactionIn]:
        """An abnormal count of small transfers in a single day."""
        account_no = self._account_no(customer.customer_id)
        self._ground_truth[account_no] = Typology.VELOCITY_SPIKE
        count = self.settings.velocity_max_txn_per_day + self._rng.randint(8, 20)

        return [
            TransactionIn(
                txn_id=self._next_txn_id(),
                account_no=account_no,
                customer_id=customer.customer_id,
                # Clustered inside one UTC day, matching the rule's bucket.
                occurred_at=self._at(days=5, hours=-(index * 17) / 60),
                amount=self._amount("20000", "180000", round_to="100"),
                txn_type=TxnType.TRANSFER,
                counterparty_country="BD",
                channel=Channel.ONLINE,
                narration="Fund transfer",
            )
            for index in range(count)
        ]

    def inject_threshold_breach(self, customer: CustomerIn) -> list[TransactionIn]:
        """A single cash deposit above the threshold.

        Reportable and not suspicious. Included deliberately: without it
        the dataset would conflate "reportable" with "suspicious", and the
        measured precision would be flattering nonsense.
        """
        account_no = self._account_no(customer.customer_id)
        self._ground_truth[account_no] = Typology.THRESHOLD_BREACH
        threshold = self.settings.ctr_threshold

        return [
            TransactionIn(
                txn_id=self._next_txn_id(),
                account_no=account_no,
                customer_id=customer.customer_id,
                occurred_at=self._at(days=2),
                amount=self._amount(
                    str(int(threshold * 110 // 100)),
                    str(int(threshold * 400 // 100)),
                    round_to="1000",
                ),
                txn_type=TxnType.CASH_DEPOSIT,
                counterparty_country="BD",
                channel=Channel.BRANCH,
                narration="Cash deposit - business proceeds",
            )
        ]

    def inject_round_amounts(self, customer: CustomerIn) -> list[TransactionIn]:
        """Repeated exact lakh multiples."""
        account_no = self._account_no(customer.customer_id)
        self._ground_truth[account_no] = Typology.ROUND_AMOUNT
        multiple = self.settings.round_amount_multiple
        count = self.settings.round_amount_min_count + self._rng.randint(0, 2)

        return [
            TransactionIn(
                txn_id=self._next_txn_id(),
                account_no=account_no,
                customer_id=customer.customer_id,
                occurred_at=self._at(days=self._rng.randint(5, 85)),
                amount=parse_money(multiple * self._rng.randint(2, 9)),
                txn_type=self._rng.choice([TxnType.TRANSFER, TxnType.CASH_DEPOSIT]),
                counterparty_country="BD",
                channel=Channel.BRANCH,
                narration="Transfer",
            )
            for _ in range(count)
        ]

    # ── Near-miss benign accounts ────────────────────────────────────

    def inject_near_miss(self, customer: CustomerIn) -> tuple[CustomerIn, list[TransactionIn]]:
        """Activity that *looks* suspicious and must not fire a rule.

        Without these, a precision figure measured on this portfolio is
        close to meaningless. Purely benign synthetic traffic never comes
        within sight of a threshold, so every rule trivially avoids it and
        precision reads 1.000 — a number that says more about the
        generator than the engine.

        These accounts sit deliberately just outside each boundary:

        * cash deposits **below** the structuring band floor
        * exactly the permitted number of transactions in a day
        * a large credit whose outflow falls **after** the window
        * untidy large amounts that are not round multiples
        * a benign corridor rather than a listed jurisdiction

        Any hit on one of these is a genuine false positive, and that is
        the point: it makes the boundary tests observable at portfolio
        scale, not just in unit tests. These accounts are **not** recorded
        in ground truth — they are supposed to stay clean.

        The declared income is raised to match the volume, and returned
        alongside the transactions. Without that the account is not a near
        miss at all: moving BDT 80 lakh on a declared BDT 15,000 a month
        *is* an income mismatch, and R007 would be right to fire. Counting
        a correct detection as a false positive would understate the
        engine's precision and teach the wrong lesson from the benchmark.

        :returns: ``(customer_with_coherent_income, transactions)``.
        """
        account_no = self._account_no(customer.customer_id)
        settings = self.settings
        out: list[TransactionIn] = []

        def add(
            amount: Money,
            txn_type: TxnType,
            *,
            days: float = 0,
            hours: float = 0,
            country: str = "BD",
        ) -> None:
            out.append(
                TransactionIn(
                    txn_id=self._next_txn_id(),
                    account_no=account_no,
                    customer_id=customer.customer_id,
                    occurred_at=self._at(days=days, hours=hours),
                    amount=amount,
                    txn_type=txn_type,
                    counterparty_country=country,
                    counterparty_name=self._faker.company() if country != "BD" else None,
                    channel=Channel.BRANCH,
                    branch_code=f"{self._rng.randint(1, 60):04d}",
                    narration="Routine activity",
                )
            )

        # Just BELOW the structuring band floor — frequent, sizeable, legal.
        below_band = parse_money(settings.structuring_floor - Decimal("1000"))
        for index in range(settings.structuring_min_count + 1):
            add(below_band, TxnType.CASH_DEPOSIT, hours=12 + index * 6)

        # Busy but within the daily velocity limit. Three transactions of
        # headroom, not zero: the account also carries ordinary traffic
        # that can land on the same UTC day, and a burst sized to exactly
        # the limit would tip over through that overlap rather than through
        # anything the rule got wrong.
        burst = max(settings.velocity_max_txn_per_day - 3, 1)
        for index in range(burst):
            add(
                self._amount("5000", "40000", round_to="100"),
                TxnType.TRANSFER,
                days=9,
                hours=-(index * 20) / 60,
            )

        # A material credit, but the outflow lands outside the window.
        credit = self._amount("1200000", "2000000", round_to="1000")
        add(credit, TxnType.WIRE_IN, days=30, country="AE")
        add(
            parse_money((credit * 95) // 100),
            TxnType.WIRE_OUT,
            days=30,
            hours=-(settings.rapid_movement_window_hours + 6),
            country="SG",
        )

        # Large but untidy — not multiples, so R006 must stay silent.
        for index in range(settings.round_amount_min_count + 1):
            add(
                parse_money(settings.round_amount_min * 3 + Decimal(self._rng.randint(137, 9973))),
                TxnType.TRANSFER,
                days=40 + index * 4,
            )

        # Declared income raised to cover the volume with margin, so this
        # account is a legitimate high-turnover customer rather than an
        # undeclared-income case. See the docstring.
        gross = sum((txn.amount for txn in out), Decimal("0.00"))
        months = Decimal("3")
        supporting_income = parse_money(
            (
                gross / months / Decimal(settings.income_mismatch_multiplier) * Decimal("1.5")
            ).quantize(Decimal("1"))
        )
        coherent_customer = customer.model_copy(
            update={
                "declared_monthly_income": max(supporting_income, customer.declared_monthly_income),
                "occupation": "Textile Exporter",
            }
        )
        return coherent_customer, out

    # ── Full portfolio ───────────────────────────────────────────────

    def build(
        self,
        *,
        customers: int | None = None,
        suspicious_accounts: int | None = None,
        near_miss_accounts: int | None = None,
    ) -> SyntheticPortfolio:
        """Generate a complete, labelled portfolio.

        Injectors are applied round-robin so every typology is represented
        in proportion. Random selection would leave a typology absent from
        a small run, and recall against a typology with zero instances is
        undefined rather than perfect.

        ``near_miss_accounts`` defaults to half the suspicious count. They
        carry boundary-adjacent benign activity and are excluded from
        ground truth, so any hit on one counts as a false positive — which
        is what makes the precision figure worth quoting.
        """
        total_customers = customers or self.settings.synthetic_customers
        total_suspicious = (
            suspicious_accounts
            if suspicious_accounts is not None
            else self.settings.synthetic_suspicious_accounts
        )
        total_near_miss = (
            near_miss_accounts if near_miss_accounts is not None else total_suspicious // 2
        )

        population = self.make_customers(total_customers)
        transactions = self.make_normal_transactions(population)

        injectors = (
            self.inject_structuring,
            self.inject_rapid_movement,
            self.inject_high_risk_jurisdiction,
            self.inject_velocity_spike,
            self.inject_threshold_breach,
            self.inject_round_amounts,
        )
        # Sampled from an ordered population so selection depends only on
        # the seed. One pool, sampled once, so an account can never be both
        # a planted typology and a near miss.
        pool = self._rng.sample(
            population, min(total_suspicious + total_near_miss, len(population))
        )
        targets, near_misses = pool[:total_suspicious], pool[total_suspicious:]

        for index, customer in enumerate(targets):
            transactions.extend(injectors[index % len(injectors)](customer))

        # A near miss returns a revised customer (its declared income is
        # raised to match the volume), so the population is updated in
        # place — otherwise the portfolio would describe an account the
        # customer record cannot support.
        by_id = {customer.customer_id: customer for customer in population}
        near_miss_accounts_seen: list[str] = []
        for customer in near_misses:
            revised, extra = self.inject_near_miss(customer)
            by_id[revised.customer_id] = revised
            transactions.extend(extra)
            near_miss_accounts_seen.append(self._account_no(revised.customer_id))

        transactions.sort(key=lambda txn: (txn.occurred_at, txn.txn_id))

        return SyntheticPortfolio(
            customers=tuple(by_id[c.customer_id] for c in population),
            transactions=tuple(transactions),
            ground_truth=dict(self._ground_truth),
            near_miss_accounts=tuple(near_miss_accounts_seen),
            as_of=self.as_of,
            seed=self.seed,
        )
