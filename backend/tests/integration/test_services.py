"""Integration tests for auth, caching and the screening pipeline.

The refresh-token reuse test is the most important one in this file. It is
the difference between "we rotate tokens" as a bullet point and a session
that actually dies when a token is stolen.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.alerts.narrative import NarrativeService
from src.audit.constants import AuditAction
from src.audit.service import AuditService
from src.auth.constants import UserRole
from src.auth.models import User
from src.auth.repository import UserRepository
from src.auth.security import hash_password
from src.auth.service import AuthService
from src.auth.tokens import decode_token
from src.common.cache import (
    IdempotencyStore,
    LoginSourceThrottle,
    LoginThrottle,
    NarrativeCache,
    RateLimiter,
    TokenDenylist,
)
from src.exceptions import AuthenticationError, RateLimitExceededError
from src.screening.constants import TxnType
from src.screening.generator import SyntheticDataGenerator
from src.screening.repository import TransactionRepository
from src.screening.schemas import CustomerIn, TransactionIn
from src.screening.service import ScreeningService
from src.watchlist.demo import (
    DEMO_LIST_CODE,
    DEMO_LIST_DESCRIPTION,
    DEMO_LIST_NAME,
    DEMO_LIST_SOURCE,
    demo_csv,
)
from src.watchlist.service import WatchlistService

pytestmark = [
    pytest.mark.integration,
    pytest.mark.asyncio(loop_scope="session"),
]

AS_OF = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
PASSWORD = "Str0ng#Passw0rd!"


def auth_service(session, settings, redis_client) -> AuthService:
    return AuthService(
        session=session,
        settings=settings,
        throttle=LoginThrottle(redis_client, settings),
        source_throttle=LoginSourceThrottle(redis_client, settings),
        denylist=TokenDenylist(redis_client),
        audit=AuditService(session),
    )


def screening_service(session, settings, provider=None) -> ScreeningService:
    return ScreeningService(
        session=session,
        settings=settings,
        narrative=NarrativeService(settings=settings, provider=provider, cache=None),
        audit=AuditService(session),
    )


async def activate_demo_list(session, settings, *, in_force_from: datetime | None = None) -> str:
    """Put the synthetic list in force, through the real approval path.

    Uploaded by one user and activated by another, inside the test's own
    transaction: the service reads lists through the same session, so
    flushed rows are visible to screening and the whole thing rolls back
    with the test. Inserting rows and setting ``status = 'active'``
    directly would leave the database in a state the application cannot
    produce.
    """
    uploader = User(
        email="wl-pipeline-uploader@example.com",
        full_name="Pipeline Uploader",
        password_hash=hash_password(PASSWORD, settings),
        role=UserRole.ADMIN,
        is_active=True,
    )
    approver = User(
        email="wl-pipeline-approver@example.com",
        full_name="Pipeline Approver",
        password_hash=hash_password(PASSWORD, settings),
        role=UserRole.COMPLIANCE_OFFICER,
        is_active=True,
    )
    session.add_all([uploader, approver])
    await session.flush()

    watchlists = WatchlistService(session, settings, AuditService(session))
    code = f"{DEMO_LIST_CODE}-PIPE"
    watchlist = await watchlists.find_list(code) or await watchlists.create_list(
        actor=uploader,
        code=code,
        name=DEMO_LIST_NAME,
        source=DEMO_LIST_SOURCE,
        description=DEMO_LIST_DESCRIPTION,
    )
    outcome = await watchlists.upload_version(
        actor=uploader,
        code=watchlist.code,
        payload=demo_csv(),
        filename="demo.csv",
        notes="Activated by a test",
    )
    version = await watchlists.activate_version(
        actor=approver,
        version_id=outcome.version.id,
        reason="Reviewed for the pipeline test",
    )
    if in_force_from is not None:
        # Back-dated deliberately. Activation stamps the current instant,
        # and the synthetic portfolio is anchored months earlier — so a
        # list activated "now" is correctly *not* in force at the run's
        # ``as_of``. Moving the interval is how the test screens against a
        # list that existed at the time, which is the same resolution a
        # replay of a historical alert performs.
        version.valid_from = in_force_from - timedelta(days=1)
    await session.flush()
    return watchlist.code


# ══════════════════════════════════════════════════════════════════════
#  Authentication
# ══════════════════════════════════════════════════════════════════════


class TestLogin:
    async def test_successful_login_issues_a_token_pair(self, session, db_settings, redis_client):
        service = auth_service(session, db_settings, redis_client)
        user = await service.create_user(
            email="login@example.com",
            full_name="Login User",
            password=PASSWORD,
            role=UserRole.ANALYST,
        )
        await session.flush()

        result = await service.login(
            email="login@example.com", password=PASSWORD, ip_address="10.0.0.1", user_agent="pytest"
        )
        assert result.user.id == user.id
        claims = decode_token(result.access.token, expect="access", settings=db_settings)
        assert claims.subject == user.id
        assert claims.role is UserRole.ANALYST

    async def test_email_is_matched_case_insensitively(self, session, db_settings, redis_client):
        """Otherwise one person ends up with two accounts and two identities."""
        service = auth_service(session, db_settings, redis_client)
        await service.create_user(
            email="Mixed.Case@Example.com",
            full_name="Mixed",
            password=PASSWORD,
            role=UserRole.ANALYST,
        )
        await session.flush()

        result = await service.login(
            email="mixed.case@example.com", password=PASSWORD, ip_address=None, user_agent=None
        )
        assert result.user.email == "mixed.case@example.com"

    async def test_wrong_password_and_unknown_email_fail_identically(
        self, session, db_settings, redis_client
    ):
        """No user-enumeration oracle.

        Same error code, and a password hash is verified even when no user
        was found, so the two cases are not separable by response time
        either — Argon2id is deliberately slow, so that gap would be wide.
        """
        service = auth_service(session, db_settings, redis_client)
        await service.create_user(
            email="enum@example.com", full_name="E", password=PASSWORD, role=UserRole.ANALYST
        )
        await session.flush()

        with pytest.raises(AuthenticationError) as wrong_password:
            await service.login(
                email="enum@example.com",
                password="WrongPassword#1",
                ip_address=None,
                user_agent=None,
            )
        with pytest.raises(AuthenticationError) as unknown_email:
            await service.login(
                email="nobody@example.com", password=PASSWORD, ip_address=None, user_agent=None
            )
        assert wrong_password.value.code == unknown_email.value.code
        assert wrong_password.value.message == unknown_email.value.message

    async def test_inactive_account_cannot_log_in(self, session, db_settings, redis_client):
        service = auth_service(session, db_settings, redis_client)
        user = await service.create_user(
            email="inactive@example.com",
            full_name="Inactive",
            password=PASSWORD,
            role=UserRole.ANALYST,
        )
        await UserRepository(session).set_active(user, is_active=False)
        await session.flush()

        with pytest.raises(AuthenticationError):
            await service.login(
                email="inactive@example.com", password=PASSWORD, ip_address=None, user_agent=None
            )

    async def test_repeated_failures_lock_the_account(self, session, db_settings, redis_client):
        service = auth_service(session, db_settings, redis_client)
        await service.create_user(
            email="throttle@example.com",
            full_name="Throttle",
            password=PASSWORD,
            role=UserRole.ANALYST,
        )
        await session.flush()

        for _ in range(db_settings.login_max_attempts):
            with pytest.raises(AuthenticationError):
                await service.login(
                    email="throttle@example.com",
                    password="WrongPassword#1",
                    ip_address=None,
                    user_agent=None,
                )

        # The next attempt is throttled, even with the correct password.
        with pytest.raises(RateLimitExceededError) as excinfo:
            await service.login(
                email="throttle@example.com", password=PASSWORD, ip_address=None, user_agent=None
            )
        assert excinfo.value.retry_after_seconds > 0

    async def test_a_sweep_from_one_address_is_throttled(self, session, db_settings, redis_client):
        """Password spraying: one attempt each against many accounts.

        No single identity reaches its own five-attempt ceiling, so the
        per-identity throttle never fires. The per-source counter is the
        only thing that sees the sweep at all.
        """
        settings = db_settings.model_copy(update={"login_source_max_attempts": 3})
        service = auth_service(session, settings, redis_client)
        attacker_ip = "198.51.100.7"

        for index in range(settings.login_source_max_attempts):
            await service.create_user(
                email=f"sweep{index}@example.com",
                full_name=f"Sweep {index}",
                password=PASSWORD,
                role=UserRole.ANALYST,
            )
            await session.flush()
            with pytest.raises(AuthenticationError):
                await service.login(
                    email=f"sweep{index}@example.com",
                    password="WrongPassword#1",
                    ip_address=attacker_ip,
                    user_agent=None,
                )

        # Each account saw exactly one failure, so none of them is locked.
        for index in range(settings.login_source_max_attempts):
            user = await UserRepository(session).by_email(f"sweep{index}@example.com")
            assert user is not None
            assert not user.is_locked

        # The address, however, is. Even a correct password for an account
        # it has never touched is refused.
        await service.create_user(
            email="untouched@example.com",
            full_name="Untouched",
            password=PASSWORD,
            role=UserRole.ANALYST,
        )
        await session.flush()
        with pytest.raises(RateLimitExceededError) as excinfo:
            await service.login(
                email="untouched@example.com",
                password=PASSWORD,
                ip_address=attacker_ip,
                user_agent=None,
            )
        assert excinfo.value.retry_after_seconds > 0

        # And only that address: everyone else still gets in.
        result = await service.login(
            email="untouched@example.com",
            password=PASSWORD,
            ip_address="203.0.113.9",
            user_agent=None,
        )
        assert result.user.email == "untouched@example.com"

    async def test_a_success_does_not_clear_the_source_counter(
        self, session, db_settings, redis_client
    ):
        """Holding one valid credential must not reset the sweep counter.

        Otherwise an attacker logs in to their own account between bursts
        and the per-source ceiling is never reached.
        """
        settings = db_settings.model_copy(update={"login_source_max_attempts": 2})
        service = auth_service(session, settings, redis_client)
        ip_address = "198.51.100.22"
        await service.create_user(
            email="holder@example.com",
            full_name="Holder",
            password=PASSWORD,
            role=UserRole.ANALYST,
        )
        await session.flush()

        with pytest.raises(AuthenticationError):
            await service.login(
                email="holder@example.com",
                password="WrongPassword#1",
                ip_address=ip_address,
                user_agent=None,
            )
        # A genuine success in between.
        await service.login(
            email="holder@example.com",
            password=PASSWORD,
            ip_address=ip_address,
            user_agent=None,
        )
        with pytest.raises(AuthenticationError):
            await service.login(
                email="holder@example.com",
                password="WrongPassword#2",
                ip_address=ip_address,
                user_agent=None,
            )

        # Two failures counted despite the success between them.
        with pytest.raises(RateLimitExceededError):
            await service.login(
                email="holder@example.com",
                password=PASSWORD,
                ip_address=ip_address,
                user_agent=None,
            )

    async def test_successful_login_clears_the_failure_counter(
        self, session, db_settings, redis_client
    ):
        service = auth_service(session, db_settings, redis_client)
        await service.create_user(
            email="clear@example.com", full_name="Clear", password=PASSWORD, role=UserRole.ANALYST
        )
        await session.flush()

        with pytest.raises(AuthenticationError):
            await service.login(
                email="clear@example.com",
                password="WrongPassword#1",
                ip_address=None,
                user_agent=None,
            )
        await service.login(
            email="clear@example.com", password=PASSWORD, ip_address=None, user_agent=None
        )

        user = await UserRepository(session).by_email("clear@example.com")
        assert user.failed_login_count == 0
        assert user.last_login_at is not None

    async def test_login_is_recorded_in_the_audit_chain(self, session, db_settings, redis_client):
        service = auth_service(session, db_settings, redis_client)
        await service.create_user(
            email="audited@example.com",
            full_name="Audited",
            password=PASSWORD,
            role=UserRole.ANALYST,
        )
        await session.flush()
        await service.login(
            email="audited@example.com",
            password=PASSWORD,
            ip_address="10.0.0.9",
            user_agent="pytest",
        )
        await session.flush()

        entries, _ = await AuditService(session).list_entries(
            action=AuditAction.LOGIN_SUCCEEDED, limit=5
        )
        assert any(entry.actor_email == "audited@example.com" for entry in entries)

    async def test_a_failed_login_is_not_attributed_to_an_actor(
        self, session, db_settings, redis_client
    ):
        """Recording a claimed identity as fact would let anyone forge
        audit entries against another user's name."""
        service = auth_service(session, db_settings, redis_client)
        with pytest.raises(AuthenticationError):
            await service.login(
                email="ghost@example.com", password=PASSWORD, ip_address=None, user_agent=None
            )
        await session.flush()

        entries, _ = await AuditService(session).list_entries(
            action=AuditAction.LOGIN_FAILED, limit=5
        )
        assert entries
        assert entries[0].actor_id is None
        # And the email is masked rather than stored in full.
        assert "@example.com" in entries[0].payload["email_hint"]
        assert entries[0].payload["email_hint"] != "ghost@example.com"


