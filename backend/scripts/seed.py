"""Seed the database with demo users and a labelled synthetic portfolio.

Run with ``make seed`` (Docker) or ``python -m scripts.seed`` locally.

Idempotent. Users are upserted by email, transactions are upserted by
``(txn_id, occurred_at)``, and alert ids derive from the evidence hash, so
running this twice gives the same database — not doubled turnover and
duplicated cases.

Refuses to create demo accounts when ``APP_ENV=production``. Seeding
known-password users into a production database would be the single worst
thing this script could do, so the guard is unconditional.
"""

from __future__ import annotations

import asyncio
import sys
from collections.abc import Sequence
from decimal import Decimal
from typing import Final

from rich.console import Console
from rich.table import Table
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from src.alerts.narrative import NarrativeService
from src.audit.constants import AuditAction
from src.audit.service import AuditService
from src.auth.constants import UserRole
from src.auth.models import User
from src.auth.security import hash_password
from src.casework.constants import AttachmentKind, NoteKind
from src.casework.models import CaseAttachment, CaseNote
from src.casework.repository import CaseworkRepository
from src.casework.upload import accept_upload
from src.common.cache import NarrativeCache, build_redis
from src.common.logging import configure_logging
from src.config import Settings, get_settings
from src.constants import AppEnv
from src.database import build_engine, build_session_factory
from src.llm import build_http_client, build_provider
from src.notifications.constants import ALL_EVENTS, ChannelKind
from src.notifications.models import NotificationChannel
from src.notifications.repository import NotificationRepository
from src.screening.generator import SyntheticDataGenerator
from src.screening.models import Customer
from src.screening.repository import CustomerRepository
from src.screening.rule_constants import ChangeStatus
from src.screening.rule_models import RuleChangeRequest
from src.screening.rule_repository import RuleRepository
from src.screening.rule_service import RuleService
from src.screening.schemas import CustomerIn
from src.screening.service import ScreeningService
from src.watchlist.demo import (
    DEMO_LIST_CODE,
    DEMO_LIST_DESCRIPTION,
    DEMO_LIST_NAME,
    DEMO_LIST_SOURCE,
    DEMO_ROWS,
    demo_csv,
)
from src.watchlist.service import WatchlistService

console = Console()


#: The seeded channel's name, used to make seeding idempotent.
DEMO_CHANNEL_NAME = "Demo mailbox (MailHog)"


def _demo_users(settings: Settings) -> list[tuple[str, str, str, UserRole]]:
    """The four roles, so separation of duties is demonstrable immediately.

    Four accounts rather than one: maker-checker cannot be shown with a
    single user, and the point of the role model is lost if a reviewer has
    to create the second account themselves.
    """
    return [
        (settings.demo_admin_email, settings.demo_admin_password, "Demo Admin", UserRole.ADMIN),
        (
            settings.demo_officer_email,
            settings.demo_officer_password,
            "Demo Compliance Officer",
            UserRole.COMPLIANCE_OFFICER,
        ),
        (
            settings.demo_supervisor_email,
            settings.demo_supervisor_password,
            "Demo Supervisor",
            UserRole.SUPERVISOR,
        ),
        (
            settings.demo_analyst_email,
            settings.demo_analyst_password,
            "Demo Analyst",
            UserRole.ANALYST,
        ),
    ]


async def seed_users(session, settings: Settings) -> list[User]:
    """Upsert the demo users.

    ``DO NOTHING`` on conflict: re-seeding must not reset a password a
    reviewer has already changed.
    """
    created: list[User] = []
    for email, password, name, role in _demo_users(settings):
        if not password:
            console.print(
                f"[yellow]skipping {role.value}: no password set in backend/.env[/yellow]"
            )
            continue
        statement = (
            pg_insert(User)
            .values(
                email=email.lower(),
                full_name=name,
                password_hash=hash_password(password, settings),
                role=role,
                is_active=True,
            )
            # The uniqueness on users.email is a FUNCTIONAL index on
            # lower(email), so the conflict target must be that same
            # expression — ``index_elements=[User.email]`` matches no
            # constraint and PostgreSQL rejects the statement outright.
            .on_conflict_do_nothing(index_elements=[text("lower(email)")])
            .returning(User.id)
        )
        result = await session.execute(statement)
        row = result.scalar_one_or_none()
        if row:
            created.append(row)
    await session.flush()
    return created


