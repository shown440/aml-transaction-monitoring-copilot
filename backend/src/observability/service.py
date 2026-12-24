"""Collecting the scrape payload.

The counters and histograms are maintained as things happen, so a scrape
only has to read them. The gauges are different: each answers "how many
right now", and the honest source for that is the database. This service
is the part that reads it, and the three rules it follows are all about
not letting the monitoring become the problem.

**A scrape never blocks on a slow database.** The gauge read is wrapped
in a timeout. On expiry the previous values are served and the failure is
counted, because a scrape that hangs takes the alerting down with it —
exactly when something is already wrong.

**A scrape does not hammer the system of record.** The snapshot is cached
for `metrics_gauge_ttl_seconds`. Prometheus scrapes every 15 seconds and
a dashboard may add scrapers of its own; without a TTL each one would run
the same aggregates against the database the application is serving from.

**A failed collection is visible, not silent.** `aml_gauge_refresh_total`
carries the outcome, so stale gauges can be seen in the same dashboard
rather than mistaken for a quiet system.
"""

from __future__ import annotations

import asyncio
import time

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker

from src.common.logging import get_logger
from src.config import Settings
from src.observability.constants import CONTENT_TYPE_LATEST
from src.observability.metrics import (
    OUTCOME_FAILURE,
    OUTCOME_SUCCESS,
    GaugeSnapshot,
    active_metrics,
    apply_gauge_snapshot,
)
from src.observability.repository import ObservabilityRepository

__all__ = ["MetricsService"]

log = get_logger(__name__)


class MetricsService:
    """Produces the exposition payload for `/metrics`."""

    def __init__(
        self,
        session_factory: async_sessionmaker[object],
        settings: Settings,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._last_refresh = 0.0
        self._lock = asyncio.Lock()

    @property
    def content_type(self) -> str:
        return CONTENT_TYPE_LATEST

    async def render(self) -> bytes:
        """The current payload, refreshing the gauges if they are stale."""
        await self.refresh_gauges()
        # Imported here rather than at module scope so the only place that
        # depends on the exposition format's writer is the one that emits
        # it; the rest of the package works in metric objects.
        from prometheus_client import generate_latest

        return generate_latest(active_metrics().registry)

    async def refresh_gauges(self, *, force: bool = False) -> bool:
        """Re-read the business gauges when the cached snapshot has aged.

        Returns whether a read actually happened, which is what the tests
        assert on — "did the TTL hold" is otherwise invisible.
        """
        ttl = self._settings.metrics_gauge_ttl_seconds
        now = time.monotonic()
        if not force and now - self._last_refresh < ttl:
            return False

        # One in-flight refresh at a time. Two scrapers arriving together
        # would otherwise both find the cache stale and both query.
        async with self._lock:
            if not force and time.monotonic() - self._last_refresh < ttl:
                return False

            began = time.perf_counter()
            metrics = active_metrics()
            try:
                async with asyncio.timeout(self._settings.metrics_collect_timeout_seconds):
                    async with self._session_factory() as session:
                        counts = await ObservabilityRepository(session).counts()
            except (TimeoutError, SQLAlchemyError) as exc:
                # Keep the previous values and say so. Zeroing them would
                # read as "nothing is pending", which is the one wrong
                # answer an operator would act on.
                metrics.gauge_refreshes.labels(outcome=OUTCOME_FAILURE).inc()
                log.error("metrics gauge refresh failed", error=str(exc)[:200])
                self._last_refresh = time.monotonic()
                return False

            apply_gauge_snapshot(
                GaugeSnapshot(
                    watchlists_screening=counts.watchlists_screening,
                    watchlist_entries=counts.watchlist_entries,
                    watchlist_exemptions_pending=counts.watchlist_exemptions_pending,
                    alerts_by_status=counts.alerts_by_status,
                    filings_by_status=counts.filings_by_status,
                    oldest_approved_unsent_age_seconds=counts.oldest_approved_unsent_age_seconds,
                    rule_change_requests_pending=counts.rule_change_requests_pending,
                    tuning_recommendations_open=counts.tuning_recommendations_open,
                    notification_channels_enabled=counts.notification_channels_enabled,
                    notification_outbox_pending=counts.notification_outbox_pending,
                    notification_deliveries_dead=counts.notification_deliveries_dead,
                    filings_by_ack_state=counts.filings_by_ack_state,
                    oldest_unacknowledged_filing_age_seconds=(
                        counts.oldest_unacknowledged_filing_age_seconds
                    ),
                    case_attachment_bytes_stored=counts.case_attachment_bytes_stored,
                    rules_enabled=counts.rules_enabled,
                    audit_entries=counts.audit_entries,
                    locked_users=counts.locked_users,
                    transaction_partitions_ahead=counts.transaction_partitions_ahead,
                    transaction_default_partition_rows=(counts.transaction_default_partition_rows),
                    last_screening_run=counts.last_screening_run,
                )
            )
            metrics.gauge_refreshes.labels(outcome=OUTCOME_SUCCESS).inc()
            metrics.gauge_refresh_duration.observe(time.perf_counter() - began)
            self._last_refresh = time.monotonic()
            return True
