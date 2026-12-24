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
from src.common.money import Money
from src.config import Settings, get_settings
from src.network.graph import NetworkSnapshot
from src.screening.baseline import BaselineSnapshot
from src.screening.rules.base import Rule, RuleContext
from src.screening.rules.registry import all_rules
from src.screening.schemas import AlertOut, CustomerIn, RuleHit, TransactionIn
from src.screening.scoring import (
    requires_ctr,
    requires_str,
    risk_level_for,
    total_score,
)
from src.watchlist.matching import WatchlistSnapshot

log = get_logger(__name__)


class RuleEngine:
    """Runs every registered rule over an account's history."""

    def __init__(
        self, settings: Settings | None = None, *, rules: Iterable[Rule] | None = None
    ) -> None:
        self.settings = settings or get_settings()
        # ``rules`` is how a stored, versioned rule set reaches the engine.
        # Left as ``None`` the engine uses the registry, which is what the
        # pure path and every unit test do — so making rules administrable
        # added no behaviour to the code path that was already verified.
        self._rules: tuple[Rule, ...] | None = tuple(rules) if rules is not None else None

    @property
    def rules(self) -> tuple[Rule, ...]:
        """The rule set this engine screens with.

        Ordered by rule id either way: hits accumulate in this order and
        the evidence hash is computed over the result, so an unstable order
        would mint a new alert id for an unchanged account.
        """
        if self._rules is None:
            return all_rules()
        return self._rules

    def rule_set_fingerprint(self) -> str:
        """Hash of the rule set as resolved, ids and parameters included.

        Stored alongside ``settings_fingerprint`` so a divergent replay can
        be attributed to a rule having been retuned or switched off, rather
        than leaving "non-deterministic" as the only available explanation.
        """
        return sha256_hex(
            [
                {
                    "rule_id": rule.rule_id,
                    "template_id": rule.template_id,
                    "version": rule.version,
                    "parameters": {name: str(value) for name, value in sorted(rule.params.items())},
                }
                for rule in self.rules
            ]
        )

    # ── Single account ───────────────────────────────────────────────

    def screen_account(
        self,
        *,
        account_no: str,
        customer_id: str,
        transactions: Iterable[TransactionIn],
        declared_monthly_income: Money | None = None,
        as_of: datetime,
        profile: CustomerIn | None = None,
        watchlist: WatchlistSnapshot | None = None,
        network: NetworkSnapshot | None = None,
        baseline: BaselineSnapshot | None = None,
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
            profile=profile,
            watchlist=watchlist,
            network=network,
            baseline=baseline,
        )
        if ctx.is_empty:
            return None

        # Registry order is sorted by rule id, so hits always accumulate in
        # the same sequence — a precondition for a stable evidence hash.
        hits: list[RuleHit] = []
        for rule in self.rules:
            # ``context_for`` applies a bound rule's own parameters as an
            # overlay on the settings. For a rule with no parameters — every
            # built-in on the pure path — it returns the context unchanged,
            # so this costs nothing where nothing is configured.
            hits.extend(rule.evaluate(rule.context_for(ctx, self.settings)))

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
        profiles: Mapping[str, CustomerIn] | None = None,
        as_of: datetime,
        watchlist: WatchlistSnapshot | None = None,
        network: NetworkSnapshot | None = None,
        baseline: BaselineSnapshot | None = None,
    ) -> list[AlertOut]:
        """Group by account, screen each, return alerts worst-first.

        Grouping is by ``account_no``, not ``customer_id``. A customer with
        three accounts gets three alerts, because an alert is about an
        account's activity and a filing references account numbers.
        Cross-account aggregation for one customer is a different rule and
        is named in the roadmap rather than smuggled in here.
        """
        # Two ways in for the same fact, because callers differ: the
        # benchmark has incomes only, the API has whole KYC profiles. The
        # profile wins where both are present, and the context resolves
        # the income from it, so the figure is never stated twice.
        incomes = income_by_customer or {}
        by_customer = profiles or {}
        by_account: dict[str, list[TransactionIn]] = defaultdict(list)
        for txn in transactions:
            by_account[txn.account_no].append(txn)

        # The graph is derived from the run's own transactions when the
        # caller does not supply one. Deriving it here rather than in the
        # service keeps the pure path whole: the rules-only endpoint, the
        # benchmark and every unit test get network detection with no
        # database and no extra wiring, from exactly the data they passed
        # in. A caller wanting to screen *without* the graph passes
        # ``NetworkSnapshot.empty(...)``, which is a different statement
        # from ``None`` and is treated as one.
        graph = (
            NetworkSnapshot.from_transactions(
                (txn for rows in by_account.values() for txn in rows), as_of=as_of
            )
            if network is None
            else network
        )

        # Same reasoning for the activity baseline, and the same escape
        # hatch: a caller that wants R005 on the plain absolute limit
        # passes ``BaselineSnapshot.empty(...)``, which states that
        # intention rather than leaving it to a ``None`` that could as
        # easily mean "forgot to wire it".
        activity = (
            BaselineSnapshot.from_transactions(
                (txn for rows in by_account.values() for txn in rows),
                as_of=as_of,
                window_days=self.settings.velocity_baseline_window_days,
            )
            if baseline is None and self.settings.velocity_baseline_enabled
            else baseline
        )

        alerts: list[AlertOut] = []
        for account_no, account_txns in by_account.items():
            customer_id = account_txns[0].customer_id
            alert = self.screen_account(
                account_no=account_no,
                customer_id=customer_id,
                transactions=account_txns,
                declared_monthly_income=(
                    incomes.get(customer_id) if customer_id not in by_customer else None
                ),
                as_of=as_of,
                profile=by_customer.get(customer_id),
                # One snapshot for the whole run. Reading the lists per
                # account would make the surface shift mid-portfolio, and
                # two accounts screened in the same run would then have
                # been screened against different lists.
                watchlist=watchlist,
                # Likewise one graph for the whole run: an account
                # screened last must not see a network the account
                # screened first could not.
                network=graph,
                # And one baseline: the median an account is measured
                # against cannot depend on its position in the batch.
                baseline=activity,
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
        declared_monthly_income: Money | None = None,
        profile: CustomerIn | None = None,
        watchlist: WatchlistSnapshot | None = None,
        network: NetworkSnapshot | None = None,
    ) -> tuple[bool, AlertOut | None]:
        """Re-screen a stored alert's inputs and compare fingerprints.

        Backs ``POST /screening/verify``. Replays with the alert's original
        ``as_of``, which is the only way the comparison means anything —
        screening the same transactions against *today* would legitimately
        differ.

        The KYC profile has to be replayed too. A rule that reads it —
        PEP exposure, for one — produces different evidence without it,
        so a verification run that omitted the profile would report a
        perfectly reproducible alert as a mismatch.

        The watchlist surface is replayed for the same reason and resolved
        the same way: by validity interval at the alert's ``as_of``, so a
        list refreshed since then does not make a correctly stored alert
        look irreproducible. The counterparty graph is the same story with
        a sharper edge: it is built from other accounts' transactions, so
        a single-account replay cannot reconstruct it and the caller must
        pass it in.

        :returns: ``(matches, replayed_alert)``.
        """
        replayed = self.screen_account(
            account_no=stored.account_no,
            customer_id=stored.customer_id,
            transactions=transactions,
            declared_monthly_income=declared_monthly_income,
            as_of=stored.as_of,
            profile=profile,
            # Replayed by validity interval, so this is the list as it
            # stood when the alert was raised, not today's list.
            watchlist=watchlist,
            # The graph has to be replayed as well, and it is the one
            # input a single-account replay cannot derive for itself: the
            # ring lives in *other* accounts' transactions. The caller
            # rebuilds it from the same window and passes it here. Omitted,
            # a network finding would read as irreproducible when the only
            # thing missing was the rest of the graph.
            network=network,
        )
        if replayed is None:
            return False, None
        return replayed.evidence_hash == stored.evidence_hash, replayed
