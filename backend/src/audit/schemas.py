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


class CheckpointOut(Schema):
    """One signed commitment to the chain's head."""

    checkpoint_id: str
    head_sequence: int
    chain_head_hash: str
    signed_at: UtcDatetime
    environment: str
    algorithm: str
    signature: str
    public_key_fingerprint: str


class CheckpointVerdictOut(Schema):
    """What one stored checkpoint says when it is checked again.

    Three separate booleans rather than one verdict, because they fail for
    different reasons and the reviewer's next action differs. A valid
    signature made by an untrusted key is not a corrupt row — it is what a
    re-signed chain looks like.
    """

    checkpoint_id: str
    head_sequence: int
    signed_at: str
    public_key_fingerprint: str
    signature_valid: bool
    key_is_trusted: bool
    #: ``None`` when the audit row this pins no longer exists.
    chain_matches: bool | None
    is_sound: bool
    message: str


class CheckpointStatusOut(Schema):
    """Whether the chain's head is anchored, and how recently."""

    is_configured: bool
    trusted_public_key_fingerprint: str | None
    total_checkpoints: int
    latest: CheckpointOut | None
    #: Audit entries written since the last checkpoint — the window in
    #: which a rewrite would currently go unanchored.
    entries_since_latest: int | None
    message: str
