"""Background worker: narrative generation off the request path.

Why a queue at all
------------------
A local 8B model on CPU takes tens of seconds per narrative. Doing that
inline means an analyst's HTTP request hangs, a gateway times out at 30
seconds, and a batch screening run holds a connection for minutes.

The rule engine does **not** go on the queue. It runs in milliseconds and
it is the part that must not be delayed: an alert has to exist before
anything else can happen to it. Only the slow, optional, best-effort step
is deferred — which is the same separation the whole architecture rests
on, expressed in infrastructure.

Why arq rather than Celery
--------------------------
arq is asyncio-native, so it shares this codebase's async session and
HTTP client directly. Celery's worker is synchronous; bridging it to an
async SQLAlchemy engine and an async provider means either a thread pool
or an event loop per task, and both are avoidable complexity here. Celery
is the better answer at a scale with routing, chords and multiple
queues — which this is not.
"""

from __future__ import annotations

from typing import Any

from arq import cron
from arq.connections import RedisSettings

from src.alerts.models import NarrativeRecord
from src.alerts.narrative import NarrativeService
from src.alerts.repository import AlertRepository
from src.audit.checkpoint_service import AuditCheckpointService
from src.audit.constants import AuditAction
from src.audit.service import AuditService
from src.common.cache import NarrativeCache, build_redis
from src.common.clock import utc_now
from src.common.logging import configure_logging, get_logger
from src.config import Settings, get_settings
from src.database import build_engine, build_session_factory
from src.filing.acknowledgement import AcknowledgementService
from src.llm import build_http_client, build_provider
from src.notifications.dispatcher import NotificationDispatcher
from src.notifications.emitter import NotificationEmitter
from src.screening.partitions import PartitionMaintenance

log = get_logger(__name__)


