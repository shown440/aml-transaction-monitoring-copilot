"""R010 and R011 — the two rules that read the counterparty graph.

Boundaries get a test each, on the same principle as every other rule:
each threshold is asserted at its own value and one unit outside it. For
a network rule "one unit" is sometimes a payer or a destination rather
than a paisa, which is exactly why these need their own file — the
generated boundary probe can construct a transaction, but only a test can
construct a shape.

The other half of this file is about silence. A graph rule handed no
graph stays quiet, and a backtest of it would report "no findings" for a
rule that is working perfectly. Each of those cases is asserted here so
the silence is a documented property rather than an observed one.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest

from src.common.hashing import canonical_json
from src.constants import RiskLevel, Typology
from src.network.graph import NetworkSnapshot
from src.screening.constants import TxnType
from src.screening.schemas import TransactionIn
from src.screening.typology import from_rule_hits
from tests.conftest import ACCOUNT, AS_OF, CUSTOMER


def row(
    txn_id: str,
    account_no: str,
    counterparty_account: str,
    txn_type: TxnType,
    amount: str,
    hours_ago: float,
) -> TransactionIn:
    return TransactionIn(
        txn_id=txn_id,
        account_no=account_no,
        customer_id=CUSTOMER,
        occurred_at=AS_OF - timedelta(hours=hours_ago),
        amount=Decimal(amount),
        txn_type=txn_type,
        counterparty_account_no=counterparty_account,
    )


def funnel(
    *,
    payers: int,
    per_payer: str = "150000.00",
    destinations: int = 1,
    outflow_share: str = "0.95",
    hours_ago: float = 6,
) -> list[TransactionIn]:
    """Inbound transfers from ``payers`` accounts, out to ``destinations``."""
    rows = [
        row(
            f"IN{index:03d}",
            ACCOUNT,
            f"ACC-PAYER{index:03d}",
            TxnType.TRANSFER_IN,
            per_payer,
            hours_ago + index,
        )
        for index in range(payers)
    ]
    leaving = (Decimal(per_payer) * payers * Decimal(outflow_share)).quantize(Decimal("0.01"))
    share = (leaving / destinations).quantize(Decimal("0.01"))
    rows += [
        row(
            f"OUT{index:03d}",
            ACCOUNT,
            f"ACC-DEST{index:03d}",
            TxnType.TRANSFER_OUT,
            format(share, "f"),
            1 + index,
        )
        for index in range(destinations)
    ]
    return rows


def graph_of(transactions: list[TransactionIn]) -> NetworkSnapshot:
    return NetworkSnapshot.from_transactions(transactions, as_of=AS_OF)


def hits_for(screen, rule_id: str, transactions: list[TransactionIn], **kwargs):
    """Screen the account and return only the hits of one rule."""
    alert = screen(
        [txn for txn in transactions if txn.account_no == ACCOUNT],
        network=graph_of(transactions),
        **kwargs,
    )
    if alert is None:
        return []
    return [hit for hit in alert.rule_hits if hit.rule_id == rule_id]


# ══════════════════════════════════════════════════════════════════════
#  R010 — funnel account
# ══════════════════════════════════════════════════════════════════════


class TestFunnelAccount:
    def test_fires_on_a_funnel(self, screen):
        hits = hits_for(screen, "R010", funnel(payers=6))

        assert len(hits) == 1
        evidence = hits[0].evidence
        assert evidence["distinct_payers"] == 6
        assert evidence["distinct_destinations"] == 1
        assert evidence["inbound_total"] == "900000.00"
        assert Decimal(evidence["outflow_ratio"]) >= Decimal("0.80")

    def test_fires_at_exactly_the_minimum_fan_in(self, screen, settings):
        hits = hits_for(screen, "R010", funnel(payers=settings.network_min_fan_in))

        assert len(hits) == 1

    def test_silent_one_payer_below_the_minimum(self, screen, settings):
        """The error this catches is a fan-in typed as 2 instead of 20."""
        hits = hits_for(screen, "R010", funnel(payers=settings.network_min_fan_in - 1))

        assert hits == []

    def test_silent_one_destination_above_the_maximum(self, screen, settings):
        """Wide redistribution is a payment hub, not a collection point."""
        hits = hits_for(
            screen,
            "R010",
            funnel(payers=8, destinations=settings.network_max_fan_out + 1),
        )

        assert hits == []

    def test_fires_at_exactly_the_maximum_fan_out(self, screen, settings):
        hits = hits_for(screen, "R010", funnel(payers=8, destinations=settings.network_max_fan_out))

        assert len(hits) == 1

    def test_silent_one_paisa_below_the_flow_floor(self, screen, settings):
        """Six payers of a trivial amount is a group settling a bill.

        The floor is BDT 500,000 and six payers are used, so the per-payer
        figure is chosen to land the total one paisa short.
        """
        short = (settings.network_min_flow / 6).quantize(Decimal("0.01")) - Decimal("0.01")
        hits = hits_for(screen, "R010", funnel(payers=6, per_payer=format(short, "f")))

        assert hits == []

    def test_silent_when_the_money_stays(self, screen):
        """A deposit account keeps a balance; a funnel is empty by evening."""
        hits = hits_for(screen, "R010", funnel(payers=6, outflow_share="0.50"))

        assert hits == []

    def test_silent_outside_the_window(self, screen, settings):
        """Anchored on ``as_of``, so a replay reproduces the verdict."""
        stale = funnel(payers=6, hours_ago=settings.network_window_hours + 2)
        hits = hits_for(screen, "R010", stale)

        assert hits == []

    def test_silent_without_a_graph(self, screen):
        """No graph is unknown, not "no funnel".

        A batch screened with no network must not produce a negative
        finding about a network nobody looked at.
        """
        rows = funnel(payers=6)
        alert = screen([txn for txn in rows if txn.account_no == ACCOUNT])

        assert alert is None or all(hit.rule_id != "R010" for hit in alert.rule_hits)

    def test_evidence_states_the_limit_of_the_search(self, screen):
        """A graph finding without its limit invites over-reading.

        The reader of an alert has not read the module docstring, so the
        limit travels on the hit — as a constant sentence, not as counts.
        The counts describe how much data existed at the time, which grows
        as transactions arrive, and an alert carrying them would hash
        differently on every replay. They are reported on the run instead.
        """
        evidence = hits_for(screen, "R010", funnel(payers=6))[0].evidence

        assert "absent rather than ruled out" in evidence["graph_scope"]
        assert "not traced individually" in evidence["basis"]
        assert "transfers_in_graph" not in evidence

    def test_evidence_is_stable_when_the_graph_grows_around_it(self, screen):
        """The replay guarantee, for a rule whose input is other accounts.

        Screening the same funnel against a wider graph must produce the
        same evidence: the account's own behaviour has not changed. This
        is the assertion that would have caught a hit carrying the graph's
        own size, which was a real defect in this build.
        """
        rows = funnel(payers=6)
        narrow = hits_for(screen, "R010", rows)[0].evidence
        unrelated = [
            row(
                "OTHER1",
                "ACC-UNRELATED-X",
                "ACC-UNRELATED-Y",
                TxnType.TRANSFER_OUT,
                "250000.00",
                3,
            )
        ]
        wide = hits_for(screen, "R010", rows + unrelated)[0].evidence

        assert canonical_json(narrow) == canonical_json(wide)

    def test_evidence_is_hashable(self, screen):
        """Evidence reaches ``evidence_hash``; a float there would be refused."""
        evidence = hits_for(screen, "R010", funnel(payers=6))[0].evidence

        assert canonical_json(evidence)


# ══════════════════════════════════════════════════════════════════════
#  R011 — circular funds
# ══════════════════════════════════════════════════════════════════════


def ring(
    *,
    amounts: tuple[str, str, str] = ("900000.00", "880000.00", "870000.00"),
    hours: tuple[float, float, float] = (72, 48, 24),
    origin: str = ACCOUNT,
    middle: str = "ACC-RING-B",
    last: str = "ACC-RING-C",
) -> list[TransactionIn]:
    """Three legs, in time order, back to where the money started."""
    legs = (
        (origin, middle, amounts[0], hours[0]),
        (middle, last, amounts[1], hours[1]),
        (last, origin, amounts[2], hours[2]),
    )
    return [
        row(f"LEG{index}", source, target, TxnType.TRANSFER_OUT, amount, hours_ago)
        for index, (source, target, amount, hours_ago) in enumerate(legs)
    ]


class TestCircularFunds:
    def test_fires_on_a_round_trip(self, screen):
        hits = hits_for(screen, "R011", ring())

        assert len(hits) == 1
        evidence = hits[0].evidence
        assert evidence["hops"] == 3
        assert evidence["path"] == [ACCOUNT, "ACC-RING-B", "ACC-RING-C", ACCOUNT]
        assert evidence["amount_sent"] == "900000.00"
        assert evidence["amount_returned"] == "870000.00"
        assert evidence["search_truncated"] is False

    def test_fires_on_a_two_hop_cycle(self, screen):
        """A and B paying each other, in order, for no commercial reason."""
        rows = [
            row("LEG0", ACCOUNT, "ACC-RING-B", TxnType.TRANSFER_OUT, "900000.00", 48),
            row("LEG1", "ACC-RING-B", ACCOUNT, TxnType.TRANSFER_OUT, "880000.00", 24),
        ]
        hits = hits_for(screen, "R011", rows)

        assert len(hits) == 1
        assert hits[0].evidence["hops"] == 2

    def test_silent_when_the_legs_are_out_of_time_order(self, screen):
        """Money cannot return before it left.

        Without this the search would assemble a "cycle" out of unordered
        transfers — an artefact of the walk rather than a finding.
        """
        hits = hits_for(screen, "R011", ring(hours=(24, 48, 72)))

        assert hits == []

    def test_silent_when_the_returning_amount_is_outside_tolerance(self, screen):
        """A ring takes a cut; it does not take ninety per cent."""
        hits = hits_for(screen, "R011", ring(amounts=("900000.00", "500000.00", "100000.00")))

        assert hits == []

    def test_fires_at_exactly_the_tolerance_boundary(self, screen, settings):
        """10% light is still a round trip; the boundary is inclusive."""
        sent = Decimal("1000000.00")
        back = sent * (1 - Decimal(str(settings.network_cycle_tolerance)))
        hits = hits_for(
            screen,
            "R011",
            ring(amounts=(format(sent, "f"), "950000.00", format(back, "f"))),
        )

        assert len(hits) == 1

    def test_silent_one_paisa_past_the_tolerance(self, screen, settings):
        sent = Decimal("1000000.00")
        back = sent * (1 - Decimal(str(settings.network_cycle_tolerance))) - Decimal("0.01")
        hits = hits_for(
            screen,
            "R011",
            ring(amounts=(format(sent, "f"), "950000.00", format(back, "f"))),
        )

        assert hits == []

    def test_silent_below_the_hop_floor(self, screen, settings):
        """One small leg breaks the chain, by design.

        Reciprocal payments between regular trading partners are a cycle
        in the graph sense and nothing in the AML sense.
        """
        below = settings.network_cycle_min_amount - Decimal("0.01")
        hits = hits_for(
            screen, "R011", ring(amounts=("900000.00", format(below, "f"), "870000.00"))
        )

        assert hits == []

    def test_silent_beyond_the_hop_limit(self, screen, settings):
        """A four-leg ring is outside a three-hop search, and says nothing."""
        assert settings.network_cycle_max_hops == 3
        rows = [
            row("LEG0", ACCOUNT, "ACC-B", TxnType.TRANSFER_OUT, "900000.00", 96),
            row("LEG1", "ACC-B", "ACC-C", TxnType.TRANSFER_OUT, "890000.00", 72),
            row("LEG2", "ACC-C", "ACC-D", TxnType.TRANSFER_OUT, "880000.00", 48),
            row("LEG3", "ACC-D", ACCOUNT, TxnType.TRANSFER_OUT, "870000.00", 24),
        ]
        hits = hits_for(screen, "R011", rows)

        assert hits == []

    def test_silent_outside_the_window(self, screen, settings):
        stale = settings.network_cycle_window_hours + 10
        hits = hits_for(screen, "R011", ring(hours=(stale + 4, stale + 2, stale)))

        assert hits == []

    def test_only_the_originating_account_fires(self, screen, engine):
        """The ring's other members are not each flagged for the same ring.

        Their own first leg happens after the leg that would close their
        cycle, and the search refuses to assemble one out of time order.
        Asserted rather than assumed, because three alerts for one ring
        would triple an analyst's work and read as three findings.
        """
        rows = ring()
        graph = graph_of(rows)
        for account in ("ACC-RING-B", "ACC-RING-C"):
            alert = engine.screen_account(
                account_no=account,
                customer_id=CUSTOMER,
                transactions=[txn for txn in rows if txn.account_no == account],
                as_of=AS_OF,
                network=graph,
            )
            assert alert is None or all(hit.rule_id != "R011" for hit in alert.rule_hits)

    def test_silent_without_a_graph(self, screen):
        rows = ring()
        alert = screen([txn for txn in rows if txn.account_no == ACCOUNT])

        assert alert is None or all(hit.rule_id != "R011" for hit in alert.rule_hits)

    def test_the_reported_cycle_is_stable_across_runs(self, screen):
        """Two runs must report the same cycle, or the alert id moves.

        The alert id derives from the evidence hash, so a search that
        reported a different-but-equally-valid cycle each time would mint
        a duplicate case on every screening run.
        """
        rows = ring()
        first = hits_for(screen, "R011", rows)[0].evidence
        second = hits_for(screen, "R011", rows)[0].evidence

        assert canonical_json(first) == canonical_json(second)

    def test_the_shortest_cycle_wins(self, screen):
        """Given a two-hop and a three-hop round trip, report the legible one."""
        rows = [
            row("LEG0", ACCOUNT, "ACC-B", TxnType.TRANSFER_OUT, "900000.00", 72),
            row("LEG1", "ACC-B", ACCOUNT, TxnType.TRANSFER_OUT, "880000.00", 60),
            row("LEG2", "ACC-B", "ACC-C", TxnType.TRANSFER_OUT, "890000.00", 48),
            row("LEG3", "ACC-C", ACCOUNT, TxnType.TRANSFER_OUT, "870000.00", 24),
        ]
        hits = hits_for(screen, "R011", rows)

        assert hits[0].evidence["hops"] == 2
        assert hits[0].evidence["cycles_found"] == 2


# ══════════════════════════════════════════════════════════════════════
#  Shared properties
# ══════════════════════════════════════════════════════════════════════


class TestNetworkRuleMetadata:
    @pytest.mark.parametrize(
        ("rule_id", "typology", "severity"),
        [
            ("R010", Typology.LAYERING_NETWORK, RiskLevel.HIGH),
            ("R011", Typology.CIRCULAR_FUNDS, RiskLevel.CRITICAL),
        ],
    )
    def test_declared_metadata(self, rule_id, typology, severity):
        from src.screening.rules import get_rule

        rule = get_rule(rule_id)
        assert rule.typology is typology
        assert rule.severity is severity
        # Declared, not inferred: a graph rule handed no graph is silent,
        # and the checks read this flag to avoid reporting it as inert.
        assert rule.reads_network is True

    def test_a_cycle_outranks_a_funnel_in_the_typology_label(self, screen):
        """An alert firing both reads as the more specific finding."""
        rows = funnel(payers=6) + ring()
        alert = screen([txn for txn in rows if txn.account_no == ACCOUNT], network=graph_of(rows))
        assert alert is not None
        hits = alert.rule_hits

        fired = {hit.rule_id for hit in hits}
        assert {"R010", "R011"} <= fired
        assert from_rule_hits(hits) is Typology.CIRCULAR_FUNDS
