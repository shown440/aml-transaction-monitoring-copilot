"""The per-account activity baseline a screening run can see.

Why this module exists
----------------------
R005 fires on an abnormal *count* of transactions in one day, and until
this existed "abnormal" meant one number shared by every account in the
bank. That number cannot be right for everyone: a salaried customer with
four transactions a month and a retail merchant with sixty a day are both
measured against it, so the limit is either so low the merchant is an
alert factory or so high the salaried account can be used as a mule
without ever reaching it. The alert that matters is not "many
transactions", it is "many **for this account**".

What it is, and what it refuses to be
-------------------------------------
A frozen, in-memory table of one number per account — the median count of
transactions on the days that account was active — built once per run from
one aggregate query. No session, no clock, no per-account round trip. The
same rule the watchlist and the counterparty graph follow applies here: a
rule that could reach a session could reach the wall clock, and the
reproducibility guarantee rests on it being unable to.

Why the median, and not the mean
--------------------------------
The window the baseline is measured over may contain the very spike being
screened, and it will certainly contain past spikes. A mean absorbs them:
one day of 300 transactions in a 90-day window lifts the mean by more than
three, and a handful of such days quietly raises the limit until the
behaviour that should have fired becomes the account's new normal. A
median does not move at all until *half* the observed days have shifted,
which is the property a baseline needs — and it is why this is safe to
compute over a window that includes the batch rather than needing a
separate, carefully excluded training period.

Where two days sit either side of the middle, the **lower** of them is
taken. A lower median means a lower limit, which means a more sensitive
rule; for a detection control that is the safe direction to round in.

Why only active days count
--------------------------
Days with no transactions are excluded from the median. Including them
would collapse almost every retail account's baseline to zero — most
accounts are idle on most days — and a baseline of zero makes the learned
limit meaningless, because any multiple of zero is still zero. The count
of active days is published with the baseline so an analyst can see how
much history the number rests on.

Why it never *raises* the floor alone
-------------------------------------
The learned limit is combined with the configured absolute limit by taking
the larger of the two, never by replacing it. An account whose median is
two cannot be put on a four-transaction hair trigger by arithmetic; the
configured floor is the point below which nothing fires, whatever the
baseline says. An account whose median is sixty gets the headroom its
history earns.

New and thin accounts
---------------------
An account with fewer than ``velocity_baseline_min_days`` active days has
no usable baseline, and the rule falls back to the absolute limit rather
than inventing one from three days of data. The fallback is stated in the
evidence, so "this fired on the absolute limit" and "this fired on learned
behaviour" are never confused when the alert is reviewed months later.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_CEILING, Decimal
from statistics import median_low
from typing import Self

from src.common.clock import day_bucket, ensure_utc
from src.config import Settings
from src.screening.schemas import TransactionIn

__all__ = ["SCOPE_NOTE", "AccountBaseline", "BaselineSnapshot", "VelocityLimit"]

#: The limitation every baseline-derived finding carries, in the finding.
#:
#: A constant, so it is stable across runs and safe inside hashed
#: evidence. The per-account numbers behind it — the median, the active
#: day count — are account-level facts and go in the evidence directly.
SCOPE_NOTE: str = (
    "the baseline is the median count of transactions on this account's active days "
    "within the look-back window; days with no activity are excluded, and history the "
    "window does not reach is absent rather than known to be quiet"
)


@dataclass(frozen=True, slots=True)
class VelocityLimit:
    """The limit R005 applies to one account, and where it came from.

    Returned as a value rather than a bare integer because the rule has to
    publish *why* the limit is what it is. An alert that says "47 exceeds
    40" is unreviewable; one that says "47 exceeds 40, which is this
    account's median of 8 times a multiplier of 5, floored at the
    configured 40" can be argued with — which is the whole point of
    evidence.
    """

    #: The count a day must strictly exceed to fire.
    limit: int
    #: ``"baseline"`` when the learned figure set the limit, ``"absolute"``
    #: when the configured floor did, ``"insufficient_history"`` when there
    #: was not enough history to learn from at all.
    basis: str
    #: ``None`` when no baseline was available for this account.
    median_daily_count: int | None
    active_days: int
    window_days: int
    multiplier: Decimal
    #: The configured absolute limit, always reported alongside.
    floor: int
    #: ``"history"`` when the baseline came from the stored transaction
    #: table, ``"run"`` when it was derived from the batch being screened.
    #: A reviewer needs to know which: a run-derived baseline saw only the
    #: data in that one call.
    source: str

    @property
    def is_learned(self) -> bool:
        return self.basis == "baseline"

    def as_evidence(self) -> dict[str, object]:
        """The limit's provenance, shaped for an evidence payload.

        Every value is a primitive and the ``Decimal`` is rendered as a
        plain string: evidence is hashed, and a float repr that differs by
        platform would make a correctly reproduced alert look tampered
        with.
        """
        return {
            "daily_limit": self.limit,
            "limit_basis": self.basis,
            "baseline_median_txn_per_day": self.median_daily_count,
            "baseline_active_days": self.active_days,
            "baseline_window_days": self.window_days,
            "baseline_multiplier": format(self.multiplier, "f"),
            "absolute_limit": self.floor,
            "baseline_source": self.source,
            "baseline_scope": SCOPE_NOTE,
        }


@dataclass(frozen=True, slots=True)
class AccountBaseline:
    """What one account's ordinary day looks like.

    Deliberately small. It holds the decided figure and the evidence for
    it, not the raw per-day counts: keeping those would make the snapshot
    grow with the window length times the account count, for data no rule
    reads.
    """

    account_no: str
    #: Median transactions on the account's active days. Never negative.
    median_daily_count: int
    #: How many days inside the window had at least one transaction.
    active_days: int
    #: The busiest day seen inside the window, for context in the evidence.
    busiest_daily_count: int

    @classmethod
    def from_counts(cls, account_no: str, counts: Iterable[int]) -> Self:
        active = [count for count in counts if count > 0]
        if not active:
            return cls(
                account_no=account_no,
                median_daily_count=0,
                active_days=0,
                busiest_daily_count=0,
            )
        return cls(
            account_no=account_no,
            # ``median_low`` rather than ``median``: see "Why the median"
            # in the module docstring. It also keeps the figure an int,
            # which an averaged pair of middle values would not.
            median_daily_count=int(median_low(sorted(active))),
            active_days=len(active),
            busiest_daily_count=max(active),
        )


@dataclass(frozen=True, slots=True)
class BaselineSnapshot:
    """The baselines in force for one screening run.

    ``accounts`` holds only the accounts the run asked about. An account
    missing from the mapping is one with no history inside the window,
    which is treated exactly like an account with too little of it.
    """

    as_of: datetime
    window_days: int
    accounts: Mapping[str, AccountBaseline]
    #: Where the per-day counts were read from. Published in the evidence
    #: of every alert the baseline shaped.
    source: str = "history"

    # ── Construction ─────────────────────────────────────────────────

    @classmethod
    def from_daily_counts(
        cls,
        rows: Iterable[tuple[str, str, int]],
        *,
        as_of: datetime,
        window_days: int,
        source: str = "history",
    ) -> Self:
        """Build from ``(account_no, day, transactions_that_day)`` rows.

        Rows are **summed** per ``(account, day)`` before the median is
        taken, so the same calendar day arriving from two sources — part
        already stored, part still in the batch being screened — counts as
        one busy day rather than two quiet ones. Getting that wrong would
        understate the median on exactly the accounts whose activity is
        being ingested in pieces.

        Two linear passes and no sort beyond the per-account median.
        """
        per_day: Counter[tuple[str, str]] = Counter()
        for account_no, day, count in rows:
            per_day[(account_no, day)] += int(count)

        grouped: dict[str, list[int]] = {}
        for (account_no, _day), count in per_day.items():
            grouped.setdefault(account_no, []).append(count)

        return cls(
            as_of=ensure_utc(as_of),
            window_days=window_days,
            accounts={
                account_no: AccountBaseline.from_counts(account_no, counts)
                for account_no, counts in grouped.items()
            },
            source=source,
        )

    @classmethod
    def from_transactions(
        cls,
        transactions: Iterable[TransactionIn],
        *,
        as_of: datetime,
        window_days: int,
    ) -> Self:
        """Derive the baseline from the transactions being screened.

        This is what keeps the pure path whole. The rules-only endpoint,
        the benchmark and every unit test get behavioural velocity with no
        database and no extra wiring, from exactly the data they passed in
        — the same arrangement the counterparty graph uses.

        **It is narrower, and says so.** A run-derived baseline knows only
        the batch, so an account whose history sits in the database but
        not in this call looks thin and falls back to the absolute limit.
        The snapshot is marked ``source="run"`` and every alert it shapes
        carries that word, so nobody reads a batch-derived median as the
        account's whole history.

        Buckets are keyed with :func:`day_bucket`, the same UTC day the
        rule reports, so the baseline and the day it is compared against
        can never mean different 24 hours.
        """
        cutoff = ensure_utc(as_of) - timedelta(days=window_days)
        tally: Counter[tuple[str, str]] = Counter()
        for txn in transactions:
            moment = ensure_utc(txn.occurred_at)
            if moment < cutoff:
                continue
            tally[(txn.account_no, day_bucket(moment))] += 1

        return cls.from_daily_counts(
            ((account_no, day, count) for (account_no, day), count in tally.items()),
            as_of=as_of,
            window_days=window_days,
            source="run",
        )

    @classmethod
    def empty(cls, *, as_of: datetime, window_days: int) -> Self:
        """A snapshot that learned nothing.

        Distinct from ``None``. ``None`` on a context means *no baseline
        was supplied*, and R005 then applies the absolute limit as it
        always did; an empty snapshot means the look-back genuinely found
        no history, which reaches the same limit by an honest route and
        says so in the evidence.
        """
        return cls(as_of=ensure_utc(as_of), window_days=window_days, accounts={}, source="empty")

    # ── The decision ─────────────────────────────────────────────────

    def limit_for(self, account_no: str, settings: Settings) -> VelocityLimit:
        """The count a single day on this account must exceed to fire.

        The whole policy lives here rather than in the rule, so it can be
        asserted directly in a unit test without building a transaction
        batch, and so a second rule that one day wants a behavioural limit
        does not reimplement the arithmetic a little differently.
        """
        floor = settings.velocity_max_txn_per_day
        multiplier = Decimal(str(settings.velocity_baseline_multiplier))
        minimum_days = settings.velocity_baseline_min_days

        baseline = self.accounts.get(account_no)
        if baseline is None or baseline.active_days < minimum_days:
            return VelocityLimit(
                limit=floor,
                basis="insufficient_history",
                median_daily_count=None if baseline is None else baseline.median_daily_count,
                active_days=0 if baseline is None else baseline.active_days,
                window_days=self.window_days,
                multiplier=multiplier,
                floor=floor,
                source=self.source,
            )

        # ``ROUND_CEILING`` so a median of 8 at a multiplier of 4.5 asks
        # for 37, not 36: rounding a detection limit down would fire on a
        # day the policy, read literally, permits.
        learned = int(
            (Decimal(baseline.median_daily_count) * multiplier).to_integral_value(
                rounding=ROUND_CEILING
            )
        )
        # The larger of the two, never a replacement — see "Why it never
        # raises the floor alone" in the module docstring.
        limit = max(floor, learned)
        return VelocityLimit(
            limit=limit,
            basis="baseline" if learned > floor else "absolute",
            median_daily_count=baseline.median_daily_count,
            active_days=baseline.active_days,
            window_days=self.window_days,
            multiplier=multiplier,
            floor=floor,
            source=self.source,
        )
