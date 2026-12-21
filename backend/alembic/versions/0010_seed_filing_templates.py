"""Seed the six shipped export templates: CTR and STR, in XML, CSV and PDF.

Separate from 0009 because 0009 adds the ``filing_export_format`` and
``filing_template_status`` enum types, and PostgreSQL will not let a new
enum label be *used* in the transaction that created the type. With
``transaction_per_migration=True`` in ``alembic/env.py``, splitting the
seed into its own revision is what makes the insert legal.

Configuration here, demonstration in the seed script
----------------------------------------------------
A template is configuration — the deployment cannot export anything
without one — so it belongs in a migration, exactly like the rule
definitions in 0003, 0006 and 0008. Demonstration data (a sample filing,
a demo watchlist) belongs in ``scripts/seed.py``, which this revision
deliberately leaves alone.

Authored by nobody, on purpose
------------------------------
The seeded versions carry no ``authored_by`` and no ``activated_by``. The
institution's own staff did not write them, and recording a user id would
make the audit trail claim somebody did. Maker-checker applies from the
first human edit onwards, which is the point at which there is a maker to
name. The ``CHECK`` constraints allow this: ``activated_by <>
authored_by`` is satisfied when both are NULL, and the decision-fields
constraint pairs ``activated_by`` with ``decided_at``, which are both
NULL here.

Idempotent
----------
Re-running inserts nothing: every statement is keyed on the template code
and skips a code that already exists. A migration that duplicated the
shipped templates would trip the (filing_type, export_format) unique
constraint and leave the revision half applied.

Revision ID: 0010
Revises: 0009
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

from src.common.hashing import sha256_hex
from src.config import get_settings
from src.filing.template_seed import seed_payloads

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

SCHEMA = get_settings().postgres_schema

#: The instant the shipped templates are treated as having come into
#: force. Deliberately far in the past: a filing exported moments after
#: the migration runs must resolve a version whose interval already
#: covers it, and "in force since before the system existed" is the
#: honest description of a default that was never approved by anybody.
_EPOCH = datetime(2000, 1, 1, tzinfo=UTC)


def upgrade() -> None:
    connection = op.get_bind()
    now = datetime.now(UTC)

    for payload in seed_payloads():
        existing = connection.execute(
            sa.text(f'SELECT id FROM "{SCHEMA}".filing_templates WHERE code = :code'),
            {"code": payload["code"]},
        ).scalar()
        if existing is not None:
            continue

        template_id = str(uuid.uuid4())
        connection.execute(
            sa.text(
                f"""
                INSERT INTO "{SCHEMA}".filing_templates
                    (id, code, name, description, filing_type, export_format,
                     is_enabled, current_version, created_at, updated_at)
                VALUES
                    (:id, :code, :name, :description,
                     CAST(:filing_type AS "{SCHEMA}".filing_type),
                     CAST(:export_format AS "{SCHEMA}".filing_export_format),
                     TRUE, 1, :now, :now)
                """
            ),
            {
                "id": template_id,
                "code": payload["code"],
                "name": payload["name"],
                "description": payload["description"],
                "filing_type": payload["filing_type"],
                "export_format": payload["export_format"],
                "now": now,
            },
        )

        body = payload["body"]
        connection.execute(
            sa.text(
                f"""
                INSERT INTO "{SCHEMA}".filing_template_versions
                    (id, template_id, version, status, body, checksum, notes,
                     authored_by, activated_by, decided_at, decision_reason,
                     valid_from, valid_to, created_at)
                VALUES
                    (:id, :template_id, 1,
                     CAST('active' AS "{SCHEMA}".filing_template_status),
                     CAST(:body AS jsonb), :checksum, :notes,
                     NULL, NULL, NULL, '',
                     :valid_from, NULL, :now)
                """
            ),
            {
                "id": str(uuid.uuid4()),
                "template_id": template_id,
                "body": json.dumps(body),
                "checksum": sha256_hex(body),
                "notes": (
                    "Shipped default. Edit it from the console: the first change is "
                    "versioned and needs a second person to put it in force."
                ),
                "valid_from": _EPOCH,
                "now": now,
            },
        )


def downgrade() -> None:
    """Remove the shipped templates, and only those.

    Keyed on the codes this revision inserts, so a template an
    administrator registered afterwards survives a downgrade. Versions go
    with their template through the cascade; an export that cites one of
    these versions blocks the delete through ``RESTRICT``, which is the
    correct outcome — a produced document must not lose its provenance to
    a schema rollback.
    """
    codes = tuple(payload["code"] for payload in seed_payloads())
    op.get_bind().execute(
        sa.text(f'DELETE FROM "{SCHEMA}".filing_templates WHERE code = ANY(:codes)'),
        {"codes": list(codes)},
    )
