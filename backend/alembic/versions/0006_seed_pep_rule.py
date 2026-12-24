"""Seed R008 — material cash activity by a politically exposed person.

``customers.is_pep`` was stored, populated and indexed —
``ix_customers_risk_pep`` was created in revision ``0001`` — and no rule
read any of it. This revision makes the rule administrable alongside the
other built-ins so an administrator can retune or disable it through the
maker-checker flow rather than through a deploy.

Seeded enabled, and that is a deliberate call
---------------------------------------------
A new detection rule arriving switched on changes what the queue
contains the next time screening runs. It is seeded enabled anyway,
because the alternative is a rule that exists, looks configured, and
detects nothing until somebody notices — a silent detection gap is worse
than an unexpected alert. The floor is set high (``PEP_ACTIVITY_FLOOR``,
default one million) precisely so the volume is reviewable: PEP status
alone never fires it.

Revision ID: 0006
Revises: 0005
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from src.config import get_settings
from src.screening.rule_seed import seed_rule_definition

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

SCHEMA = get_settings().postgres_schema

#: Mirrors ``PepExposureRule.parameters_spec``, spelled out rather than
#: imported for the reason given in ``rule_seed``.
PEP_RULE: dict[str, object] = {
    "rule_id": "R008",
    "template_id": "pep_exposure",
    "rule_name": "PEP Material Activity",
    "description": (
        "Cash activity by a politically exposed person reaching a material floor within "
        "the monitoring window. PEP status alone never fires this rule — it is the "
        "amplifier, and the cash movement is the trigger."
    ),
    "severity": "high",
    "typology": "pep_exposure",
    "regulation_ref": "FATF Recommendation 12 / BFIU CDD — enhanced due diligence for PEPs",
    "score_param": "pep_score",
    "params": ("pep_activity_floor", "pep_window_hours", "pep_score"),
}


def upgrade() -> None:
    seed_rule_definition(
        op.get_bind(),
        schema=SCHEMA,
        entry=PEP_RULE,
        settings=get_settings(),
        change_reason="Seeded with the shipped PEP thresholds; enhanced due diligence for PEPs",
    )


def downgrade() -> None:
    """Remove the definition and its version history.

    Safe to delete, unlike the typology label: these two rows are
    configuration rather than history. Alerts R008 already raised keep
    their stored evidence and their typology — the rule set that produced
    them is recorded on the run's ``rule_set_fingerprint``, not by the
    continued existence of the definition row.

    Versions first: ``rule_definition_versions`` references the
    definition, so deleting the parent first would be refused by the
    foreign key.
    """
    connection = op.get_bind()
    for statement in (
        f"""DELETE FROM "{SCHEMA}".rule_definition_versions WHERE rule_id = 'R008'""",
        f"""DELETE FROM "{SCHEMA}".rule_definitions WHERE rule_id = 'R008'""",
    ):
        connection.execute(sa.text(statement))
