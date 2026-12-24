"""Creating, listing and verifying signed audit checkpoints.

Kept apart from :class:`~src.audit.service.AuditService` on purpose. That
class is on the write path of every request in the system and takes only a
session; this one needs settings and a signing key, and loading a key file
is not something a request handler should be doing by accident.

See :mod:`src.audit.checkpoints` for what a signature here establishes and
where the boundary is.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.audit.checkpoints import SIGNATURE_ALGORITHM, CheckpointPayload, CheckpointSigner
from src.audit.constants import AuditAction
from src.audit.models import AuditCheckpoint, AuditEntry
from src.audit.service import AuditService
from src.common.clock import utc_now
from src.common.logging import get_logger
from src.config import Settings
from src.exceptions import ConfigurationError

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class CheckpointVerdict:
    """What one stored checkpoint says when it is checked again.

    Three independent facts, reported separately because they fail for
    different reasons and a reviewer needs to know which:

    * ``signature_valid`` — the signature matches the payload under the
      key stored on the row. False means the row itself was altered.
    * ``key_is_trusted`` — that key is the one this deployment is
      configured to trust. False with a valid signature is the signature
      of a re-signing attack: somebody produced consistent checkpoints
      with their own key.
    * ``chain_matches`` — the audit row at ``head_sequence`` still has the
      hash the checkpoint pinned. False means the chain was rewritten
      after this checkpoint was made, which is the gap checkpoints exist
      to close.

    A ``None`` on ``chain_matches`` means the row is simply not there any
    more, which is itself a finding and is reported as its own message
    rather than collapsed into "false".
    """

    checkpoint_id: str
    head_sequence: int
    signed_at: str
    public_key_fingerprint: str
    signature_valid: bool
    key_is_trusted: bool
    chain_matches: bool | None
    message: str

    @property
    def is_sound(self) -> bool:
        return self.signature_valid and self.key_is_trusted and self.chain_matches is True


class AuditCheckpointService:
    """The checkpoint lifecycle: sign one, list them, check them."""

    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self._session = session
        self._settings = settings
        self._signer = CheckpointSigner.from_settings(settings)

    @property
    def is_configured(self) -> bool:
        """Is there a signing key at all?

        Exposed so the API can answer "checkpointing is not set up" rather
        than returning an empty list that reads as "the chain has never
        been checkpointed", which is a different and much worse fact.
        """
        return self._signer is not None and self._signer.can_sign

    @property
    def trusted_fingerprint(self) -> str | None:
        """The key this deployment trusts, configured or implied."""
        pinned = self._settings.audit_checkpoint_trusted_fingerprint.strip()
        if pinned:
            return pinned
        return None if self._signer is None else self._signer.fingerprint

    # ── Creating ─────────────────────────────────────────────────────

    async def create(self, *, actor_id: str | None = None) -> AuditCheckpoint:
        """Sign the chain's current head and store the result.

        :raises ConfigurationError: no signing key is configured.
        :raises ValueError: the chain is empty, so there is no head to
            pin. Signing a checkpoint over nothing would produce a row
            that looks like evidence and attests to no state at all.

        The audit entry recording the signing is written **after** the
        checkpoint, so it is not part of the head this checkpoint pins.
        The next checkpoint covers it, which is how a skipped signing
        becomes visible: the chain records the gap between two
        checkpoints even when the checkpoint table does not.
        """
        if self._signer is None or not self._signer.can_sign:
            raise ConfigurationError(
                "No audit checkpoint signing key is configured. "
                "Set AUDIT_CHECKPOINT_KEY_PATH to an Ed25519 PEM private key."
            )

        head = await self._session.scalar(
            select(AuditEntry).order_by(AuditEntry.sequence.desc()).limit(1)
        )
        if head is None:
            raise ValueError("The audit chain is empty; there is no head to checkpoint.")

        signed_at = utc_now()
        payload = CheckpointPayload(
            sequence=head.sequence,
            chain_head_hash=head.row_hash,
            signed_at=signed_at.isoformat(),
            environment=self._settings.app_env,
        )
        checkpoint = AuditCheckpoint(
            head_sequence=payload.sequence,
            chain_head_hash=payload.chain_head_hash,
            signed_at=signed_at,
            environment=payload.environment,
            algorithm=SIGNATURE_ALGORITHM,
            signature=self._signer.sign(payload),
            public_key_fingerprint=self._signer.fingerprint,
            public_key_pem=self._signer.public_key_pem,
        )
        self._session.add(checkpoint)
        await self._session.flush()

        await AuditService(self._session).record(
            action=AuditAction.AUDIT_CHECKPOINT_SIGNED,
            entity_type="audit_checkpoint",
            entity_id=checkpoint.id,
            actor_id=actor_id,
            payload={
                "head_sequence": checkpoint.head_sequence,
                "chain_head_hash": checkpoint.chain_head_hash,
                "public_key_fingerprint": checkpoint.public_key_fingerprint,
            },
        )
        log.info(
            "audit checkpoint signed",
            head_sequence=checkpoint.head_sequence,
            fingerprint=checkpoint.public_key_fingerprint,
        )
        return checkpoint

    # ── Reading ──────────────────────────────────────────────────────

    async def list(self, *, limit: int = 50, offset: int = 0) -> tuple[list[AuditCheckpoint], int]:
        """Checkpoints, newest first, with the total."""
        total = int(
            await self._session.scalar(select(func.count()).select_from(AuditCheckpoint)) or 0
        )
        rows = await self._session.scalars(
            select(AuditCheckpoint)
            .order_by(AuditCheckpoint.head_sequence.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(rows), total

    async def latest(self) -> AuditCheckpoint | None:
        return await self._session.scalar(
            select(AuditCheckpoint).order_by(AuditCheckpoint.head_sequence.desc()).limit(1)
        )

    # ── Verifying ────────────────────────────────────────────────────

    async def verify_all(self, *, limit: int = 50) -> list[CheckpointVerdict]:
        """Re-check the most recent checkpoints against the chain.

        Bounded rather than exhaustive: each verdict costs one indexed
        lookup against ``audit_log``, and the useful question in an
        investigation is "do the recent ones still hold", which localises
        a rewrite to a window. An examiner wanting every checkpoint has
        the export.
        """
        # Dropped *before* anything is loaded, for the same reason
        # ``verify_chain`` does it: a cached row would let the verifier
        # check the application's own view rather than what is stored,
        # which is the thing it exists to distrust. Expiring afterwards
        # would also leave the loaded rows needing a lazy refresh on first
        # attribute access, which is IO in the wrong place on an async
        # session.
        self._session.expire_all()
        checkpoints, _ = await self.list(limit=limit)

        trusted = self.trusted_fingerprint
        verdicts: list[CheckpointVerdict] = []
        for checkpoint in checkpoints:
            verdicts.append(await self._verify_one(checkpoint, trusted=trusted))
        return verdicts

    async def _verify_one(
        self, checkpoint: AuditCheckpoint, *, trusted: str | None
    ) -> CheckpointVerdict:
        payload = CheckpointPayload(
            sequence=checkpoint.head_sequence,
            chain_head_hash=checkpoint.chain_head_hash,
            signed_at=checkpoint.signed_at.isoformat(),
            environment=checkpoint.environment,
        )
        # Verified against the key stored on the row, then separately
        # asked whether that key is the trusted one. Checking only the
        # configured key would report "invalid signature" for a forgery,
        # which reads as corruption rather than as what it is.
        try:
            verifier = CheckpointSigner.from_public_key_pem(checkpoint.public_key_pem)
            signature_valid = verifier.verify(payload, checkpoint.signature)
        except ConfigurationError:
            signature_valid = False

        key_is_trusted = trusted is not None and checkpoint.public_key_fingerprint == trusted

        stored_hash = await self._session.scalar(
            select(AuditEntry.row_hash).where(AuditEntry.sequence == checkpoint.head_sequence)
        )
        chain_matches = None if stored_hash is None else stored_hash == checkpoint.chain_head_hash

        return CheckpointVerdict(
            checkpoint_id=checkpoint.id,
            head_sequence=checkpoint.head_sequence,
            signed_at=checkpoint.signed_at.isoformat(),
            public_key_fingerprint=checkpoint.public_key_fingerprint,
            signature_valid=signature_valid,
            key_is_trusted=key_is_trusted,
            chain_matches=chain_matches,
            message=_message(signature_valid, key_is_trusted, chain_matches),
        )

    # ── Exporting ────────────────────────────────────────────────────

    async def export(self) -> dict[str, object]:
        """Every checkpoint, in a form that verifies without this system.

        The point of the export is that copies live somewhere this
        database cannot reach. A checkpoint table an attacker can delete
        from pins nothing on its own; one that was downloaded last month
        and sits in a compliance share is what makes the deletion
        detectable.

        Self-contained deliberately: each record carries its own public
        key and the exact payload fields the signature covers, so the
        verification is a dozen lines in any language. The algorithm is
        named rather than implied by the signature's length.
        """
        checkpoints, total = await self.list(limit=10_000)
        return {
            "exported_at": utc_now().isoformat(),
            "environment": self._settings.app_env,
            "algorithm": SIGNATURE_ALGORITHM,
            "trusted_public_key_fingerprint": self.trusted_fingerprint,
            "signed_fields": ["sequence", "chain_head_hash", "signed_at", "environment"],
            "canonicalisation": (
                "JSON with sorted keys, separators (',', ':'), UTF-8, no escaping of "
                "non-ASCII characters"
            ),
            "total": total,
            "checkpoints": [
                {
                    "checkpoint_id": row.id,
                    "sequence": row.head_sequence,
                    "chain_head_hash": row.chain_head_hash,
                    "signed_at": row.signed_at.isoformat(),
                    "environment": row.environment,
                    "signature": row.signature,
                    "public_key_fingerprint": row.public_key_fingerprint,
                    "public_key_pem": row.public_key_pem,
                }
                for row in checkpoints
            ],
        }


def _message(signature_valid: bool, key_is_trusted: bool, chain_matches: bool | None) -> str:
    """One sentence a reviewer can act on, in order of severity."""
    if not signature_valid:
        return (
            "The signature does not match this checkpoint's own contents: the stored row "
            "was altered."
        )
    if not key_is_trusted:
        return (
            "The signature is valid, but it was made with a key this deployment does not "
            "trust. A re-signed chain looks exactly like this."
        )
    if chain_matches is None:
        return (
            "The audit entry this checkpoint pins no longer exists. The chain was "
            "truncated or the row was deleted."
        )
    if not chain_matches:
        return (
            "The audit entry at this sequence no longer has the hash that was signed: "
            "the chain was rewritten after this checkpoint was made."
        )
    return "Signed by the trusted key, and the chain still matches what was signed."
