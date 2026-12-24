"""Signing and verifying audit checkpoints, without a database.

What is being asserted here is the cryptography and the canonicalisation —
the parts that have to be exactly right for an exported checkpoint to be
verifiable years later by somebody with a public key and no access to this
system. The database half is in the integration suite.
"""

from __future__ import annotations

import base64
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.rsa import generate_private_key

from src.audit.checkpoints import SIGNATURE_ALGORITHM, CheckpointPayload, CheckpointSigner
from src.exceptions import ConfigurationError


def _payload(**overrides) -> CheckpointPayload:
    fields = {
        "sequence": 1234,
        "chain_head_hash": "a" * 64,
        "signed_at": "2026-12-22T03:30:00+00:00",
        "environment": "production",
    }
    fields.update(overrides)
    return CheckpointPayload(**fields)  # type: ignore[arg-type]


def _signer() -> CheckpointSigner:
    key = Ed25519PrivateKey.generate()
    return CheckpointSigner(private_key=key, public_key=key.public_key())


def _write_key(directory: Path, key: Ed25519PrivateKey | None = None) -> Path:
    key = key or Ed25519PrivateKey.generate()
    path = directory / "checkpoint.key"
    path.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    return path


class TestPayload:
    def test_the_signed_bytes_are_canonical(self):
        """Two processes signing the same facts must produce the same bytes.

        Sorted keys and fixed separators. A format that varied by Python
        version would make old signatures unverifiable, which would read
        as tampering.
        """
        assert _payload().to_bytes() == (
            b'{"chain_head_hash":"' + b"a" * 64 + b'","environment":"production",'
            b'"sequence":1234,"signed_at":"2026-12-22T03:30:00+00:00"}'
        )

    def test_every_field_is_covered(self):
        """Changing any one of the four changes the bytes.

        If a field were omitted from the signature, an attacker could
        alter it freely and the signature would still verify — which is
        the whole class of bug this asserts away.
        """
        base = _payload().to_bytes()
        for field, value in (
            ("sequence", 1235),
            ("chain_head_hash", "b" * 64),
            ("signed_at", "2026-12-22T03:31:00+00:00"),
            ("environment", "staging"),
        ):
            assert _payload(**{field: value}).to_bytes() != base


class TestSigning:
    def test_a_signature_verifies_against_its_own_payload(self):
        signer = _signer()
        payload = _payload()
        assert signer.verify(payload, signer.sign(payload))

    def test_a_signature_does_not_verify_against_a_changed_payload(self):
        """The point of the exercise: the head cannot be edited quietly."""
        signer = _signer()
        signature = signer.sign(_payload())
        assert not signer.verify(_payload(chain_head_hash="b" * 64), signature)

    def test_a_staging_checkpoint_does_not_verify_as_production(self):
        """One key may serve several deployments; one chain may not."""
        signer = _signer()
        signature = signer.sign(_payload(environment="staging"))
        assert not signer.verify(_payload(environment="production"), signature)

    def test_another_key_does_not_verify(self):
        signature = _signer().sign(_payload())
        assert not _signer().verify(_payload(), signature)

    def test_a_malformed_signature_is_false_rather_than_an_exception(self):
        """A failed check is a reportable finding, not a crash.

        An integrity check that raises on corrupt input is an integrity
        check that stops at the first bad row instead of reporting it.
        """
        signer = _signer()
        assert not signer.verify(_payload(), "not base64 at all!!")
        assert not signer.verify(_payload(), base64.b64encode(b"short").decode())

    def test_the_signature_is_base64_and_the_right_size(self):
        """Ed25519 signatures are 64 bytes; the column is sized for that."""
        signature = _signer().sign(_payload())
        assert len(base64.b64decode(signature)) == 64
        assert len(signature) <= 128

    def test_signing_is_deterministic(self):
        """Ed25519 has no nonce, so the same facts give the same signature.

        Worth asserting because it means a checkpoint can be re-derived
        and compared byte for byte, not merely verified.
        """
        signer = _signer()
        assert signer.sign(_payload()) == signer.sign(_payload())

    def test_a_verify_only_signer_refuses_to_sign(self):
        signer = CheckpointSigner.from_public_key_pem(_signer().public_key_pem)
        assert not signer.can_sign
        with pytest.raises(ConfigurationError):
            signer.sign(_payload())

    def test_a_verify_only_signer_still_verifies(self):
        """What an examiner does with an exported file and nothing else."""
        original = _signer()
        signature = original.sign(_payload())
        from_file = CheckpointSigner.from_public_key_pem(original.public_key_pem)
        assert from_file.verify(_payload(), signature)
        assert from_file.fingerprint == original.fingerprint


class TestFingerprint:
    def test_it_is_stable_across_reloads(self):
        key = Ed25519PrivateKey.generate()
        first = CheckpointSigner(private_key=key, public_key=key.public_key())
        second = CheckpointSigner.from_public_key_pem(first.public_key_pem)
        assert first.fingerprint == second.fingerprint

    def test_different_keys_have_different_fingerprints(self):
        assert _signer().fingerprint != _signer().fingerprint

    def test_it_is_short_enough_for_a_log_line(self):
        assert len(_signer().fingerprint) == 16


class TestLoading:
    def test_no_path_means_no_signer(self, settings):
        """Not an error: a deployment may not have set this up yet.

        Refusing to start without a signing key would make the audit
        trail less available in exchange for a guarantee nobody asked
        for.
        """
        assert CheckpointSigner.from_settings(settings) is None

    def test_a_key_file_is_loaded(self, settings, tmp_path):
        path = _write_key(tmp_path)
        configured = settings.model_copy(update={"audit_checkpoint_key_path": str(path)})
        signer = CheckpointSigner.from_settings(configured)
        assert signer is not None
        assert signer.can_sign

    def test_a_missing_file_is_a_configuration_error(self, settings, tmp_path):
        """Intent was stated and the deployment is wrong: fail loudly."""
        configured = settings.model_copy(
            update={"audit_checkpoint_key_path": str(tmp_path / "absent.key")}
        )
        with pytest.raises(ConfigurationError, match="cannot be read"):
            CheckpointSigner.from_settings(configured)

    def test_a_file_that_is_not_a_key_is_a_configuration_error(self, settings, tmp_path):
        path = tmp_path / "junk.key"
        path.write_text("this is not a PEM file")
        configured = settings.model_copy(update={"audit_checkpoint_key_path": str(path)})
        with pytest.raises(ConfigurationError, match="not a readable PEM"):
            CheckpointSigner.from_settings(configured)

    def test_a_key_of_the_wrong_type_is_refused(self, settings, tmp_path):
        """An RSA key would work cryptographically and is still refused.

        The algorithm is named in every stored row. Silently accepting a
        different one would make ``algorithm`` a field that cannot be
        trusted, which is worse than not having it.
        """
        path = tmp_path / "rsa.key"
        path.write_bytes(
            generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.PKCS8,
                encryption_algorithm=serialization.NoEncryption(),
            )
        )
        configured = settings.model_copy(update={"audit_checkpoint_key_path": str(path)})
        with pytest.raises(ConfigurationError, match="not Ed25519"):
            CheckpointSigner.from_settings(configured)

    def test_the_algorithm_is_named_rather_than_implied(self):
        """Named in every stored row, not inferred from a byte length.

        A future migration to another algorithm has to be tellable from a
        forgery, and a column that says which one was used is the only
        thing that makes that possible.
        """
        assert SIGNATURE_ALGORITHM == "ed25519"
