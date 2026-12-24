"""Metric names, labels and buckets, in one place.

Every name is defined here rather than at its call site, because a metric
name is an interface: a dashboard panel, an alert rule and a recording
rule all reference it by string, and a rename that compiles cleanly can
still silence an alert nobody notices is gone.

Naming follows the Prometheus conventions the ecosystem's tooling
assumes — ``<namespace>_<subject>_<unit>``, seconds rather than
milliseconds, ``_total`` on counters — so Grafana's unit inference and
``rate()`` behave as a reader expects.

Why so few labels
-----------------
Every distinct label combination is a separate time series held in
memory, in the scrape payload and in Prometheus' index. So the labels
here are closed vocabularies with a known, small size: nine rule ids,
four risk levels, five filing statuses. A customer id, an account number
or a raw URL path would be unbounded, and an unbounded label is how a
metrics endpoint becomes the outage it was installed to prevent.
"""

from __future__ import annotations

from typing import Final

#: Prefix for every metric this application defines.
NAMESPACE: Final[str] = "aml"

# ── HTTP ──────────────────────────────────────────────────────────────
HTTP_REQUESTS_TOTAL: Final[str] = "aml_http_requests_total"
HTTP_REQUEST_DURATION: Final[str] = "aml_http_request_duration_seconds"
HTTP_REQUESTS_IN_FLIGHT: Final[str] = "aml_http_requests_in_flight"

# ── Screening ─────────────────────────────────────────────────────────
SCREENING_RUNS_TOTAL: Final[str] = "aml_screening_runs_total"
SCREENING_DURATION: Final[str] = "aml_screening_duration_seconds"
TRANSACTIONS_SCREENED_TOTAL: Final[str] = "aml_transactions_screened_total"
ACCOUNTS_SCREENED_TOTAL: Final[str] = "aml_accounts_screened_total"
ALERTS_RAISED_TOTAL: Final[str] = "aml_alerts_raised_total"
RULE_HITS_TOTAL: Final[str] = "aml_rule_hits_total"
LAST_SCREENING_RUN: Final[str] = "aml_last_screening_run_timestamp_seconds"

# ── Narrative and the model ───────────────────────────────────────────
NARRATIVES_TOTAL: Final[str] = "aml_narratives_total"
NARRATIVE_DURATION: Final[str] = "aml_narrative_duration_seconds"
GUARDRAIL_CHECKS_TOTAL: Final[str] = "aml_guardrail_checks_total"

# ── Filings ───────────────────────────────────────────────────────────
FILING_TRANSITIONS_TOTAL: Final[str] = "aml_filing_transitions_total"
FILING_EXPORTS_TOTAL: Final[str] = "aml_filing_exports_total"
FILINGS_BY_STATUS: Final[str] = "aml_filings"
FILINGS_APPROVED_UNSENT_AGE: Final[str] = "aml_oldest_approved_unsent_filing_age_seconds"

# ── Watchlists ────────────────────────────────────────────────────────
WATCHLISTS_SCREENING: Final[str] = "aml_watchlists_screening"
WATCHLIST_ENTRIES_IN_FORCE: Final[str] = "aml_watchlist_entries_in_force"
WATCHLIST_EXEMPTIONS_PENDING: Final[str] = "aml_watchlist_exemptions_pending"

# ── Governance ────────────────────────────────────────────────────────
ALERTS_BY_STATUS: Final[str] = "aml_alerts"
RULE_CHANGE_REQUESTS_PENDING: Final[str] = "aml_rule_change_requests_pending"
TUNING_RECOMMENDATIONS_OPEN: Final[str] = "aml_tuning_recommendations_open"
#: Delivery. The first of these answers the same shape of question as
#: ``aml_watchlists_screening``: a system with no enabled channel
#: escalates nothing, and nothing about that writes an error line.
NOTIFICATION_CHANNELS_ENABLED: Final[str] = "aml_notification_channels_enabled"
NOTIFICATION_OUTBOX_PENDING: Final[str] = "aml_notification_outbox_pending"
NOTIFICATION_DELIVERIES_DEAD: Final[str] = "aml_notification_deliveries_dead"
#: Case file. The bytes gauge is the one operational consequence of
#: keeping documents in PostgreSQL rather than an object store: it is
#: what grows the backup, and it is the number an operator needs before
#: it becomes a disk alert. The two counters answer the question an
#: examiner asks instead — how much is being written, and how often a
#: customer's document is read back out.
#: Regulator correspondence. A breakdown across **all four** states, not
#: only the open ones: "how many has the regulator refused?" is a question
#: an alert rule asks, and a series that exists only while a filing is
#: unanswered cannot answer it. Named for what it carries — an earlier
#: name said "awaiting" and then published a series labelled
#: ``state="acknowledged"``, which is a contradiction on the dashboard.
FILINGS_BY_ACK_STATE: Final[str] = "aml_filings_by_acknowledgement_state"
OLDEST_UNACKNOWLEDGED_FILING_AGE: Final[str] = "aml_oldest_unacknowledged_filing_age_seconds"
CASE_ATTACHMENT_BYTES_STORED: Final[str] = "aml_case_attachment_bytes_stored"
CASE_NOTES_TOTAL: Final[str] = "aml_case_notes_total"
CASE_DOCUMENTS_TOTAL: Final[str] = "aml_case_documents_total"
RULES_ENABLED: Final[str] = "aml_rules_enabled"
#: Months of transaction partition calendar still ahead of today. A
#: calendar that runs out does not fail loudly: inserts start landing in
#: the default partition, where they are invisible to partition pruning.
TRANSACTION_PARTITIONS_AHEAD: Final[str] = "aml_transaction_partition_months_ahead"
#: Rows that missed the calendar. Any non-zero value is a finding.
TRANSACTION_DEFAULT_PARTITION_ROWS: Final[str] = "aml_transaction_default_partition_rows"
AUDIT_ENTRIES: Final[str] = "aml_audit_entries"
LOCKED_USERS: Final[str] = "aml_locked_users"
LOGIN_FAILURES_TOTAL: Final[str] = "aml_login_failures_total"

