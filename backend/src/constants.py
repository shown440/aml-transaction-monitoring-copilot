"""Literal constants that are *not* configuration.

The distinction matters. Anything a regulator could change by circular
lives in ``backend/.env`` and is read through ``core.config``. What lives
here is fixed by arithmetic or by the data format itself — the number of
paisa in a taka is not a policy choice.
"""

from __future__ import annotations

from decimal import Decimal
from enum import StrEnum, unique
from pathlib import Path
from typing import Final

# ── Paths ─────────────────────────────────────────────────────────────
#: ``backend/`` — this module is ``backend/src/constants.py``, so the
#: project root is one level above the ``src`` package.
#:
#: Depth-sensitive by nature: if this file ever moves, the index moves
#: with it. A test asserts the resolved path contains ``alembic.ini``,
#: so a wrong index fails loudly instead of silently resolving outside
#: the project.
BACKEND_ROOT: Final[Path] = Path(__file__).resolve().parents[1]
DEFAULT_ENV_FILE: Final[Path] = BACKEND_ROOT / ".env"
DATA_DIR: Final[Path] = BACKEND_ROOT / "data"

# ── Money ─────────────────────────────────────────────────────────────
#: BDT is a two-decimal currency: 1 taka = 100 paisa.
#:
#: Every monetary value crosses the API as an integer count of paisa.
#: Integers cannot drift, so the browser can add a thousand amounts and
#: still agree with PostgreSQL's NUMERIC to the last paisa — which a
#: JavaScript ``number`` holding ``2500000.10`` cannot promise.
MINOR_UNITS_PER_MAJOR: Final[int] = 100
MONEY_SCALE: Final[int] = 2
MONEY_PRECISION: Final[int] = 20
MONEY_QUANT: Final[Decimal] = Decimal("0.01")

#: Largest amount this system accepts for a single value: ~1 trillion.
#:
#: This is a *policy* cap, well inside what ``NUMERIC(20, 2)`` could hold,
#: and it is set by the browser rather than by PostgreSQL. Amounts cross
#: the API as integer **paisa** so the UI can add them without drift, and
#: JavaScript integers are only exact up to ``Number.MAX_SAFE_INTEGER``
#: (9,007,199,254,740,991). One trillion taka is 10^14 paisa, two orders
#: of magnitude inside that limit, so a page of rows can be summed in the
#: browser and still agree with the database to the last paisa.
#:
#: Allowing the column's full 18 digits would put paisa at 10^17 — past
#: the safe range — and reintroduce in the frontend exactly the drift the
#: minor-unit contract exists to prevent. ``tests/unit/test_money.py``
#: asserts this relationship holds.
MAX_MONEY_MAJOR: Final[Decimal] = Decimal("999999999999.99")

# ── Identifiers ───────────────────────────────────────────────────────
ALERT_ID_PREFIX: Final[str] = "ALT"
TXN_ID_PREFIX: Final[str] = "TXN"
CUSTOMER_ID_PREFIX: Final[str] = "CUST"
FILING_REF_PREFIX: Final[str] = "FIL"
#: Hex characters taken from the evidence digest when minting an alert id.
ALERT_ID_HASH_CHARS: Final[int] = 12

# ── Hashing / audit chain ─────────────────────────────────────────────
HASH_ALGORITHM: Final[str] = "sha256"
#: Sentinel ``prev_hash`` for the first row of the audit chain.
GENESIS_HASH: Final[str] = "0" * 64
HASH_HEX_LENGTH: Final[int] = 64

# ── HTTP ──────────────────────────────────────────────────────────────
REQUEST_ID_HEADER: Final[str] = "X-Request-ID"
IDEMPOTENCY_KEY_HEADER: Final[str] = "Idempotency-Key"
RATE_LIMIT_LIMIT_HEADER: Final[str] = "X-RateLimit-Limit"
RATE_LIMIT_REMAINING_HEADER: Final[str] = "X-RateLimit-Remaining"
RATE_LIMIT_RESET_HEADER: Final[str] = "X-RateLimit-Reset"
RETRY_AFTER_HEADER: Final[str] = "Retry-After"
#: Carries a produced document's SHA-256 so a recipient can check the
#: bytes against the audit entry without asking for the record again.
CONTENT_SHA256_HEADER: Final[str] = "X-Content-SHA256"
#: Says a template preview was rendered from fictional sample data.
PREVIEW_SAMPLE_HEADER: Final[str] = "X-Preview-Sample"
#: Characters the preview's format could not represent, comma separated.
PREVIEW_SUBSTITUTIONS_HEADER: Final[str] = "X-Preview-Substitutions"
#: Standard, but listed here because a cross-origin client cannot read it
#: unless it is exposed explicitly.
CONTENT_DISPOSITION_HEADER: Final[str] = "Content-Disposition"
REFRESH_COOKIE_NAME: Final[str] = "aml_refresh_token"

#: Headers scrubbed before a request is logged or audited.
SENSITIVE_HEADERS: Final[frozenset[str]] = frozenset(
    {"authorization", "cookie", "set-cookie", "x-api-key", "proxy-authorization"}
)
#: Body keys replaced with "***" in logs and audit payloads.
SENSITIVE_BODY_KEYS: Final[frozenset[str]] = frozenset(
    {"password", "current_password", "new_password", "token", "refresh_token", "secret"}
)

