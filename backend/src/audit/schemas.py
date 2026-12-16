"""Audit-trail schemas: one chain link, and a chain verification result."""

from __future__ import annotations

from typing import Any

from src.common.schemas.base import Schema, UtcDatetime


class AuditEntryOut(Schema):
    """One link in the append-only, hash-chained audit log."""

    sequence: int
    actor_id: str | None
    actor_email: str | None
    action: str
    entity_type: str
    entity_id: str | None
    payload: dict[str, Any]
    occurred_at: UtcDatetime
    prev_hash: str
    row_hash: str
    ip_address: str | None = None


class ChainVerificationOut(Schema):
    """Result of re-walking the audit chain.

    ``first_broken_sequence`` localises tampering: every row before it
    verifies, so the break is the first row that was altered or deleted.
    """

    rows_checked: int
    is_intact: bool
    first_broken_sequence: int | None = None
    head_hash: str | None = None
    message: str
