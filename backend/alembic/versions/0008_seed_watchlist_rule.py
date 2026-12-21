"""Seed R009 — sanctions and watchlist name screening.

Seeded enabled, and it detects nothing until somebody activates a list.
That is not a contradiction: the rule's thresholds are what an
administrator retunes through maker-checker, and they have to exist as a
stored definition before there is anything to retune. A rule that
appeared only once a list was uploaded would have no version history at
the moment its first list went live, which is exactly the moment its
configuration becomes interesting.

Why no list is seeded here
--------------------------
The demo list is demonstration data and lives in ``scripts/seed.py`` with
the rest of it. A migration that planted names into ``watchlist_entries``
would put them in every environment the migration runs in, production
included, and a synthetic name screening a real portfolio is a false
positive with an official-looking provenance. Migrations carry
configuration; the seed script carries the demonstration.

Revision ID: 0008
Revises: 0007
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from src.config import get_settings
from src.screening.rule_seed import seed_rule_definition

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

SCHEMA = get_settings().postgres_schema

#: Mirrors ``WatchlistMatchRule.parameters_spec``, spelled out rather
#: than imported for the reason given in ``rule_seed``.
WATCHLIST_RULE: dict[str, object] = {
    "rule_id": "R009",
    "template_id": "watchlist_match",
    "rule_name": "Sanctions / Watchlist Name Match",
    "description": (
        "The account holder's name, or a counterparty's, matches an entry on an active "
        "sanctions or watchlist at or above the configured similarity threshold. Reports "
        "the list, the version and the basis of the match; it does not decide the outcome."
    ),
    "severity": "critical",
    "typology": "sanctions_match",
    "regulation_ref": (
        "UNSCR 1267/1373 via BFIU circulars / FATF Recommendation 6 — targeted financial sanctions"
    ),
    "score_param": "watchlist_score",
    "params": (
        "watchlist_match_threshold",
        "watchlist_strong_match_threshold",
        "watchlist_score",
        "watchlist_max_hits",
    ),
}


def upgrade() -> None:
    seed_rule_definition(
        op.get_bind(),
        schema=SCHEMA,
        entry=WATCHLIST_RULE,
        settings=get_settings(),
        change_reason=(
            "Seeded with the shipped similarity thresholds; screens the account holder "
            "and every named counterparty against the active lists"
        ),
    )


def downgrade() -> None:
    """Remove the definition and its version history.

    Versions first: ``rule_definition_versions`` references the
    definition, so deleting the parent first would be refused by the
    foreign key. Alerts R009 already raised keep their stored evidence —
    the rule set that produced them is recorded on the run's
    ``rule_set_fingerprint``, not by this row continuing to exist.
    """
    connection = op.get_bind()
    for statement in (
        f"""DELETE FROM "{SCHEMA}".rule_definition_versions WHERE rule_id = 'R009'""",
        f"""DELETE FROM "{SCHEMA}".rule_definitions WHERE rule_id = 'R009'""",
    ):
        connection.execute(sa.text(statement))
