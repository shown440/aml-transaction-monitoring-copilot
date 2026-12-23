"""R005's learned per-account baseline.

Why this suite exists separately from ``test_rules.py``
------------------------------------------------------
The velocity boundary tests there assert the *absolute* limit, and they
pass no baseline at all — which is the configuration every alert raised
before baselining existed was screened under, and which must keep working
unchanged. This suite asserts the other half: that an account measured
against its own history gets a different, defensible answer.

The arithmetic is tested directly on the snapshot
-------------------------------------------------
``BaselineSnapshot.limit_for`` is where the policy lives, so most of what
follows asserts it without building a transaction at all. A limit rule
whose only test is "an alert came out" cannot tell a median of eight from
a median of nine, and those are the numbers a tuning argument turns on.
"""

from __future__ import annotations

import pytest

from src.common.hashing import canonical_json
from src.screening.baseline import AccountBaseline, BaselineSnapshot
from src.screening.constants import TxnType
from tests.conftest import ACCOUNT, AS_OF

# ══════════════════════════════════════════════════════════════════════
#  The baseline figure itself
# ══════════════════════════════════════════════════════════════════════


class TestAccountBaseline:
    def test_idle_days_are_excluded(self):
        """Including them collapses almost every baseline to zero.

        Most retail accounts are idle on most days, and a baseline of zero
        makes the learned limit meaningless: any multiple of zero is zero.
        """
        baseline = AccountBaseline.from_counts(ACCOUNT, [0, 0, 0, 4, 6, 8])
        assert baseline.active_days == 3
        assert baseline.median_daily_count == 6

    def test_an_account_with_no_activity_has_no_baseline(self):
        baseline = AccountBaseline.from_counts(ACCOUNT, [0, 0])
        assert baseline.active_days == 0
        assert baseline.median_daily_count == 0
        assert baseline.busiest_daily_count == 0

    def test_the_lower_of_two_middle_values_wins(self):
        """Four active days: the median is the lower pair member, not 5.5.

        A lower median is a lower limit is a more sensitive rule, which is
        the safe direction for a detection control to round in. It also
        keeps the figure an integer, which an averaged pair would not.
        """
        baseline = AccountBaseline.from_counts(ACCOUNT, [2, 4, 7, 9])
        assert baseline.median_daily_count == 4

    def test_one_spike_does_not_move_the_median(self):
        """The property the whole design rests on.

        A mean over these fourteen days is above 25; the median is 3. A
        baseline that absorbed spikes would raise its own limit every time
        the behaviour it exists to catch recurred.
        """
        counts = [3] * 13 + [300]
        baseline = AccountBaseline.from_counts(ACCOUNT, counts)
        assert baseline.median_daily_count == 3
        assert baseline.busiest_daily_count == 300


# ══════════════════════════════════════════════════════════════════════
#  The limit decision
# ══════════════════════════════════════════════════════════════════════


def _snapshot(counts: list[int], *, window_days: int = 90) -> BaselineSnapshot:
    """A snapshot holding one account with the given per-day counts."""
    return BaselineSnapshot.from_daily_counts(
        [(ACCOUNT, f"2026-05-{day + 1:02d}", count) for day, count in enumerate(counts)],
        as_of=AS_OF,
        window_days=window_days,
    )


