"""Seeding one rule definition, shared by the revisions that need it.

Why a helper and not a copy per revision
----------------------------------------
Revision ``0003`` seeded R001–R007 and every later revision that adds a
built-in rule needs the same two inserts, in the same order, with the
same encoding of parameter values. Three copies of that would be three
chances for a seeded rule to disagree with the ones before it about how
a ratio is stored — and a ratio stored as a JSON float, rather than as an
exact string, is refused outright by the audit hashing layer.

What this module deliberately does **not** import
-------------------------------------------------
The rule engine. A migration that imports ``src.screening.rules`` stops
running the day a rule class is refactored or deleted, and a migration
that cannot run is a database nobody can rebuild. Each caller passes a
plain dictionary describing the rule; the only thing read from the
application is ``Settings``, which is configuration rather than code that
moves.

That restriction is also why this file sits in the screening domain
rather than beside the revisions: ``alembic`` is the name of an installed
package, so a module inside the project's ``alembic/`` directory cannot
be imported without shadowing it. The content here is plain SQL against
three table names and holds no rule logic, which is what keeps it safe
for a revision to depend on.
"""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

import sqlalchemy as sa
from sqlalchemy.engine import Connection

__all__ = ["json_for_jsonb", "seed_rule_definition", "storable"]


def storable(value: Any) -> Any:
    """A parameter value in the form the database must hold.

    Every non-integer number becomes an exact decimal string, money and
    ratios alike. These values reach audit payloads, which are hashed, and
    the hashing layer refuses floats — see ``_storable`` in
    ``rule_service.py``, which this mirrors deliberately rather than
    importing, for the reason given in the module docstring.
    """
    if isinstance(value, bool | int):
        return value
    if isinstance(value, Decimal | float):
        return str(value)
    return value


def json_for_jsonb(payload: object) -> str:
    """Serialise for a ``jsonb`` cast, refusing anything lossy.

    ``default=str`` is deliberately *not* used: it would quietly turn an
    unexpected type into its repr and store a threshold that reads fine
    and parses to nothing.
    """
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)


def seed_rule_definition(
    connection: Connection,
    *,
    schema: str,
    entry: dict[str, Any],
    settings: Any,
    change_reason: str,
) -> None:
    """Insert one rule definition and its opening version.

    Parameter values are read from the live settings, so this is a
    transcription rather than a second source of truth: an institution
    that raised a threshold in its environment gets the raised value
    seeded and its behaviour is unchanged, which is the only acceptable
    outcome for a migration that touches detection.

    Both inserts are ``ON CONFLICT DO NOTHING``. Re-running an upgrade
    must not raise, and must never overwrite a value an administrator has
    since changed through the application.
    """
    params: dict[str, Any] = {name: storable(getattr(settings, name)) for name in entry["params"]}
    score = getattr(settings, entry["score_param"])

    snapshot = {
        "rule_id": entry["rule_id"],
        "template_id": entry["template_id"],
        "rule_name": entry["rule_name"],
        "severity": entry["severity"],
        "typology": entry["typology"],
        "regulation_ref": entry["regulation_ref"],
        "description": entry["description"],
        "score": score,
        "parameters": params,
        "is_enabled": True,
        "is_builtin": True,
        "version": 1,
    }

    connection.execute(
        sa.text(
            f"""
            INSERT INTO "{schema}".rule_definitions
                (rule_id, template_id, rule_name, description, regulation_ref,
                 severity, typology, score, parameters, is_enabled, is_builtin,
                 current_version)
            VALUES
                (:rule_id, :template_id, :rule_name, '', :regulation_ref,
                 CAST(:severity AS "{schema}".risk_level),
                 CAST(:typology AS "{schema}".typology),
                 :score, CAST(:parameters AS jsonb), true, true, 1)
            ON CONFLICT (rule_id) DO NOTHING
            """
        ),
        {
            "rule_id": entry["rule_id"],
            "template_id": entry["template_id"],
            "rule_name": entry["rule_name"],
            "regulation_ref": entry["regulation_ref"],
            "severity": entry["severity"],
            "typology": entry["typology"],
            "score": score,
            "parameters": json_for_jsonb(params),
        },
    )

    connection.execute(
        sa.text(
            f"""
            INSERT INTO "{schema}".rule_definition_versions
                (rule_id, version, snapshot, valid_from, change_reason)
            VALUES
                (:rule_id, 1, CAST(:snapshot AS jsonb), now(), :change_reason)
            ON CONFLICT (rule_id, version) DO NOTHING
            """
        ),
        {
            "rule_id": entry["rule_id"],
            "snapshot": json_for_jsonb(snapshot),
            "change_reason": change_reason,
        },
    )