# ── Build and scrape health ───────────────────────────────────────────
BUILD_INFO: Final[str] = "aml_build_info"
GAUGE_REFRESH_TOTAL: Final[str] = "aml_gauge_refresh_total"
GAUGE_REFRESH_DURATION: Final[str] = "aml_gauge_refresh_duration_seconds"

# ── Label names ───────────────────────────────────────────────────────
LABEL_METHOD: Final[str] = "method"
#: The *route template* (``/api/v1/alerts/{alert_id}``), never the
#: resolved path: one series per route instead of one per alert.
LABEL_ROUTE: Final[str] = "route"
LABEL_STATUS: Final[str] = "status"
LABEL_OUTCOME: Final[str] = "outcome"
LABEL_RULE_ID: Final[str] = "rule_id"
LABEL_SEVERITY: Final[str] = "severity"
LABEL_PROVIDER: Final[str] = "provider"
LABEL_FORMAT: Final[str] = "format"
LABEL_FILING_TYPE: Final[str] = "filing_type"
LABEL_REASON: Final[str] = "reason"
LABEL_VERSION: Final[str] = "version"
LABEL_ENVIRONMENT: Final[str] = "environment"
LABEL_RULE_SET: Final[str] = "rule_set_fingerprint"
#: Closed vocabularies: the note kinds and the three things that can
#: happen to a document. Both come from Python enums, never from input.
LABEL_KIND: Final[str] = "kind"
LABEL_ACTION: Final[str] = "action"
#: The regulator's position on a filing. A closed vocabulary from an enum.
LABEL_STATE: Final[str] = "state"

#: Stands in for a request that matched no route, so a scanner probing
#: random paths produces one series rather than thousands.
UNMATCHED_ROUTE: Final[str] = "<unmatched>"

# ── Buckets ───────────────────────────────────────────────────────────
#: API latency, in seconds. The lower edges are tight because this API's
#: reads are tens of milliseconds, and a default bucket set starting at
#: 0.005 and jumping to 0.01 says nothing useful about them.
HTTP_DURATION_BUCKETS: Final[tuple[float, ...]] = (
    0.005,
    0.01,
    0.025,
    0.05,
    0.1,
    0.25,
    0.5,
    1.0,
    2.5,
    5.0,
    10.0,
)

#: A screening run is a batch: seconds to minutes, not milliseconds.
SCREENING_DURATION_BUCKETS: Final[tuple[float, ...]] = (
    0.1,
    0.5,
    1.0,
    5.0,
    15.0,
    30.0,
    60.0,
    300.0,
    900.0,
)

#: A local model on CPU answers in tens of seconds; the cloud providers in
#: low single digits. The range has to cover both or the histogram is all
#: in the last bucket for one of them.
NARRATIVE_DURATION_BUCKETS: Final[tuple[float, ...]] = (
    0.05,
    0.25,
    1.0,
    2.5,
    5.0,
    10.0,
    20.0,
    40.0,
    80.0,
    160.0,
)

#: How long a gauge snapshot is reused before another scrape re-reads the
#: database. Prometheus scrapes every 15s by default and a dashboard may
#: add more scrapers; without this, each one would run the same handful
#: of aggregate queries against the system of record.
DEFAULT_GAUGE_TTL_SECONDS: Final[int] = 15

#: Scrape payload content type, as the exposition format specifies it.
CONTENT_TYPE_LATEST: Final[str] = "text/plain; version=0.0.4; charset=utf-8"