class TestLimitFor:
    def test_a_thin_account_falls_back_to_the_absolute_limit(self, settings):
        """Three days of history is not a behavioural profile."""
        applied = _snapshot([5, 5, 5]).limit_for(ACCOUNT, settings)
        assert applied.basis == "insufficient_history"
        assert applied.limit == settings.velocity_max_txn_per_day
        assert applied.active_days == 3
        assert not applied.is_learned

    def test_an_unknown_account_falls_back_too(self, settings):
        applied = _snapshot([5] * 20).limit_for("ACC-NOT-IN-RUN", settings)
        assert applied.basis == "insufficient_history"
        assert applied.limit == settings.velocity_max_txn_per_day
        assert applied.median_daily_count is None

    def test_a_busy_account_earns_headroom(self, settings):
        """A merchant with a median of 60 is not an alert at 61.

        This is the false positive the absolute limit produced, and the
        reason the rule was listed as a known gap.
        """
        applied = _snapshot([60] * 30).limit_for(ACCOUNT, settings)
        assert applied.is_learned
        assert applied.median_daily_count == 60
        # 60 x the default multiplier of 4.
        assert applied.limit == 240

    def test_a_quiet_account_is_never_put_below_the_floor(self, settings):
        """4 x a median of 2 is 8, and 8 is below the configured 15.

        Taking the larger of the two is what makes the floor a floor. An
        account cannot be put on a hair trigger by arithmetic.
        """
        applied = _snapshot([2] * 30).limit_for(ACCOUNT, settings)
        assert applied.basis == "absolute"
        assert applied.limit == settings.velocity_max_txn_per_day
        assert applied.median_daily_count == 2

    def test_the_multiple_rounds_up(self, settings):
        """A median of 7 at 4.5x asks for 32, not 31.

        Rounding a detection limit down would fire on a day the policy,
        read literally, permits.
        """
        tuned = settings.model_copy(update={"velocity_baseline_multiplier": 4.5})
        applied = _snapshot([7] * 30).limit_for(ACCOUNT, tuned)
        assert applied.limit == 32

    def test_the_minimum_day_count_is_configurable(self, settings):
        tuned = settings.model_copy(update={"velocity_baseline_min_days": 3})
        applied = _snapshot([60, 60, 60]).limit_for(ACCOUNT, tuned)
        assert applied.is_learned
        assert applied.limit == 240

    def test_the_evidence_explains_the_number(self, settings):
        """An alert that says "47 exceeds 40" is unreviewable.

        Every figure behind the limit reaches the evidence, and the
        multiplier reaches it as a string: evidence is hashed, and a float
        repr that differs by platform would make a correctly reproduced
        alert look tampered with.
        """
        evidence = _snapshot([60] * 30).limit_for(ACCOUNT, settings).as_evidence()
        assert evidence["daily_limit"] == 240
        assert evidence["limit_basis"] == "baseline"
        assert evidence["baseline_median_txn_per_day"] == 60
        assert evidence["baseline_active_days"] == 30
        assert evidence["baseline_window_days"] == 90
        assert evidence["baseline_multiplier"] == "4.0"
        assert evidence["absolute_limit"] == settings.velocity_max_txn_per_day
        assert evidence["baseline_source"] == "history"
        assert isinstance(evidence["baseline_scope"], str)
        assert not any(isinstance(value, float) for value in evidence.values())


# ══════════════════════════════════════════════════════════════════════
#  Construction
# ══════════════════════════════════════════════════════════════════════


class TestConstruction:
    def test_the_same_day_from_two_sources_is_one_day(self):
        """Five in the morning plus seven this afternoon is a day of twelve.

        Recording them as two days of five and seven would understate the
        median on exactly the accounts whose activity arrives in pieces.
        """
        snapshot = BaselineSnapshot.from_daily_counts(
            [(ACCOUNT, "2026-05-01", 5), (ACCOUNT, "2026-05-01", 7)],
            as_of=AS_OF,
            window_days=90,
        )
        baseline = snapshot.accounts[ACCOUNT]
        assert baseline.active_days == 1
        assert baseline.median_daily_count == 12

    def test_an_empty_snapshot_is_not_a_missing_one(self, settings):
        """``empty`` is a statement; ``None`` on a context is an absence."""
        snapshot = BaselineSnapshot.empty(as_of=AS_OF, window_days=90)
        assert snapshot.accounts == {}
        assert snapshot.source == "empty"
        assert snapshot.limit_for(ACCOUNT, settings).limit == settings.velocity_max_txn_per_day

    def test_a_run_derived_baseline_buckets_by_utc_day(self, txn):
        """The same bucket the rule reports, so the two cannot disagree."""
        transactions = [
            txn("1000.00", TxnType.TRANSFER, hours_ago=hours, txn_id=f"B{hours}")
            for hours in (0, 1, 2, 25, 26, 50)
        ]
        snapshot = BaselineSnapshot.from_transactions(transactions, as_of=AS_OF, window_days=90)
        assert snapshot.source == "run"
        # AS_OF is midday, so 0-2 hours ago is today, 25-26 is yesterday,
        # 50 is the day before.
        assert snapshot.accounts[ACCOUNT].active_days == 3
        assert snapshot.accounts[ACCOUNT].median_daily_count == 2

    def test_transactions_older_than_the_window_are_ignored(self, txn):
        transactions = [
            txn("1000.00", TxnType.TRANSFER, hours_ago=hours, txn_id=f"W{hours}")
            for hours in (0, 24 * 100)
        ]
        snapshot = BaselineSnapshot.from_transactions(transactions, as_of=AS_OF, window_days=90)
        assert snapshot.accounts[ACCOUNT].active_days == 1


# ══════════════════════════════════════════════════════════════════════
#  The rule, end to end
# ══════════════════════════════════════════════════════════════════════


def _day_of(count: int, *, txn, day_offset: int, prefix: str) -> list:
    """``count`` transfers inside one UTC day, ``day_offset`` days back.

    The spacing is derived from the count rather than fixed, so a day of
    241 transactions stays inside its ten-hour span. A fixed increment
    would push a large day across midnight UTC, split it into two
    half-days, and quietly test something other than what the test says —
    the exact bucketing trap R005's own evidence exists to make visible.
    """
    spacing = 10 / max(count, 1)
    return [
        txn(
            "50000.00",
            TxnType.TRANSFER,
            hours_ago=day_offset * 24 + index * spacing,
            txn_id=f"{prefix}-{day_offset}-{index}",
        )
        for index in range(count)
    ]