async def seed_customers(session, customers: Sequence[CustomerIn]) -> int:
    """Upsert KYC records for the generated population.

    The insert itself lives in ``CustomerRepository``: the rules read
    these records back through the same repository, and one place that
    knows how a DTO maps to a row cannot drift out of step with itself.
    """
    return await CustomerRepository(session).bulk_upsert(customers, is_synthetic=True)


async def _user_by_email(session, email: str) -> User | None:
    return await session.scalar(select(User).where(func.lower(User.email) == email.lower()))


async def seed_watchlist(session, settings: Settings) -> tuple[str, int]:
    """Load the synthetic list, through the real maker-checker path.

    The administrator uploads and the compliance officer activates, which
    is the same sequence the interface enforces — rather than inserting
    rows and setting ``status = 'active'`` directly. Seeding around the
    control would leave the demo database in a state the application
    itself cannot produce, and the first thing a reviewer does is compare
    the two.

    Idempotent by the list's ``current_version``: a second run finds a
    version already in force and leaves it alone, because re-uploading
    would mint version 2 with an identical checksum and a diff of zero.
    """
    watchlists = WatchlistService(session, settings, AuditService(session))
    admin = await _user_by_email(session, settings.demo_admin_email)
    officer = await _user_by_email(session, settings.demo_officer_email)
    if admin is None or officer is None:  # pragma: no cover - users are seeded first
        return DEMO_LIST_CODE, 0

    existing = await watchlists._repo.by_code(DEMO_LIST_CODE)
    if existing is None:
        existing = await watchlists.create_list(
            actor=admin,
            code=DEMO_LIST_CODE,
            name=DEMO_LIST_NAME,
            source=DEMO_LIST_SOURCE,
            description=DEMO_LIST_DESCRIPTION,
        )
    if existing.current_version >= 1:
        return existing.code, 0

    outcome = await watchlists.upload_version(
        actor=admin,
        code=existing.code,
        payload=demo_csv(),
        filename=f"{DEMO_LIST_CODE.lower()}.csv",
        notes="Synthetic demonstration list seeded with the portfolio",
    )
    await watchlists.activate_version(
        actor=officer,
        version_id=outcome.version.id,
        reason="Demonstration list reviewed and activated by the compliance officer",
    )
    return existing.code, outcome.version.entry_count


async def seed_notification_channel(session, settings: Settings) -> str:
    """Point an email channel at the MailHog container in the demo stack.

    Seeded **enabled**, which is the one place that differs from the API:
    a channel created through the console is always disabled until
    somebody has tested it, because its credentials reach a real mail
    server and real people. This one reaches a container that accepts
    anything, shows it in a web inbox and forgets it on restart — so the
    thing the rule protects against cannot happen, and a demo whose
    notifications go nowhere demonstrates nothing.

    Idempotent by name: a second run finds the channel and leaves it,
    including whatever an administrator has since changed about it.
    """
    repository = NotificationRepository(session)
    existing = await repository.channel_named(DEMO_CHANNEL_NAME)
    if existing is not None:
        return existing.name

    admin = await _user_by_email(session, settings.demo_admin_email)
    if admin is None:  # pragma: no cover - users are seeded first
        return ""

    repository.add_channel(
        NotificationChannel(
            name=DEMO_CHANNEL_NAME,
            kind=ChannelKind.EMAIL,
            enabled=True,
            events=[event.value for event in ALL_EVENTS],
            config={
                # The container name, because the worker resolves this
                # inside the compose network, not from the host.
                "host": "mailhog",
                "port": 1025,
                "use_tls": False,
                "use_starttls": False,
                "sender": "aml-copilot@example.invalid",
                "recipients": ["compliance@example.invalid"],
                # No password: MailHog authenticates nobody, so there is
                # no secret to encrypt and the demo does not need
                # NOTIFICATIONS_SECRET_KEY to be set.
            },
            created_by=admin.id,
        )
    )
    await session.flush()
    await AuditService(session).record(
        action=AuditAction.NOTIFICATION_CHANNEL_CREATED,
        entity_type="notification_channel",
        entity_id=DEMO_CHANNEL_NAME,
        actor_id=admin.id,
        payload={"name": DEMO_CHANNEL_NAME, "kind": "email", "source": "seed"},
    )
    return DEMO_CHANNEL_NAME


