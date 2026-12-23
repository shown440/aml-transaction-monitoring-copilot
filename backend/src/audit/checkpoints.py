"""Signed checkpoints over the audit chain's head.

The gap this closes
-------------------
The hash chain makes tampering *evident*: altering row 500 invalidates
row 500 and every row after it, and the verifier reports the first break.
It does not make tampering *hard*. A database superuser can edit row 500
and recompute the whole tail, and the chain then verifies perfectly — it
has no idea what the head used to be.

A checkpoint is the missing memory. At intervals, the head's sequence and
hash are signed with a private key that **is not in the database**, and
the signature is stored alongside. An attacker who rewrites history now
has to produce a signature over the new head, which needs a key the
database does not contain. Without it, the stored checkpoint and the
recomputed chain disagree, and the disagreement names the sequence where
history was changed.

What this does and does not buy
------------------------------
It is honest to be precise about the boundary, because "cryptographically
signed" is the sort of phrase that invites more trust than it earns:

* **Closed.** Rewriting the chain inside the database is now detectable
  after the fact, by anyone holding the public key, even if every row
  hash in the table is internally consistent.
* **Closed.** Deleting the inconvenient checkpoints is detectable too,
  because checkpoints carry their own sequence and the gap shows — and
  because they are meant to be exported, so copies exist outside.
* **Open.** Someone who can read the application host's filesystem can
  read the signing key and forge checkpoints. Moving that boundary means
  a KMS or an HSM, which is a deployment decision this repository cannot
  make. The key living outside the *database* is the meaningful step:
  a database dump, a replica, a backup and a stolen ``SELECT *`` no
  longer contain the means to forge.
* **Open.** A checkpoint proves the head's value at signing time. It says
  nothing about what happened between two checkpoints, so the interval is
  the window an attacker has. That is a tuning decision, not a flaw to
  hide: the default is daily, and the setting is in plain sight.

Why no outbound call
--------------------
A public timestamping authority or a blockchain anchor would add
third-party evidence of *when* the head existed. Both were rejected
deliberately: this system screens financial transactions, and a
compliance control that depends on an external service being reachable
degrades in exactly the circumstances where it matters most. Signing
locally keeps the control inside the trust boundary the institution
already owns. The checkpoint carries its own timestamp, which is weaker
than a notary's and is labelled as such.

Why Ed25519
-----------
Deterministic signatures, no parameter choices to get wrong, 64 bytes,
and verification needs only the 32-byte public key — which means an
examiner can verify an exported file with a short script and no access to
this system at all. RSA would work and would be larger in every
dimension, including the number of ways to misconfigure it.

Why the public key is stored on the row *and* pinned in configuration
---------------------------------------------------------------------
Stored, so an exported checkpoint is self-contained and verifiable by
someone who has only the file. Pinned, because a stored public key proves
nothing on its own: an attacker who re-signed the chain with their own key
would store their own public key beside it, and the file would verify
against itself. Verification therefore reports two separate facts — the
signature is valid, and the key that made it is the key this deployment
is configured to trust. A checkpoint that satisfies the first and fails
the second is the signature of exactly that attack.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from src.common.hashing import canonical_json, sha256_hex
from src.common.logging import get_logger
from src.config import Settings
from src.exceptions import ConfigurationError

__all__ = ["SIGNATURE_ALGORITHM", "CheckpointPayload", "CheckpointSigner"]

log = get_logger(__name__)

#: Named in every row, so a future migration to another algorithm can be
#: told apart from a forgery rather than inferred from the byte length.
SIGNATURE_ALGORITHM: Final[str] = "ed25519"


@dataclass(frozen=True, slots=True)
class CheckpointPayload:
    """Exactly what gets signed.

    Frozen and tiny on purpose: the signature covers these four fields and
    nothing else, so what a signature attests to is readable in one place.
    Adding a field here changes what every future signature means, which
    is why it is a dataclass rather than a loose dictionary assembled at
    the call site.
    """

    #: The chain head's sequence at signing time.
    sequence: int
    #: That row's ``row_hash``.
    chain_head_hash: str
    #: When the signature was made, ISO-8601 UTC. The institution's own
    #: clock — weaker than a notary's attestation, and labelled as such.
    signed_at: str
    #: Which chain. Lets one key serve more than one deployment without a
    #: checkpoint from staging verifying against production.
    environment: str

    def to_bytes(self) -> bytes:
        """The canonical bytes a signature is made over.

        ``canonical_json`` rather than any convenient string: sorted keys
        and fixed separators mean two processes signing the same facts
        produce the same bytes, which is the whole requirement. A format
        that varied by Python version would make old signatures
        unverifiable and look like tampering.
        """
        return canonical_json(
            {
                "sequence": self.sequence,
                "chain_head_hash": self.chain_head_hash,
                "signed_at": self.signed_at,
                "environment": self.environment,
            }
        ).encode("utf-8")


def _fingerprint(public_key: Ed25519PublicKey) -> str:
    """A short, stable name for a key.

    The SHA-256 of the raw public key, first sixteen hex characters. Long
    enough that a collision is not a practical concern for a handful of
    keys, short enough to appear in a log line and a UI column.
    """
    raw = public_key.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return sha256_hex(raw.hex())[:16]


class CheckpointSigner:
    """Signs and verifies checkpoints with one Ed25519 key pair.

    The private key is read from a **file**, named by
    ``AUDIT_CHECKPOINT_KEY_PATH``. Not from the database, which is the
    whole point, and not from an environment variable either: a key in the
    environment ends up in process listings, crash dumps and container
    inspection output, while a file can be mounted read-only and owned by
    one user.

    Verification does not need the private key, so a deployment that only
    verifies — an examiner's copy of this code, for instance — can be
    given the public key alone.
    """

    def __init__(
        self,
        *,
        private_key: Ed25519PrivateKey | None,
        public_key: Ed25519PublicKey,
    ) -> None:
        self._private_key = private_key
        self._public_key = public_key

    # ── Construction ─────────────────────────────────────────────────

    @classmethod
    def from_settings(cls, settings: Settings) -> CheckpointSigner | None:
        """Load the signing key, or ``None`` when none is configured.

        ``None`` rather than an exception: checkpointing is a control that
        a deployment may not have set up yet, and a service that refused
        to start without a signing key would make the audit trail *less*
        available in exchange for a guarantee it was not yet asked for.
        The caller logs the absence; the job skips; the API says so.

        :raises ConfigurationError: the path is set but unusable. That is
            a different situation — somebody intended to sign and the
            deployment is wrong — and failing loudly is the correct
            answer.
        """
        configured = settings.audit_checkpoint_key_path.strip()
        if not configured:
            return None

        path = Path(configured)
        try:
            material = path.read_bytes()
        except OSError as error:
            raise ConfigurationError(
                f"AUDIT_CHECKPOINT_KEY_PATH points at {path}, which cannot be read. "
                "Generate a key with: openssl genpkey -algorithm ed25519 -out "
                "audit-checkpoint.key"
            ) from error

        try:
            loaded = serialization.load_pem_private_key(material, password=None)
        except (ValueError, TypeError) as error:
            raise ConfigurationError(
                f"The file at {path} is not a readable PEM private key."
            ) from error

        if not isinstance(loaded, Ed25519PrivateKey):
            raise ConfigurationError(
                f"The key at {path} is {type(loaded).__name__}, not Ed25519. "
                "Regenerate it with: openssl genpkey -algorithm ed25519"
            )

        return cls(private_key=loaded, public_key=loaded.public_key())

    @classmethod
    def from_public_key_pem(cls, pem: str) -> CheckpointSigner:
        """A verify-only signer, built from a stored public key.

        Used to check an exported checkpoint whose key is not the one this
        deployment holds — the signature is then valid or not on its own
        terms, and whether that key is *trusted* is a separate question
        the service answers against the configured fingerprint.
        """
        loaded = serialization.load_pem_public_key(pem.encode("utf-8"))
        if not isinstance(loaded, Ed25519PublicKey):
            raise ConfigurationError("The stored checkpoint key is not an Ed25519 public key.")
        return cls(private_key=None, public_key=loaded)

    # ── Identity ─────────────────────────────────────────────────────

    @property
    def can_sign(self) -> bool:
        return self._private_key is not None

    @property
    def fingerprint(self) -> str:
        return _fingerprint(self._public_key)

    @property
    def public_key_pem(self) -> str:
        """The public key, PEM encoded, for storing on the checkpoint."""
        return self._public_key.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode("ascii")

    # ── Use ──────────────────────────────────────────────────────────

    def sign(self, payload: CheckpointPayload) -> str:
        """Sign a payload. :returns: the signature, base64 encoded.

        Base64 rather than hex: it is half the length in a database column
        that is written daily and read in bulk, and every language an
        examiner might verify with has a decoder in its standard library.
        """
        if self._private_key is None:
            raise ConfigurationError("This signer holds only a public key and cannot sign.")
        return base64.b64encode(self._private_key.sign(payload.to_bytes())).decode("ascii")

    def verify(self, payload: CheckpointPayload, signature: str) -> bool:
        """Is this signature valid for this payload, under this key?

        Returns a boolean rather than raising: a failed verification is an
        expected, reportable outcome of an integrity check, not an
        exceptional condition. The caller turns it into a finding.
        """
        try:
            self._public_key.verify(base64.b64decode(signature), payload.to_bytes())
        except (InvalidSignature, ValueError, TypeError):
            return False
        return True
