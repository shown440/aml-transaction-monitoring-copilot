"""The rule engine — the system of record.

**No LLM, no network, no database, no clock, no randomness.** A pure
function from (transactions, customer profile, settings, ``as_of``) to
alerts. If this module is correct, the system is defensible to a regulator
regardless of how the narrative layer behaves.

Reproducibility, made checkable
-------------------------------
Three mechanisms, each doing one job:

``as_of`` **is an argument.**
    Rules never read the wall clock. Re-screen last month's data with last
    month's ``as_of`` and you get last month's answer.

``evidence_hash`` **fingerprints the verdict.**
    SHA-256 over the canonical form of every rule hit. Two runs agreeing
    on the hash agree on everything — compared in one line instead of
    diffing nested JSON.

``alert_id`` **derives from that hash.**
    So re-screening an unchanged account *upserts* the same alert rather
    than queueing a duplicate case. Ingest becomes idempotent as a
    property of the design, not as a deduplication step bolted on later.

Why these three matter together: "deterministic" is the project's central
claim, and a claim an interviewer can poke at needs to be mechanically
verifiable rather than asserted. ``POST /screening/verify`` re-runs a
stored alert and compares hashes.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import datetime

from src.common.hashing import derive_alert_id, sha256_hex
from src.common.logging import get_logger
from src.common.money import ZERO, Money
from src.config import Settings, get_settings
from src.screening.rules.base import RuleContext
from src.screening.rules.registry import all_rules
from src.screening.schemas import AlertOut, RuleHit, TransactionIn
from src.screening.scoring import (
    requires_ctr,
    requires_str,
    risk_level_for,
    total_score,
)

log = get_logger(__name__)


class RuleEngine:
    """Runs every registered rule over an account's history."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    # ── Single account ───────────────────────────────────────────────

    def screen_account(
        self,
        *,
        account_no: str,
        customer_id: str,
        transactions: Iterable[TransactionIn],
        declared_monthly_income: Money = ZERO,
        as_of: datetime,
    ) -> AlertOut | None:
        """Screen one account. ``None`` when no rule fires.

        Returning ``None`` rather than a zero-score alert is deliberate: a
        clean account is not a finding, and persisting one per screened
        account would bury the real alerts in an analyst's queue.
        """
        ctx = RuleContext.build(
            account_no=account_no,
            customer_id=customer_id,
            transactions=transactions,
            declared_monthly_income=declared_monthly_income,
            as_of=as_of,
            settings=self.settings,
        )
        if ctx.is_empty:
            return None

        # Registry order is sorted by rule id, so hits always accumulate in
        # the same sequence — a precondition for a stable evidence hash.
        hits: list[RuleHit] = []
        for rule in all_rules():
            hits.extend(rule.evaluate(ctx))

        if not hits:
            return None

        score = total_score(hits, self.settings)
        level = risk_level_for(score, self.settings)
        evidence_hash = self.evidence_hash(hits)

        return AlertOut(
            alert_id=derive_alert_id(account_no, evidence_hash),
            account_no=account_no,
            customer_id=customer_id,
            # created_at mirrors as_of rather than reading the clock, so a
            # replayed screening is byte-identical to the original.
            created_at=ctx.as_of,
            as_of=ctx.as_of,
            txn_ids=[txn.txn_id for txn in ctx.transactions],
            rule_hits=hits,
            total_score=score,
            risk_level=level,
            requires_ctr=requires_ctr(hits),
            requires_str=requires_str(level),
            evidence_hash=evidence_hash,
        )

    # ── Portfolio ────────────────────────────────────────────────────

    def screen_portfolio(
        self,
        transactions: Iterable[TransactionIn],
        *,
        income_by_customer: Mapping[str, Money] | None = None,
        as_of: datetime,
    ) -> list[AlertOut]:
        """Group by account, screen each, return alerts worst-first.

        Grouping is by ``account_no``, not ``customer_id``. A customer with
        three accounts gets three alerts, because an alert is about an
        account's activity and a filing references account numbers.
        Cross-account aggregation for one customer is a different rule and
        is named in the roadmap rather than smuggled in here.
        """
        incomes = income_by_customer or {}
        by_account: dict[str, list[TransactionIn]] = defaultdict(list)
        for txn in transactions:
            by_account[txn.account_no].append(txn)

        alerts: list[AlertOut] = []
        for account_no, account_txns in by_account.items():
            customer_id = account_txns[0].customer_id
            alert = self.screen_account(
                account_no=account_no,
                customer_id=customer_id,
                transactions=account_txns,
                declared_monthly_income=incomes.get(customer_id, ZERO),
                as_of=as_of,
            )
            if alert is not None:
                alerts.append(alert)

        # Highest score first, then alert id. The id tie-break keeps the
        # ordering total: without it, two equal-scoring alerts could swap
        # places between runs and a diff of two runs would show noise.
        alerts.sort(key=lambda alert: (-alert.total_score, alert.alert_id))

        log.info(
            "portfolio screened",
            accounts=len(by_account),
            alerts=len(alerts),
            flag_rate_pct=round(100 * len(alerts) / len(by_account), 2) if by_account else 0.0,
        )
        return alerts

    # ── Reproducibility ──────────────────────────────────────────────

    @staticmethod
    def evidence_hash(hits: Iterable[RuleHit]) -> str:
        """SHA-256 over the canonical form of the rule hits.

        Covers rule id, score, severity and the full evidence payload, so
        any change in *what the engine found* changes the hash. Excludes
        ids and timestamps assigned after the fact, so the hash describes
        the finding rather than the run.
        """
        return sha256_hex(
            [
                {
                    "rule_id": hit.rule_id,
                    "severity": hit.severity,
                    "score": hit.score,
                    "typology": hit.typology,
                    "evidence": hit.evidence,
                }
                for hit in hits
            ]
        )

    def verify_reproducible(
        self,
        *,
        stored: AlertOut,
        transactions: Iterable[TransactionIn],
        declared_monthly_income: Money = ZERO,
    ) -> tuple[bool, AlertOut | None]:
        """Re-screen a stored alert's inputs and compare fingerprints.

        Backs ``POST /screening/verify``. Replays with the alert's original
        ``as_of``, which is the only way the comparison means anything —
        screening the same transactions against *today* would legitimately
        differ.

        :returns: ``(matches, replayed_alert)``.
        """
        replayed = self.screen_account(
            account_no=stored.account_no,
            customer_id=stored.customer_id,
            transactions=transactions,
            declared_monthly_income=declared_monthly_income,
            as_of=stored.as_of,
        )
        if replayed is None:
            return False, None
        return replayed.evidence_hash == stored.evidence_hash, replayed