DEMO_NOTE_BODY = (
    "Branch confirmed the account holder visited on 11 March and described the deposits "
    "as proceeds from a boro rice harvest. Statement requested; see the attached extract."
)
#: A tiny CSV, built here rather than shipped as a fixture file: a demo
#: attachment must be real bytes that pass the same acceptance checks as
#: an uploaded one, and a committed binary would be a file nobody reads.
DEMO_ATTACHMENT = (
    b"txn_date,channel,amount_bdt\n"
    b"2026-03-04,branch,900000.00\n"
    b"2026-03-07,branch,950000.00\n"
    b"2026-03-11,branch,980000.00\n"
)
DEMO_ATTACHMENT_NAME = "counter-deposits-march.csv"


async def seed_case_file(session, settings: Settings, alert_id: str) -> bool:
    """Put one note and one document on the highest-scoring alert.

    A case file with nothing in it demonstrates an empty table. One note
    and one document show the two halves — the human record and a stored
    document with its checksum — and the document is a handful of bytes,
    so a clone does not ship a megabyte of sample PDF.

    Idempotent: a second run finds the note and does nothing, which keeps
    ``make seed`` repeatable against a database somebody has since worked
    in.
    """
    analyst = await _user_by_email(session, settings.demo_analyst_email)
    if analyst is None:  # pragma: no cover - users are seeded first
        return False

    repository = CaseworkRepository(session)
    if await repository.notes(alert_id):
        return False

    repository.add_note(
        CaseNote(
            alert_id=alert_id,
            author_id=analyst.id,
            kind=NoteKind.CUSTOMER_CONTACT,
            body=DEMO_NOTE_BODY,
        )
    )
    accepted = accept_upload(
        filename=DEMO_ATTACHMENT_NAME,
        content_type="text/csv",
        content=DEMO_ATTACHMENT,
        max_bytes=settings.case_attachment_max_bytes,
    )
    repository.add_attachment(
        CaseAttachment(
            alert_id=alert_id,
            uploaded_by=analyst.id,
            kind=AttachmentKind.TRANSACTION_EXTRACT,
            filename=accepted.filename,
            content_type=accepted.content_type,
            byte_size=accepted.byte_size,
            content_sha256=accepted.content_sha256,
            description="Counter deposits, 4-11 March, as provided by the branch",
        ),
        accepted.content,
    )
    return True


#: The rule the demo change request proposes to loosen, and the amount it
#: proposes. A loosening is the point: a tightening applies immediately,
#: so proposing one would leave the approvals queue as empty as before.
DEMO_PROPOSAL_RULE: Final = "R001"
DEMO_PROPOSAL_REASON: Final = (
    "Demonstration proposal: raise the CTR reporting threshold. Staged rather than "
    "applied, because fewer transactions would be reported than today."
)
DEMO_EXEMPTION_REASON: Final = (
    "Demonstration request: the customer is a different individual from the listed person. "
    "Passport and date of birth differ; branch holds certified copies."
)


async def seed_pending_approvals(session, settings: Settings) -> tuple[bool, bool]:
    """Leave one rule change and one exemption waiting for a second person.

    Everything else the seed creates is already settled, which left two
    screens showing a maker-checker queue with nothing in it — and a
    reviewer looking at the console could not tell whether the approve
    and reject controls existed at all. Both of these are created by one
    role and need a *different*, higher one to resolve them, so the demo
    shows the control working rather than asserting that it does.

    Neither is resolved here on purpose. A seeded database that already
    approved its own proposal would demonstrate the opposite of the rule
    it is meant to illustrate.

    Idempotent: a pending change request or any exemption already in the
    database means this has run, and a second run leaves both alone.
    """
    admin = await _user_by_email(session, settings.demo_admin_email)
    analyst = await _user_by_email(session, settings.demo_analyst_email)
    if admin is None or analyst is None:  # pragma: no cover - users are seeded first
        return (False, False)

    audit = AuditService(session)
    rules = RuleService(RuleRepository(session), audit, settings)
    staged = False
    pending, _ = await rules.change_requests(status=ChangeStatus.PENDING)
    if not pending:
        definition = await rules.require_definition(DEMO_PROPOSAL_RULE)
        threshold = Decimal(str(definition.parameters["ctr_threshold"]))
        proposal = await rules.propose_update(
            actor=admin,
            rule_id=DEMO_PROPOSAL_RULE,
            # A quarter above today's limit: large enough that the
            # loosening check cannot read it as noise, small enough to be
            # the kind of change a circular actually makes.
            parameters={**definition.parameters, "ctr_threshold": str(threshold * Decimal("1.25"))},
        )
        outcome = await rules.apply_or_stage(proposal, actor=admin, reason=DEMO_PROPOSAL_REASON)
        staged = isinstance(outcome, RuleChangeRequest)

    watchlists = WatchlistService(session, settings, audit=audit)
    requested = False
    if not await watchlists.exemptions():
        customer = (await session.execute(select(Customer).limit(1))).scalar_one_or_none()
        listed_id, listed_name = DEMO_ROWS[0][0], DEMO_ROWS[0][1]
        if customer is not None:
            await watchlists.request_exemption(
                actor=analyst,
                customer_id=customer.customer_id,
                watchlist_code=DEMO_LIST_CODE,
                entry_external_id=listed_id,
                listed_name=listed_name,
                reason=DEMO_EXEMPTION_REASON,
            )
            requested = True

    return (staged, requested)


