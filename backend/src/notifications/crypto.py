"""Encryption at rest for the two secrets a channel has to be able to use.

Why encryption rather than hashing
----------------------------------
Everywhere else in this codebase a secret is hashed: a password is
verified, never recovered. These two are different in kind. An SMTP
password has to be *presented* to the mail server on every send, and a
webhook signing secret has to be *used* to compute an HMAC. A one-way
function cannot do either, so the only honest choices are to encrypt the
value or to keep it out of the database entirely.

Keeping it out of the database was the alternative, and it was rejected
for a stated reason: the requirement is that an administrator configures
delivery **in the console**. A design where the console stores the name of
an environment variable, and an operator then edits a file and restarts
the service, is not that requirement with better security — it is a
different product.

Why Fernet
----------
`cryptography`'s Fernet is AES-128-CBC with an HMAC-SHA256 over the
ciphertext and a version byte. It authenticates, it carries its own
format version, and it is one import. Raw AES-GCM would be a marginally
better primitive and a much larger surface to get wrong: a nonce the
caller has to keep unique, an AAD decision, and a bespoke envelope format
in a file nobody reviews twice.

What this does not claim
------------------------
The key lives in `NOTIFICATIONS_SECRET_KEY`, which means anyone who can
read the process environment can decrypt. That is a real limit and it is
stated rather than dressed up: this protects a database dump, a replica,
a backup and a careless `SELECT *` in a support session. It does not
protect against a compromised application host. A KMS or an HSM is where
that boundary moves, and both are deployment decisions this repository
cannot make.
"""

from __future__ import annotations

from collections.abc import Mapping
from functools import lru_cache
from typing import Any, Final

from cryptography.fernet import Fernet, InvalidToken

from src.config import Settings
from src.exceptions import ConfigurationError
from src.notifications.constants import SECRET_KEYS

#: Marks a stored value as ciphertext this module produced. Fernet tokens
#: are already recognisable, but a prefix makes an unencrypted legacy
#: value distinguishable without trying to decrypt it first.
PREFIX: Final[str] = "enc:v1:"


class SecretBox:
    """Encrypts and decrypts channel secrets with one symmetric key.

    Constructed per request from settings. Fernet objects are cheap and
    hold no connection state, so there is nothing to pool; the key
    derivation is cached because parsing it raises on a bad key and that
    error should be reported once, not once per field.
    """

    __slots__ = ("_fernet",)

    def __init__(self, key: str) -> None:
        self._fernet = _fernet_for(key)

    def seal(self, plaintext: str) -> str:
        """Encrypt one secret. An empty string stays empty.

        An empty value means "this channel has no secret", which is a
        legitimate state — a webhook to an internal endpoint on a trusted
        network need not be signed — and encrypting it would produce
        ciphertext that decrypts to nothing while looking configured.
        """
        if not plaintext:
            return ""
        return PREFIX + self._fernet.encrypt(plaintext.encode()).decode()

    def open(self, stored: str) -> str:
        """Decrypt one secret, raising if the key cannot read it.

        A wrong key is a configuration error, not a data error: the row is
        intact and will decrypt the moment the right key is supplied. It
        must not be reported as a corrupt channel, because that invites
        somebody to delete and recreate the channel — losing the audit
        trail to fix an environment variable.
        """
        if not stored:
            return ""
        if not stored.startswith(PREFIX):
            raise ConfigurationError(
                "A stored channel secret is not in the expected encrypted form."
            )
        try:
            return self._fernet.decrypt(stored[len(PREFIX) :].encode()).decode()
        except InvalidToken as exc:  # pragma: no cover - exercised via the service
            raise ConfigurationError(
                "A channel secret cannot be decrypted with the configured "
                "NOTIFICATIONS_SECRET_KEY. The key has changed, or this row was "
                "written by a different deployment."
            ) from exc


@lru_cache(maxsize=4)
def _fernet_for(key: str) -> Fernet:
    """Parse the key once. Cached by value, so a rotation builds a new one."""
    if not key:
        raise ConfigurationError(
            "NOTIFICATIONS_SECRET_KEY is not set, so channel secrets cannot be "
            "stored or read. Generate one with "
            '`python -c "from cryptography.fernet import Fernet; '
            'print(Fernet.generate_key().decode())"`.'
        )
    try:
        return Fernet(key.encode())
    except (ValueError, TypeError) as exc:
        raise ConfigurationError(
            "NOTIFICATIONS_SECRET_KEY is not a valid Fernet key. It must be "
            "32 url-safe base64-encoded bytes."
        ) from exc


def secret_box(settings: Settings) -> SecretBox:
    """Build the box for this deployment's key."""
    return SecretBox(settings.notifications_secret_key)


def open_config(config: Mapping[str, Any], settings: Settings) -> dict[str, Any]:
    """Return a channel configuration with its secret values decrypted.

    Lives here, next to the key handling, rather than on the service:
    the API's test-send and the worker's drain both need a usable
    configuration, and a second copy of this loop is a second place for
    somebody to forget a key name. The box is built lazily so a channel
    with no secrets works on a deployment that never set a key.
    """
    opened = dict(config)
    box: SecretBox | None = None
    for key in SECRET_KEYS:
        if opened.get(key):
            box = box or secret_box(settings)
            opened[key] = box.open(str(opened[key]))
    return opened


__all__ = ["PREFIX", "SecretBox", "open_config", "secret_box"]
