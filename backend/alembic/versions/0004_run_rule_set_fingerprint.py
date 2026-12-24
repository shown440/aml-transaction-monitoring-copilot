"""Record which rule set produced each screening run.

``settings_fingerprint`` answered "which thresholds?" for as long as
thresholds lived only in configuration. Once rules are stored, versioned
and switchable, it stops being the whole answer: a rule switched off
changes every verdict it would have produced while leaving each value in
``.env`` exactly as it was, so two runs can carry the same settings
fingerprint and legitimately disagree.

This column closes that gap. A divergent replay can now be attributed —
configuration moved, the rule set moved, or neither and the inputs
changed — instead of leaving "non-deterministic" as the only available
explanation, which in an AML context is the one explanation that cannot
be offered to an examiner.

Existing rows keep an empty string rather than a fabricated hash. They
were produced before rules were administrable, when the registry *was*
the rule set, and inventing a fingerprint for them would assert a fact
about a run nobody measured.

Revision ID: 0004
Revises: 0003
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from src.config import get_settings

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

SCHEMA = get_settings().postgres_schema


def upgrade() -> None:
    op.add_column(
        "screening_runs",
        sa.Column(
            "rule_set_fingerprint",
            sa.String(64),
            nullable=False,
            server_default="",
        ),
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_column("screening_runs", "rule_set_fingerprint", schema=SCHEMA)