async def main() -> int:
    settings = get_settings()
    configure_logging("WARNING", settings.log_format)

    console.rule(f"[bold cyan]{settings.app_name} — demo seed")

    if settings.app_env is AppEnv.PRODUCTION:
        console.print(
            "[bold red]Refusing to run: APP_ENV=production.[/bold red]\n"
            "This script creates accounts with passwords from backend/.env and "
            "loads fabricated transactions. Neither belongs in a production database."
        )
        return 1

    engine = build_engine(settings)
    session_factory = build_session_factory(engine)
    redis = build_redis(settings)
    http_client = build_http_client(settings)

    provider = None
    if settings.llm_enabled:
        try:
            candidate = build_provider(settings, http_client)
            provider = candidate if await candidate.health() else None
        except Exception as exc:
            console.print(f"[yellow]LLM unavailable ({exc}); narratives will be templates[/yellow]")

    console.print(
        f"[dim]provider:[/dim] {settings.llm_provider} "
        f"[dim]reachable:[/dim] {'yes' if provider else 'no'}  "
        f"[dim]seed:[/dim] {settings.synthetic_seed}"
    )

    try:
        # ── Generate ──
        generator = SyntheticDataGenerator(settings)
        portfolio = generator.build()
        console.print(
            f"\ngenerated [bold]{len(portfolio.transactions):,}[/bold] transactions across "
            f"[bold]{len(portfolio.customers)}[/bold] customers "
            f"([bold]{len(portfolio.ground_truth)}[/bold] planted typologies, "
            f"[bold]{len(portfolio.near_miss_accounts)}[/bold] near-miss accounts)"
        )

        async with session_factory() as session:
            users = await seed_users(session, settings)
            customer_count = await seed_customers(session, portfolio.customers)
            # Before screening: the run reads the list as it stands at
            # that moment, and a list activated afterwards would leave the
            # planted sanctions case undetected in the seeded database.
            list_code, listed_names = await seed_watchlist(session, settings)
            # Before screening too: the run queues a notification for each
            # critical alert, and a channel created afterwards would have
            # been subscribed to nothing at the moment it mattered.
            channel_name = await seed_notification_channel(session, settings)

            narrative = NarrativeService(
                settings=settings,
                provider=provider,
                cache=NarrativeCache(redis, settings),
            )
            screening = ScreeningService(
                session=session,
                settings=settings,
                narrative=narrative,
                audit=AuditService(session),
            )

            result = await screening.run(
                portfolio.transactions,
                customers=portfolio.customers,
                as_of=portfolio.as_of,
                narrate=provider is not None,
                persist=True,
                is_synthetic=True,
                ground_truth=portfolio.ground_truth,
            )
            # After screening, because the case file hangs off an alert
            # and there are no alerts until the engine has run.
            seeded_case = False
            if result.alerts:
                top_alert = max(result.alerts, key=lambda alert: alert.total_score)
                seeded_case = await seed_case_file(session, settings, top_alert.alert_id)
            # After screening: the exemption names a customer the run has
            # just persisted, and the proposal reads the rule definition
            # the run used.
            staged, exempted = await seed_pending_approvals(session, settings)
            await session.commit()

        console.print(
            f"seeded [bold]{len(users)}[/bold] users, "
            f"[bold]{customer_count}[/bold] customer records, "
            f"[bold]{listed_names}[/bold] names on [bold]{list_code}[/bold]"
        )
        if seeded_case:
            console.print(
                f"case file: one note and [bold]{DEMO_ATTACHMENT_NAME}[/bold] "
                f"({len(DEMO_ATTACHMENT)} bytes) on the highest-scoring alert"
            )
        if staged or exempted:
            waiting = ", ".join(
                label
                for label, present in (
                    ("one rule change", staged),
                    ("one watchlist exemption", exempted),
                )
                if present
            )
            console.print(f"awaiting a second person: [bold]{waiting}[/bold]")
        if channel_name:
            console.print(
                f"notifications → [bold]{channel_name}[/bold]; read them at http://localhost:8025"
            )

        # ── Report ──
        summary = Table(title="Screening Run", show_header=False)
        summary.add_column("", style="dim")
        summary.add_column("", justify="right")
        summary.add_row("Transactions screened", f"{result.transactions_screened:,}")
        summary.add_row("Accounts screened", f"{result.accounts_screened:,}")
        summary.add_row("Alerts raised", str(result.alerts_raised))
        summary.add_row("Flag rate", f"{result.flag_rate_pct}%")
        summary.add_row("Rule engine time", f"{result.rules_duration_ms:.0f} ms")
        elapsed_seconds = max(result.rules_duration_ms / 1000, 1e-9)
        throughput = int(result.transactions_screened / elapsed_seconds)
        summary.add_row("Throughput", f"{throughput:,} txn/sec")
        summary.add_row("LLM calls made", str(result.llm_calls_made))
        summary.add_row("LLM calls avoided", f"{result.llm_calls_avoided:,}")
        console.print(summary)

        if result.metrics:
            metrics = Table(title="Detection vs Injected Ground Truth")
            metrics.add_column("Metric")
            metrics.add_column("Value", justify="right")
            for key, value in result.metrics.model_dump().items():
                if key == "per_rule_hits":
                    continue
                metrics.add_row(key.replace("_", " ").title(), str(value))
            console.print(metrics)

            per_rule = Table(title="Alerts per Rule")
            per_rule.add_column("Rule")
            per_rule.add_column("Alerts", justify="right")
            for rule_id, count in result.metrics.per_rule_hits.items():
                per_rule.add_row(rule_id, str(count))
            console.print(per_rule)

        top = Table(title="Top 10 Alerts")
        for column in ("Alert", "Account", "Score", "Level", "Rules", "CTR", "STR"):
            top.add_column(column, justify="right" if column == "Score" else "left")
        for alert in result.alerts[:10]:
            top.add_row(
                alert.alert_id,
                alert.account_no,
                str(alert.total_score),
                alert.risk_level.value,
                ",".join(sorted(set(alert.rule_ids))),
                "✓" if alert.requires_ctr else "",
                "✓" if alert.requires_str else "",
            )
        console.print(top)

        if result.narratives:
            sample = result.narratives[0]
            console.rule("[bold green]Sample STR draft")
            console.print(
                f"[dim]typology:[/dim] {sample.typology.value} "
                f"[dim]confidence:[/dim] {sample.typology_confidence:.2f} "
                f"[dim]model:[/dim] {sample.model_used} "
                f"[dim]status:[/dim] {sample.status.value}"
            )
            if sample.guardrail_notes:
                console.print(f"[red]guardrail:[/red] {'; '.join(sample.guardrail_notes)}")
            console.print(f"\n[bold]English[/bold]\n{sample.str_draft_en}\n")
            console.print(f"[bold]বাংলা[/bold]\n{sample.summary_bn}\n")
            for index, action in enumerate(sample.recommended_actions, start=1):
                console.print(f"  {index}. {action}")

        console.print(
            "\n[dim]All data above is synthetic — fixed seed "
            f"{portfolio.seed}, fixed anchor {portfolio.as_of.date()}. "
            "No real customer or transaction data is involved.[/dim]"
        )
        console.print(
            f"\nSign in at the web UI with [bold]{settings.demo_analyst_email}[/bold] "
            "(see backend/.env for the password)."
        )
        return 0

    finally:
        await http_client.aclose()
        await redis.aclose()
        await engine.dispose()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
