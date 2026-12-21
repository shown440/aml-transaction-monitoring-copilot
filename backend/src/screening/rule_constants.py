"""Vocabulary for rule administration.

Separate from ``screening/constants.py`` so the models, the service and the
Alembic migration can all import these without pulling in the rule engine —
a migration that imports the engine is a migration that stops running the
day the engine changes.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Final

__all__ = [
    "BUILTIN_RULE_ID_CEILING",
    "CUSTOM_RULE_ID_FLOOR",
    "ChangeKind",
    "ChangeStatus",
    "RuleScope",
]


class ChangeKind(StrEnum):
    """What a change request would do."""

    CREATE = "create"
    UPDATE = "update"
    ENABLE = "enable"
    DISABLE = "disable"


class ChangeStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class RuleScope(StrEnum):
    """Which rules a listing asks for."""

    ALL = "all"
    ENABLED = "enabled"
    DISABLED = "disabled"


#: Built-ins occupy ``R001``–``R099``; administrator-created rules start at
#: ``R100``. The split is readable rather than enforced by the format
#: check, so an audit entry naming ``R101`` says "somebody created this"
#: without a lookup.
BUILTIN_RULE_ID_CEILING: Final[int] = 99
CUSTOM_RULE_ID_FLOOR: Final[int] = 100
