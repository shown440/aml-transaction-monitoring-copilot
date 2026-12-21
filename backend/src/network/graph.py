"""The counterparty graph a screening run can see, built once per run.

Why this module exists
----------------------
Every rule from R001 to R009 reads **one account's** history. That is the
right shape for nine of them and a structural blind spot for the tenth: a
laundering ring is a pattern *between* accounts, and each member can sit
comfortably under every per-account threshold while the ring as a whole
moves a fortune. R010 and R011 need a view no :class:`RuleContext` of a
single account can provide.

What it is, and what it refuses to be
-------------------------------------
A frozen, in-memory, directed multigraph of transfers — nothing more. No
database session, no query, no clock. The same guarantee the watchlist
snapshot gives applies here: a rule that could reach a session could reach
the wall clock, and the determinism claim rests on it being unable to.

**Edges come from account numbers, never from names.** Matching parties by
name would merge every customer sharing one into a single node, and a ring
invented out of a common surname is worse than no ring at all — it is a
false accusation with a diagram attached.

**The graph is only as wide as the run.** It is built from the
transactions being screened, so an account whose counterparties were not
part of this run has no edges to them. This is the honest limitation of
doing graph detection without a graph store, and both rules state the
scope they were given in their evidence rather than implying they looked
at the whole bank.

Mirrored transfers
------------------
An internal transfer appears twice in a portfolio feed: as a debit on the
sender with the receiver as counterparty, and as a credit on the receiver
with the sender as counterparty. Counted naively that is two edges for one
movement of money, which would double every flow total a rule reports. The
builder therefore de-duplicates on the full signature of a movement —
source, target, amount and instant — keeping the lowest transaction id so
the choice is stable across runs.

The cost is stated plainly: two genuinely distinct transfers of the same
amount between the same pair at the same instant collapse into one edge. A
graph that under-counts flow is the safe direction to err in, because the
alternative is a rule reporting money that never moved.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Self

from src.common.clock import ensure_utc
from src.common.money import Money, total
from src.screening.schemas import TransactionIn

__all__ = ["SCOPE_NOTE", "Edge", "NetworkSnapshot"]

#: The limitation every network finding carries, in the finding itself.
#:
#: A constant, so it is stable across runs and safe inside hashed
#: evidence. The *numbers* behind it — how many accounts and transfers
#: the graph held — are run-level context and are reported on the run,
#: because they change as data arrives and would otherwise make a
#: correctly reproduced alert look irreproducible.
SCOPE_NOTE: str = (
    "the graph covers transfers between accounts screened in this run, built from "
    "counterparty account numbers only; a relationship the run did not see is absent "
    "rather than ruled out"
)


@dataclass(frozen=True, slots=True)
class Edge:
    """One movement of money from one account to another.

    Frozen, and built from primitives a rule can place straight into an
    evidence payload: account numbers, an exact decimal amount and an
    instant. Nothing here is an ORM object, so nothing can lazy-load and
    nothing can be mutated by the rule that reads it.
    """

    txn_id: str
    source: str
    target: str
    amount: Money
    occurred_at: datetime

    @property
    def signature(self) -> tuple[str, str, str, datetime]:
        """What makes two rows the same movement of money.

        The amount is compared as a string rather than as a ``Decimal``:
        ``Decimal("1000") == Decimal("1000.00")`` is true, but the two
        reach an evidence payload differently, and a de-duplication key
        that depends on trailing zeros is a bug waiting for a feed that
        formats them differently.
        """
        return (self.source, self.target, f"{self.amount:.2f}", self.occurred_at)


@dataclass(frozen=True, slots=True)
class NetworkSnapshot:
    """The graph in force for one screening run.

    ``edges`` is ordered by instant then transaction id. Both rules walk
    it, and an unstable order would change which cycle a bounded search
    finds first — which would change the evidence, the evidence hash and
    therefore the alert id, for an account whose data had not changed.
    """

    as_of: datetime
    edges: tuple[Edge, ...]
    #: Edges leaving each account, in the same order as ``edges``.
    out_edges: Mapping[str, tuple[Edge, ...]]
    #: Edges arriving at each account.
    in_edges: Mapping[str, tuple[Edge, ...]]
    #: Accounts that appear in the run, whether or not they have edges.
    accounts_in_scope: int
    transactions_in_scope: int
    #: Transfers that could not become an edge because the source system
    #: did not supply a counterparty account. Reported in the evidence so
    #: "no ring found" is never mistaken for "no ring exists".
    unlinked_transfers: int

    # ── Construction ─────────────────────────────────────────────────

    @classmethod
    def from_transactions(cls, transactions: Iterable[TransactionIn], *, as_of: datetime) -> Self:
        """Build the graph from the transactions being screened.

        One pass to collect candidate edges, one sort, one pass to index
        them by endpoint. Linear in the number of transactions apart from
        the sort, and it happens once per run rather than once per account.
        """
        reference = ensure_utc(as_of)
        candidates: dict[tuple[str, str, str, datetime], Edge] = {}
        accounts: set[str] = set()
        counted = 0
        unlinked = 0

        for txn in transactions:
            counted += 1
            accounts.add(txn.account_no)

            other = (txn.counterparty_account_no or "").strip()
            # Asked of the instrument, not derived from its direction. A
            # cash deposit is a credit, and a cash row carrying a stray
            # counterparty account would otherwise have become an edge —
            # a relationship invented out of a data-entry error.
            if not txn.txn_type.moves_between_accounts:
                continue
            if not other or other == txn.account_no:
                # A transfer with no resolvable second side, or an account
                # transferring to itself — neither describes a relationship
                # between two parties, which is the only thing this graph
                # is for. Self-transfers are excluded rather than kept as
                # loops, because a loop would satisfy any cycle search
                # trivially and every own-account sweep would read as a
                # laundering ring.
                if not other:
                    unlinked += 1
                continue

            accounts.add(other)
            if txn.txn_type.is_debit:
                edge = Edge(
                    txn_id=txn.txn_id,
                    source=txn.account_no,
                    target=other,
                    amount=txn.amount,
                    occurred_at=ensure_utc(txn.occurred_at),
                )
            else:
                edge = Edge(
                    txn_id=txn.txn_id,
                    source=other,
                    target=txn.account_no,
                    amount=txn.amount,
                    occurred_at=ensure_utc(txn.occurred_at),
                )

            existing = candidates.get(edge.signature)
            # Lowest transaction id wins, so which side of a mirrored pair
            # was read first cannot change the graph.
            if existing is None or edge.txn_id < existing.txn_id:
                candidates[edge.signature] = edge

        ordered = tuple(sorted(candidates.values(), key=lambda e: (e.occurred_at, e.txn_id)))

        outgoing: dict[str, list[Edge]] = defaultdict(list)
        incoming: dict[str, list[Edge]] = defaultdict(list)
        for edge in ordered:
            outgoing[edge.source].append(edge)
            incoming[edge.target].append(edge)

        return cls(
            as_of=reference,
            edges=ordered,
            out_edges={account: tuple(rows) for account, rows in outgoing.items()},
            in_edges={account: tuple(rows) for account, rows in incoming.items()},
            accounts_in_scope=len(accounts),
            transactions_in_scope=counted,
            unlinked_transfers=unlinked,
        )

    @classmethod
    def empty(cls, *, as_of: datetime) -> Self:
        """A graph with nothing in it.

        Distinct from ``None``. ``None`` on a context means *no graph was
        supplied* and a rule must stay silent; an empty graph means the run
        genuinely described no transfers between known accounts, which is a
        real finding of nothing.
        """
        return cls(
            as_of=ensure_utc(as_of),
            edges=(),
            out_edges={},
            in_edges={},
            accounts_in_scope=0,
            transactions_in_scope=0,
            unlinked_transfers=0,
        )

    # ── Queries the rules use ────────────────────────────────────────

    @property
    def is_empty(self) -> bool:
        return not self.edges

    def scope(self) -> dict[str, int]:
        """How wide the search was, for the **run**, not for the evidence.

        Deliberately *not* part of a rule hit. These counts describe how
        much data existed when the run happened, and that legitimately
        changes as transactions arrive: a graph finding carrying them
        would hash differently on every replay, so an alert that was
        reproduced perfectly would be reported as diverged. Found exactly
        that way, by replaying a live cycle alert.

        What a rule states instead is the *qualitative* limit — see
        :data:`SCOPE_NOTE` — which is a property of the design rather than
        of the data, and is therefore stable. The counts travel on the
        screening run's own summary, where a changing number is
        information rather than a contradiction.
        """
        return {
            "accounts_in_scope": self.accounts_in_scope,
            "transfers_in_graph": len(self.edges),
            "transactions_in_scope": self.transactions_in_scope,
            "transfers_without_counterparty_account": self.unlinked_transfers,
        }

    def inflows(self, account: str, *, since: datetime, until: datetime) -> tuple[Edge, ...]:
        """Edges arriving at ``account`` inside a half-open window."""
        return self._within(self.in_edges.get(account, ()), since=since, until=until)

    def outflows(self, account: str, *, since: datetime, until: datetime) -> tuple[Edge, ...]:
        """Edges leaving ``account`` inside a half-open window."""
        return self._within(self.out_edges.get(account, ()), since=since, until=until)

    def window_start(self, hours: int) -> datetime:
        """Start of the lookback window, measured from ``as_of``."""
        return self.as_of - timedelta(hours=hours)

    @staticmethod
    def _within(edges: Sequence[Edge], *, since: datetime, until: datetime) -> tuple[Edge, ...]:
        """Half-open ``[since, until]``, inclusive at both ends.

        Inclusive on purpose, and the boundary tests assert it: a transfer
        landing exactly on ``as_of`` is part of the run being screened, and
        excluding it would make a rule's answer depend on whether a clock
        ticked between two statements.
        """
        return tuple(edge for edge in edges if since <= edge.occurred_at <= until)

    @staticmethod
    def flow(edges: Iterable[Edge]) -> Money:
        """Exact sum of a set of edges."""
        return total(edge.amount for edge in edges)

    @staticmethod
    def counterparties(edges: Iterable[Edge], *, of: str) -> tuple[str, ...]:
        """Distinct accounts on the other side, in first-seen order.

        First-seen rather than sorted: the order edges were walked in is
        itself stable, and reporting the counterparties in the order the
        money moved reads as a sequence of events rather than as a list.
        """
        seen: dict[str, None] = {}
        for edge in edges:
            other = edge.target if edge.source == of else edge.source
            seen.setdefault(other, None)
        return tuple(seen)
