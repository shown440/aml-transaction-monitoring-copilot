"""Seed R010 and R011 — the two counterparty-network rules.

Seeded enabled, like every other built-in rule, and they detect nothing
on a feed that carries no counterparty account numbers. That is not a
contradiction: their thresholds are what an administrator retunes through
maker-checker, and a definition has to exist as a stored row before there
is anything to retune or any version history to read.

Why the parameters are transcribed rather than imported
-------------------------------------------------------
``seed_rule_definition`` reads the values from the live ``Settings``, so
an institution that raised a floor in its environment gets the raised
value seeded and its behaviour does not change on upgrade. What is spelled
out here is the *list* of parameter names, deliberately not imported from
the rule classes: a migration that imports the rule engine stops running
the day a rule class is refactored, and a migration that cannot run is a
database nobody can rebuild.

Revision ID: 0012
Revises: 0011
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from src.config import get_settings
from src.screening.rule_seed import seed_rule_definition

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

SCHEMA = get_settings().postgres_schema

#: Mirrors ``FunnelAccountRule.parameters_spec``.
FUNNEL_RULE: dict[str, object] = {
    "rule_id": "R010",
    "template_id": "funnel_account",
    "rule_name": "Funnel Account (Fan-In / Fan-Out)",
    "description": (
        "Inbound transfers from many distinct accounts, consolidated and passed on to very "
        "few destinations within the window. Reports the inflow, the outflow and both "
        "counterparty sets; it does not claim to trace which funds went where."
    ),
    "severity": "high",
    "typology": "layering_network",
    "regulation_ref": (
        "FATF layering typology / BFIU STR — collection and pass-through accounts"
    ),
    "score_param": "network_score",
    "params": (
        "network_window_hours",
        "network_min_fan_in",
        "network_max_fan_out",
        "network_min_flow",
        "network_outflow_ratio",
        "network_score",
    ),
}

#: Mirrors ``CircularFundsRule.parameters_spec``. The path ceiling is
#: deliberately absent: it bounds the *search*, not the finding, and a
#: parameter an administrator could lower until the rule stops looking is
#: a detection gap with an approval trail attached.
CIRCULAR_RULE: dict[str, object] = {
    "rule_id": "R011",
    "template_id": "circular_funds",
    "rule_name": "Circular Funds Flow",
    "description": (
        "Funds leaving the account and returning to it through other accounts within the "
        "window, at an amount within tolerance of the amount that left. The search is "
        "bounded by hops, time order and a path ceiling, and reports which bound it hit."
    ),
    "severity": "critical",
    "typology": "circular_funds",
    "regulation_ref": "FATF layering typology / BFIU STR — circular and round-trip transfers",
    "score_param": "network_cycle_score",
    "params": (
        "network_cycle_max_hops",
        "network_cycle_window_hours",
        "network_cycle_min_amount",
        "network_cycle_tolerance",
        "network_cycle_score",
    ),
}


def upgrade() -> None:
    connection = op.get_bind()
    settings = get_settings()

    seed_rule_definition(
        connection,
        schema=SCHEMA,
        entry=FUNNEL_RULE,
        settings=settings,
        change_reason=(
            "Seeded with the shipped fan-in, fan-out and materiality thresholds; reads the "
            "counterparty graph built from the transactions screened in each run"
        ),
    )
    seed_rule_definition(
        connection,
        schema=SCHEMA,
        entry=CIRCULAR_RULE,
        settings=settings,
        change_reason=(
            "Seeded with the shipped hop limit, window and return tolerance; the path "
            "ceiling that bounds the search is configuration, not a tunable threshold"
        ),
    )


def downgrade() -> None:
    """Remove both definitions and their version history.

    Versions first: ``rule_definition_versions`` references the
    definition, so deleting the parent first would be refused by the
    foreign key. Alerts these rules already raised keep their stored
    evidence — the rule set that produced them is recorded on the run's
    ``rule_set_fingerprint``, not by these rows continuing to exist.
    """
    connection = op.get_bind()
    for rule_id in ("R011", "R010"):
        for table in ("rule_definition_versions", "rule_definitions"):
            connection.execute(
                sa.text(f"""DELETE FROM "{SCHEMA}".{table} WHERE rule_id = :rule_id"""),
                {"rule_id": rule_id},
            )
