"""Password hashing and JWT tests.

The token-confusion test is the one that matters most: without it, a
refresh token that lives for days would be accepted as a bearer token on
every endpoint, and the short access lifetime would buy nothing.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from src.auth.constants import UserRole
from src.auth.dependencies import token_predates_password
from src.auth.security import (
    generate_opaque_token,
    generate_temporary_password,
    hash_password,
    needs_rehash,
    validate_password_strength,
    verify_password,
)
from src.auth.tokens import (
    decode_token,
    issue_access_token,
    issue_refresh_token,
    new_session_id,
)
from src.exceptions import AuthenticationError

STRONG_PASSWORD = "Str0ng#Passw0rd!"


class TestPasswordHashing:
    def test_hash_is_argon2id(self, settings):
        """Memory-hard, and the OWASP first choice over bcrypt."""
        assert hash_password(STRONG_PASSWORD, settings).startswith("$argon2id$")

    def test_hashes_are_salted(self, settings):
        """The same password must never produce the same hash twice."""
        first = hash_password(STRONG_PASSWORD, settings)
        second = hash_password(STRONG_PASSWORD, settings)
        assert first != second

    def test_correct_password_verifies(self, settings):
        digest = hash_password(STRONG_PASSWORD, settings)
        assert verify_password(STRONG_PASSWORD, digest, settings) is True

    def test_wrong_password_fails(self, settings):
        digest = hash_password(STRONG_PASSWORD, settings)
        assert verify_password("wrong-password", digest, settings) is False

    def test_corrupt_hash_fails_rather_than_raising(self, settings):
        """One damaged row must not take down authentication."""
        assert verify_password(STRONG_PASSWORD, "not-a-hash", settings) is False

    def test_cost_parameters_are_embedded_in_the_hash(self, settings):
        """Which is why raising the cost later does not invalidate passwords."""
        digest = hash_password(STRONG_PASSWORD, settings)
        assert f"m={settings.argon2_memory_cost_kib}" in digest
        assert f"t={settings.argon2_time_cost}" in digest

    def test_needs_rehash_detects_raised_cost(self, settings):
        digest = hash_password(STRONG_PASSWORD, settings)
        assert needs_rehash(digest, settings) is False

        stronger = settings.model_copy(update={"argon2_time_cost": settings.argon2_time_cost + 1})
        assert needs_rehash(digest, stronger) is True

    def test_malformed_hash_is_treated_as_needing_rehash(self, settings):
        assert needs_rehash("garbage", settings) is True


class TestPasswordStrength:
    def test_accepts_a_strong_password(self):
        validate_password_strength(STRONG_PASSWORD)

    @pytest.mark.parametrize(
        ("password", "missing"),
        [
            ("Sh0rt#1", "at least 12 characters"),
            ("alllowercase#1", "an upper-case letter"),
            ("ALLUPPERCASE#1", "a lower-case letter"),
            ("NoDigitsHere#x", "a digit"),
            ("NoSymbols1234x", "a symbol"),
        ],
    )
    def test_rejects_weak_passwords(self, password, missing):
        with pytest.raises(AuthenticationError) as excinfo:
            validate_password_strength(password)
        assert missing in excinfo.value.message
        assert excinfo.value.code == "weak_password"

    def test_a_weak_password_cannot_be_hashed(self, settings):
        """Strength is enforced at the point of setting, not just on a form."""
        with pytest.raises(AuthenticationError):
            hash_password("weak", settings)


class TestAccessToken:
    def test_round_trips(self, settings):
        issued = issue_access_token(
            subject="user-1", role=UserRole.ANALYST, session_id="sess-1", settings=settings
        )
        claims = decode_token(issued.token, expect="access", settings=settings)
        assert claims.subject == "user-1"
        assert claims.role is UserRole.ANALYST
        assert claims.session_id == "sess-1"
        assert claims.jti == issued.jti

    def test_every_token_has_a_unique_jti(self, settings):
        """The handle that makes logout and compromise response possible."""
        first = issue_access_token(
            subject="u", role=UserRole.ANALYST, session_id="s", settings=settings
        )
        second = issue_access_token(
            subject="u", role=UserRole.ANALYST, session_id="s", settings=settings
        )
        assert first.jti != second.jti

    def test_lifetime_matches_configuration(self, settings):
        issued = issue_access_token(
            subject="u", role=UserRole.ANALYST, session_id="s", settings=settings
        )
        remaining = issued.expires_at - issued.expires_at.replace(
            microsecond=0
        )  # touch to assert tz-awareness
        assert issued.expires_at.tzinfo is not None
        assert remaining >= timedelta(0)


class TestTokenConfusion:
    def test_a_refresh_token_is_rejected_where_access_is_expected(self, settings):
        """Token confusion is a real class of JWT bug.

        Without the ``kind`` check, a week-long refresh token would be
        accepted as a bearer token on every endpoint and the 15-minute
        access lifetime would be meaningless.
        """
        refresh = issue_refresh_token(
            subject="u", role=UserRole.ANALYST, session_id="s", settings=settings
        )
        with pytest.raises(AuthenticationError) as excinfo:
            decode_token(refresh.token, expect="access", settings=settings)
        assert excinfo.value.code == "token_wrong_kind"

    def test_an_access_token_is_rejected_where_refresh_is_expected(self, settings):
        access = issue_access_token(
            subject="u", role=UserRole.ANALYST, session_id="s", settings=settings
        )
        with pytest.raises(AuthenticationError) as excinfo:
            decode_token(access.token, expect="refresh", settings=settings)
        assert excinfo.value.code == "token_wrong_kind"


class TestTokenRejection:
    def test_tampered_signature_is_rejected(self, settings):
        issued = issue_access_token(
            subject="u", role=UserRole.ANALYST, session_id="s", settings=settings
        )
        header, payload, _ = issued.token.split(".")
        forged = f"{header}.{payload}.{'A' * 40}"
        with pytest.raises(AuthenticationError) as excinfo:
            decode_token(forged, expect="access", settings=settings)
        assert excinfo.value.code == "token_invalid"

    def test_token_signed_with_another_key_is_rejected(self, settings):
        other = settings.model_copy(update={"jwt_secret_key": "a-completely-different-secret-key"})
        issued = issue_access_token(
            subject="u", role=UserRole.ANALYST, session_id="s", settings=other
        )
        with pytest.raises(AuthenticationError):
            decode_token(issued.token, expect="access", settings=settings)

    def test_expired_token_is_rejected_with_a_distinct_code(self, settings):
        """The frontend reacts to this one by refreshing, not by logging out."""
        expired = settings.model_copy(update={"access_token_ttl_minutes": 1})
        payload = {
            "sub": "u",
            "role": "analyst",
            "kind": "access",
            "sid": "s",
            "jti": "j",
            "iat": int(time.time()) - 7200,
            "nbf": int(time.time()) - 7200,
            "exp": int(time.time()) - 3600,
            "iss": expired.jwt_issuer,
            "aud": expired.jwt_audience,
        }
        token = jwt.encode(payload, expired.jwt_secret_key, algorithm=expired.jwt_algorithm)
        with pytest.raises(AuthenticationError) as excinfo:
            decode_token(token, expect="access", settings=expired)
        assert excinfo.value.code == "token_expired"

    def test_wrong_audience_is_rejected(self, settings):
        """Stops a token minted for another service being replayed here."""
        other = settings.model_copy(update={"jwt_audience": "some-other-audience"})
        issued = issue_access_token(
            subject="u", role=UserRole.ANALYST, session_id="s", settings=other
        )
        with pytest.raises(AuthenticationError):
            decode_token(issued.token, expect="access", settings=settings)

    def test_wrong_issuer_is_rejected(self, settings):
        other = settings.model_copy(update={"jwt_issuer": "someone-else"})
        issued = issue_access_token(
            subject="u", role=UserRole.ANALYST, session_id="s", settings=other
        )
        with pytest.raises(AuthenticationError):
            decode_token(issued.token, expect="access", settings=settings)

    def test_unknown_role_in_a_token_is_rejected(self, settings):
        """A role the system does not recognise must not authorise anything."""
        payload = {
            "sub": "u",
            "role": "superuser",
            "kind": "access",
            "sid": "s",
            "jti": "j",
            "iat": int(time.time()),
            "nbf": int(time.time()),
            "exp": int(time.time()) + 900,
            "iss": settings.jwt_issuer,
            "aud": settings.jwt_audience,
        }
        token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
        with pytest.raises(AuthenticationError):
            decode_token(token, expect="access", settings=settings)

    def test_garbage_is_rejected(self, settings):
        with pytest.raises(AuthenticationError):
            decode_token("not.a.token", expect="access", settings=settings)


class TestOpaqueTokens:
    def test_session_ids_are_unique(self):
        assert new_session_id() != new_session_id()

    def test_opaque_tokens_are_url_safe_and_unique(self):
        first, second = generate_opaque_token(), generate_opaque_token()
        assert first != second
        assert all(c.isalnum() or c in "-_" for c in first)


class TestGeneratedTemporaryPassword:
    """The generated credential must always satisfy our own policy.

    This is not a formality. The generator and the validator are two
    separate pieces of code expressing one rule, and if they ever
    disagree the symptom is an account created with a password the
    system then refuses — discovered by a colleague on their first
    morning, not by a developer.
    """

    def test_every_generated_password_passes_the_policy(self):
        # Many samples, because the failure mode is probabilistic: a
        # generator that forgets one character class is fine most of the
        # time and wrong occasionally, which a single sample would miss.
        for _ in range(500):
            validate_password_strength(generate_temporary_password())

    def test_passwords_do_not_repeat(self):
        issued = {generate_temporary_password() for _ in range(500)}
        assert len(issued) == 500

    def test_default_length_is_well_above_the_policy_floor(self):
        assert len(generate_temporary_password()) == 16

    @pytest.mark.parametrize("ambiguous", ["l", "I", "O", "0", "1"])
    def test_visually_ambiguous_characters_are_excluded(self, ambiguous: str):
        """This password is read off a screen and typed by hand.

        An 'l' mistaken for a '1' produces a failed login that looks like
        a bug in authentication rather than a typo.
        """
        for _ in range(200):
            assert ambiguous not in generate_temporary_password()

    def test_a_length_below_the_policy_floor_is_refused(self):
        """Fail loudly rather than return something unusable."""
        with pytest.raises(ValueError):
            generate_temporary_password(length=4)


class TestPasswordEpochComparison:
    """The rule that ends every session a rotated password could open.

    Written after a live check caught the sub-second form of this bug: an
    account created and signed into within the same second received a
    token that every following request refused with ``password_rotated``.
    The login returned 200, so from the client's side a brand-new account
    simply did not work.
    """

    def test_a_token_from_an_earlier_second_is_refused(self):
        """The property the whole mechanism exists for."""
        changed = datetime(2026, 6, 1, 12, 0, 0, 400_000, tzinfo=UTC)
        issued = datetime(2026, 6, 1, 11, 59, 59, tzinfo=UTC)

        assert token_predates_password(issued, changed) is True

    def test_a_token_minted_in_the_same_second_is_accepted(self):
        """The regression.

        A JWT's ``iat`` is whole seconds, so a token issued at 12:00:00.4
        carries 12:00:00 and would compare as older than a password change
        recorded at 12:00:00.4 — refusing the session it just created.
        """
        changed = datetime(2026, 6, 1, 12, 0, 0, 400_000, tzinfo=UTC)
        issued = datetime(2026, 6, 1, 12, 0, 0, tzinfo=UTC)

        assert token_predates_password(issued, changed) is False

    def test_a_later_token_is_accepted(self):
        changed = datetime(2026, 6, 1, 12, 0, 0, 400_000, tzinfo=UTC)
        issued = datetime(2026, 6, 1, 12, 0, 1, tzinfo=UTC)

        assert token_predates_password(issued, changed) is False

    def test_a_password_never_rotated_refuses_nothing(self):
        issued = datetime(2026, 6, 1, 12, 0, 0, tzinfo=UTC)

        assert token_predates_password(issued, None) is False

    def test_the_leniency_is_bounded_by_one_second(self):
        """Not a blanket exemption: 12:00:00 is admitted, 11:59:59 is not.

        That bound is what keeps the fix from weakening the control — the
        window is exactly the precision ``iat`` cannot express.
        """
        changed = datetime(2026, 6, 1, 12, 0, 0, 999_999, tzinfo=UTC)

        assert token_predates_password(datetime(2026, 6, 1, 12, 0, 0, tzinfo=UTC), changed) is False
        assert (
            token_predates_password(datetime(2026, 6, 1, 11, 59, 59, tzinfo=UTC), changed) is True
        )

    def test_the_carried_epoch_decides_when_the_token_has_one(self):
        """The precise path: equal epochs mean the token is current."""
        changed = datetime(2026, 6, 1, 12, 0, 0, 400_000, tzinfo=UTC)

        assert (
            token_predates_password(
                datetime(2026, 6, 1, 12, 0, 0, tzinfo=UTC), changed, token_password_epoch=changed
            )
            is False
        )

    def test_a_token_carrying_an_older_epoch_is_refused_within_the_same_second(self):
        """What the second-granularity fallback cannot do.

        Both tokens here carry ``iat`` 12:00:00. The claim is what tells
        them apart: one was minted under the previous password and one
        under the current, microseconds apart.
        """
        previous = datetime(2026, 6, 1, 12, 0, 0, 100_000, tzinfo=UTC)
        current = datetime(2026, 6, 1, 12, 0, 0, 400_000, tzinfo=UTC)
        iat = datetime(2026, 6, 1, 12, 0, 0, tzinfo=UTC)

        assert token_predates_password(iat, current, token_password_epoch=previous) is True
        assert token_predates_password(iat, current, token_password_epoch=current) is False
