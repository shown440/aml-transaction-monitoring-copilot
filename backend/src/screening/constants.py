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
    #: A transfer whose direction the source system did not state.
    #:
    #: Kept because historical rows carry it, and treated as directionless
    #: everywhere: it is neither a credit nor a debit, and it contributes
    #: no edge to the counterparty graph. Guessing a direction from a sign
    #: that does not exist would put arrows on a laundering diagram that
    #: nobody put there.
    TRANSFER = "transfer"
    #: Account-to-account transfers with a stated direction. These are the
    #: rows that can describe a relationship between two parties, which is
    #: why R010 and R011 exist at all.
    TRANSFER_IN = "transfer_in"
    TRANSFER_OUT = "transfer_out"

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

    @property
    def moves_between_accounts(self) -> bool:
        """Whether this instrument can describe an edge of the graph.

        Wires and directed transfers can: there is an account on the other
        side, and a feed that knows it can say so. Cash and ATM cannot —
        the other side is a counter or a machine, not an account — and
        ``transfer`` carries no direction, so no arrow can be drawn from
        it either.

        Checked explicitly rather than inferred from ``is_credit`` /
        ``is_debit``, because a cash deposit *is* a credit: a row that
        carried a stray counterparty account number would otherwise have
        become an edge, and a relationship invented out of a data-entry
        error is the one failure a graph rule must never produce.
        """
        return self in _ACCOUNT_TO_ACCOUNT_TYPES


_CASH_TYPES = frozenset({TxnType.CASH_DEPOSIT, TxnType.CASH_WITHDRAWAL})
_CREDIT_TYPES = frozenset({TxnType.CASH_DEPOSIT, TxnType.WIRE_IN, TxnType.TRANSFER_IN})
_DEBIT_TYPES = frozenset({TxnType.CASH_WITHDRAWAL, TxnType.WIRE_OUT, TxnType.TRANSFER_OUT})
_ACCOUNT_TO_ACCOUNT_TYPES = frozenset(
    {TxnType.WIRE_IN, TxnType.WIRE_OUT, TxnType.TRANSFER_IN, TxnType.TRANSFER_OUT}
)


@unique
class Channel(StrEnum):
    BRANCH = "branch"
    ATM = "atm"
    ONLINE = "online"
    AGENT = "agent"
    MOBILE = "mobile"