class TestRefreshRotation:
    async def _logged_in(self, session, db_settings, redis_client, email: str):
        service = auth_service(session, db_settings, redis_client)
        await service.create_user(
            email=email, full_name="Rotate", password=PASSWORD, role=UserRole.ANALYST
        )
        await session.flush()
        result = await service.login(
            email=email, password=PASSWORD, ip_address=None, user_agent=None
        )
        return service, result

    async def test_refresh_issues_a_new_pair(self, session, db_settings, redis_client):
        service, first = await self._logged_in(
            session, db_settings, redis_client, "rotate1@example.com"
        )
        second = await service.refresh(
            refresh_token=first.refresh.token, ip_address=None, user_agent=None
        )
        assert second.refresh.token != first.refresh.token
        assert second.access.token != first.access.token
        # Same session, so a single logout still ends everything.
        assert second.session_id == first.session_id

    async def test_reusing_a_refresh_token_burns_the_whole_session(
        self, session, db_settings, redis_client
    ):
        """The reason rotation exists.

        A second use of one refresh token can only come from a second copy
        of it, which is the signature of theft. The response is to kill the
        session, so the attacker's copy *and* the legitimate client's are
        both dead and the user must re-authenticate.
        """
        service, first = await self._logged_in(
            session, db_settings, redis_client, "reuse@example.com"
        )
        rotated = await service.refresh(
            refresh_token=first.refresh.token, ip_address=None, user_agent=None
        )

        # Replay the token that was already consumed.
        with pytest.raises(AuthenticationError) as excinfo:
            await service.refresh(
                refresh_token=first.refresh.token, ip_address=None, user_agent=None
            )
        assert excinfo.value.code == "token_reused"

        # The replacement is now dead too — the session was revoked.
        with pytest.raises(AuthenticationError):
            await service.refresh(
                refresh_token=rotated.refresh.token, ip_address=None, user_agent=None
            )

    async def test_reuse_is_recorded_in_the_audit_chain(self, session, db_settings, redis_client):
        service, first = await self._logged_in(
            session, db_settings, redis_client, "reuseaudit@example.com"
        )
        await service.refresh(refresh_token=first.refresh.token, ip_address=None, user_agent=None)
        with pytest.raises(AuthenticationError):
            await service.refresh(
                refresh_token=first.refresh.token, ip_address="10.0.0.5", user_agent=None
            )
        await session.flush()

        entries, _ = await AuditService(session).list_entries(
            action=AuditAction.LOGIN_FAILED, limit=10
        )
        assert any(e.payload.get("reason") == "refresh_token_reuse" for e in entries)

    async def test_logout_revokes_the_session(self, session, db_settings, redis_client):
        service, result = await self._logged_in(
            session, db_settings, redis_client, "logout@example.com"
        )
        await service.logout(refresh_token=result.refresh.token, actor=result.user, ip_address=None)
        with pytest.raises(AuthenticationError):
            await service.refresh(
                refresh_token=result.refresh.token, ip_address=None, user_agent=None
            )

    async def test_logout_succeeds_with_an_unusable_token(self, session, db_settings, redis_client):
        """Clicking "sign out" must always sign the user out."""
        service, result = await self._logged_in(
            session, db_settings, redis_client, "logout2@example.com"
        )
        await service.logout(refresh_token="not-a-jwt", actor=result.user, ip_address=None)

    async def test_an_access_token_is_not_accepted_for_refresh(
        self, session, db_settings, redis_client
    ):
        service, result = await self._logged_in(
            session, db_settings, redis_client, "confuse@example.com"
        )
        with pytest.raises(AuthenticationError) as excinfo:
            await service.refresh(
                refresh_token=result.access.token, ip_address=None, user_agent=None
            )
        assert excinfo.value.code == "token_wrong_kind"


