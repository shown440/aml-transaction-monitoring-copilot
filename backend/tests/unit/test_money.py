"""Money arithmetic tests.

Each of these guards a specific way a financial system loses money, and
the first one is the whole reason the module exists.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from src.common.money import (
    MoneyError,
    apply_ratio,
    format_money,
    from_minor,
    is_multiple_of,
    parse_money,
    quantize,
    ratio,
    to_minor,
    total,
)


class TestFloatRejection:
    def test_float_input_is_rejected_outright(self):
        """A float has already lost precision; quantising it hides that.

        ``0.1 + 0.2 == 0.30000000000000004``. Accepting a float here would
        mean the caller's arithmetic was already wrong upstream, and
        rounding it away would make the error invisible rather than fixed.
        """
        with pytest.raises(MoneyError, match="float is not accepted"):
            parse_money(1000000.01)  # type: ignore[arg-type]

    def test_the_bug_this_prevents(self):
        """A threshold test that a float gets wrong and a Decimal gets right.

        Ten amounts of 0.10 sum to exactly 1.00, so a ``>= 1.00`` test must
        pass. In binary floating point the running total is
        0.9999999999999999 and the test *fails* — the aggregate reads as
        below the limit when it is exactly at it.

        The scale is small for legibility; the mechanism is identical at
        BDT 10,00,000, where the consequence is a missed mandatory filing
        rather than a rounding curiosity.
        """
        float_total = 0.0
        for _ in range(10):
            float_total += 0.10

        # The breach is invisible to the float comparison.
        assert float_total < 1.0
        assert float_total != 1.0

        exact_total = total(parse_money("0.10") for _ in range(10))
        assert exact_total == Decimal("1.00")
        assert exact_total >= Decimal("1.00")

    def test_string_and_decimal_are_accepted(self):
        assert parse_money("2500000.50") == Decimal("2500000.50")
        assert parse_money(Decimal("2500000.50")) == Decimal("2500000.50")
        assert parse_money(2500000) == Decimal("2500000.00")


class TestValidation:
    def test_negative_amount_is_rejected(self):
        """Direction is carried by txn_type, never by the sign."""
        with pytest.raises(MoneyError, match="must not be negative"):
            parse_money("-100.00")

    def test_unparseable_string_is_rejected(self):
        with pytest.raises(MoneyError, match="not a valid monetary amount"):
            parse_money("one lakh")

    def test_non_finite_is_rejected(self):
        for value in ("NaN", "Infinity", "-Infinity"):
            with pytest.raises(MoneyError):
                parse_money(value)

    def test_amount_beyond_column_range_is_rejected(self):
        """Caught here rather than as a database error mid-transaction."""
        with pytest.raises(MoneyError, match="exceeds NUMERIC"):
            parse_money("9" * 20)


class TestMinorUnits:
    @pytest.mark.parametrize(
        ("major", "minor"),
        [("0.01", 1), ("1.00", 100), ("1000000.00", 100_000_000), ("2500000.55", 250_000_055)],
    )
    def test_round_trip(self, major, minor):
        assert to_minor(Decimal(major)) == minor
        assert from_minor(minor) == Decimal(major)

    def test_minor_units_stay_inside_javascript_safe_range(self):
        """The browser does money arithmetic on these integers.

        ``Number.MAX_SAFE_INTEGER`` is 9,007,199,254,740,991. The schema's
        ceiling in paisa must stay below it, or the frontend's sums start
        drifting — which is the exact problem minor units exist to avoid.
        """
        from src.constants import MAX_MONEY_MAJOR

        assert to_minor(MAX_MONEY_MAJOR) < 9_007_199_254_740_991

    def test_float_minor_units_are_rejected(self):
        with pytest.raises(MoneyError):
            from_minor(100.5)  # type: ignore[arg-type]


class TestRounding:
    def test_half_up_not_bankers_rounding(self):
        """What a compliance officer gets when checking the figure by hand.

        Python's default is ROUND_HALF_EVEN, which would turn 0.125 into
        0.12 and cause an unexplainable one-paisa discrepancy.
        """
        assert quantize(Decimal("0.125")) == Decimal("0.13")
        assert quantize(Decimal("0.135")) == Decimal("0.14")

    def test_apply_ratio_is_exact(self):
        """Threshold bands must not drift: 1,000,000 x 0.85 = 850,000.00."""
        assert apply_ratio(Decimal("1000000.00"), "0.85") == Decimal("850000.00")
        assert apply_ratio(Decimal("1000000.00"), "0.80") == Decimal("800000.00")


class TestRatio:
    def test_zero_denominator_returns_zero(self):
        """Ordinary input for a rule — an unknown income, an account with
        no credits — not an exceptional condition."""
        assert ratio(Decimal("100.00"), Decimal("0.00")) == Decimal("0")

    def test_precision_is_explicit(self):
        assert ratio(Decimal("1.00"), Decimal("3.00"), places=4) == Decimal("0.3333")


class TestMultiples:
    def test_exact_multiple_detected(self):
        assert is_multiple_of(Decimal("500000.00"), Decimal("100000.00")) is True

    def test_one_paisa_off_is_not_a_multiple(self):
        """The decimal-modulo guarantee. Float ``%`` is not reliable here."""
        assert is_multiple_of(Decimal("500000.01"), Decimal("100000.00")) is False

    def test_zero_multiple_is_rejected(self):
        with pytest.raises(MoneyError):
            is_multiple_of(Decimal("100.00"), Decimal("0.00"))


class TestFormatting:
    @pytest.mark.parametrize(
        ("amount", "expected"),
        [
            ("1234567.00", "12,34,567.00"),
            ("100000.00", "1,00,000.00"),
            ("999.50", "999.50"),
            ("10000000.00", "1,00,00,000.00"),
        ],
    )
    def test_lakh_crore_grouping(self, amount, expected):
        """South Asian 2-2-3 grouping.

        A Bangladeshi compliance officer reads ``12,34,567`` at a glance;
        ``1,234,567`` makes them count digits, which is how a figure gets
        misread into a filing.
        """
        assert format_money(Decimal(amount)) == expected

    def test_western_grouping_available(self):
        assert format_money(Decimal("1234567.00"), lakh_crore_grouping=False) == "1,234,567.00"

    def test_symbol_prefix(self):
        assert format_money(Decimal("1000.00"), symbol="৳") == "৳ 1,000.00"


class TestTotal:
    def test_empty_sum_keeps_the_scale(self):
        """``sum()`` would start from the int 0 and return a scaleless value."""
        assert total([]) == Decimal("0.00")

    def test_sum_is_exact_over_many_terms(self):
        assert total([Decimal("0.01")] * 1000) == Decimal("10.00")


class TestProjectRoot:
    """``BACKEND_ROOT`` is computed by counting parent directories.

    That makes it silently wrong the moment the module moves — and a wrong
    value resolves *outside* the project, so ``DEFAULT_ENV_FILE`` points at
    a path that does not exist and every setting falls back to its default
    with no error. These assertions turn that into a failing test.
    """

    def test_root_contains_the_project_markers(self):
        from src.constants import BACKEND_ROOT

        assert (BACKEND_ROOT / "pyproject.toml").is_file()
        assert (BACKEND_ROOT / "alembic.ini").is_file()
        assert (BACKEND_ROOT / "src").is_dir()

    def test_env_file_path_sits_inside_the_project(self):
        from src.constants import BACKEND_ROOT, DEFAULT_ENV_FILE

        assert DEFAULT_ENV_FILE.parent == BACKEND_ROOT
        assert DEFAULT_ENV_FILE.name == ".env"
