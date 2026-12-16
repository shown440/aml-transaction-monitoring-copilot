"""Monetary arithmetic. The only module in the backend allowed to do it.

Why this module exists at all
----------------------------
``float`` cannot represent ``0.1`` exactly, so ``0.1 + 0.2 == 0.30000000000000004``.
Summed over a few thousand transactions that drift becomes visible, and on
a *reporting threshold* it is not a cosmetic problem: an amount stored as
``999999.9999999999`` fails a ``>= 1000000`` test that it should pass, and
the institution misses a mandatory filing.

So, end to end:

=============  ====================================================
Layer          Representation
=============  ====================================================
PostgreSQL     ``NUMERIC(20, 2)`` — exact decimal, never ``float8``
Python         ``decimal.Decimal``, quantised to 2 places
JSON / API     integer **paisa** (``amount_minor``) + display string
TypeScript     ``number`` of paisa — integers, so no drift
=============  ====================================================

Rounding is ``ROUND_HALF_UP`` throughout: it is what financial reporting
expects, and unlike Python's default ``ROUND_HALF_EVEN`` it is what a
compliance officer gets when they check the figure by hand.
"""

from __future__ import annotations

from collections.abc import Iterable
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Final, TypeAlias

from src.constants import MAX_MONEY_MAJOR, MINOR_UNITS_PER_MAJOR, MONEY_QUANT

#: A monetary amount in major units (taka), exact to two decimal places.
Money: TypeAlias = Decimal

ZERO: Final[Money] = Decimal("0.00")
_MINOR: Final[Decimal] = Decimal(MINOR_UNITS_PER_MAJOR)


class MoneyError(ValueError):
    """Raised when a value cannot be a valid monetary amount."""


def quantize(amount: Decimal) -> Money:
    """Snap a ``Decimal`` to exactly two decimal places, half-up."""
    return amount.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


def parse_money(value: Decimal | int | str) -> Money:
    """Coerce an external value into an exact two-place ``Decimal``.

    ``float`` is rejected on purpose rather than converted. Accepting one
    would mean the caller had already lost precision upstream, and silently
    quantising that loss away is how a wrong figure reaches a filing.

    :raises MoneyError: on a float, an unparseable string, a negative
        amount, a non-finite value, or an amount past the column's range.
    """
    if isinstance(value, float):
        raise MoneyError(
            "float is not accepted for a monetary amount — pass a string, "
            "int or Decimal (binary floating point cannot hold 0.01 exactly)"
        )
    try:
        amount = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except (InvalidOperation, ArithmeticError) as exc:
        raise MoneyError(f"not a valid monetary amount: {value!r}") from exc

    if not amount.is_finite():
        raise MoneyError(f"monetary amount must be finite, got {value!r}")
    if amount < 0:
        raise MoneyError(
            f"monetary amount must not be negative, got {amount}; "
            "direction is carried by txn_type, not by the sign"
        )
    if amount > MAX_MONEY_MAJOR:
        raise MoneyError(f"monetary amount {amount} exceeds NUMERIC(20, 2) range")
    return quantize(amount)


def to_minor(amount: Money) -> int:
    """Major units → integer minor units (taka → paisa).

    This is the form every amount takes on the wire. An integer survives
    JSON, JavaScript and addition without drifting.
    """
    return int(quantize(amount) * _MINOR)


def from_minor(minor: int) -> Money:
    """Integer minor units → major units (paisa → taka)."""
    if not isinstance(minor, int) or isinstance(minor, bool):
        raise MoneyError(f"minor units must be an int, got {type(minor).__name__}")
    return quantize(Decimal(minor) / _MINOR)


def total(amounts: Iterable[Money]) -> Money:
    """Exact sum. ``sum()`` would start from the ``int`` 0 and lose the scale."""
    return quantize(sum(amounts, start=ZERO))


def ratio(numerator: Money, denominator: Money, *, places: int = 4) -> Decimal:
    """Exact ratio of two amounts, rounded to ``places``.

    Returns ``0`` on a zero denominator rather than raising: rules call
    this on customer data where a zero (an unknown declared income, an
    account with no credits) is ordinary, not exceptional. Each caller
    decides what a zero ratio means for its own rule.
    """
    if denominator == 0:
        return Decimal("0")
    quant = Decimal(1).scaleb(-places)
    return (numerator / denominator).quantize(quant, rounding=ROUND_HALF_UP)


def apply_ratio(amount: Money, factor: Decimal | str | int) -> Money:
    """Multiply an amount by a ratio, exactly.

    Used for threshold bands — ``threshold * 0.85`` — where a ``float``
    factor would reintroduce exactly the drift this module prevents.
    """
    return quantize(amount * (factor if isinstance(factor, Decimal) else Decimal(str(factor))))


def is_multiple_of(amount: Money, multiple: Money) -> bool:
    """``True`` when ``amount`` is an exact multiple of ``multiple``.

    Backs R006. ``Decimal`` modulo is exact, so ``500000.00 % 100000.00``
    is a clean zero where the float equivalent is not reliably so.
    """
    if multiple <= 0:
        raise MoneyError("multiple must be positive")
    return quantize(amount) % quantize(multiple) == 0


def format_money(
    amount: Money,
    *,
    symbol: str = "",
    lakh_crore_grouping: bool = True,
) -> str:
    """Human-readable amount, for logs and template narratives only.

    ``lakh_crore_grouping`` renders the South Asian 2-2-3 pattern
    (``12,34,567.00``) rather than ``1,234,567.00``. A Bangladeshi
    compliance officer reads the former at a glance; the latter makes them
    count digits, which is how a figure gets misread in a filing.

    Never parse this back. ``parse_money`` takes the raw value.
    """
    amount = quantize(amount)
    integral, _, fraction = f"{amount:f}".partition(".")
    fraction = fraction or "00"

    if not lakh_crore_grouping:
        grouped = f"{int(integral):,}"
    else:
        head, tail = integral[:-3], integral[-3:]
        if head:
            pairs: list[str] = []
            while len(head) > 2:
                pairs.insert(0, head[-2:])
                head = head[:-2]
            if head:
                pairs.insert(0, head)
            grouped = ",".join([*pairs, tail])
        else:
            grouped = tail

    prefix = f"{symbol} " if symbol else ""
    return f"{prefix}{grouped}.{fraction}"