# ══════════════════════════════════════════════════════════════════════
#  Redis-backed concerns
# ══════════════════════════════════════════════════════════════════════


class TestRateLimiting:
    async def test_allows_up_to_the_limit_then_refuses(self, redis_client):
        limiter = RateLimiter(redis_client)
        for index in range(3):
            allowed, remaining, _ = await limiter.check(subject="user-1", bucket="screen", limit=3)
            assert allowed is True
            assert remaining == 3 - index - 1

        allowed, _, retry_after = await limiter.check(subject="user-1", bucket="screen", limit=3)
        assert allowed is False
        assert retry_after > 0

    async def test_limits_are_per_subject(self, redis_client):
        """One analyst's bulk run must not throttle the rest of the team."""
        limiter = RateLimiter(redis_client)
        for _ in range(3):
            await limiter.check(subject="user-a", bucket="screen", limit=3)
        allowed, _, _ = await limiter.check(subject="user-b", bucket="screen", limit=3)
        assert allowed is True

    async def test_limits_are_per_bucket(self, redis_client):
        limiter = RateLimiter(redis_client)
        for _ in range(3):
            await limiter.check(subject="user-c", bucket="screen", limit=3)
        allowed, _, _ = await limiter.check(subject="user-c", bucket="narrate", limit=3)
        assert allowed is True


