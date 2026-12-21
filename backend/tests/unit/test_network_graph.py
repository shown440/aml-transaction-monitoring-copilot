"""The counterparty graph: what becomes an edge, and what deliberately does not.

Every assertion here is about a decision that could silently invent a
relationship between two customers. A graph rule's output is a diagram
with account numbers on it, so an edge that should not exist is not a
false positive — it is a false accusation.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from src.network.graph import NetworkSnapshot
from src.screening.constants import TxnType
from src.screening.schemas import TransactionIn
from tests.conftest import AS_OF


def transfer(
    txn_id: str,
    account_no: str,
    *,
    counterparty_account: str | None,
    txn_type: TxnType = TxnType.TRANSFER_OUT,
    amount: str = "100000.00",
    hours_ago: float = 1,
) -> TransactionIn:
    return TransactionIn(
        txn_id=txn_id,
        account_no=account_no,
        customer_id="CUST000001",
        occurred_at=AS_OF - timedelta(hours=hours_ago),
        amount=Decimal(amount),
        txn_type=txn_type,
        counterparty_account_no=counterparty_account,
    )


class TestWhatBecomesAnEdge:
    def test_a_directed_transfer_becomes_one_edge(self):
        snapshot = NetworkSnapshot.from_transactions(
            [transfer("T1", "A", counterparty_account="B")], as_of=AS_OF
        )

        assert len(snapshot.edges) == 1
        edge = snapshot.edges[0]
        assert (edge.source, edge.target) == ("A", "B")

    def test_a_credit_points_the_other_way(self):
        """Direction comes from the transaction type, not from the row order.

        A ``transfer_in`` on account B naming A means A paid B. Reading it
        as B → A would reverse every arrow in a laundering diagram.
        """
        snapshot = NetworkSnapshot.from_transactions(
            [transfer("T1", "B", counterparty_account="A", txn_type=TxnType.TRANSFER_IN)],
            as_of=AS_OF,
        )

        edge = snapshot.edges[0]
        assert (edge.source, edge.target) == ("A", "B")

    def test_a_mirrored_pair_is_one_movement_of_money(self):
        """The defect this prevents is doubling every flow total.

        A portfolio feed carries an internal transfer twice: the debit on
        the sender and the credit on the receiver. Counted naively, a
        funnel's inbound total would read twice its real value, and the
        materiality floor would be reached by half the money it was set
        for.
        """
        snapshot = NetworkSnapshot.from_transactions(
            [
                transfer("T2", "A", counterparty_account="B"),
                transfer("T1", "B", counterparty_account="A", txn_type=TxnType.TRANSFER_IN),
            ],
            as_of=AS_OF,
        )

        assert len(snapshot.edges) == 1
        # The lower transaction id wins, so which side of the pair was
        # read first cannot change the graph.
        assert snapshot.edges[0].txn_id == "T1"

    def test_cash_never_becomes_an_edge(self):
        """Cash has no second account, whatever else the row carries."""
        snapshot = NetworkSnapshot.from_transactions(
            [transfer("T1", "A", counterparty_account="B", txn_type=TxnType.CASH_DEPOSIT)],
            as_of=AS_OF,
        )

        assert snapshot.edges == ()

    def test_a_directionless_transfer_never_becomes_an_edge(self):
        """``transfer`` states no direction, so no arrow can be drawn.

        Guessing one would put a relationship on a diagram that nobody
        recorded.
        """
        snapshot = NetworkSnapshot.from_transactions(
            [transfer("T1", "A", counterparty_account="B", txn_type=TxnType.TRANSFER)],
            as_of=AS_OF,
        )

        assert snapshot.edges == ()

    def test_a_transfer_without_a_counterparty_account_is_counted_not_dropped(self):
        """Silence has to be measurable.

        A feed that carries no counterparty accounts produces an empty
        graph, and "no ring found" from an empty graph means nothing. The
        count reaches every hit's evidence so a reader can tell the two
        apart.
        """
        snapshot = NetworkSnapshot.from_transactions(
            [transfer("T1", "A", counterparty_account=None)], as_of=AS_OF
        )

        assert snapshot.edges == ()
        assert snapshot.scope()["transfers_without_counterparty_account"] == 1

    def test_a_self_transfer_is_not_a_loop(self):
        """An own-account sweep would otherwise close every cycle search."""
        snapshot = NetworkSnapshot.from_transactions(
            [transfer("T1", "A", counterparty_account="A")], as_of=AS_OF
        )

        assert snapshot.edges == ()
        # Not counted as unlinked either: the counterparty *was* supplied.
        assert snapshot.scope()["transfers_without_counterparty_account"] == 0

    def test_a_name_alone_does_not_make_a_node(self):
        """Two customers sharing a name are not one account."""
        txn = TransactionIn(
            txn_id="T1",
            account_no="A",
            customer_id="CUST000001",
            occurred_at=AS_OF - timedelta(hours=1),
            amount=Decimal("900000.00"),
            txn_type=TxnType.TRANSFER_OUT,
            counterparty_name="Mohammad Rahman",
        )

        assert NetworkSnapshot.from_transactions([txn], as_of=AS_OF).edges == ()


class TestOrderingAndWindows:
    def test_edges_are_ordered_by_time_then_id(self):
        """The order decides which cycle a bounded search reports first.

        An unstable order would change the evidence, the evidence hash and
        therefore the alert id, for an account whose data had not changed.
        """
        snapshot = NetworkSnapshot.from_transactions(
            [
                transfer("T3", "A", counterparty_account="B", hours_ago=1),
                transfer("T1", "C", counterparty_account="D", hours_ago=5),
                transfer("T2", "C", counterparty_account="E", hours_ago=5),
            ],
            as_of=AS_OF,
        )

        assert [edge.txn_id for edge in snapshot.edges] == ["T1", "T2", "T3"]

    def test_the_window_includes_both_bounds(self):
        """A transfer landing exactly on ``as_of`` is part of this run.

        Excluding it would make the answer depend on whether a clock
        ticked between two statements.
        """
        snapshot = NetworkSnapshot.from_transactions(
            [
                transfer("T1", "A", counterparty_account="B", hours_ago=0),
                transfer("T2", "A", counterparty_account="C", hours_ago=24),
                transfer("T3", "A", counterparty_account="D", hours_ago=25),
            ],
            as_of=AS_OF,
        )

        inside = snapshot.outflows("A", since=snapshot.window_start(24), until=snapshot.as_of)
        assert [edge.txn_id for edge in inside] == ["T2", "T1"]

    def test_counterparties_are_reported_in_the_order_money_moved(self):
        snapshot = NetworkSnapshot.from_transactions(
            [
                transfer("T1", "A", counterparty_account="Z", hours_ago=3),
                transfer("T2", "A", counterparty_account="Y", hours_ago=2),
                transfer("T3", "A", counterparty_account="Z", hours_ago=1),
            ],
            as_of=AS_OF,
        )

        edges = snapshot.outflows("A", since=snapshot.window_start(72), until=snapshot.as_of)
        assert snapshot.counterparties(edges, of="A") == ("Z", "Y")

    def test_flow_is_exact(self):
        snapshot = NetworkSnapshot.from_transactions(
            [
                transfer("T1", "A", counterparty_account="B", amount="0.10"),
                transfer("T2", "A", counterparty_account="C", amount="0.20"),
            ],
            as_of=AS_OF,
        )

        assert NetworkSnapshot.flow(snapshot.edges) == Decimal("0.30")


class TestEmptyIsNotUnknown:
    def test_empty_graph_reports_zero_scope(self):
        snapshot = NetworkSnapshot.empty(as_of=AS_OF)

        assert snapshot.is_empty
        assert snapshot.scope() == {
            "accounts_in_scope": 0,
            "transfers_in_graph": 0,
            "transactions_in_scope": 0,
            "transfers_without_counterparty_account": 0,
        }

    def test_scope_reports_how_wide_the_search_was(self):
        snapshot = NetworkSnapshot.from_transactions(
            [
                transfer("T1", "A", counterparty_account="B"),
                transfer("T2", "A", counterparty_account=None),
            ],
            as_of=AS_OF,
        )

        scope = snapshot.scope()
        assert scope["transactions_in_scope"] == 2
        assert scope["transfers_in_graph"] == 1
        assert scope["transfers_without_counterparty_account"] == 1
        # A, B — the counterparty counts as in scope because it is a node
        # on the graph, even though it was never screened itself.
        assert scope["accounts_in_scope"] == 2
