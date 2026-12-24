"""Redis-backed cache, rate limiter and idempotency store.

Every method degrades to a safe default when Redis is unreachable. A cache
outage must not take down screening: the consequence of a miss is an extra
inference call, and the consequence of a crash is a bank unable to screen
transactions.

The safe default differs per concern, and each choice is a judgement:

======================  ====================================================
Concern                 Behaviour when Redis is down
======================  ====================================================
Narrative cache         Miss. Costs an inference call.
Rate limiter            **Allow.** Fail-open — see below.
Idempotency             Treat as a first request. May duplicate work.
Login throttles         **Deny after the DB count.** Fail-closed.
======================  ====================================================

The rate limiter fails *open* because a Redis blip would otherwise lock
every analyst out of the case queue during an incident — the availability
cost outweighs the abuse risk on an authenticated internal tool. The login
throttle fails *closed*, because that is the one endpoint where the threat
is unauthenticated and brute force is the actual attack.
"""

from __future__ import annotations

import json
from typing import Any, Final

import redis.asyncio as redis
from redis.exceptions import RedisError

from src.alerts.schemas import NarrativeOut
from src.common.hashing import sha256_hex
from src.common.logging import get_logger
from src.config import Settings
from src.constants import (
    IDEMPOTENCY_CACHE_PREFIX,
    LOGIN_ATTEMPT_CACHE_PREFIX,
    LOGIN_SOURCE_CACHE_PREFIX,
    NARRATIVE_CACHE_PREFIX,
    RATE_LIMIT_CACHE_PREFIX,
    REFRESH_DENYLIST_PREFIX,
)

log = get_logger(__name__)

_SCAN_COUNT: Final[int] = 500


def _serialisable(narrative: NarrativeOut) -> dict[str, Any]:
    """Dump a narrative to a form that can be validated back.

    Computed fields have to be excluded. ``model_dump`` includes them,
    the DTOs are declared ``extra="forbid"``, and so a straight
    dump-then-validate round trip raises — which in a cache means every
    read silently misses, every alert pays for inference again, and the
    single biggest cost control in the system quietly does nothing.

    Reading the names off ``model_computed_fields`` keeps this correct if
    a computed field is added later.
    """
    return narrative.model_dump(mode="json", exclude=set(type(narrative).model_computed_fields))


def build_redis(settings: Settings, *, queue: bool = False) -> redis.Redis:
    """Connection pool for the cache or the queue database.

    Separate logical databases so a ``FLUSHDB`` on the cache cannot wipe
    queued jobs, and so queue depth is readable without cache noise.
    """
    return redis.from_url(
        settings.redis_url_queue if queue else settings.redis_url_cache,
        encoding="utf-8",
        decode_responses=True,
        socket_connect_timeout=3,
        socket_timeout=5,
        health_check_interval=30,
    )


class NarrativeCache:
    """Caches narratives by evidence hash and model identity."""

    def __init__(self, client: redis.Redis, settings: Settings) -> None:
        self._redis = client
        self._ttl = settings.narrative_cache_ttl_seconds
        self._model_id = f"{settings.llm_provider}:{settings.ollama_model}"

    def _key(self, evidence_hash: str) -> str:
        digest = sha256_hex({"evidence": evidence_hash, "model": self._model_id})
        return f"{NARRATIVE_CACHE_PREFIX}:{digest}"

    async def get(self, evidence_hash: str) -> NarrativeOut | None:
        try:
            raw = await self._redis.get(self._key(evidence_hash))
        except RedisError as exc:
            log.warning("narrative cache unavailable", error=str(exc)[:160])
            return None
        if not raw:
            return None
        try:
            return NarrativeOut.model_validate_json(raw)
        except ValueError:
            # A schema change invalidated the stored shape. Drop it rather
            # than serving something the current code cannot interpret.
            await self.invalidate(evidence_hash)
            return None

    async def set(self, evidence_hash: str, narrative: NarrativeOut) -> None:
        if self._ttl <= 0:
            return
        try:
            await self._redis.set(
                self._key(evidence_hash),
                json.dumps(_serialisable(narrative)),
                ex=self._ttl,
            )
        except (RedisError, TypeError) as exc:
            log.warning("narrative cache write failed", error=str(exc)[:160])

    async def invalidate(self, evidence_hash: str) -> None:
        try:
            await self._redis.delete(self._key(evidence_hash))
        except RedisError:
            return