# ── Pagination ────────────────────────────────────────────────────────
DEFAULT_PAGE_SIZE: Final[int] = 25
MAX_PAGE_SIZE: Final[int] = 200
#: Hard ceiling on a single ingest / screening batch. Beyond this the
#: caller is told to paginate rather than being allowed to exhaust memory.
MAX_BATCH_TRANSACTIONS: Final[int] = 50_000

# ── Time ──────────────────────────────────────────────────────────────
SECONDS_PER_HOUR: Final[int] = 3_600
SECONDS_PER_DAY: Final[int] = 86_400
#: Average days per month used to annualise a declared monthly income over
#: an observed window. Approximate by nature, which is why R007 publishes
#: the period it used in its evidence instead of hiding it.
DAYS_PER_MONTH: Final[Decimal] = Decimal("30")

# ── Database ──────────────────────────────────────────────────────────
#: Transactions are RANGE-partitioned by month. One partition per month
#: keeps the hot index small and makes retention a ``DROP PARTITION``.
PARTITION_INTERVAL_MONTHS: Final[int] = 1
#: Months of partitions pre-created ahead of today by the migration.
PARTITION_LOOKAHEAD_MONTHS: Final[int] = 12
PARTITION_LOOKBEHIND_MONTHS: Final[int] = 24
#: Rows per ``executemany`` chunk on bulk ingest.
BULK_INSERT_CHUNK_SIZE: Final[int] = 1_000

# ── Cache keys ────────────────────────────────────────────────────────
CACHE_PREFIX: Final[str] = "aml"
NARRATIVE_CACHE_PREFIX: Final[str] = f"{CACHE_PREFIX}:narrative"
IDEMPOTENCY_CACHE_PREFIX: Final[str] = f"{CACHE_PREFIX}:idem"
RATE_LIMIT_CACHE_PREFIX: Final[str] = f"{CACHE_PREFIX}:rl"
LOGIN_ATTEMPT_CACHE_PREFIX: Final[str] = f"{CACHE_PREFIX}:login"
#: Separate key space from the per-identity counter above: both keys are
#: a 64-character digest and would otherwise be impossible to tell apart.
LOGIN_SOURCE_CACHE_PREFIX: Final[str] = f"{CACHE_PREFIX}:login-src"
REFRESH_DENYLIST_PREFIX: Final[str] = f"{CACHE_PREFIX}:revoked"

# ── Worker ────────────────────────────────────────────────────────────
QUEUE_NAME_NARRATIVE: Final[str] = "aml:narratives"

# ── Rule engine ───────────────────────────────────────────────────────
#: Amounts kept in an evidence payload before it is truncated, so a
#: 400-transaction velocity alert does not write a megabyte of JSONB.
MAX_EVIDENCE_LIST_ITEMS: Final[int] = 25


# ══════════════════════════════════════════════════════════════════════
#  Application-wide vocabulary
#
#  Closed vocabularies read by more than one domain. A domain-specific one
#  lives in that domain's own ``constants.py``: roles in ``auth``,
#  instruments in ``screening``, case statuses in ``alerts``, audit actions
#  in ``audit``.
#
#  ``StrEnum`` is deliberate: the wire value equals the member value, so
#  JSON, SQL and Python all agree on the same literal string.
# ══════════════════════════════════════════════════════════════════════


@unique
class AppEnv(StrEnum):
    DEVELOPMENT = "development"
    STAGING = "staging"
    PRODUCTION = "production"
    TEST = "test"


@unique
class LogFormat(StrEnum):
    CONSOLE = "console"
    JSON = "json"


@unique
class RiskLevel(StrEnum):
    """Additive-score band. Ordered, so comparisons are meaningful."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"

    @property
    def rank(self) -> int:
        return _RISK_RANK[self]

    def at_least(self, floor: RiskLevel) -> bool:
        """``True`` when this level is as severe as ``floor`` or worse.

        Used by the narrate gate so the threshold is configuration
        (``NARRATE_MIN_RISK_LEVEL``) rather than a hardcoded set.
        """
        return self.rank >= floor.rank


_RISK_RANK: dict[RiskLevel, int] = {
    RiskLevel.LOW: 0,
    RiskLevel.MEDIUM: 1,
    RiskLevel.HIGH: 2,
    RiskLevel.CRITICAL: 3,
}


@unique
class Typology(StrEnum):
    """AML typologies this system can label.

    ``NONE`` is explicit rather than null: an alert with no pattern is a
    meaningful outcome (a bare threshold breach), not missing data.
    """

    STRUCTURING = "structuring"
    RAPID_MOVEMENT = "rapid_movement"
    HIGH_RISK_JURISDICTION = "high_risk_jurisdiction"
    ROUND_AMOUNT = "round_amount"
    DORMANT_REACTIVATION = "dormant_reactivation"
    VELOCITY_SPIKE = "velocity_spike"
    THRESHOLD_BREACH = "threshold_breach"
    INCOME_MISMATCH = "income_mismatch"
    PEP_EXPOSURE = "pep_exposure"
    SANCTIONS_MATCH = "sanctions_match"
    LAYERING_NETWORK = "layering_network"
    CIRCULAR_FUNDS = "circular_funds"
    NONE = "none"
