"""Shared Pydantic base model and annotated types.

Every DTO in every domain inherits :class:`Schema` and uses the money and
timestamp aliases defined here, so the wire contract is identical across
domains rather than re-decided in each one.

The money contract
------------------
A monetary field is declared as :data:`MoneyDecimal`, which

* **rejects ``float`` input** — a JSON number like ``2500000.1`` has
  already lost precision, so it is refused rather than quietly rounded;
* **serialises as an exact decimal string** (``"2500000.00"``), because
  ``JSON.parse`` would turn a bare number straight back into a float;
* travels alongside an integer **minor-unit** field (paisa) that the
  frontend uses for arithmetic.

So an amount is exact in PostgreSQL, exact in Python, exact on the wire
and exact in the browser. That chain is the point.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Annotated, TypeAlias

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
)

from src.common.clock import ensure_utc
from src.common.money import Money, format_money, parse_money

# ── Reusable annotated types ──────────────────────────────────────────

MoneyDecimal: TypeAlias = Annotated[
    Decimal,
    BeforeValidator(parse_money),
    PlainSerializer(lambda value: format(value, "f"), return_type=str, when_used="json"),
    Field(description="Exact decimal amount in major currency units, serialised as a string"),
]

#: Timezone-aware UTC instant.
#:
#: ``AfterValidator``, not ``BeforeValidator``: Pydantic must parse the
#: incoming ISO-8601 string into a ``datetime`` first. A before-validator
#: receives the raw string and ``ensure_utc`` would be handed a ``str``.

UtcDatetime: TypeAlias = Annotated[datetime, AfterValidator(ensure_utc)]

CountryCode: TypeAlias = Annotated[
    str,
    BeforeValidator(lambda v: str(v).strip().upper()),
    Field(min_length=2, max_length=2, pattern=r"^[A-Z]{2}$"),
]

Score: TypeAlias = Annotated[int, Field(ge=0, le=100)]


class Schema(BaseModel):
    """Base for every DTO: immutable, strict, no silent coercion."""

    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        str_strip_whitespace=True,
        validate_assignment=True,
        use_enum_values=False,
        populate_by_name=True,
    )


# ── Display helpers ───────────────────────────────────────────────────


def money_display(amount: Money, symbol: str = "", lakh_crore: bool = True) -> str:
    """Formatted amount for template narratives and log lines.

    Re-exported here so DTO consumers do not reach past the schema layer
    into :mod:`src.common.money`.
    """
    return format_money(amount, symbol=symbol, lakh_crore_grouping=lakh_crore)
