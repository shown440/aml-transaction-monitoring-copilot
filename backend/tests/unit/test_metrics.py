"""Tests for the metric instruments and the recording functions.

These assert on the *exposed* names and labels rather than on attribute
access, because a metric name is an interface: a dashboard panel and an
alert rule reference it by string, and a rename that type-checks cleanly
can still silence an alert nobody notices is gone. So each test reads the
generated exposition text, which is exactly what Prometheus reads.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from prometheus_client import CollectorRegistry, generate_latest

from src.observability import constants as names
from src.observability.metrics import (
    GaugeSnapshot,
    apply_gauge_snapshot,
    build_metric_set,
    record_filing_export,
    record_guardrail,
    record_http_request,
    record_login_failure,
    record_narrative,
    record_screening_run,
    set_build_info,
    use_metric_set,
)


@pytest.fixture
def metrics() -> Iterator[CollectorRegistry]:
    """A set of instruments nobody else has touched.

    The recording functions write to the module's active set, so each
    test installs its own and restores the previous one — otherwise one
    test's counter is the next test's starting value, and the suite
    passes or fails by ordering.
    """
    registry = CollectorRegistry()
    previous = use_metric_set(build_metric_set(registry))
    yield registry
    use_metric_set(previous)


def exposed(registry: CollectorRegistry) -> str:
    return generate_latest(registry).decode()


class TestNaming:
    """The exposed names are the ones the dashboards reference."""

    def test_a_counter_is_not_double_suffixed(self, metrics: CollectorRegistry) -> None:
        # prometheus_client appends `_total` itself. Passing the constant
        # verbatim would expose `aml_alerts_raised_total_total`, which is
        # the kind of break that only shows up as an empty panel.
        record_screening_run(
            outcome="rules_only",
            duration=0.5,
            transactions=10,
            accounts=3,
            alerts_by_severity={"high": 1},
            hits_by_rule={"R001": 1},
        )
        text = exposed(metrics)
        assert f"{names.ALERTS_RAISED_TOTAL}{{severity=" in text
        assert "_total_total" not in text

    def test_every_documented_name_is_actually_exposed(self, metrics: CollectorRegistry) -> None:
        # The gauges need a value before they appear with labels, so the
        # labelled ones are exercised through a snapshot first.
        record_http_request(method="GET", route="/api/v1/alerts", status_code=200, duration=0.01)
        record_narrative(provider="ollama", outcome="generated", duration=1.5)
        record_guardrail(passed=True)
        record_filing_export(export_format="xml", rendered=True)
        record_login_failure(reason="bad_password")
        set_build_info(version="1.0.0", environment="test", rule_set_fingerprint="abc123def456")
        apply_gauge_snapshot(_snapshot())

        text = exposed(metrics)
        for name in (
            names.HTTP_REQUESTS_TOTAL,
            names.HTTP_REQUEST_DURATION,
            names.HTTP_REQUESTS_IN_FLIGHT,
            names.SCREENING_RUNS_TOTAL,
            names.NARRATIVES_TOTAL,
            names.GUARDRAIL_CHECKS_TOTAL,
            names.FILING_EXPORTS_TOTAL,
            names.LOGIN_FAILURES_TOTAL,
            names.BUILD_INFO,
            names.WATCHLISTS_SCREENING,
            names.WATCHLIST_ENTRIES_IN_FORCE,
            names.ALERTS_BY_STATUS,
            names.FILINGS_BY_STATUS,
            names.FILINGS_APPROVED_UNSENT_AGE,
            names.RULE_CHANGE_REQUESTS_PENDING,
            names.TUNING_RECOMMENDATIONS_OPEN,
            names.NOTIFICATION_CHANNELS_ENABLED,
            names.NOTIFICATION_OUTBOX_PENDING,
            names.NOTIFICATION_DELIVERIES_DEAD,
            names.AUDIT_ENTRIES,
            names.LOCKED_USERS,
        ):
            assert name in text, f"{name} is documented but not exposed"


class TestHttpRecording:
    def test_the_status_code_is_collapsed_to_its_class(self, metrics: CollectorRegistry) -> None:
        record_http_request(method="GET", route="/api/v1/alerts", status_code=404, duration=0.01)
        record_http_request(method="GET", route="/api/v1/alerts", status_code=422, duration=0.01)

        text = exposed(metrics)
        # Both are client errors. A series per code would multiply every
        # route by the codes it can return for no added insight.
        assert 'status="4xx"} 2.0' in text
        assert 'status="404"' not in text

    def test_the_route_label_is_whatever_the_caller_passes(
        self, metrics: CollectorRegistry
    ) -> None:
        # The template/path distinction is the middleware's to make; this
        # function cannot tell them apart, and the test says so rather
        # than implying a guarantee that is not here.
        record_http_request(
            method="GET", route="/api/v1/alerts/{alert_id}", status_code=200, duration=0.02
        )
        assert 'route="/api/v1/alerts/{alert_id}"' in exposed(metrics)


class TestScreeningRecording:
    def test_a_run_reports_what_it_screened_and_produced(self, metrics: CollectorRegistry) -> None:
        record_screening_run(
            outcome="narrated",
            duration=2.0,
            transactions=120,
            accounts=40,
            alerts_by_severity={"critical": 2, "high": 3},
            hits_by_rule={"R001": 4, "R009": 1},
            finished_at=1_800_000_000.0,
        )

        text = exposed(metrics)
        assert f"{names.TRANSACTIONS_SCREENED_TOTAL} 120.0" in text
        assert f"{names.ACCOUNTS_SCREENED_TOTAL} 40.0" in text
        assert 'severity="critical"} 2.0' in text
        assert 'rule_id="R009"} 1.0' in text
        # A timestamp, not a countdown: `time() - gauge` stays correct
        # between scrapes, where a precomputed age would be stale.
        assert f"{names.LAST_SCREENING_RUN} 1.8e+09" in text


class TestGaugeSnapshot:
    def test_a_status_that_empties_reports_zero_rather_than_its_last_value(
        self, metrics: CollectorRegistry
    ) -> None:
        apply_gauge_snapshot(_snapshot(alerts={"open": 5, "escalated": 2}))
        assert 'status="escalated"} 2.0' in exposed(metrics)

        # The escalated queue has been cleared. Without the clear in
        # `apply_gauge_snapshot` the stale 2 would persist for the life of
        # the process — a queue that emptied reading as still full is the
        # direction of error that gets an alert ignored.
        apply_gauge_snapshot(_snapshot(alerts={"open": 5}))
        text = exposed(metrics)
        assert 'status="escalated"' not in text
        assert 'status="open"} 5.0' in text

    def test_the_filing_gauge_is_labelled_by_report_and_status(
        self, metrics: CollectorRegistry
    ) -> None:
        apply_gauge_snapshot(_snapshot(filings={("ctr", "approved"): 3, ("str", "draft"): 1}))
        text = exposed(metrics)
        assert 'filing_type="ctr",status="approved"} 3.0' in text
        assert 'filing_type="str",status="draft"} 1.0' in text


class TestBuildInfo:
    def test_the_value_is_one_and_the_labels_carry_the_identity(
        self, metrics: CollectorRegistry
    ) -> None:
        set_build_info(
            version="1.0.0",
            environment="production",
            rule_set_fingerprint="0123456789abcdef0123456789abcdef",
        )
        text = exposed(metrics)
        assert 'version="1.0.0"' in text
        assert 'environment="production"' in text
        # Truncated: the full 64 hex characters in a label would be
        # carried on every scrape forever to say what 12 already say.
        assert 'rule_set_fingerprint="0123456789ab"' in text


class TestIsolation:
    def test_two_metric_sets_can_coexist(self) -> None:
        """Two applications in one interpreter must not collide.

        The integration suite builds several, and metrics registered
        against a shared global registry fail the second construction with
        "Duplicated timeseries" — a failure that says nothing about what
        the test was doing.
        """
        first = build_metric_set(CollectorRegistry())
        second = build_metric_set(CollectorRegistry())
        assert first.registry is not second.registry

        previous = use_metric_set(first)
        try:
            record_guardrail(passed=False)
            assert 'outcome="rejected"} 1.0' in generate_latest(first.registry).decode()
            # The second set never saw it.
            assert 'outcome="rejected"} 1.0' not in generate_latest(second.registry).decode()
        finally:
            use_metric_set(previous)


def _snapshot(
    *,
    alerts: dict[str, int] | None = None,
    filings: dict[tuple[str, str], int] | None = None,
) -> GaugeSnapshot:
    return GaugeSnapshot(
        watchlists_screening=1,
        watchlist_entries=10,
        watchlist_exemptions_pending=0,
        alerts_by_status=alerts if alerts is not None else {"open": 1},
        filings_by_status=filings if filings is not None else {("str", "draft"): 1},
        oldest_approved_unsent_age_seconds=0.0,
        rule_change_requests_pending=0,
        tuning_recommendations_open=0,
        notification_channels_enabled=0,
        notification_outbox_pending=0,
        notification_deliveries_dead=0,
        filings_by_ack_state={"awaiting": 0},
        oldest_unacknowledged_filing_age_seconds=0.0,
        case_attachment_bytes_stored=0,
        rules_enabled=9,
        audit_entries=42,
        locked_users=0,
        transaction_partitions_ahead=18,
        transaction_default_partition_rows=0,
        last_screening_run=None,
    )
