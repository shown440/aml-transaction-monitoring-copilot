"""Canonical serialisation and the hashes built on top of it.

Three things in this system depend on hashing the *same* input to the
*same* digest, forever:

``evidence_hash``
    A fingerprint of a rule engine verdict. Re-screen the same
    transactions and you must get the same hash — that is the
    reproducibility claim, made checkable instead of asserted.

``alert_id``
    Derived from ``evidence_hash``, so an alert id is a function of its
    evidence rather than a random UUID. Re-running a batch cannot create
    duplicate alerts for an unchanged finding, which is what makes ingest
    idempotent.

``audit_log.row_hash``
    Each audit row commits to its predecessor's hash. Altering or deleting
    any historical row breaks every hash after it, so tampering is
    detectable rather than merely discouraged.

All three need one property: canonical bytes. ``json.dumps`` with default
settings is not canonical — key order and float formatting vary — so
serialisation goes through :func:`canonical_json` and nothing else.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any
from uuid import UUID

from src.constants import ALERT_ID_HASH_CHARS, ALERT_ID_PREFIX, GENESIS_HASH

__all__ = [
    "GENESIS_HASH",
    "audit_row_hash",
    "canonical_json",
    "derive_alert_id",
    "sha256_hex",
]


def _canonicalise(value: Any) -> Any:
    """Reduce arbitrary Python to JSON-safe, order-stable primitives.

    ``Decimal`` becomes its exact decimal *string*, never a float. Turning
    ``Decimal("1000000.00")`` into ``1000000.0`` would make the digest
    depend on binary floating-point formatting, and two runs on different
    platforms could then disagree about whether evidence had changed.
    """
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, dict):
        # Sorted keys: a dict's insertion order must not change the digest.
        return {
            str(k): _canonicalise(v) for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))
        }
    if isinstance(value, list | tuple):
        return [_canonicalise(v) for v in value]
    if isinstance(value, set | frozenset):
        # Sets have no order, so sort their canonical forms for stability.
        return sorted((_canonicalise(v) for v in value), key=repr)
    if isinstance(value, float):
        # A float here means a caller used the wrong type for something
        # numeric. Fail loudly rather than bake drift into an audit hash.
        raise TypeError(
            "float is not canonicalisable — use Decimal or str for any value "
            "that feeds a hash (see core.money)"
        )
    return value


def canonical_json(payload: Any) -> str:
    """Deterministic JSON: sorted keys, no insignificant whitespace, UTF-8.

    ``ensure_ascii=False`` keeps Bengali text as Bengali, which matters
    because the Bengali narrative summary is part of the hashed record.
    """
    return json.dumps(
        _canonicalise(payload),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def sha256_hex(payload: Any) -> str:
    """SHA-256 of the canonical JSON form, as 64 lower-case hex chars."""
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def derive_alert_id(account_no: str, evidence_hash: str) -> str:
    """Deterministic alert id: ``ALT`` + 12 hex chars.

    An account plus an evidence fingerprint always yields the same id, so
    re-screening an unchanged account is a no-op upsert rather than a
    duplicate case in the analyst's queue.

    A ``uuid4`` here would be the obvious choice and the wrong one: it
    leaves the *rule hits* reproducible but the *alert* not, which is
    enough to undermine the whole deterministic-replay guarantee.
    """
    digest = sha256_hex({"account_no": account_no, "evidence_hash": evidence_hash})
    return f"{ALERT_ID_PREFIX}{digest[:ALERT_ID_HASH_CHARS].upper()}"


def audit_row_hash(
    *,
    sequence: int,
    actor_id: str | None,
    action: str,
    entity_type: str,
    entity_id: str | None,
    payload: dict[str, Any],
    occurred_at: datetime,
    prev_hash: str,
) -> str:
    """One link in the audit chain.

    ``prev_hash`` is inside the digest, which is the whole point: row *n*
    commits to row *n-1*. Rewriting history means recomputing every
    subsequent hash, and ``scripts/verify_audit.py`` walks the chain to
    find the first row where that was not done.

    ``sequence`` is included so two rows with identical content at the same
    instant still hash differently and cannot be reordered unnoticed.
    """
    return sha256_hex(
        {
            "sequence": sequence,
            "actor_id": actor_id,
            "action": action,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "payload": payload,
            "occurred_at": occurred_at,
            "prev_hash": prev_hash,
        }
    )
