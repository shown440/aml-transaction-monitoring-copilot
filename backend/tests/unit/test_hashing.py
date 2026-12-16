"""Canonical serialisation and the hashes built on it.

Three guarantees depend on identical input producing an identical digest,
forever: the evidence fingerprint, the derived alert id, and the audit
chain. These tests pin the properties that make that true.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from src.common.hashing import (
    GENESIS_HASH,
    audit_row_hash,
    canonical_json,
    derive_alert_id,
    sha256_hex,
)
from src.constants import RiskLevel

MOMENT = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)


class TestCanonicalJson:
    def test_key_order_does_not_affect_output(self):
        """A dict's insertion order must not change the digest."""
        assert canonical_json({"a": 1, "b": 2}) == canonical_json({"b": 2, "a": 1})

    def test_nested_key_order_does_not_affect_output(self):
        first = {"outer": {"z": 1, "a": 2}, "list": [{"y": 1, "x": 2}]}
        second = {"list": [{"x": 2, "y": 1}], "outer": {"a": 2, "z": 1}}
        assert canonical_json(first) == canonical_json(second)

    def test_decimal_serialises_as_an_exact_string(self):
        """Never as a float.

        ``Decimal("1000000.00") -> 1000000.0`` would make the digest depend
        on binary floating-point formatting, and two platforms could then
        disagree about whether evidence had changed.
        """
        assert canonical_json({"amount": Decimal("1000000.00")}) == '{"amount":"1000000.00"}'

    def test_decimal_scale_is_preserved(self):
        """1.5 and 1.50 are different evidence and must hash differently."""
        assert sha256_hex(Decimal("1.5")) != sha256_hex(Decimal("1.50"))

    def test_float_is_rejected(self):
        """A float here means a caller used the wrong type."""
        with pytest.raises(TypeError, match="float is not canonicalisable"):
            canonical_json({"amount": 1000000.01})

    def test_enum_serialises_as_its_value(self):
        assert canonical_json({"level": RiskLevel.HIGH}) == '{"level":"high"}'

    def test_datetime_serialises_as_iso8601(self):
        assert "2026-06-01T12:00:00+00:00" in canonical_json({"at": MOMENT})

    def test_bengali_text_is_preserved(self):
        """The Bengali summary is part of the hashed record."""
        output = canonical_json({"summary": "ঝুঁকিপূর্ণ লেনদেন"})
        assert "ঝুঁকিপূর্ণ" in output

    def test_set_order_is_stabilised(self):
        """Sets have no order, so their canonical form must be sorted."""
        assert canonical_json({"c": {"b", "a"}}) == canonical_json({"c": {"a", "b"}})

    def test_output_has_no_insignificant_whitespace(self):
        assert canonical_json({"a": 1, "b": [1, 2]}) == '{"a":1,"b":[1,2]}'


class TestEvidenceHash:
    def test_identical_payloads_hash_identically(self):
        payload = {"rule_id": "R002", "amount": Decimal("950000.00")}
        assert sha256_hex(payload) == sha256_hex(dict(payload))

    def test_one_paisa_difference_changes_the_hash(self):
        """Evidence must be sensitive to the smallest unit of money."""
        assert sha256_hex({"a": Decimal("1000000.00")}) != sha256_hex({"a": Decimal("1000000.01")})

    def test_digest_is_64_hex_characters(self):
        digest = sha256_hex({"any": "payload"})
        assert len(digest) == 64
        assert all(c in "0123456789abcdef" for c in digest)


class TestAlertId:
    def test_same_account_and_evidence_gives_the_same_id(self):
        """Re-screening unchanged activity must not queue a duplicate case."""
        first = derive_alert_id("ACC-1", "a" * 64)
        second = derive_alert_id("ACC-1", "a" * 64)
        assert first == second

    def test_different_evidence_gives_a_different_id(self):
        assert derive_alert_id("ACC-1", "a" * 64) != derive_alert_id("ACC-1", "b" * 64)

    def test_different_account_gives_a_different_id(self):
        """Two accounts with identical activity are two separate cases."""
        assert derive_alert_id("ACC-1", "a" * 64) != derive_alert_id("ACC-2", "a" * 64)

    def test_format_is_stable(self):
        alert_id = derive_alert_id("ACC-1", "a" * 64)
        assert alert_id.startswith("ALT")
        assert len(alert_id) == 15
        assert alert_id[3:].isupper()


class TestAuditChain:
    def _link(self, sequence: int, prev_hash: str, payload: dict | None = None) -> str:
        return audit_row_hash(
            sequence=sequence,
            actor_id="user-1",
            action="alert_status_changed",
            entity_type="alert",
            entity_id="ALT1",
            payload=payload or {"from": "open", "to": "in_review"},
            occurred_at=MOMENT,
            prev_hash=prev_hash,
        )

    def test_genesis_hash_is_64_zeros(self):
        """Every row has the same shape, so the verifier needs no special
        case for the head of the chain."""
        assert GENESIS_HASH == "0" * 64

    def test_the_same_link_hashes_identically(self):
        assert self._link(1, GENESIS_HASH) == self._link(1, GENESIS_HASH)

    def test_changing_the_payload_changes_the_hash(self):
        """The core tamper-detection property."""
        original = self._link(1, GENESIS_HASH)
        tampered = self._link(1, GENESIS_HASH, {"from": "open", "to": "filed"})
        assert original != tampered

    def test_changing_the_predecessor_changes_the_hash(self):
        """Row n commits to row n-1, so history cannot be rewritten in place."""
        assert self._link(2, "a" * 64) != self._link(2, "b" * 64)

    def test_sequence_is_part_of_the_digest(self):
        """Two identical rows at the same instant must still differ, or they
        could be reordered unnoticed."""
        assert self._link(1, GENESIS_HASH) != self._link(2, GENESIS_HASH)

    def test_a_chain_verifies_end_to_end(self):
        """Builds five links and re-walks them, as the verifier does."""
        hashes = []
        previous = GENESIS_HASH
        for sequence in range(1, 6):
            current = self._link(sequence, previous)
            hashes.append((sequence, previous, current))
            previous = current

        for sequence, prev_hash, row_hash in hashes:
            assert self._link(sequence, prev_hash) == row_hash

    def test_tampering_breaks_every_subsequent_link(self):
        """Why a rewrite is detectable rather than merely discouraged.

        Recomputing row 3 with altered content yields a different hash, so
        row 4's stored ``prev_hash`` no longer matches — and so on to the
        head of the chain.
        """
        previous = GENESIS_HASH
        chain = []
        for sequence in range(1, 5):
            current = self._link(sequence, previous)
            chain.append((sequence, previous, current))
            previous = current

        _, prev_of_three, original_three = chain[2]
        tampered_three = self._link(3, prev_of_three, {"from": "open", "to": "filed"})
        assert tampered_three != original_three
        # Row 4 recorded prev_hash = original_three, which no longer matches.
        assert chain[3][1] == original_three
        assert chain[3][1] != tampered_three
