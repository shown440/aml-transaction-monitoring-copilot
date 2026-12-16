"""Re-walk the audit hash chain and report any tampering.

Run with ``make verify-audit`` or ``python -m scripts.verify_audit``.

Exits non-zero when the chain is broken, so it can be wired into a
scheduled integrity check and alert on failure rather than being something
a person has to remember to look at.

What a pass proves: every row's stored hash matches its content and its
predecessor's hash, and the sequence has no gaps. Any edit or deletion
invalidates every subsequent hash.

What it does not prove: that tampering is impossible. A database superuser
can rewrite rows and recompute the tail. Detecting that needs the head
hash anchored outside this database — write-once storage, or a notary —
which is noted in the roadmap rather than claimed here.
"""

from __future__ import annotations

import asyncio
import sys

from rich.console import Console
from rich.table import Table

from src.audit.service import AuditService
from src.common.logging import configure_logging
from src.config import get_settings
from src.database import build_engine, build_session_factory

console = Console()


async def main() -> int:
    settings = get_settings()
    configure_logging("WARNING", settings.log_format)

    console.rule("[bold cyan]Audit chain verification")

    engine = build_engine(settings)
    session_factory = build_session_factory(engine)

    try:
        async with session_factory() as session:
            audit = AuditService(session)
            result = await audit.verify_chain()

        table = Table(show_header=False)
        table.add_column("", style="dim")
        table.add_column("")
        table.add_row("Entries checked", f"{result.rows_checked:,}")
        table.add_row(
            "Chain status",
            "[bold green]INTACT[/bold green]"
            if result.is_intact
            else "[bold red]BROKEN[/bold red]",
        )
        if result.head_hash:
            table.add_row("Head hash", result.head_hash)
        if result.first_broken_sequence is not None:
            table.add_row("First broken sequence", f"[red]{result.first_broken_sequence}[/red]")
        console.print(table)
        console.print(f"\n{result.message}")

        if not result.is_intact:
            console.print(
                "\n[yellow]Every entry before the break verifies, so the break is the "
                "earliest altered or deleted row. Investigate from that sequence "
                "forward.[/yellow]"
            )
            return 1

        console.print(
            "\n[dim]Each entry's hash commits to its predecessor's, so altering any "
            "historical row would invalidate every hash after it.[/dim]"
        )
        return 0

    finally:
        await engine.dispose()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
