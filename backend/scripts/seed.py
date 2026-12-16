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

from rich.console import Console
from rich.table import Table
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from src.alerts.narrative import NarrativeService
from src.audit.service import AuditService
from src.auth.constants import UserRole
from src.auth.models import User
from src.auth.security import hash_password
from src.common.cache import NarrativeCache, build_redis
from src.common.logging import configure_logging
from src.config import Settings, get_settings
from src.constants import AppEnv
from src.database import build_engine, build_session_factory
from src.llm import build_http_client, build_provider
from src.screening.generator import SyntheticDataGenerator
from src.screening.models import Customer
from src.screening.schemas import CustomerIn
from src.screening.service import ScreeningService

console = Console()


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
    """Upsert KYC records for the generated population."""
    inserted = 0
    for customer in customers:
        statement = (
            pg_insert(Customer)
            .values(
                customer_id=customer.customer_id,
                full_name=customer.full_name,
                account_opened_at=customer.account_opened_at,
                kyc_risk_rating=customer.kyc_risk_rating,
                occupation=customer.occupation,
                # Zero in the DTO means "not declared"; store it as NULL so
                # R007 reads it as unknown rather than as a tiny income.
                declared_monthly_income=(
                    customer.declared_monthly_income
                    if customer.declared_monthly_income > 0
                    else None
                ),
                is_pep=customer.is_pep,
                country=customer.country,
                is_synthetic=True,
            )
            .on_conflict_do_nothing(index_elements=[Customer.customer_id])
        )
        result = await session.execute(statement)
        inserted += result.rowcount or 0
    await session.flush()
    return inserted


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
            await session.commit()

        console.print(
            f"seeded [bold]{len(users)}[/bold] users, "
            f"[bold]{customer_count}[/bold] customer records"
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