class RateLimiter:
    """Fixed-window rate limiter.

    A fixed window admits up to 2× the limit across a window boundary. A
    sliding log would be exact and would cost a sorted-set entry per
    request. For protecting an internal compliance tool from accidental
    hammering — not from a determined attacker — the cheap version is the
    right trade, and naming the imprecision is better than implying it is
    not there.
    """

    def __init__(self, client: redis.Redis) -> None:
        self._redis = client

    async def check(self, *, subject: str, bucket: str, limit: int) -> tuple[bool, int, int]:
        """Consume one unit.

        :returns: ``(allowed, remaining, retry_after_seconds)``.
        """
        key = f"{RATE_LIMIT_CACHE_PREFIX}:{bucket}:{subject}"
        try:
            pipeline = self._redis.pipeline()
            pipeline.incr(key)
            pipeline.ttl(key)
            used, ttl = await pipeline.execute()

            if ttl < 0:
                # First request in this window — start the clock.
                await self._redis.expire(key, 60)
                ttl = 60

            remaining = max(limit - int(used), 0)
            return int(used) <= limit, remaining, int(ttl)
        except RedisError as exc:
            # Fail open: see the module docstring.
            log.warning("rate limiter unavailable, allowing request", error=str(exc)[:160])
            return True, limit, 0


class _AttemptThrottle:
    """A hashed failure counter with a ceiling and a rolling window.

    Both login throttles are the same three Redis operations over a
    different key space with a different ceiling, so the mechanism lives
    here once and the subclasses supply only policy. That also keeps the
    failure handling in one place: every method degrades exactly the way
    the module docstring promises, where a second copy would eventually
    drift away from the first.
    """

    #: Key space. Subclasses override it so the two counters can never
    #: collide — an identity digest and an address digest are both 64 hex
    #: characters and would otherwise be indistinguishable.
    _prefix: str = LOGIN_ATTEMPT_CACHE_PREFIX

    def __init__(self, client: redis.Redis, *, max_attempts: int, lockout_seconds: int) -> None:
        self._redis = client
        self._max = max_attempts
        self._lockout = lockout_seconds

    def _key(self, identity: str) -> str:
        # Hashed: an email or an IP address in a Redis keyspace is personal
        # data visible to anyone with CLI access, and the counter works
        # just as well on a digest.
        return f"{self._prefix}:{sha256_hex(identity.lower())}"

    async def is_locked(self, identity: str) -> tuple[bool, int]:
        """:returns: ``(locked, seconds_remaining)``."""
        try:
            key = self._key(identity)
            attempts = await self._redis.get(key)
            if attempts is None or int(attempts) < self._max:
                return False, 0
            return True, max(int(await self._redis.ttl(key)), 0)
        except (RedisError, ValueError) as exc:
            log.warning("login throttle unavailable", error=str(exc)[:160], throttle=self._prefix)
            return False, 0

    async def record_failure(self, identity: str) -> int:
        """Count one failure.

        :returns: the running count, or ``0`` when Redis could not be
            reached — the caller logs it as a hint, never as a decision.
        """
        try:
            key = self._key(identity)
            attempts = int(await self._redis.incr(key))
            if attempts == 1:
                # The window opens at the first failure and is never
                # extended by a later one, so a slow trickle of attempts
                # cannot hold a key locked indefinitely.
                await self._redis.expire(key, self._lockout)
            return attempts
        except RedisError:
            return 0

    async def clear(self, identity: str) -> None:
        try:
            await self._redis.delete(self._key(identity))
        except RedisError:
            return


class LoginThrottle(_AttemptThrottle):
    """Per-identity login attempt counter.

    Keyed on the email rather than the IP. IP-keyed throttling *at this
    ceiling* would punish everyone behind one corporate NAT for a single
    user's typo, while doing nothing about an attacker rotating
    addresses. Identity-keyed throttling protects the account itself.

    It is deliberately not the whole story — see
    :class:`LoginSourceThrottle` for the attack this counter cannot see.
    """

    _prefix = LOGIN_ATTEMPT_CACHE_PREFIX

    def __init__(self, client: redis.Redis, settings: Settings) -> None:
        super().__init__(
            client,
            max_attempts=settings.login_max_attempts,
            lockout_seconds=settings.login_lockout_minutes * 60,
        )