class TestIdempotency:
    async def test_replays_the_stored_response_for_the_same_payload(
        self, db_settings, redis_client
    ):
        store = IdempotencyStore(redis_client, db_settings)
        matches, stored = await store.lookup(
            scope="screen", idem_key="key-1", payload_fingerprint="fp-1"
        )
        assert matches is True and stored is None

        await store.remember(
            scope="screen",
            idem_key="key-1",
            payload_fingerprint="fp-1",
            response={"alerts_raised": 3},
        )
        matches, stored = await store.lookup(
            scope="screen", idem_key="key-1", payload_fingerprint="fp-1"
        )
        assert matches is True
        assert stored == {"alerts_raised": 3}

    async def test_detects_a_key_reused_with_a_different_payload(self, db_settings, redis_client):
        """Replaying the first response would be wrong — the caller asked
        for something else."""
        store = IdempotencyStore(redis_client, db_settings)
        await store.remember(
            scope="screen",
            idem_key="key-2",
            payload_fingerprint="fp-a",
            response={"alerts_raised": 1},
        )
        matches, _ = await store.lookup(
            scope="screen", idem_key="key-2", payload_fingerprint="fp-b"
        )
        assert matches is False


class TestTokenDenylist:
    async def test_revoked_token_is_reported_as_revoked(self, redis_client):
        denylist = TokenDenylist(redis_client)
        assert await denylist.is_revoked("jti-1") is False
        await denylist.revoke("jti-1", ttl_seconds=60)
        assert await denylist.is_revoked("jti-1") is True

    async def test_a_zero_ttl_is_not_stored(self, redis_client):
        """A denylist entry never needs to outlive the token it denies."""
        denylist = TokenDenylist(redis_client)
        await denylist.revoke("jti-expired", ttl_seconds=0)
        assert await denylist.is_revoked("jti-expired") is False

    async def test_session_revocation_covers_the_whole_session(self, redis_client):
        denylist = TokenDenylist(redis_client)
        await denylist.revoke_session("sess-1", ttl_seconds=60)
        assert await denylist.is_session_revoked("sess-1") is True
        assert await denylist.is_session_revoked("sess-other") is False


