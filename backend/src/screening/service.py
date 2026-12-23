"""Screening orchestration: ingest → rules → persist → narrate.

The narrate gate is the architecture, quantified
------------------------------------------------
Only alerts at or above ``NARRATE_MIN_RISK_LEVEL`` reach the model. On a
realistic portfolio that is a fraction of one percent of transactions, and
the pipeline reports ``llm_calls_avoided`` on every run so the saving is a
measured number rather than a claim.

Three strategies on the same portfolio:

======================================  ==================
Strategy                                Calls per 3,500 txns
======================================  ==================
Ask a model about every transaction     3,500
Narrate every alert                     ~25
Narrate HIGH+ alerts only (this)        ~15
======================================  ==================

The rule path costs nothing per transaction and runs at hundreds of
thousands per second, so the expensive component scales with *findings*
rather than with volume. That is the property that makes the design
deployable at a bank's transaction rate at all.

Transaction boundaries
----------------------
Rules and persistence commit together. Narration is deliberately **outside**
that commit: a model timeout must not roll back alerts the engine already
found. An alert with no narrative is a working case; a lost alert is a
missed filing.
"""

from __future__ import annotations

import time
import uuid
from collections import Counter
from collections.abc import Sequence
from datetime import datetime, timedelta
from itertools import chain
from typing import Any

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from src.alerts.models import NarrativeRecord
from src.alerts.narrative import NarrativeService
from src.alerts.repository import AlertRepository
from src.alerts.schemas import NarrativeOut
from src.audit.constants import AuditAction
from src.audit.service import AuditService
from src.common.clock import day_bucket, ensure_utc, utc_now
from src.common.hashing import sha256_hex
from src.common.logging import get_logger
from src.config import Settings
from src.constants import RiskLevel, Typology
from src.network.graph import NetworkSnapshot
from src.notifications.constants import NOTIFY_MAX_ALERTS_PER_RUN, NotificationEvent
from src.notifications.emitter import NotificationEmitter
from src.observability import record_screening_run
from src.screening.baseline import BaselineSnapshot
from src.screening.models import ScreeningRun
from src.screening.repository import CustomerRepository, TransactionRepository
from src.screening.rule_repository import RuleRepository
from src.screening.rules import RuleEngine
from src.screening.rules.base import ParamKind, ParamSpec
from src.screening.rules.registry import all_rules, bind
from src.screening.schemas import (
    AlertOut,
    CustomerIn,
    EngineMetrics,
    ScreeningResult,
    TransactionIn,
)
from src.watchlist.matching import WatchlistSnapshot
from src.watchlist.service import WatchlistService

log = get_logger(__name__)


