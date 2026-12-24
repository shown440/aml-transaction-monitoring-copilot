"""Authentication: login, refresh rotation, logout.

Refresh-token rotation and reuse detection
------------------------------------------
Every refresh issues a *new* refresh token and revokes the one presented.
A token therefore has exactly one legitimate use.

That single property is what turns theft into a detectable event. If an
attacker steals a refresh token and uses it, the legitimate client's next
refresh presents a token that is already revoked — and the only way that
happens is if someone else used it. The response is to revoke the whole
session, not just the token, so both copies die and the user re-logs in.
Without rotation a stolen refresh token is a week of silent access.

Brute force: two counters, not one
----------------------------------
Login is guarded at two different granularities, because each one is
blind to the attack the other catches:

* **Per identity** (:class:`~src.common.cache.LoginThrottle`, five
  attempts) stops someone grinding passwords against one account.
* **Per source address** (:class:`~src.common.cache.LoginSourceThrottle`,
  a much higher ceiling) stops someone trying one password against a
  thousand accounts — a sweep in which no single identity ever reaches
  its own ceiling.

The source counter is checked first: it is the cheaper decision, and a
sweep should be cut off before it costs a password verification. Both
counters record every failure; the account lockout held in the database
is a third, slower layer that survives a Redis flush.

Enumeration resistance
----------------------
A wrong email and a wrong password return the identical error, and the
password hash is verified even when no user was found, against a dummy
hash. Skipping the hash on a missing user makes the two cases
distinguishable by response time — Argon2id is deliberately slow, so the
gap is milliseconds wide and trivially measurable.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from src.audit.constants import AuditAction
from src.audit.service import AuditService
from src.auth.constants import UserRole
from src.auth.models import User
from src.auth.repository import UserRepository
from src.auth.security import hash_password, needs_rehash, verify_password
from src.auth.tokens import (
    IssuedToken,
    TokenClaims,
    decode_token,
    issue_access_token,
    issue_refresh_token,
    new_session_id,
)
from src.common.cache import LoginSourceThrottle, LoginThrottle, TokenDenylist
from src.common.clock import utc_now
from src.common.logging import get_logger
from src.config import Settings
from src.exceptions import AuthenticationError, RateLimitExceededError
from src.observability import record_login_failure

log = get_logger(__name__)

#: A valid Argon2id hash of a value no one can present. Verified against
#: when the email is unknown, so the timing of a failed login does not
#: reveal whether the account exists.
_DUMMY_HASH = (
    "$argon2id$v=19$m=65536,t=3,p=4$"
    "c29tZXNhbHRzb21lc2FsdA$7Qb2bNiHCTYYJMpnEFgCHcQEVaJhTCnDyQtVcMRTvSo"
)


@dataclass(frozen=True, slots=True)
class AuthResult:
    user: User
    access: IssuedToken
    refresh: IssuedToken
    session_id: str


class AuthService:
    def __init__(
        self,
        *,
        session: AsyncSession,
        settings: Settings,
        throttle: LoginThrottle,
        source_throttle: LoginSourceThrottle,
        denylist: TokenDenylist,
        audit: AuditService,
    ) -> None:
        self._users = UserRepository(session)
        self._settings = settings
        self._throttle = throttle
        self._source_throttle = source_throttle
        self._denylist = denylist
        self._audit = audit

    # ── Login ────────────────────────────────────────────────────────

    async def login(
        self, *, email: str, password: str, ip_address: str | None, user_agent: str | None
    ) -> AuthResult:
        """Authenticate and issue a token pair.

        :raises RateLimitExceededError: the account, or the address it is
            being tried from, is throttled.
        :raises AuthenticationError: wrong credentials, or an inactive or
            locked account — all reported identically.
        """
        # Source first: see "Brute force: two counters" above. A sweep is
        # refused before it costs an Argon2id verification, and the
        # account-level counter is left untouched so a spray cannot lock
        # out the accounts it is sweeping.
        if ip_address:
            locked, retry_after = await self._source_throttle.is_locked(ip_address)
            if locked:
                # ``_audit_failure`` already publishes the metric.
                await self._audit_failure(email, "throttled_source", ip_address, user_agent)
                log.warning("login refused, source throttled", retry_after=retry_after)
                raise RateLimitExceededError(retry_after)

        locked, retry_after = await self._throttle.is_locked(email)
        if locked:
            await self._audit_failure(email, "throttled", ip_address, user_agent)
            raise RateLimitExceededError(retry_after)

        user = await self._users.by_email(email)

        # Always verify a hash. See "Enumeration resistance" above.
        password_ok = verify_password(
            password, user.password_hash if user else _DUMMY_HASH, self._settings
        )

        if user is None or not password_ok:
            attempts = await self._throttle.record_failure(email)
            from_source = (
                await self._source_throttle.record_failure(ip_address) if ip_address else 0
            )
            if user is not None:
                await self._users.record_login_failure(
                    user,
                    max_attempts=self._settings.login_max_attempts,
                    lockout_minutes=self._settings.login_lockout_minutes,
                )
            await self._audit_failure(email, "bad_credentials", ip_address, user_agent)
            log.warning(
                "login failed",
                email_hint=_mask(email),
                attempts=attempts,
                attempts_from_source=from_source,
            )
            raise AuthenticationError()

        # Checked only after the password is verified: telling an attacker
        # "correct password, but the account is disabled" confirms both the
        # account and the credential.
        if not user.is_active or user.is_locked:
            await self._audit_failure(email, "inactive_or_locked", ip_address, user_agent)
            raise AuthenticationError()

        # Transparent upgrade when the cost parameters have been raised.
        if needs_rehash(user.password_hash, self._settings):
            user.password_hash = hash_password(password, self._settings)
            user.password_changed_at = utc_now()

        await self._throttle.clear(email)
        await self._users.record_login_success(user)

        session_id = new_session_id()
        result = AuthResult(
            user=user,
            access=issue_access_token(
                subject=user.id,
                role=user.role,
                session_id=session_id,
                settings=self._settings,
                password_epoch=user.password_changed_at,
            ),
            refresh=issue_refresh_token(
                subject=user.id,
                role=user.role,
                session_id=session_id,
                settings=self._settings,
                password_epoch=user.password_changed_at,
            ),
            session_id=session_id,
        )

        await self._audit.record(
            action=AuditAction.LOGIN_SUCCEEDED,
            entity_type="user",
            entity_id=user.id,
            actor_id=user.id,
            actor_email=user.email,
            actor_role=user.role.value,
            payload={"session_id": session_id},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return result

    # ── Refresh ──────────────────────────────────────────────────────

    async def refresh(
        self, *, refresh_token: str, ip_address: str | None, user_agent: str | None
    ) -> AuthResult:
        """Rotate the token pair, detecting reuse.

        :raises AuthenticationError: the token is invalid, expired,
            already used, or its session was revoked.
        """
        claims = decode_token(refresh_token, expect="refresh", settings=self._settings)

        # Reuse detection. A revoked token being presented means a second
        # copy exists, so the entire session is burned — see the module
        # docstring.
        if await self._denylist.is_revoked(claims.jti):
            await self._denylist.revoke_session(
                claims.session_id, self._settings.refresh_token_ttl_days * 86_400
            )
            log.error(
                "refresh token reuse detected, session revoked",
                subject=claims.subject,
                session_id=claims.session_id,
            )
            await self._audit.record(
                action=AuditAction.LOGIN_FAILED,
                entity_type="user",
                entity_id=claims.subject,
                payload={"reason": "refresh_token_reuse", "session_id": claims.session_id},
                ip_address=ip_address,
                user_agent=user_agent,
            )
            raise AuthenticationError("Session is no longer valid.", code="token_reused")

        if await self._denylist.is_session_revoked(claims.session_id):
            raise AuthenticationError("Session is no longer valid.", code="session_revoked")

        user = await self._users.by_id(claims.subject)
        if user is None or not user.is_active or user.is_locked:
            raise AuthenticationError("Session is no longer valid.", code="user_inactive")

        # The presented token dies here, before the replacement is issued.
        await self._denylist.revoke(claims.jti, _seconds_until(claims))

        result = AuthResult(
            user=user,
            access=issue_access_token(
                subject=user.id,
                role=user.role,
                session_id=claims.session_id,
                settings=self._settings,
                password_epoch=user.password_changed_at,
            ),
            refresh=issue_refresh_token(
                subject=user.id,
                role=user.role,
                session_id=claims.session_id,
                settings=self._settings,
                password_epoch=user.password_changed_at,
            ),
            session_id=claims.session_id,
        )
        await self._audit.record(
            action=AuditAction.TOKEN_REFRESHED,
            entity_type="user",
            entity_id=user.id,
            actor_id=user.id,
            actor_email=user.email,
            actor_role=user.role.value,
            payload={"session_id": claims.session_id},
            ip_address=ip_address,
        )
        return result

    # ── Logout ───────────────────────────────────────────────────────

    async def logout(
        self, *, refresh_token: str | None, actor: User, ip_address: str | None
    ) -> None:
        """Revoke the session.

        Best-effort on an unparseable token: a user clicking "sign out"
        must always end up signed out, so a malformed cookie is logged and
        the local session is cleared regardless.
        """
        session_id = ""
        if refresh_token:
            try:
                claims = decode_token(refresh_token, expect="refresh", settings=self._settings)
                session_id = claims.session_id
                await self._denylist.revoke(claims.jti, _seconds_until(claims))
                await self._denylist.revoke_session(claims.session_id, _seconds_until(claims))
            except AuthenticationError:
                log.info("logout with an unusable refresh token", user_id=actor.id)

        await self._audit.record(
            action=AuditAction.LOGOUT,
            entity_type="user",
            entity_id=actor.id,
            actor_id=actor.id,
            actor_email=actor.email,
            actor_role=actor.role.value,
            payload={"session_id": session_id},
            ip_address=ip_address,
        )

    # ── Provisioning ─────────────────────────────────────────────────

    async def create_user(
        self,
        *,
        email: str,
        full_name: str,
        password: str,
        role: UserRole,
        actor: User | None = None,
    ) -> User:
        """Create a user. Password strength is enforced by ``hash_password``."""
        if await self._users.by_email(email) is not None:
            raise AuthenticationError(
                "An account with that email already exists.", code="email_taken"
            )
        user = await self._users.create(
            email=email,
            full_name=full_name,
            password_hash=hash_password(password, self._settings),
            role=role,
        )
        await self._audit.record(
            action=AuditAction.USER_CREATED,
            entity_type="user",
            entity_id=user.id,
            actor_id=actor.id if actor else None,
            actor_email=actor.email if actor else None,
            actor_role=actor.role.value if actor else None,
            payload={"email": user.email, "role": role.value},
        )
        return user

    async def _audit_failure(
        self, email: str, reason: str, ip_address: str | None, user_agent: str | None
    ) -> None:
        """Record a failed login with no actor attribution.

        ``actor_id`` stays NULL: the identity is unverified, and writing a
        claimed email as an attributed fact would let anyone forge audit
        entries against another user's name.
        """
        # The reason is a closed vocabulary set by the call sites in this
        # module, so it is safe as a metric label; the email never is, and
        # is not passed on.
        record_login_failure(reason=reason)
        await self._audit.record(
            action=AuditAction.LOGIN_FAILED,
            entity_type="user",
            entity_id=None,
            payload={"reason": reason, "email_hint": _mask(email)},
            ip_address=ip_address,
            user_agent=user_agent,
        )


def _seconds_until(claims: TokenClaims) -> int:
    """Remaining lifetime of a token, floored at zero.

    A denylist entry only has to outlive the token it denies — which is
    what keeps the denylist bounded instead of growing forever.
    """
    return max(int((claims.expires_at - utc_now()).total_seconds()), 0)


def _mask(email: str) -> str:
    """Partially mask an email for logs: ``an****@bank.com``.

    Enough to correlate repeated attempts during an incident, not enough
    to turn the log into a harvestable address list.
    """
    local, _, domain = email.partition("@")
    if not domain:
        return "***"
    visible = local[:2]
    return f"{visible}{'*' * max(len(local) - 2, 1)}@{domain}"
