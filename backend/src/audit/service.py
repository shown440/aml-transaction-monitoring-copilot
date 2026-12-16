"""Writing and verifying the hash-chained audit log.

Appending a link
----------------
Each row commits to its predecessor's hash, so the write must read the
current head and extend it. That read-then-write is a race: two concurrent
appends could both read head *n* and both claim position *n+1*, producing
a fork in the chain that the verifier would report as tampering.

The race is closed with ``SELECT ... FOR UPDATE`` on the head row, which
serialises appends within the transaction. The cost is that audit writes
do not parallelise — acceptable, because an audit entry accompanies a
human action, not a per-transaction event, so the volume is small. If it
ever became a bottleneck the honest answer is a dedicated append service,
not a weaker chain.

Verification
------------
:meth:`AuditService.verify_chain` recomputes every hash and reports the
first sequence that fails, which localises the earliest tampered or
deleted row. Gaps in the sequence are reported too: a deleted row leaves
its hash referenced by the next one, so deletion cannot hide either.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.audit.constants import AuditAction
from src.audit.models import AuditEntry
from src.audit.schemas import AuditEntryOut, ChainVerificationOut
from src.common.clock import utc_now
from src.common.hashing import GENESIS_HASH, audit_row_hash
from src.common.logging import get_logger, request_id_ctx
from src.constants import SENSITIVE_BODY_KEYS

log = get_logger(__name__)

_MAX_PAYLOAD_DEPTH = 6


def scrub(payload: Any, depth: int = 0) -> Any:
    """Remove secrets from an audit payload before it is written.

    The audit log is the longest-retained store in the system. A password
    or token written here is disclosed for as long as the retention policy
    runs — typically years after the credential was rotated. Scrubbing
    happens at the single write path so no caller can forget.
    """
    if depth > _MAX_PAYLOAD_DEPTH:
        return "<truncated>"
    if isinstance(payload, dict):
        return {
            key: ("***" if str(key).lower() in SENSITIVE_BODY_KEYS else scrub(value, depth + 1))
            for key, value in payload.items()
        }
    if isinstance(payload, list | tuple):
        return [scrub(item, depth + 1) for item in payload]
    return payload


class AuditService:
    """Appends to, and verifies, the audit chain."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ── Append ───────────────────────────────────────────────────────

    async def record(
        self,
        *,
        action: AuditAction,
        entity_type: str,
        entity_id: str | None = None,
        payload: dict[str, Any] | None = None,
        actor_id: str | None = None,
        actor_email: str | None = None,
        actor_role: str | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
        occurred_at: datetime | None = None,
    ) -> AuditEntry:
        """Append one entry, extending the chain.

        Joins the caller's transaction rather than opening its own. That is
        deliberate: the audit entry and the action it describes commit or
        roll back together, so there can be no entry for a change that was
        rolled back, and no change without an entry.
        """
        head = await self._lock_head()
        prev_hash = head.row_hash if head is not None else GENESIS_HASH
        sequence = (head.sequence + 1) if head is not None else 1

        clean_payload = scrub(payload or {})
        moment = occurred_at or utc_now()

        row_hash = audit_row_hash(
            sequence=sequence,
            actor_id=actor_id,
            action=action.value,
            entity_type=entity_type,
            entity_id=entity_id,
            payload=clean_payload,
            occurred_at=moment,
            prev_hash=prev_hash,
        )

        entry = AuditEntry(
            sequence=sequence,
            actor_id=actor_id,
            actor_email=actor_email,
            actor_role=actor_role,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            payload=clean_payload,
            occurred_at=moment,
            prev_hash=prev_hash,
            row_hash=row_hash,
            ip_address=ip_address,
            user_agent=(user_agent or "")[:300] or None,
            request_id=request_id_ctx.get(),
        )
        self._session.add(entry)
        # Flush, not commit: surfaces a constraint violation here, while
        # the surrounding transaction can still be rolled back as a whole.
        await self._session.flush()
        return entry

    async def _lock_head(self) -> AuditEntry | None:
        """Current chain head, row-locked for the rest of the transaction.

        ``skip_locked=False`` — the default — is what we want: a concurrent
        appender must *wait* for the head rather than skip it, or both
        would write the same sequence.
        """
        result = await self._session.execute(
            select(AuditEntry).order_by(AuditEntry.sequence.desc()).limit(1).with_for_update()
        )
        return result.scalar_one_or_none()

    # ── Verify ───────────────────────────────────────────────────────

    async def verify_chain(self, *, limit: int | None = None) -> ChainVerificationOut:
        """Recompute every hash and report the first break.

        Streams in sequence order with ``yield_per`` so verifying a large
        log does not load it all into memory — the verification must stay
        possible on the table it is protecting, however big that gets.
        """
        # Drop any cached state first. If this session already loaded an
        # audit row, SQLAlchemy's identity map would hand back the
        # in-memory copy and the verifier would check the application's
        # own view rather than what is actually stored — which is exactly
        # the thing it exists to distrust.
        self._session.expire_all()

        statement = select(AuditEntry).order_by(AuditEntry.sequence.asc())
        if limit:
            statement = statement.limit(limit)

        expected_prev = GENESIS_HASH
        expected_sequence = 1
        checked = 0
        head_hash: str | None = None

        stream = await self._session.stream_scalars(statement.execution_options(yield_per=500))
        async for entry in stream:
            checked += 1

            # A gap means a row was deleted. The chain hash would also
            # break, but reporting the gap explicitly names the cause.
            if entry.sequence != expected_sequence:
                return ChainVerificationOut(
                    rows_checked=checked,
                    is_intact=False,
                    first_broken_sequence=expected_sequence,
                    head_hash=head_hash,
                    message=(
                        f"Sequence gap: expected {expected_sequence}, found "
                        f"{entry.sequence}. One or more rows were deleted."
                    ),
                )

            if entry.prev_hash != expected_prev:
                return ChainVerificationOut(
                    rows_checked=checked,
                    is_intact=False,
                    first_broken_sequence=entry.sequence,
                    head_hash=head_hash,
                    message=(
                        f"Chain broken at sequence {entry.sequence}: prev_hash does "
                        "not match the preceding row's hash."
                    ),
                )

            recomputed = audit_row_hash(
                sequence=entry.sequence,
                actor_id=entry.actor_id,
                action=entry.action.value,
                entity_type=entry.entity_type,
                entity_id=entry.entity_id,
                payload=entry.payload,
                occurred_at=entry.occurred_at,
                prev_hash=entry.prev_hash,
            )
            if recomputed != entry.row_hash:
                return ChainVerificationOut(
                    rows_checked=checked,
                    is_intact=False,
                    first_broken_sequence=entry.sequence,
                    head_hash=head_hash,
                    message=(
                        f"Row {entry.sequence} was modified after it was written: "
                        "its stored hash does not match its content."
                    ),
                )

            expected_prev = entry.row_hash
            head_hash = entry.row_hash
            expected_sequence += 1

        return ChainVerificationOut(
            rows_checked=checked,
            is_intact=True,
            head_hash=head_hash,
            message=(
                f"Chain intact: {checked} entries verified."
                if checked
                else "Audit log is empty; nothing to verify."
            ),
        )

    # ── Read ─────────────────────────────────────────────────────────

    async def list_entries(
        self,
        *,
        entity_type: str | None = None,
        entity_id: str | None = None,
        actor_id: str | None = None,
        action: AuditAction | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[AuditEntryOut], int]:
        """Filtered page of audit entries, newest first, with a total count."""
        filters = []
        if entity_type:
            filters.append(AuditEntry.entity_type == entity_type)
        if entity_id:
            filters.append(AuditEntry.entity_id == entity_id)
        if actor_id:
            filters.append(AuditEntry.actor_id == actor_id)
        if action:
            filters.append(AuditEntry.action == action)

        total = await self._session.scalar(
            select(func.count()).select_from(AuditEntry).where(*filters)
        )
        rows = await self._session.scalars(
            select(AuditEntry)
            .where(*filters)
            .order_by(AuditEntry.sequence.desc())
            .limit(limit)
            .offset(offset)
        )
        entries = [
            AuditEntryOut(
                sequence=row.sequence,
                actor_id=row.actor_id,
                actor_email=row.actor_email,
                action=row.action.value,
                entity_type=row.entity_type,
                entity_id=row.entity_id,
                payload=row.payload,
                occurred_at=row.occurred_at,
                prev_hash=row.prev_hash,
                row_hash=row.row_hash,
                ip_address=str(row.ip_address) if row.ip_address else None,
            )
            for row in rows
        ]
        return entries, int(total or 0)