class ScreeningService:
    """End-to-end screening with persistence and audit."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        settings: Settings,
        narrative: NarrativeService,
        audit: AuditService,
        emitter: NotificationEmitter | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._engine = RuleEngine(settings)
        # Stored rule definitions. Resolved per screening run so a run
        # always uses the rule set that was in force at its ``as_of``.
        self._rules = RuleRepository(session)
        self._alerts = AlertRepository(session)
        self._transactions = TransactionRepository(session)
        self._customers = CustomerRepository(session)
        # Sanctions and watchlist names. Read through the service so the
        # engine, the administrator's test screen and a replay all resolve
        # the surface the same way — by validity interval at an instant.
        self._watchlists = WatchlistService(session, settings, audit)
        self._narrative = narrative
        self._audit = audit
        # Nullable: the benchmarks and the deterministic sweep screen tens
        # of thousands of transactions through this service, and a
        # benchmark must not queue notifications. A run with no emitter
        # raises alerts exactly as before and tells nobody.
        self._emitter = emitter

    # ── Resolving the rule set ───────────────────────────────────────

    async def engine_for(self, as_of: datetime) -> RuleEngine:
        """The engine to screen with for one point in time.

        Rules live in the database and are versioned, so "which rules?" is
        a question with a timestamp attached. Resolving it per run is what
        lets a replay of a March alert run March's thresholds even after a
        threshold has moved — without it, retuning a rule would silently
        falsify every stored verdict that rule had produced.

        Falls back to the registry when no definition is stored. That is
        not a quiet failure mode: it is the state before migration ``0003``
        has run, and the state of every unit test, and in both the built-in
        rules with their shipped defaults are exactly the right answer.
        """
        try:
            bindings = await self._rules.bindings_in_force(as_of)
        except SQLAlchemyError:
            # A rule table that cannot be read must not take screening
            # down with it; the shipped defaults still detect.
            log.warning("rule definitions unreadable, screening with the shipped defaults")
            return self._engine
        if not bindings:
            return self._engine
        return RuleEngine(self._settings, rules=[bind(binding) for binding in bindings])

    # ── Stateless path ───────────────────────────────────────────────

    async def screen_in_memory(
        self,
        transactions: Sequence[TransactionIn],
        *,
        customers: Sequence[CustomerIn] = (),
        as_of: datetime | None = None,
    ) -> list[AlertOut]:
        """Rules only, nothing persisted, no model, no network.

        The path a bank would actually run at volume: millions of
        transactions, zero inference cost, and because it touches nothing
        it is also what the entire CI suite exercises.
        """
        reference_time = as_of or utc_now()
        engine = await self.engine_for(reference_time)
        return engine.screen_portfolio(
            transactions,
            profiles=await self._profiles_for(transactions, customers),
            as_of=reference_time,
            watchlist=await self._watchlist_for(reference_time),
            # Passed explicitly rather than left to the engine, which
            # would otherwise build a graph from the batch alone. The
            # stored window is what lets this path see a ring whose other
            # legs were ingested yesterday.
            network=await self._network_for(reference_time, transactions),
            # Behavioural velocity needs the account's history, which the
            # batch alone does not carry.
            baseline=await self._baseline_for(reference_time, transactions),
        )

    async def _profiles_for(
        self,
        transactions: Sequence[TransactionIn],
        customers: Sequence[CustomerIn],
    ) -> dict[str, CustomerIn]:
        """The KYC profiles to screen a batch against.

        Profiles supplied in the request win outright: a caller screening
        a hypothetical population must not have it silently overwritten by
        whatever the database happens to hold for those ids.

        For the rest, the stored records are read in one query. That is
        what lets a rule reason about the account *holder* — PEP status,
        KYC rating, country — on the API path, where the client sends
        transactions and no KYC at all. A database that cannot be read
        must not take screening down with it, so a failure here degrades
        to "no profile", and a rule that needs one stays silent.
        """
        supplied = {customer.customer_id: customer for customer in customers}
        missing = {txn.customer_id for txn in transactions} - supplied.keys()
        if not missing:
            return supplied
        try:
            stored = await self._customers.profiles_for(sorted(missing))
        except SQLAlchemyError:
            log.warning("customer profiles unreadable, screening without KYC attributes")
            return supplied
        return {**stored, **supplied}

    async def _watchlist_for(self, as_of: datetime) -> WatchlistSnapshot:
        """The sanctions surface in force at ``as_of``, read once per run.

        One read per run rather than per account: the surface must not
        shift mid-portfolio, or two accounts screened in the same run
        would have been screened against different lists.

        A list table that cannot be read degrades to an empty surface,
        matching how an unreadable rule table degrades to the shipped
        defaults — but the distinction is louder here, because an empty
        surface makes a name-screening rule silent rather than making it
        use a default. It is logged at ``error`` for that reason: a
        screening run that consulted no list is a control failure even
        when every other rule worked.
        """
        try:
            return await self._watchlists.snapshot(as_of)
        except SQLAlchemyError:
            log.error("watchlists unreadable, screening without name screening", as_of=as_of)
            return WatchlistSnapshot.empty(as_of)

    async def _network_for(
        self, as_of: datetime, batch: Sequence[TransactionIn] = ()
    ) -> NetworkSnapshot:
        """The counterparty graph in force at ``as_of``.

        Built from two sources, deliberately:

        * every transfer already stored inside the widest window either
          network rule looks at, so a ring laid down over several days is
          visible to a batch that only carries today's activity;
        * the batch being screened, which has not been persisted yet at
          the point the rules run.

        The snapshot de-duplicates on the full signature of a movement, so
        a transaction appearing in both sources contributes one edge
        rather than two, and the overlap is harmless.

        An unreadable transactions table degrades to the batch alone and
        is logged at ``error``, not ``warning``. A screening run whose
        graph covers only the batch can still raise a funnel or a cycle
        wholly contained in it, but it cannot see one that reaches back in
        time, and reporting "no network finding" from a graph that was
        never loaded would be the quiet failure these rules exist to stop.
        """
        hours = max(
            self._settings.network_window_hours,
            self._settings.network_cycle_window_hours,
        )
        since = as_of - timedelta(hours=hours)
        try:
            stored = await self._transactions.transfers_in_window(since=since, until=as_of)
        except SQLAlchemyError:
            log.error(
                "transfers unreadable, network detection limited to the batch",
                as_of=as_of,
                window_hours=hours,
            )
            stored = []
        return NetworkSnapshot.from_transactions(chain(stored, batch), as_of=as_of)

    async def _baseline_for(
        self,
        as_of: datetime,
        batch: Sequence[TransactionIn] = (),
        *,
        accounts: Sequence[str] = (),
    ) -> BaselineSnapshot:
        """What an ordinary day looks like for the accounts in this run.

        Built from the same two sources as the counterparty graph, for the
        same reason: the stored history is where an account's habits
        actually live, and the batch has not been persisted at the point
        the rules run. Reading both means a day that arrived in two pieces
        is one day, and screening the same account twice in a row does not
        see two different baselines.

        **Re-posted rows are counted once.** A batch whose transactions
        the table already holds — a retried call, a replayed extract — is
        de-duplicated against the stored ids before its days are added.
        Double counting would raise the account's median, and a median
        raised by accident *loosens* the rule, which is the one direction
        a detection control must never drift in on its own.

        An unreadable transactions table degrades to the batch alone and
        is logged at ``error``. R005 still fires on the absolute limit, so
        detection does not stop; what is lost is the behavioural half, and
        every alert raised in that state says ``baseline_source: run`` so
        the degradation is visible in the evidence rather than only in a
        log nobody reads.
        """
        window = self._settings.velocity_baseline_window_days
        if not self._settings.velocity_baseline_enabled:
            # An explicit "no baseline", distinct from a failure: R005
            # reads it as the absolute limit and reports that basis.
            return BaselineSnapshot.empty(as_of=as_of, window_days=window)

        scope = sorted({*accounts, *(txn.account_no for txn in batch)})
        if not scope:
            return BaselineSnapshot.empty(as_of=as_of, window_days=window)

        since = as_of - timedelta(days=window)
        try:
            counts = await self._transactions.daily_counts_in_window(
                accounts=scope, since=since, until=as_of
            )
            already_stored = (
                await self._transactions.stored_ids_in_window(
                    [txn.txn_id for txn in batch], since=since, until=as_of
                )
                if batch
                else set()
            )
        except SQLAlchemyError:
            log.error(
                "transaction history unreadable, velocity baseline limited to the batch",
                as_of=as_of,
                window_days=window,
            )
            return BaselineSnapshot.from_transactions(batch, as_of=as_of, window_days=window)

        fresh = Counter(
            (txn.account_no, day_bucket(txn.occurred_at))
            for txn in batch
            if txn.txn_id not in already_stored and ensure_utc(txn.occurred_at) >= since
        )
        return BaselineSnapshot.from_daily_counts(
            chain(
                counts,
                ((account_no, day, count) for (account_no, day), count in fresh.items()),
            ),
            as_of=as_of,
            window_days=window,
        )

    # ── Persisted path ───────────────────────────────────────────────

    async def run(
        self,
        transactions: Sequence[TransactionIn],
        *,
        customers: Sequence[CustomerIn] = (),
        as_of: datetime | None = None,
        narrate: bool = True,
        persist: bool = True,
        actor_id: str | None = None,
        is_synthetic: bool = False,
        ground_truth: dict[str, Typology] | None = None,
    ) -> ScreeningResult:
        """Screen a batch, persist the findings, narrate the serious ones."""
        reference_time = as_of or utc_now()
        run_ref = f"RUN{uuid.uuid4().hex[:10].upper()}"
        started_at = utc_now()

        profiles = await self._profiles_for(transactions, customers)
        watchlist = await self._watchlist_for(reference_time)
        network = await self._network_for(reference_time, transactions)
        baseline = await self._baseline_for(reference_time, transactions)

        # ── Stage 1: rules ──
        engine = await self.engine_for(reference_time)
        rules_began = time.perf_counter()
        alerts = engine.screen_portfolio(
            transactions,
            profiles=profiles,
            as_of=reference_time,
            watchlist=watchlist,
            network=network,
            baseline=baseline,
        )
        rules_ms = (time.perf_counter() - rules_began) * 1000

        accounts = len({txn.account_no for txn in transactions})
        metrics = self._evaluate(alerts, ground_truth, transactions) if ground_truth else None

        # Decided before anything is written, because it decides whether
        # the findings are committed before the slow stage begins.
        floor = RiskLevel(self._settings.narrate_min_risk_level)
        targets = [alert for alert in alerts if alert.risk_level.at_least(floor)]
        will_narrate = bool(narrate and self._narrative.is_llm_available and targets)

        run_id: str | None = None
        if persist:
            run_id = await self._persist(
                run_ref=run_ref,
                as_of=reference_time,
                started_at=started_at,
                transactions=transactions,
                alerts=alerts,
                accounts=accounts,
                rules_ms=rules_ms,
                actor_id=actor_id,
                is_synthetic=is_synthetic,
                metrics=metrics,
                rule_set_fingerprint=engine.rule_set_fingerprint(),
            )
            if will_narrate:
                # The boundary this module's docstring describes, made
                # real. Narration can take minutes — a local model
                # narrating twenty alerts at fifteen seconds each — and
                # anything failing during it used to roll back the alerts
                # too, because nothing had committed yet. This is what
                # makes "a model timeout must not lose an alert the engine
                # already found" true rather than intended.
                #
                # Only when a model is actually going to be called. A
                # rules-only run has no slow stage to protect against, and
                # committing anyway would take the transaction boundary
                # away from the caller for no benefit.
                await self._session.commit()

        # ── Stage 2: narration, outside the rules transaction ──
        narratives: list[NarrativeOut] = []
        narrative_ms = 0.0

        if will_narrate:
            narrative_began = time.perf_counter()
            log.info(
                "narrating alerts",
                targeted=len(targets),
                of_alerts=len(alerts),
                floor=floor.value,
            )
            for alert in targets:
                narratives.append(await self._narrative.generate(alert))
            narrative_ms = (time.perf_counter() - narrative_began) * 1000

            if persist and run_id:
                try:
                    await self._persist_narratives(narratives)
                    await self._session.commit()
                except SQLAlchemyError:
                    # The alerts are already committed. A narrative lost
                    # here is a case without a draft, which an analyst can
                    # regenerate; raising would turn it into a run that
                    # appears to have failed after it had already
                    # succeeded.
                    await self._session.rollback()
                    log.error("narratives could not be stored", alerts=len(narratives))

        # One record per run, after both stages, so the duration reported
        # is the deterministic stage and the alert counts are final. The
        # outcome label distinguishes a run that narrated from one that
        # did not, because "no narratives" is normal in rules-only mode
        # and a symptom when the model was meant to be reachable.
        record_screening_run(
            outcome="narrated" if narratives else "rules_only",
            duration=rules_ms / 1000,
            transactions=len(transactions),
            accounts=accounts,
            alerts_by_severity=Counter(alert.risk_level.value for alert in alerts),
            hits_by_rule=Counter(hit.rule_id for alert in alerts for hit in alert.rule_hits),
            finished_at=utc_now().timestamp(),
        )

        return ScreeningResult(
            run_id=run_ref,
            transactions_screened=len(transactions),
            accounts_screened=accounts,
            alerts_raised=len(alerts),
            alerts=alerts,
            narratives=narratives,
            rules_duration_ms=rules_ms,
            narrative_duration_ms=narrative_ms,
            llm_calls_made=len(narratives),
            # The architectural saving, as a number on every run.
            llm_calls_avoided=max(len(transactions) - len(narratives), 0),
            metrics=metrics,
            # Run-level context for the two network rules: the figures a
            # reviewer needs to judge "no ring found" without putting a
            # moving number inside hashed evidence.
            network_scope=network.scope(),
        )

    # ── Persistence ──────────────────────────────────────────────────

    async def _persist(
        self,
        *,
        run_ref: str,
        as_of: datetime,
        started_at: datetime,
        transactions: Sequence[TransactionIn],
        alerts: Sequence[AlertOut],
        accounts: int,
        rules_ms: float,
        actor_id: str | None,
        is_synthetic: bool,
        metrics: EngineMetrics | None,
        rule_set_fingerprint: str,
    ) -> str:
        inserted = await self._transactions.bulk_upsert(transactions, is_synthetic=is_synthetic)

        run = ScreeningRun(
            run_ref=run_ref,
            as_of=as_of,
            started_at=started_at,
            finished_at=utc_now(),
            transactions_screened=len(transactions),
            accounts_screened=accounts,
            alerts_raised=len(alerts),
            rules_duration_ms=rules_ms,
            settings_fingerprint=self.settings_fingerprint(),
            rule_set_fingerprint=rule_set_fingerprint,
            metrics=metrics.model_dump(mode="json") if metrics else None,
            triggered_by=actor_id,
        )
        self._session.add(run)
        await self._session.flush()

        created, unchanged = await self._alerts.upsert_many(alerts, run_id=run.id)
        await self._notify_critical(alerts)

        await self._audit.record(
            action=AuditAction.SCREENING_RUN,
            entity_type="screening_run",
            entity_id=run.id,
            actor_id=actor_id,
            payload={
                "run_ref": run_ref,
                "transactions_submitted": len(transactions),
                "transactions_inserted": inserted,
                "accounts_screened": accounts,
                "alerts_new": created,
                "alerts_unchanged": unchanged,
                "as_of": as_of.isoformat(),
                "settings_fingerprint": run.settings_fingerprint,
            },
        )
        log.info(
            "screening run persisted",
            run_ref=run_ref,
            alerts_new=created,
            alerts_unchanged=unchanged,
        )
        return run.id

    async def _notify_critical(self, alerts: Sequence[AlertOut]) -> None:
        """Queue a notification for each CRITICAL alert in this run.

        Three things make this safe to call unconditionally.

        **It cannot duplicate.** An alert id derives from the evidence
        hash, so re-screening an unchanged account produces the same id,
        and the outbox's unique index over ``dedupe_key`` turns the second
        enqueue into a no-op. The producer therefore does not need to know
        which alerts ``upsert_many`` considered new — a question whose
        answer it only has as a count.

        **It cannot flood.** The run notifies about at most
        ``NOTIFY_MAX_ALERTS_PER_RUN`` alerts and logs the remainder. A
        first run over a year of history raises hundreds of critical
        alerts at once, and a channel that receives hundreds of messages
        is a channel somebody mutes — which costs the next real one.

        **It cannot outlive a rollback.** The rows are written in this
        transaction, beside the alerts themselves.
        """
        if self._emitter is None:
            return
        critical = [alert for alert in alerts if alert.risk_level is RiskLevel.CRITICAL]
        if not critical:
            return

        for alert in critical[:NOTIFY_MAX_ALERTS_PER_RUN]:
            await self._emitter.emit(
                event=NotificationEvent.ALERT_CRITICAL,
                entity_type="alert",
                entity_id=alert.alert_id,
                # No account number, no customer id, no amount: the rule
                # ids and the score say how serious it is, and the console
                # link says where to look.
                detail={
                    "risk_level": alert.risk_level.value,
                    "score": alert.total_score,
                    "rules": [hit.rule_id for hit in alert.rule_hits],
                    "requires_str": alert.requires_str,
                },
            )
        if len(critical) > NOTIFY_MAX_ALERTS_PER_RUN:
            log.warning(
                "critical alert notifications capped",
                raised=len(critical),
                notified=NOTIFY_MAX_ALERTS_PER_RUN,
                suppressed=len(critical) - NOTIFY_MAX_ALERTS_PER_RUN,
            )

    async def _persist_narratives(self, narratives: Sequence[NarrativeOut]) -> None:
        """Store narratives as new versions, never overwriting.

        A regenerated narrative must not destroy the draft an analyst has
        already read and may have relied on.
        """
        self._session.add_all(
            [
                NarrativeRecord(
                    alert_id=narrative.alert_id,
                    typology=narrative.typology,
                    typology_confidence=narrative.typology_confidence,
                    summary_en=narrative.summary_en,
                    summary_bn=narrative.summary_bn,
                    str_draft_en=narrative.str_draft_en,
                    recommended_actions=list(narrative.recommended_actions),
                    status=narrative.status,
                    model_used=narrative.model_used,
                    evidence_hash=narrative.evidence_hash,
                    generation_ms=narrative.generation_ms,
                    guardrail_notes=list(narrative.guardrail_notes),
                )
                for narrative in narratives
            ]
        )
        await self._session.flush()

    # ── Replay ───────────────────────────────────────────────────────

    async def verify_alert(self, alert_id: str) -> dict[str, object]:
        """Re-screen a stored alert's inputs and compare fingerprints.

        The deterministic claim, made checkable. Replays against the
        alert's original ``as_of``; screening the same transactions against
        *today* would legitimately differ and prove nothing.
        """
        from src.exceptions import NotFoundError

        stored = await self._alerts.get(alert_id)
        if stored is None:
            raise NotFoundError("Alert", alert_id)

        transactions = await self._transactions.for_alert(stored.txn_ids)
        # Resolved against the alert's own ``as_of``, not today's rule set.
        engine = await self.engine_for(stored.as_of)
        replayed = engine.screen_account(
            account_no=stored.account_no,
            customer_id=stored.customer_id,
            transactions=transactions,
            as_of=stored.as_of,
            # Without the KYC profile a rule that reads it produces
            # different evidence, and a reproducible alert would be
            # reported as a mismatch.
            profile=await self._customers.get(stored.customer_id),
            # Resolved at the alert's own ``as_of``, so a list refreshed
            # since then cannot make a correctly stored alert look
            # irreproducible.
            watchlist=await self._watchlist_for(stored.as_of),
            # The one input a single-account replay cannot reconstruct
            # for itself: a cycle lives in *other* accounts' transfers,
            # and the alert stores only its own transaction ids. Rebuilt
            # from the same window, anchored on the alert's ``as_of``.
            network=await self._network_for(stored.as_of),
            # Rebuilt for this one account from the same window. By replay
            # time the alert's own transactions are stored, so they reach
            # the baseline through the table rather than through a batch —
            # the same counts by a different route, which is what keeps
            # the replay comparable.
            baseline=await self._baseline_for(stored.as_of, accounts=[stored.account_no]),
        )

        matches = replayed is not None and replayed.evidence_hash == stored.evidence_hash
        return {
            "alert_id": alert_id,
            "reproducible": matches,
            "stored_evidence_hash": stored.evidence_hash,
            "replayed_evidence_hash": replayed.evidence_hash if replayed else None,
            "stored_score": stored.total_score,
            "replayed_score": replayed.total_score if replayed else None,
            "transactions_replayed": len(transactions),
            "as_of": stored.as_of.isoformat(),
            "message": (
                "Verdict reproduced exactly from the stored inputs."
                if matches
                else "Replay diverged. The transactions, thresholds, or engine have changed "
                "since this alert was raised; compare settings_fingerprint on the run."
            ),
        }

    def settings_fingerprint(self) -> str:
        """Hash of every threshold that affects a verdict.

        Stored on each run, so a divergent replay can be attributed to a
        configuration change rather than leaving "non-deterministic" as the
        only explanation. Only decision-affecting settings are included —
        a log-level change must not invalidate a historical run.

        Derived from the rules themselves rather than from a hand-written
        list. The list this replaced had to be edited every time a rule
        gained a parameter, and forgetting to edit it was undetectable:
        the fingerprint would keep matching across a threshold change it
        no longer covered, and a replay divergence would be attributed to
        the wrong cause. Each rule declares its parameters in
        ``parameters_spec`` already, so the registry is the one place that
        knows what affects a verdict.
        """
        settings = self._settings
        payload: dict[str, Any] = {}
        for rule in all_rules():
            for spec in rule.parameters_spec:
                payload[spec.name] = _fingerprint_value(spec, getattr(settings, spec.name))

        # The bands are not any one rule's parameter, but they turn a
        # score into the risk level that decides whether a filing is
        # required — so they belong in the same fingerprint.
        payload.update(
            {
                "risk_band_medium": settings.risk_band_medium,
                "risk_band_high": settings.risk_band_high,
                "risk_band_critical": settings.risk_band_critical,
                "risk_score_cap": settings.risk_score_cap,
            }
        )
        return sha256_hex(payload)

    # ── Measurement ──────────────────────────────────────────────────

    @staticmethod
    def _evaluate(
        alerts: Sequence[AlertOut],
        ground_truth: dict[str, Typology] | None,
        transactions: Sequence[TransactionIn],
    ) -> EngineMetrics:
        """Precision, recall and F1 against injected labels.

        Only meaningful on generated data. Production data has no ground
        truth, which is why ``ScreeningRun.metrics`` is nullable rather
        than defaulted to zeros — a fabricated 0.0 precision is worse than
        an honest NULL.
        """
        truth = set(ground_truth or {})
        flagged = {alert.account_no for alert in alerts}
        # Only accounts actually present in the batch can be judged.
        screened = {txn.account_no for txn in transactions}
        truth &= screened

        true_positives = len(flagged & truth)
        false_positives = len(flagged - truth)
        false_negatives = len(truth - flagged)

        precision = (
            true_positives / (true_positives + false_positives)
            if (true_positives + false_positives)
            else 0.0
        )
        recall = (
            true_positives / (true_positives + false_negatives)
            if (true_positives + false_negatives)
            else 0.0
        )
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0

        per_rule: dict[str, int] = {}
        for alert in alerts:
            for rule_id in set(alert.rule_ids):
                per_rule[rule_id] = per_rule.get(rule_id, 0) + 1

        return EngineMetrics(
            injected_suspicious=len(truth),
            alerts_raised=len(alerts),
            true_positives=true_positives,
            false_positives=false_positives,
            false_negatives=false_negatives,
            precision=round(precision, 3),
            recall=round(recall, 3),
            f1=round(f1, 3),
            per_rule_hits=dict(sorted(per_rule.items())),
        )


def _fingerprint_value(spec: ParamSpec, value: Any) -> Any:
    """One parameter, in the exact form the fingerprint hashes.

    Encoding is by parameter kind, not by guesswork at the call site:

    * a country list is **sorted**, because "IR,KP" and "KP,IR" are the
      same policy and must not produce two different fingerprints
    * a ratio is a **string**, since it is held as a float and a float is
      refused by ``canonical_json`` outright
    * money stays a ``Decimal``, which canonicalises exactly
    """
    if spec.kind is ParamKind.COUNTRY_LIST:
        return sorted(part.strip().upper() for part in str(value).split(",") if part.strip())
    if spec.kind in (ParamKind.RATIO, ParamKind.MULTIPLIER):
        return str(value)
    return value