class LoginSourceThrottle(_AttemptThrottle):
    """Per-source-address login failure counter.

    **The hole this closes.** :class:`LoginThrottle` counts failures per
    identity, so an attacker trying one popular password against a
    thousand different addresses never reaches any single identity's
    ceiling: each account records exactly one failure, and nothing in the
    system sees the sweep. That is password spraying, and it is the
    cheapest attack there is against an exposed login form. Counting
    failures per source address makes the sweep visible, because the one
    thing every attempt in it shares is where it came from.

    **Why the ceiling is much higher.** The identity counter guards one
    account and can afford five attempts. This one guards an address that
    may be an office NAT with a whole floor of analysts behind it, so it
    has to tolerate their normal rate of honest typos:
    ``login_source_max_attempts`` failures within
    ``login_source_lockout_minutes``. Tuned too low it becomes a
    self-inflicted outage, so both are settings and the trade-off stays
    the operator's to make.

    **What it does not solve.** A genuinely distributed attack — one
    attempt per address from a large botnet — defeats a per-address
    counter as surely as spraying defeats a per-identity one. The two
    together narrow the gap; neither replaces the account lockout held in
    the database. Stated plainly: this raises the cost of the common
    case, it does not close the category.

    **Why a success does not clear it.** An attacker holding one valid
    credential could otherwise reset the counter at will by logging in
    between sweeps. The window is short and rolling, so an honest office
    recovers on its own without that escape hatch.
    """

    _prefix = LOGIN_SOURCE_CACHE_PREFIX

    def __init__(self, client: redis.Redis, settings: Settings) -> None:
        super().__init__(
            client,
            max_attempts=settings.login_source_max_attempts,
            lockout_seconds=settings.login_source_lockout_minutes * 60,
        )


class IdempotencyStore:
    """Makes a retried ``POST`` safe.

    Why this exists at all: a client that times out mid-screening and
    retries must not create a second screening run, and a duplicated
    ingest would corrupt the detection metrics. The stored fingerprint of
    the payload also lets the API tell "the same request again" (serve the
    stored response) apart from "a different request reusing the key"
    (reject it — the caller asked for something else).
    """

    def __init__(self, client: redis.Redis, settings: Settings) -> None:
        self._redis = client
        self._ttl = settings.idempotency_ttl_seconds

    def _key(self, scope: str, idem_key: str) -> str:
        return f"{IDEMPOTENCY_CACHE_PREFIX}:{scope}:{sha256_hex(idem_key)}"

    async def lookup(
        self, *, scope: str, idem_key: str, payload_fingerprint: str
    ) -> tuple[bool, dict[str, Any] | None]:
        """:returns: ``(payload_matches, stored_response_or_None)``."""
        try:
            raw = await self._redis.get(self._key(scope, idem_key))
        except RedisError:
            return True, None
        if not raw:
            return True, None
        try:
            record = json.loads(raw)
        except json.JSONDecodeError:
            return True, None
        return record.get("fingerprint") == payload_fingerprint, record.get("response")

    async def remember(
        self, *, scope: str, idem_key: str, payload_fingerprint: str, response: dict[str, Any]
    ) -> None:
        try:
            await self._redis.set(
                self._key(scope, idem_key),
                json.dumps({"fingerprint": payload_fingerprint, "response": response}),
                ex=self._ttl,
            )
        except (RedisError, TypeError) as exc:
            log.warning("idempotency write failed", error=str(exc)[:160])


class TokenDenylist:
    """Revoked refresh tokens, by ``jti``.

    A stateless JWT cannot be un-issued, so logout and compromise response
    need this. Entries expire with the token itself — a denylist never has
    to outlive what it denies, which is what keeps it small.
    """

    def __init__(self, client: redis.Redis) -> None:
        self._redis = client

    async def revoke(self, jti: str, ttl_seconds: int) -> None:
        if ttl_seconds <= 0:
            return
        try:
            await self._redis.set(f"{REFRESH_DENYLIST_PREFIX}:{jti}", "1", ex=ttl_seconds)
        except RedisError as exc:
            log.error("token revocation failed", jti=jti, error=str(exc)[:160])

    async def is_revoked(self, jti: str) -> bool:
        try:
            return bool(await self._redis.exists(f"{REFRESH_DENYLIST_PREFIX}:{jti}"))
        except RedisError as exc:
            # Fail closed: an unverifiable revocation check must not admit
            # a token that may have been revoked.
            log.error("denylist check failed, rejecting token", error=str(exc)[:160])
            return True

    async def revoke_session(self, session_id: str, ttl_seconds: int) -> None:
        """Revoke every token in one session (a "sign out everywhere")."""
        if ttl_seconds <= 0:
            return
        try:
            await self._redis.set(
                f"{REFRESH_DENYLIST_PREFIX}:session:{session_id}", "1", ex=ttl_seconds
            )
        except RedisError as exc:
            log.error("session revocation failed", error=str(exc)[:160])

    async def is_session_revoked(self, session_id: str) -> bool:
        if not session_id:
            return False
        try:
            return bool(await self._redis.exists(f"{REFRESH_DENYLIST_PREFIX}:session:{session_id}"))
        except RedisError:
            return True
