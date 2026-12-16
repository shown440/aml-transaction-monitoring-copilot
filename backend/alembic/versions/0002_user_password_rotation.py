"""Force a password change after an administrative reset.

One column, and it closes a real hole. When an administrator resets a
forgotten password, the administrator necessarily *knows* a working
credential for somebody else's audit identity. Until the owner changes it,
any action taken under that account is attributable to the wrong person —
which in an AML system means the maker-checker trail can no longer be
trusted, because "two distinct user ids" stops implying "two people".

``must_change_password`` marks that window. A session opened with such a
credential is admitted, but every route except reading your own profile,
changing your password and logging out is refused until the owner sets a
password only they know. The window therefore closes on first use.

The column is also set when a user is created, since the generated
one-time password is shown to whoever created the account.

Revision ID: 0002
Revises: 0001
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from src.config import get_settings

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

SCHEMA = get_settings().postgres_schema


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "must_change_password",
            sa.Boolean(),
            nullable=False,
            # Existing rows were not created through the admin flow, so
            # their passwords are known only to their owners. Defaulting
            # them to true would lock out every current user at once.
            server_default=sa.false(),
        ),
        schema=SCHEMA,
    )
    # Partial index: the only query against this column asks "who is still
    # holding a temporary credential?", which is a small set and usually
    # empty. Indexing the false rows would cost write throughput on every
    # login for nothing.
    op.create_index(
        "ix_users_must_change_password",
        "users",
        ["must_change_password"],
        unique=False,
        schema=SCHEMA,
        postgresql_where=sa.text("must_change_password"),
    )


def downgrade() -> None:
    op.drop_index("ix_users_must_change_password", table_name="users", schema=SCHEMA)
    op.drop_column("users", "must_change_password", schema=SCHEMA)
