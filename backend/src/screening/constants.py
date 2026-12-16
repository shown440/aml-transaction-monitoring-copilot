"""Transaction vocabulary for the screening domain.

Instrument and channel types, plus the cash / credit / debit sets the
rules classify against. Direction lives in the type, never in the
sign of an amount."""

from __future__ import annotations

from enum import StrEnum, unique


@unique
class TxnType(StrEnum):
    """Transaction instrument. Direction is implied by the type.

    Amounts are always positive; a withdrawal is not a negative deposit.
    Keeping sign out of the amount removes a whole class of rule bug.
    """

    CASH_DEPOSIT = "cash_deposit"
    CASH_WITHDRAWAL = "cash_withdrawal"
    WIRE_IN = "wire_in"
    WIRE_OUT = "wire_out"
    ATM = "atm"
    TRANSFER = "transfer"

    @property
    def is_cash(self) -> bool:
        """Cash instruments only — the CTR universe.

        A wire above the reporting threshold is not a cash transaction
        report event, and conflating the two causes over-filing.
        """
        return self in _CASH_TYPES

    @property
    def is_credit(self) -> bool:
        """Money arriving in the account."""
        return self in _CREDIT_TYPES

    @property
    def is_debit(self) -> bool:
        """Money leaving the account."""
        return self in _DEBIT_TYPES


_CASH_TYPES = frozenset({TxnType.CASH_DEPOSIT, TxnType.CASH_WITHDRAWAL})
_CREDIT_TYPES = frozenset({TxnType.CASH_DEPOSIT, TxnType.WIRE_IN})
_DEBIT_TYPES = frozenset({TxnType.CASH_WITHDRAWAL, TxnType.WIRE_OUT})


@unique
class Channel(StrEnum):
    BRANCH = "branch"
    ATM = "atm"
    ONLINE = "online"
    AGENT = "agent"
    MOBILE = "mobile"
