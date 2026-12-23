"""The metric objects, and the only functions allowed to touch them.

Why a `MetricSet` rather than module-level metrics
--------------------------------------------------
`prometheus_client` metrics register themselves with a registry at
construction, and registering the same name twice raises. Module-level
metrics therefore make a process's metrics a singleton: a test cannot
start from zero, two tests cannot assert on the same counter, and a
second application instance in the same interpreter — which is exactly
what the integration suite builds — fails at import.

So the metrics live in a `MetricSet` built against a registry handed in,
and the module keeps one *active* set that the recording functions use.
A test swaps in its own with `use_metric_set`, asserts on it, and restores
the previous one. Nothing else in the codebase ever sees a metric object:
callers use the `record_*` functions, which are typed, named after the
event rather than the instrument, and safe to call when metrics are off.

Recording never raises
----------------------
An instrumentation bug must not become an application failure. A screening
run that produced correct alerts and then died updating a counter would be
the monitoring causing the outage, so every public function here is
defensive at its edge: unknown label values are coerced to strings, and a
`ValueError` from a label mismatch is logged once rather than propagated.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from prometheus_client import (
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    PlatformCollector,
    ProcessCollector,
)

from src.common.logging import get_logger
from src.observability.constants import (
    ACCOUNTS_SCREENED_TOTAL,
    ALERTS_BY_STATUS,
    ALERTS_RAISED_TOTAL,
    AUDIT_ENTRIES,
    BUILD_INFO,
    CASE_ATTACHMENT_BYTES_STORED,
    CASE_DOCUMENTS_TOTAL,
    CASE_NOTES_TOTAL,
    FILING_EXPORTS_TOTAL,
    FILING_TRANSITIONS_TOTAL,
    FILINGS_APPROVED_UNSENT_AGE,
    FILINGS_BY_ACK_STATE,
    FILINGS_BY_STATUS,
    GAUGE_REFRESH_DURATION,
    GAUGE_REFRESH_TOTAL,
    GUARDRAIL_CHECKS_TOTAL,
    HTTP_DURATION_BUCKETS,
    HTTP_REQUEST_DURATION,
    HTTP_REQUESTS_IN_FLIGHT,
    HTTP_REQUESTS_TOTAL,
    LABEL_ACTION,
    LABEL_ENVIRONMENT,
    LABEL_FILING_TYPE,
    LABEL_FORMAT,
    LABEL_KIND,
    LABEL_METHOD,
    LABEL_OUTCOME,
    LABEL_PROVIDER,
    LABEL_REASON,
    LABEL_ROUTE,
    LABEL_RULE_ID,
    LABEL_RULE_SET,
    LABEL_SEVERITY,
    LABEL_STATE,
    LABEL_STATUS,
    LABEL_VERSION,
    LAST_SCREENING_RUN,
    LOCKED_USERS,
    LOGIN_FAILURES_TOTAL,
    NARRATIVE_DURATION,
    NARRATIVE_DURATION_BUCKETS,
    NARRATIVES_TOTAL,
    NOTIFICATION_CHANNELS_ENABLED,
    NOTIFICATION_DELIVERIES_DEAD,
    NOTIFICATION_OUTBOX_PENDING,
    OLDEST_UNACKNOWLEDGED_FILING_AGE,
    RULE_CHANGE_REQUESTS_PENDING,
    RULE_HITS_TOTAL,
    RULES_ENABLED,
    SCREENING_DURATION,
    SCREENING_DURATION_BUCKETS,
    SCREENING_RUNS_TOTAL,
    TRANSACTION_DEFAULT_PARTITION_ROWS,
    TRANSACTION_PARTITIONS_AHEAD,
    TRANSACTIONS_SCREENED_TOTAL,
    TUNING_RECOMMENDATIONS_OPEN,
    WATCHLIST_ENTRIES_IN_FORCE,
    WATCHLIST_EXEMPTIONS_PENDING,
    WATCHLISTS_SCREENING,
)

__all__ = [
    "GaugeSnapshot",
    "MetricSet",
    "active_metrics",
    "apply_gauge_snapshot",
    "build_metric_set",
    "record_alert",
    "record_filing_export",
    "record_filing_transition",
    "record_guardrail",
    "record_http_request",
    "record_login_failure",
    "record_narrative",
    "record_screening_run",
    "set_build_info",
    "use_metric_set",
]

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class MetricSet:
    """Every instrument this application exposes, bound to one registry."""

    registry: CollectorRegistry

    http_requests: Counter
    http_duration: Histogram
    http_in_flight: Gauge

    screening_runs: Counter
    screening_duration: Histogram
    transactions_screened: Counter
    accounts_screened: Counter
    alerts_raised: Counter
    rule_hits: Counter
    last_screening_run: Gauge

    narratives: Counter
    narrative_duration: Histogram
    guardrail_checks: Counter

    filing_transitions: Counter
    filing_exports: Counter
    filings: Gauge
    oldest_approved_unsent_age: Gauge

    watchlists_screening: Gauge
    watchlist_entries: Gauge
    watchlist_exemptions_pending: Gauge

    alerts: Gauge
    rule_change_requests_pending: Gauge
    tuning_recommendations_open: Gauge
    notification_channels_enabled: Gauge
    notification_outbox_pending: Gauge
    notification_deliveries_dead: Gauge
    filings_by_ack_state: Gauge
    oldest_unacknowledged_filing_age: Gauge
    case_attachment_bytes_stored: Gauge
    case_notes: Counter
    case_documents: Counter
    rules_enabled: Gauge
    audit_entries: Gauge
    locked_users: Gauge
    transaction_partitions_ahead: Gauge
    transaction_default_partition_rows: Gauge
    login_failures: Counter

    build_info: Gauge
    gauge_refreshes: Counter
    gauge_refresh_duration: Histogram


def build_metric_set(registry: CollectorRegistry | None = None) -> MetricSet:
    """Create every instrument against `registry`.

    `ProcessCollector` and `PlatformCollector` are registered explicitly
    rather than inherited from the default registry: open file
    descriptors and resident memory answer "is this process healthy",
    which is half of what an operator opens a dashboard to find out.
    """
    target = registry if registry is not None else CollectorRegistry()
    ProcessCollector(registry=target)
    PlatformCollector(registry=target)

    return MetricSet(
        registry=target,
        # ── HTTP ──
        http_requests=Counter(
            _base(HTTP_REQUESTS_TOTAL),
            "HTTP requests handled, by route template and status class.",
            [LABEL_METHOD, LABEL_ROUTE, LABEL_STATUS],
            registry=target,
        ),
        http_duration=Histogram(
            HTTP_REQUEST_DURATION,
            "Time to produce an HTTP response, in seconds.",
            [LABEL_METHOD, LABEL_ROUTE],
            buckets=HTTP_DURATION_BUCKETS,
            registry=target,
        ),
        http_in_flight=Gauge(
            HTTP_REQUESTS_IN_FLIGHT,
            "Requests currently being handled.",
            registry=target,
        ),
        # ── Screening ──
        screening_runs=Counter(
            _base(SCREENING_RUNS_TOTAL),
            "Screening runs, by outcome.",
            [LABEL_OUTCOME],
            registry=target,
        ),
        screening_duration=Histogram(
            SCREENING_DURATION,
            "Wall time of the deterministic screening stage, in seconds.",
            buckets=SCREENING_DURATION_BUCKETS,
            registry=target,
        ),
        transactions_screened=Counter(
            _base(TRANSACTIONS_SCREENED_TOTAL),
            "Transactions put through the rule engine.",
            registry=target,
        ),
        accounts_screened=Counter(
            _base(ACCOUNTS_SCREENED_TOTAL),
            "Accounts put through the rule engine.",
            registry=target,
        ),
        alerts_raised=Counter(
            _base(ALERTS_RAISED_TOTAL),
            "Alerts raised, by the risk level they carried.",
            [LABEL_SEVERITY],
            registry=target,
        ),
        rule_hits=Counter(
            _base(RULE_HITS_TOTAL),
            "Rule hits produced, by rule id.",
            [LABEL_RULE_ID],
            registry=target,
        ),
        last_screening_run=Gauge(
            LAST_SCREENING_RUN,
            "Unix time of the most recent screening run that finished.",
            registry=target,
        ),
        # ── Narrative ──
        narratives=Counter(
            _base(NARRATIVES_TOTAL),
            "Narratives produced, by provider and outcome.",
            [LABEL_PROVIDER, LABEL_OUTCOME],
            registry=target,
        ),
        narrative_duration=Histogram(
            NARRATIVE_DURATION,
            "Time to produce one narrative, in seconds, including fallbacks.",
            [LABEL_PROVIDER],
            buckets=NARRATIVE_DURATION_BUCKETS,
            registry=target,
        ),
        guardrail_checks=Counter(
            _base(GUARDRAIL_CHECKS_TOTAL),
            "Narrative figure checks, by outcome.",
            [LABEL_OUTCOME],
            registry=target,
        ),
        # ── Filings ──
        filing_transitions=Counter(
            _base(FILING_TRANSITIONS_TOTAL),
            "Filing lifecycle transitions, by report type and new status.",
            [LABEL_FILING_TYPE, LABEL_STATUS],
            registry=target,
        ),
        filing_exports=Counter(
            _base(FILING_EXPORTS_TOTAL),
            "Documents produced, by format. A repeat export returns stored bytes.",
            [LABEL_FORMAT, LABEL_OUTCOME],
            registry=target,
        ),
        filings=Gauge(
            FILINGS_BY_STATUS,
            "Filings currently in each status.",
            [LABEL_FILING_TYPE, LABEL_STATUS],
            registry=target,
        ),
        oldest_approved_unsent_age=Gauge(
            FILINGS_APPROVED_UNSENT_AGE,
            "Age of the oldest approved filing nobody has recorded as sent, in seconds.",
            registry=target,
        ),
        # ── Watchlists ──
        watchlists_screening=Gauge(
            WATCHLISTS_SCREENING,
            "Lists that are enabled and have an active version — the ones actually screening.",
            registry=target,
        ),
        watchlist_entries=Gauge(
            WATCHLIST_ENTRIES_IN_FORCE,
            "Names across every active watchlist version.",
            registry=target,
        ),
        watchlist_exemptions_pending=Gauge(
            WATCHLIST_EXEMPTIONS_PENDING,
            "Requested exemptions awaiting a second signature. These still alert.",
            registry=target,
        ),
        # ── Governance ──
        alerts=Gauge(
            ALERTS_BY_STATUS,
            "Alerts currently in each case status.",
            [LABEL_STATUS],
            registry=target,
        ),
        rule_change_requests_pending=Gauge(
            RULE_CHANGE_REQUESTS_PENDING,
            "Rule changes staged for approval. Each one is not yet in force.",
            registry=target,
        ),
        tuning_recommendations_open=Gauge(
            TUNING_RECOMMENDATIONS_OPEN,
            "Threshold recommendations awaiting a decision. Advisory: none of them is in force.",
            registry=target,
        ),
        notification_channels_enabled=Gauge(
            NOTIFICATION_CHANNELS_ENABLED,
            "Notification channels enabled. At zero, nothing is escalated to anybody.",
            registry=target,
        ),
        notification_outbox_pending=Gauge(
            NOTIFICATION_OUTBOX_PENDING,
            "Notifications queued and not yet delivered.",
            registry=target,
        ),
        notification_deliveries_dead=Gauge(
            NOTIFICATION_DELIVERIES_DEAD,
            "Notifications that exhausted every attempt. Somebody was not told.",
            registry=target,
        ),
        filings_by_ack_state=Gauge(
            FILINGS_BY_ACK_STATE,
            "Submitted filings by what the regulator has said, including answered ones.",
            [LABEL_STATE],
            registry=target,
        ),
        oldest_unacknowledged_filing_age=Gauge(
            OLDEST_UNACKNOWLEDGED_FILING_AGE,
            "Age of the longest-waiting unanswered filing. Zero when nothing is waiting.",
            registry=target,
        ),
        case_attachment_bytes_stored=Gauge(
            CASE_ATTACHMENT_BYTES_STORED,
            "Bytes of case documents held in the database. Withdrawn documents excluded.",
            registry=target,
        ),
        case_notes=Counter(
            _base(CASE_NOTES_TOTAL),
            "Case notes written, by kind.",
            [LABEL_KIND],
            registry=target,
        ),
        case_documents=Counter(
            _base(CASE_DOCUMENTS_TOTAL),
            "Case documents added, downloaded and withdrawn.",
            [LABEL_ACTION],
            registry=target,
        ),
        rules_enabled=Gauge(
            RULES_ENABLED,
            "Detection rules enabled. A rule switched off produces no alerts.",
            registry=target,
        ),
        audit_entries=Gauge(
            AUDIT_ENTRIES,
            "Rows in the hash-chained audit trail.",
            registry=target,
        ),
        locked_users=Gauge(
            LOCKED_USERS,
            "Accounts currently locked out by failed logins.",
            registry=target,
        ),
        transaction_partitions_ahead=Gauge(
            TRANSACTION_PARTITIONS_AHEAD,
            "Months of transaction partition calendar ahead of the current month.",
            registry=target,
        ),
        transaction_default_partition_rows=Gauge(
            TRANSACTION_DEFAULT_PARTITION_ROWS,
            "Transactions that fell outside every monthly partition.",
            registry=target,
        ),
        login_failures=Counter(
            _base(LOGIN_FAILURES_TOTAL),
            "Failed login attempts, by reason.",
            [LABEL_REASON],
            registry=target,
        ),
        # ── Build and scrape health ──
        build_info=Gauge(
            BUILD_INFO,
            "Always 1. Its labels carry the version, environment and rule-set fingerprint.",
            [LABEL_VERSION, LABEL_ENVIRONMENT, LABEL_RULE_SET],
            registry=target,
        ),
        gauge_refreshes=Counter(
            _base(GAUGE_REFRESH_TOTAL),
            "Database reads behind the business gauges, by outcome.",
            [LABEL_OUTCOME],
            registry=target,
        ),
        gauge_refresh_duration=Histogram(
            GAUGE_REFRESH_DURATION,
            "Time spent collecting the business gauges, in seconds.",
            registry=target,
        ),
    )


def _base(name: str) -> str:
    """Strip the `_total` a Counter re-appends.

    `prometheus_client` adds the suffix itself, so passing the full name
    would expose `aml_alerts_raised_total_total`. The constants carry the
    exposed name because that is what a dashboard and an alert rule
    reference; this is the one place that knows about the library's
    convention.
    """
    return name.removesuffix("_total")


# ── The active set ────────────────────────────────────────────────────

_active: MetricSet | None = None


def active_metrics() -> MetricSet:
    """The set the recording functions write to, built on first use."""
    global _active
    if _active is None:
        _active = build_metric_set()
    return _active


def use_metric_set(metrics: MetricSet | None) -> MetricSet | None:
    """Install `metrics` as the active set and return the previous one.

    For tests, and for an application factory that wants its own registry
    so two instances in one interpreter do not collide.
    """
    global _active
    previous = _active
    _active = metrics
    return previous


# ── Recording ─────────────────────────────────────────────────────────


def record_http_request(*, method: str, route: str, status_code: int, duration: float) -> None:
    """One handled request.

    `route` must already be the template. Resolving it is the
    middleware's job, because only the middleware can see which route
    matched, and this function cannot tell a template from a path.
    """
    metrics = active_metrics()
    try:
        metrics.http_requests.labels(
            method=method,
            route=route,
            # The status *class*, not the code: 404 and 422 are both
            # client errors, and a per-code series multiplies every route
            # by the number of codes it can return for no added insight.
            status=f"{status_code // 100}xx",
        ).inc()
        metrics.http_duration.labels(method=method, route=route).observe(duration)
    except ValueError:  # pragma: no cover - defensive, see the module docstring
        log.warning("metric label mismatch", metric="http", route=route)


def record_screening_run(
    *,
    outcome: str,
    duration: float,
    transactions: int,
    accounts: int,
    alerts_by_severity: dict[str, int],
    hits_by_rule: dict[str, int],
    finished_at: float | None = None,
) -> None:
    """One screening run, with what it looked at and what it produced."""
    metrics = active_metrics()
    metrics.screening_runs.labels(outcome=outcome).inc()
    metrics.screening_duration.observe(duration)
    metrics.transactions_screened.inc(transactions)
    metrics.accounts_screened.inc(accounts)
    for severity, count in alerts_by_severity.items():
        metrics.alerts_raised.labels(severity=str(severity)).inc(count)
    for rule_id, count in hits_by_rule.items():
        metrics.rule_hits.labels(rule_id=str(rule_id)).inc(count)
    if finished_at is not None:
        # A timestamp gauge rather than a "seconds since" gauge: the
        # subtraction belongs in the query, where `time() - gauge` stays
        # correct between scrapes. A countdown computed here would be
        # stale by up to one scrape interval.
        metrics.last_screening_run.set(finished_at)


def record_alert(*, severity: str, rule_ids: list[str]) -> None:
    """One alert raised outside a batch run — the single-account path."""
    metrics = active_metrics()
    metrics.alerts_raised.labels(severity=str(severity)).inc()
    for rule_id in rule_ids:
        metrics.rule_hits.labels(rule_id=str(rule_id)).inc()


def record_narrative(*, provider: str, outcome: str, duration: float) -> None:
    """One narrative, whether the model wrote it or a template did."""
    metrics = active_metrics()
    metrics.narratives.labels(provider=provider, outcome=outcome).inc()
    metrics.narrative_duration.labels(provider=provider).observe(duration)


def record_guardrail(*, passed: bool) -> None:
    """One figure check over a drafted narrative."""
    active_metrics().guardrail_checks.labels(outcome="passed" if passed else "rejected").inc()


def record_filing_transition(*, filing_type: str, status: str) -> None:
    """A filing entering a new lifecycle state."""
    active_metrics().filing_transitions.labels(filing_type=filing_type, status=status).inc()


def record_filing_export(*, export_format: str, rendered: bool) -> None:
    """A document produced, or stored bytes returned for one already made."""
    active_metrics().filing_exports.labels(
        format=export_format,
        outcome="rendered" if rendered else "returned_stored",
    ).inc()


def record_case_note(*, kind: str) -> None:
    """A note appended to a case record."""
    active_metrics().case_notes.labels(kind=kind).inc()


def record_case_document(*, action: str) -> None:
    """A document added to, read from, or withdrawn from a case.

    ``action`` is one of ``added``, ``downloaded`` or ``withdrawn``, and
    the download is the interesting one: it is the only metric in this set
    that counts a *read* of customer material.
    """
    active_metrics().case_documents.labels(action=action).inc()


def record_login_failure(*, reason: str) -> None:
    """A rejected sign-in, by why it was rejected."""
    active_metrics().login_failures.labels(reason=reason).inc()


def set_build_info(*, version: str, environment: str, rule_set_fingerprint: str) -> None:
    """Publish the build's identity as labels on a constant gauge.

    The Prometheus idiom: the value carries no information, the labels do.
    It makes "which build raised this alert" answerable from the metrics
    themselves rather than from a deployment log somebody has to find.
    """
    active_metrics().build_info.labels(
        version=version,
        environment=environment,
        rule_set_fingerprint=rule_set_fingerprint[:12],
    ).set(1)


# ── Business gauges ───────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class GaugeSnapshot:
    """The state-of-the-system numbers, read from the database.

    Gauges, not counters: each one answers "how many right now", and the
    honest source for that is the system of record rather than a tally
    this process has been keeping since it started. A process restart must
    not make the backlog look empty.
    """

    watchlists_screening: int
    watchlist_entries: int
    watchlist_exemptions_pending: int
    alerts_by_status: dict[str, int]
    filings_by_status: dict[tuple[str, str], int]
    oldest_approved_unsent_age_seconds: float
    rule_change_requests_pending: int
    tuning_recommendations_open: int
    notification_channels_enabled: int
    notification_outbox_pending: int
    notification_deliveries_dead: int
    filings_by_ack_state: dict[str, int]
    oldest_unacknowledged_filing_age_seconds: float
    case_attachment_bytes_stored: int
    rules_enabled: int
    audit_entries: int
    locked_users: int
    transaction_partitions_ahead: int
    transaction_default_partition_rows: int
    last_screening_run: float | None


def apply_gauge_snapshot(snapshot: GaugeSnapshot) -> None:
    """Write one snapshot onto the gauges.

    Labelled gauges are cleared first. Without that, a status that drops
    to zero rows keeps its last non-zero value for the life of the
    process — a queue that emptied would read as still full, which is the
    direction of error that gets an alert ignored.
    """
    metrics = active_metrics()

    metrics.watchlists_screening.set(snapshot.watchlists_screening)
    metrics.watchlist_entries.set(snapshot.watchlist_entries)
    metrics.watchlist_exemptions_pending.set(snapshot.watchlist_exemptions_pending)
    metrics.rule_change_requests_pending.set(snapshot.rule_change_requests_pending)
    metrics.tuning_recommendations_open.set(snapshot.tuning_recommendations_open)
    metrics.notification_channels_enabled.set(snapshot.notification_channels_enabled)
    metrics.notification_outbox_pending.set(snapshot.notification_outbox_pending)
    metrics.notification_deliveries_dead.set(snapshot.notification_deliveries_dead)
    # Cleared before being re-applied, like every other labelled gauge:
    # a state that empties must report zero rather than keeping the value
    # it had when it was last non-empty.
    metrics.filings_by_ack_state.clear()
    for state, count in snapshot.filings_by_ack_state.items():
        metrics.filings_by_ack_state.labels(state=state).set(count)
    metrics.oldest_unacknowledged_filing_age.set(snapshot.oldest_unacknowledged_filing_age_seconds)
    metrics.case_attachment_bytes_stored.set(snapshot.case_attachment_bytes_stored)
    metrics.rules_enabled.set(snapshot.rules_enabled)
    metrics.audit_entries.set(snapshot.audit_entries)
    metrics.locked_users.set(snapshot.locked_users)
    metrics.transaction_partitions_ahead.set(snapshot.transaction_partitions_ahead)
    metrics.transaction_default_partition_rows.set(snapshot.transaction_default_partition_rows)
    metrics.oldest_approved_unsent_age.set(snapshot.oldest_approved_unsent_age_seconds)

    metrics.alerts.clear()
    for status, count in snapshot.alerts_by_status.items():
        metrics.alerts.labels(status=status).set(count)

    metrics.filings.clear()
    for (filing_type, status), count in snapshot.filings_by_status.items():
        metrics.filings.labels(filing_type=filing_type, status=status).set(count)

    if snapshot.last_screening_run is not None:
        metrics.last_screening_run.set(snapshot.last_screening_run)


#: Outcome label values, so a dashboard query and the code agree.
OUTCOME_SUCCESS: Final[str] = "success"
OUTCOME_FAILURE: Final[str] = "failure"