class TestR005WithABaseline:
    def test_a_merchants_ordinary_day_no_longer_fires(self, screen, txn, settings):
        """60 transactions a day, every day: the false positive that was.

        The absolute limit of 15 fires on every one of these days. The
        learned limit of 240 does not fire on any of them, which is the
        correct answer about an account doing exactly what it always does.
        """
        transactions = _day_of(60, txn=txn, day_offset=0, prefix="M")
        baseline = _snapshot([60] * 30)

        assert "R005" in (screen(transactions).rule_ids or [])
        quiet = screen(transactions, baseline=baseline)
        assert quiet is None or "R005" not in quiet.rule_ids

    def test_the_same_merchant_still_fires_on_a_real_spike(self, screen, txn, settings):
        """241 on an account whose median day is 60. Four times normal."""
        transactions = _day_of(241, txn=txn, day_offset=0, prefix="S")
        alert = screen(transactions, baseline=_snapshot([60] * 30))
        assert alert is not None
        hit = next(h for h in alert.rule_hits if h.rule_id == "R005")
        assert hit.evidence["txn_count"] == 241
        assert hit.evidence["daily_limit"] == 240
        assert hit.evidence["limit_basis"] == "baseline"
        assert hit.evidence["baseline_median_txn_per_day"] == 60
        assert hit.evidence["exceeded_by"] == 1

    def test_a_mule_account_is_caught_by_the_floor(self, screen, txn, settings):
        """A median of 2, sixteen transactions today.

        16 beats the absolute 15, and the learned figure of 8 is below the
        floor, so the floor is what fires. The evidence says so, which is
        how a reviewer tells this apart from a behavioural finding.
        """
        transactions = _day_of(16, txn=txn, day_offset=0, prefix="Q")
        alert = screen(transactions, baseline=_snapshot([2] * 30))
        assert alert is not None
        hit = next(h for h in alert.rule_hits if h.rule_id == "R005")
        assert hit.evidence["limit_basis"] == "absolute"
        assert hit.evidence["daily_limit"] == settings.velocity_max_txn_per_day

    def test_a_new_account_is_screened_on_the_absolute_limit(self, screen, txn, settings):
        """Three days of history cannot excuse a spike on day four."""
        transactions = _day_of(60, txn=txn, day_offset=0, prefix="N")
        alert = screen(transactions, baseline=_snapshot([60, 60, 60]))
        assert alert is not None
        hit = next(h for h in alert.rule_hits if h.rule_id == "R005")
        assert hit.evidence["limit_basis"] == "insufficient_history"
        assert hit.evidence["daily_limit"] == settings.velocity_max_txn_per_day

    def test_no_baseline_at_all_behaves_exactly_as_before(self, screen, txn, settings):
        """The degradation path, asserted rather than assumed.

        A profiling query that fails must leave R005 blunt, not silent.
        """
        transactions = _day_of(16, txn=txn, day_offset=0, prefix="D")
        hit = next(h for h in screen(transactions).rule_hits if h.rule_id == "R005")
        assert hit.evidence["daily_limit"] == settings.velocity_max_txn_per_day
        assert hit.evidence["baseline_source"] == "empty"
        assert hit.evidence["baseline_median_txn_per_day"] is None

    def test_the_evidence_stays_hashable(self, screen, txn):
        """Everything the baseline adds survives canonical JSON.

        A float anywhere in here is refused outright, and the rule would
        raise on the first alert it tried to hash rather than on this
        line.
        """
        transactions = _day_of(241, txn=txn, day_offset=0, prefix="H")
        hit = next(
            h
            for h in screen(transactions, baseline=_snapshot([60] * 30)).rule_hits
            if h.rule_id == "R005"
        )
        assert canonical_json(hit.evidence)


@pytest.mark.parametrize(
    ("median", "multiplier", "expected"),
    [
        (8, 1.0, 15),  # 8 x 1 is below the floor of 15.
        (8, 2.0, 16),
        (8, 4.0, 32),
        (100, 4.0, 400),
    ],
)
def test_the_limit_is_the_larger_of_the_two(settings, median, multiplier, expected):
    """The ``AND`` of the two limits, read off the table it describes."""
    tuned = settings.model_copy(update={"velocity_baseline_multiplier": multiplier})
    assert _snapshot([median] * 30).limit_for(ACCOUNT, tuned).limit == expected


def test_the_window_is_carried_into_the_evidence(settings):
    """A reviewer needs the window the median was measured over."""
    applied = _snapshot([60] * 30, window_days=30).limit_for(ACCOUNT, settings)
    assert applied.window_days == 30
    assert applied.as_evidence()["baseline_window_days"] == 30