async def generate_narrative(ctx: dict[str, Any], alert_id: str, *, force: bool = False) -> dict:
    """Draft a narrative for one alert and store it.

    Returns a summary rather than raising on a model failure: the job has
    *succeeded* in producing the best available narrative, even when that
    is the deterministic template. Failing the job would make arq retry
    something that will fail identically, and would leave the alert with
    no narrative at all.
    """
    settings: Settings = ctx["settings"]
    session_factory = ctx["session_factory"]

    async with session_factory() as session:
        repository = AlertRepository(session)
        stored = await repository.get(alert_id)
        if stored is None:
            log.warning("narrative job for a missing alert", alert_id=alert_id)
            return {"alert_id": alert_id, "status": "alert_not_found"}

        # Import here rather than at module scope: the conversion helper
        # lives in the API layer, and the worker should not drag FastAPI
        # into its import graph at start-up.
        from src.alerts.router import _to_alert_dto

        narrative_service = NarrativeService(
            settings=settings,
            provider=ctx.get("llm_provider"),
            cache=NarrativeCache(ctx["redis"], settings),
        )
        narrative = await narrative_service.generate(_to_alert_dto(stored), use_cache=not force)

        session.add(
            NarrativeRecord(
                alert_id=alert_id,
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
        )
        await AuditService(session).record(
            action=AuditAction.NARRATIVE_GENERATED,
            entity_type="alert",
            entity_id=alert_id,
            payload={
                "status": narrative.status.value,
                "model": narrative.model_used,
                "source": "worker",
            },
        )
        await session.commit()

    log.info(
        "narrative generated",
        alert_id=alert_id,
        status=narrative.status.value,
        duration_ms=round(narrative.generation_ms, 1),
    )
    return {
        "alert_id": alert_id,
        "status": narrative.status.value,
        "model": narrative.model_used,
    }


async def deliver_notifications(ctx: dict[str, Any]) -> dict[str, Any]:
    """Drain the notification outbox once.

    Runs on a schedule rather than being enqueued by the producer, and
    that is the point of the outbox: the producing transaction writes a
    row and owes nothing else, so nothing on a request path can be made
    slow or fragile by a receiver that is down.

    Ten seconds between cycles is a deliberate compromise. A critical
    alert should escalate promptly, and a drain that ran every second
    would query the database eighty-six thousand times a day to find an
    empty queue on almost all of them. The claim query is a single
    indexed read against a partial index, so an idle cycle is cheap —
    but cheap is not free, and ten seconds is well inside the time it
    takes a human to react to anything.

    Returns a summary instead of raising: a failed delivery is ordinary
    operational news, already recorded on the row and on the channel,
    and an arq job that failed would retry the whole cycle on top of the
    per-delivery backoff that already governs retries.
    """
    settings: Settings = ctx["settings"]
    session_factory = ctx["session_factory"]

    async with session_factory() as session:
        dispatcher = NotificationDispatcher(session, settings, ctx["http_client"])
        report = await dispatcher.drain()

    return {
        "claimed": report.claimed,
        "delivered": report.delivered,
        "retrying": report.retrying,
        "dead": report.dead,
        "skipped": report.skipped,
    }


async def chase_acknowledgements(ctx: dict[str, Any]) -> dict[str, Any]:
    """Raise a notification for every filing past its acknowledgement deadline.

    A job rather than a request handler, because *nothing happening* is
    not an event any request can notice: a filing that was sent and never
    answered produces no traffic at all, and the only way to find it is to
    go and look.

    Once a day, not once a minute. The thing being measured is a deadline
    expressed in days, so checking more often would raise nothing new and
    would make the notification outbox the busiest table in the schema.
    The dedupe key carries the date, so a worker restarted five times in
    one morning still produces one notification per filing per day.
    """
    settings: Settings = ctx["settings"]
    session_factory = ctx["session_factory"]

    async with session_factory() as session:
        service = AcknowledgementService(
            session,
            settings,
            AuditService(session),
            NotificationEmitter(session, settings),
        )
        raised = await service.raise_overdue()
        # The emitter writes into the caller's transaction by design, so
        # the commit belongs to whoever owns the session — here, this job.
        await session.commit()

    return {"overdue": raised}


async def maintain_partitions(ctx: dict[str, Any]) -> dict[str, Any]:
    """Keep the transaction partition calendar ahead of the data.

    The job that was missing. ``0001`` pre-creates eighteen months and
    ships the helper to create more; without something calling it, the
    calendar expires eighteen months after deployment and every later
    insert lands in the default partition, where it is invisible to
    partition pruning and cannot be moved into a real partition until the
    overlap is cleared by hand.

    Once a day, and on all but one day a month it creates nothing and
    returns zero. That is the point: the work is cheap, the failure it
    prevents is a slow one, and a calendar whose expiry is a year and a
    half away is exactly the kind of thing a human rota forgets.

    ``run_at_startup`` is on. A deployment that has been down past a month
    boundary should come back with its calendar already extended rather
    than waiting for the next scheduled slot.
    """
    settings: Settings = ctx["settings"]
    session_factory = ctx["session_factory"]

    if not settings.partition_maintenance_enabled:
        log.info("partition maintenance disabled by configuration")
        return {"created": 0, "months_ahead": None, "default_partition_rows": None}

    async with session_factory() as session:
        maintenance = PartitionMaintenance(session, schema=settings.postgres_schema)
        created = await maintenance.ensure_calendar(
            as_of=utc_now(), months_ahead=settings.partition_months_ahead
        )
        # DDL in PostgreSQL is transactional, so the new partitions appear
        # only when this commits — which is what makes a half-finished run
        # safe to repeat.
        await session.commit()
        calendar = await maintenance.calendar(as_of=utc_now())

    if calendar.default_partition_rows:
        # Loud, and at ``error``: rows here mean the calendar already ran
        # short once. Creating partitions now does not move them, and the
        # correct partition cannot be attached while they overlap it.
        log.error(
            "rows are sitting in the default transaction partition",
            rows=calendar.default_partition_rows,
            first_uncovered_month=(
                None
                if calendar.first_uncovered_month is None
                else calendar.first_uncovered_month.isoformat()
            ),
        )

    return {
        "created": len(created),
        "months_ahead": calendar.months_ahead,
        "default_partition_rows": calendar.default_partition_rows,
    }


async def checkpoint_audit_chain(ctx: dict[str, Any]) -> dict[str, Any]:
    """Sign the audit chain's head, so a rewrite stops being deniable.

    The hash chain makes tampering evident; it cannot tell a chain that
    was never touched from one that was rewritten and recomputed. A
    signature over the head, made with a key that is not in the database,
    is the memory that closes the difference — see
    :mod:`src.audit.checkpoints`.

    Once a day. The interval *is* the exposure window: entries written
    between two checkpoints are not yet anchored, so a shorter interval
    is a smaller window and a larger table. Daily is the trade-off this
    deployment makes, and the status endpoint reports the current window
    rather than implying there is none.

    A deployment with no signing key is not an error. The job says so
    once per run and does nothing, because an audit trail that refused to
    run without a key would be less available in exchange for a guarantee
    nobody asked for.
    """
    settings: Settings = ctx["settings"]
    session_factory = ctx["session_factory"]

    async with session_factory() as session:
        service = AuditCheckpointService(session, settings)
        if not service.is_configured:
            log.info("audit checkpointing is not configured, skipping")
            return {"signed": False, "reason": "no signing key configured"}

        try:
            checkpoint = await service.create()
        except ValueError:
            # An empty chain. A checkpoint over nothing would be a row
            # that looks like evidence and attests to no state at all.
            log.info("audit chain is empty, nothing to checkpoint")
            return {"signed": False, "reason": "empty chain"}

        # The checkpoint and the audit entry recording it commit together.
        await session.commit()
        return {
            "signed": True,
            "head_sequence": checkpoint.head_sequence,
            "fingerprint": checkpoint.public_key_fingerprint,
        }


async def startup(ctx: dict[str, Any]) -> None:
    """Build the shared resources once per worker process."""
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)

    ctx["settings"] = settings
    # NullPool: arq forks, and a pooled connection inherited across a fork
    # is shared by two processes that each believe they own it — which
    # shows up as corrupted result sets rather than a clean error.
    ctx["engine"] = build_engine(settings, for_worker=True)
    ctx["session_factory"] = build_session_factory(ctx["engine"])
    ctx["redis"] = build_redis(settings)
    ctx["http_client"] = build_http_client(settings)
    ctx["llm_provider"] = None

    if settings.llm_enabled:
        try:
            provider = build_provider(settings, ctx["http_client"])
            if await provider.health():
                ctx["llm_provider"] = provider
        except Exception as exc:
            log.warning("llm unavailable in worker", error=str(exc)[:200])

    log.info(
        "worker started",
        max_jobs=settings.worker_max_jobs,
        llm_available=ctx["llm_provider"] is not None,
    )


