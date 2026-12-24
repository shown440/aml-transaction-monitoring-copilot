"""Generate the Ed25519 key pair that signs audit checkpoints.

Run with ``make audit-checkpoint-key`` or
``python -m scripts.audit_checkpoint_key [path]``.

``openssl genpkey -algorithm ed25519`` does the same job in one line. This
exists because the deployment that most needs a checkpoint key is often a
container with no ``openssl`` binary, and because it prints the matching
fingerprint — which is the value that goes into
``AUDIT_CHECKPOINT_TRUSTED_FINGERPRINT`` and has to be read off the key,
not guessed.

**It refuses to overwrite.** Replacing a signing key silently would leave
every existing checkpoint verifying against a key the deployment no longer
trusts, which reads exactly like the re-signing attack the fingerprint
check exists to catch.
"""

from __future__ import annotations

import stat
import sys
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from rich.console import Console

from src.audit.checkpoints import CheckpointSigner

console = Console()

DEFAULT_PATH = Path("audit-checkpoint.key")


def main() -> int:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PATH

    if path.exists():
        console.print(
            f"[red]{path} already exists.[/red] Replacing a signing key would leave every "
            "existing checkpoint verifying against a key this deployment no longer trusts — "
            "which is indistinguishable from the attack the fingerprint check detects. "
            "Move the old key aside deliberately if that is really what you want."
        )
        return 1

    private_key = Ed25519PrivateKey.generate()
    path.write_bytes(
        private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            # Unencrypted: the worker has to read it unattended, and a
            # passphrase it would have to store next to the key is
            # ceremony, not security. File permissions are the control
            # here, and a KMS is where that boundary actually moves.
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    # Owner read/write only. A signing key readable by the whole container
    # is a signing key available to every process in it.
    path.chmod(stat.S_IRUSR | stat.S_IWUSR)

    signer = CheckpointSigner(private_key=private_key, public_key=private_key.public_key())
    console.print(f"[green]Wrote[/green] {path} [dim](mode 0600)[/dim]")
    console.print(f"[bold]Fingerprint:[/bold] {signer.fingerprint}")
    console.print("\nAdd to the backend environment:")
    console.print(f"  AUDIT_CHECKPOINT_KEY_PATH={path}")
    console.print(f"  AUDIT_CHECKPOINT_TRUSTED_FINGERPRINT={signer.fingerprint}")
    console.print(
        "\n[dim]The public key is stored on every checkpoint, so an exported file "
        "verifies on its own. The fingerprint above is what makes a valid signature "
        "also a trusted one.[/dim]"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