class TestNarrativeCache:
    async def test_caches_and_returns_a_narrative(self, db_settings, redis_client):
        from src.alerts.constants import NarrativeStatus
        from src.alerts.schemas import NarrativeOut
        from src.constants import Typology

        cache = NarrativeCache(redis_client, db_settings)
        narrative = NarrativeOut(
            alert_id="ALT1",
            typology=Typology.STRUCTURING,
            typology_confidence=0.9,
            summary_en="Summary.",
            summary_bn="সারসংক্ষেপ।",
            str_draft_en="Draft.",
            recommended_actions=["Act"],
            status=NarrativeStatus.GENERATED,
            model_used="stub:model",
            evidence_hash="e" * 64,
            generated_at=AS_OF,
            generation_ms=12.5,
        )
        assert await cache.get("e" * 64) is None
        await cache.set("e" * 64, narrative)
        cached = await cache.get("e" * 64)
        assert cached is not None
        assert cached.str_draft_en == "Draft."

    async def test_a_different_evidence_hash_misses(self, db_settings, redis_client):
        """Keyed by evidence, so a changed alert is correctly redrafted."""
        cache = NarrativeCache(redis_client, db_settings)
        assert await cache.get("f" * 64) is None


# ══════════════════════════════════════════════════════════════════════
#  End-to-end screening
# ══════════════════════════════════════════════════════════════════════