async def shutdown(ctx: dict[str, Any]) -> None:
    await ctx["http_client"].aclose()
    await ctx["redis"].aclose()
    await ctx["engine"].dispose()
    log.info("worker stopped")


class WorkerSettings:
    """arq entry point: ``arq src.execution.background_worker.WorkerSettings``."""

    _settings = get_settings()

    functions = [
        generate_narrative,
        deliver_notifications,
        chase_acknowledgements,
        maintain_partitions,
        checkpoint_audit_chain,
    ]
    # Every ten seconds. ``cron`` with a set of seconds rather than a
    # self-rescheduling job: arq's scheduler guarantees one run per slot
    # across every worker process, so two workers do not drain in
    # parallel, and a worker that dies mid-cycle does not take the
    # schedule with it.
    cron_jobs = [
        cron(
            deliver_notifications,
            second={0, 10, 20, 30, 40, 50},
            # A cycle that overruns its slot must not stack: the next
            # slot is skipped rather than queued behind it.
            max_tries=1,
            run_at_startup=False,
            timeout=_settings.notification_timeout_seconds * 4,
        ),
        # Once a day, early enough that a compliance team finds the
        # notification before the working day starts and late enough that
        # a deadline falling today has already passed.
        cron(
            chase_acknowledgements,
            hour={6},
            minute={5},
            max_tries=1,
            run_at_startup=False,
            timeout=120,
        ),
        # Once a day, and at startup. A month boundary crossed while the
        # worker was down would otherwise leave the calendar one month
        # short until the next slot — and the first insert past the
        # boundary does not wait for a schedule.
        cron(
            maintain_partitions,
            hour={3},
            minute={15},
            max_tries=1,
            run_at_startup=True,
            timeout=120,
        ),
        # Once a day, just after the partition job. Not at startup: a
        # worker that restarts six times in an afternoon would otherwise
        # write six checkpoints that pin almost the same head, which
        # makes the table longer without shortening the window.
        cron(
            checkpoint_audit_chain,
            hour={3},
            minute={30},
            max_tries=1,
            run_at_startup=False,
            timeout=120,
        ),
    ]
    on_startup = startup
    on_shutdown = shutdown

    redis_settings = RedisSettings(
        host=_settings.redis_host,
        port=_settings.redis_port,
        password=_settings.redis_password or None,
        database=_settings.redis_db_queue,
    )
    max_jobs = _settings.worker_max_jobs
    job_timeout = _settings.worker_job_timeout_seconds
    keep_result = _settings.worker_keep_result_seconds
    # One retry. A model failure is already handled by the template
    # fallback, so repeated retries would mostly re-run work that
    # succeeded in the only sense that matters.
    max_tries = 2