class TestScreeningPipeline:
    async def test_persists_a_run_with_alerts_and_metrics(self, session, db_settings):
        """Recall of 1.0 across every planted typology, through the database.

        The list is activated first, and that ordering is the point: the
        service resolves the screening surface from the tables at the
        run's ``as_of``, so a sanctions case planted in the portfolio is
        undetectable until a version is actually in force. A test that
        skipped this step would report recall of 0.9 and make a correct
        engine look broken.
        """
        portfolio = SyntheticDataGenerator(db_settings).build(customers=60, suspicious_accounts=10)
        await activate_demo_list(session, db_settings, in_force_from=portfolio.as_of)
        result = await screening_service(session, db_settings).run(
            portfolio.transactions,
            customers=portfolio.customers,
            as_of=portfolio.as_of,
            narrate=False,
            persist=True,
            is_synthetic=True,
            ground_truth=portfolio.ground_truth,
        )
        await session.flush()

        assert result.alerts_raised > 0
        assert result.metrics is not None
        assert result.metrics.recall == 1.0
        # Nothing reached a model, and the saving is reported per run.
        assert result.llm_calls_made == 0
        assert result.llm_calls_avoided == len(portfolio.transactions)

    async def test_replaying_a_stored_alert_reproduces_the_verdict(self, session, db_settings):
        """The determinism claim, checked against persisted data."""
        transactions = [
            TransactionIn(
                txn_id="REPLAY1",
                account_no="ACC-REPLAY",
                customer_id="CUST-REPLAY",
                occurred_at=AS_OF - timedelta(hours=2),
                amount="2500000.00",
                txn_type=TxnType.CASH_DEPOSIT,
            )
        ]
        service = screening_service(session, db_settings)
        result = await service.run(transactions, as_of=AS_OF, narrate=False, persist=True)
        await session.flush()

        verification = await service.verify_alert(result.alerts[0].alert_id)
        assert verification["reproducible"] is True
        assert verification["stored_evidence_hash"] == verification["replayed_evidence_hash"]

    async def test_settings_fingerprint_changes_with_a_threshold(self, session, db_settings):
        """So a divergent replay can be attributed to a config change
        rather than leaving "non-deterministic" as the only explanation."""
        from decimal import Decimal

        baseline = screening_service(session, db_settings).settings_fingerprint()
        changed = db_settings.model_copy(update={"ctr_threshold": Decimal("500000.00")})
        assert screening_service(session, changed).settings_fingerprint() != baseline

    async def test_log_level_does_not_change_the_fingerprint(self, session, db_settings):
        """Only decision-affecting settings belong in the fingerprint; a
        logging change must not invalidate a historical run."""
        baseline = screening_service(session, db_settings).settings_fingerprint()
        noisy = db_settings.model_copy(update={"log_level": "DEBUG"})
        assert screening_service(session, noisy).settings_fingerprint() == baseline

    async def test_in_memory_screening_writes_nothing(self, session, db_settings):
        """The rules-only path: no persistence, no model, no network."""
        from sqlalchemy import func, select

        from src.alerts.models import Alert

        before = await session.scalar(select(func.count()).select_from(Alert))
        alerts = await screening_service(session, db_settings).screen_in_memory(
            [
                TransactionIn(
                    txn_id="MEM1",
                    account_no="ACC-MEM",
                    customer_id="CUST-MEM",
                    occurred_at=AS_OF,
                    amount="2500000.00",
                    txn_type=TxnType.CASH_DEPOSIT,
                )
            ],
            as_of=AS_OF,
        )
        after = await session.scalar(select(func.count()).select_from(Alert))
        assert len(alerts) == 1
        assert before == after

    async def test_the_velocity_baseline_is_read_from_stored_history(self, session, db_settings):
        """R005's behavioural half, through the database.

        A merchant with 40 transactions a day for 30 days is ingested, and
        then one more ordinary day is screened. The absolute limit of 15
        would fire on it; the account's own median of 40 should not. This
        is the false positive the rule was listed as a known gap for, and
        it can only be proved on the persisted path — the baseline lives
        in the transaction table, not in the batch.
        """
        repository = TransactionRepository(session)
        history = [
            TransactionIn(
                txn_id=f"HIST-{day}-{index}",
                account_no="ACC-MERCHANT",
                customer_id="CUST-MERCHANT",
                # Midday minus a few hours keeps every row inside one UTC
                # day, which is the bucket both the query and the rule use.
                occurred_at=AS_OF - timedelta(days=day, hours=index * 0.2),
                amount="50000.00",
                txn_type=TxnType.TRANSFER,
            )
            for day in range(1, 31)
            for index in range(40)
        ]
        await repository.bulk_upsert(history)
        await session.flush()

        today = [
            TransactionIn(
                txn_id=f"TODAY-{index}",
                account_no="ACC-MERCHANT",
                customer_id="CUST-MERCHANT",
                occurred_at=AS_OF - timedelta(hours=index * 0.2),
                amount="50000.00",
                txn_type=TxnType.TRANSFER,
            )
            for index in range(40)
        ]
        service = screening_service(session, db_settings)
        alerts = await service.screen_in_memory(today, as_of=AS_OF)
        assert not any("R005" in alert.rule_ids for alert in alerts)

        # And the baseline itself says where the figure came from.
        snapshot = await service._baseline_for(AS_OF, today)
        applied = snapshot.limit_for("ACC-MERCHANT", db_settings)
        assert applied.basis == "baseline"
        assert applied.median_daily_count == 40
        assert applied.active_days == 31
        assert applied.source == "history"

    async def test_a_reposted_batch_is_not_counted_twice(self, session, db_settings):
        """Double counting would raise the median and loosen the rule.

        Re-posting a batch is a normal operational event — a retried call,
        a replayed extract — and the ingest upsert is built for it. The
        baseline has to be built for it too, because a control that
        loosens itself when data arrives twice fails silently.
        """
        batch = [
            TransactionIn(
                txn_id=f"DUP-{index}",
                account_no="ACC-DUP",
                customer_id="CUST-DUP",
                occurred_at=AS_OF - timedelta(hours=index * 0.2),
                amount="50000.00",
                txn_type=TxnType.TRANSFER,
            )
            for index in range(12)
        ]
        await TransactionRepository(session).bulk_upsert(batch)
        await session.flush()

        service = screening_service(session, db_settings)
        snapshot = await service._baseline_for(AS_OF, batch)
        baseline = snapshot.accounts["ACC-DUP"]
        assert baseline.active_days == 1
        # Twelve, not twenty-four.
        assert baseline.median_daily_count == 12

    async def test_a_disabled_baseline_leaves_the_absolute_limit_alone(self, session, db_settings):
        """The deployment switch, asserted rather than assumed."""
        off = db_settings.model_copy(update={"velocity_baseline_enabled": False})
        snapshot = await screening_service(session, off)._baseline_for(AS_OF)
        assert snapshot.accounts == {}
        assert snapshot.limit_for("ACC-ANY", off).limit == off.velocity_max_txn_per_day

    async def test_income_is_taken_from_the_customer_profile(self, session, db_settings):
        """R007 needs the KYC income to be wired through the pipeline."""
        customer = CustomerIn(
            customer_id="CUST-INC",
            full_name="Low Income",
            account_opened_at=AS_OF - timedelta(days=400),
            declared_monthly_income="20000.00",
        )
        transactions = [
            TransactionIn(
                txn_id=f"INC{i}",
                account_no="ACC-INC",
                customer_id="CUST-INC",
                occurred_at=AS_OF - timedelta(days=d),
                amount="4000000.00",
                txn_type=TxnType.TRANSFER,
            )
            for i, d in enumerate((80, 40, 1))
        ]
        alerts = await screening_service(session, db_settings).screen_in_memory(
            transactions, customers=[customer], as_of=AS_OF
        )
        assert alerts
        assert "R007" in alerts[0].rule_ids
