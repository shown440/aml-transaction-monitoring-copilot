"""Re-walk the audit hash chain and report any tampering.

Run with ``make verify-audit`` or ``python -m scripts.verify_audit``.

Exits non-zero when the chain is broken, so it can be wired into a
scheduled integrity check and alert on failure rather than being something
a person has to remember to look at.

What a pass proves: every row's stored hash matches its content and its
predecessor's hash, and the sequence has no gaps. Any edit or deletion
invalidates every subsequent hash.

What the chain walk does not prove on its own: that tampering is
impossible. A database superuser can rewrite rows and recompute the whole
tail, and the chain then verifies perfectly — it has no memory of what the
head used to be.

That is what the second half of this script checks. Signed checkpoints
commit to the head's sequence and hash with a key that is not in the
database, so a recomputed tail no longer matches the signature. The
remaining boundary is stated plainly in :mod:`src.audit.checkpoints`:
someone who can read the application host's filesystem can read the key.
"""

from __future__ import annotations

import asyncio
import sys

from rich.console import Console
from rich.table import Table

from src.audit.checkpoint_service import AuditCheckpointService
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
            checkpoints = AuditCheckpointService(session, settings)
            verdicts = await checkpoints.verify_all()
            anchored = checkpoints.is_configured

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

        # ── The second question: was the head ever anchored? ──
        console.rule("[bold cyan]Signed checkpoints")
        if not anchored:
            console.print(
                "[yellow]No signing key is configured, so the chain's head is not "
                "anchored outside the database. A rewrite that recomputed every hash "
                "would pass the check above.[/yellow]\n"
                "[dim]Set AUDIT_CHECKPOINT_KEY_PATH and run "
                "`make audit-checkpoint-key` to generate one.[/dim]"
            )
            # Not a failure. Checkpointing is a control a deployment may
            # not have set up; reporting it as a broken chain would cry
            # wolf on every development database.
            return 0

        if not verdicts:
            console.print("[yellow]A key is configured, but nothing has been signed yet.[/yellow]")
            return 0

        checkpoint_table = Table()
        checkpoint_table.add_column("Sequence", justify="right")
        checkpoint_table.add_column("Signed at")
        checkpoint_table.add_column("Key")
        checkpoint_table.add_column("Verdict")
        for verdict in verdicts:
            checkpoint_table.add_row(
                f"{verdict.head_sequence:,}",
                verdict.signed_at,
                verdict.public_key_fingerprint,
                "[bold green]sound[/bold green]"
                if verdict.is_sound
                else "[bold red]FAILED[/bold red]",
            )
        console.print(checkpoint_table)

        unsound = [verdict for verdict in verdicts if not verdict.is_sound]
        if unsound:
            for verdict in unsound:
                console.print(f"[red]Sequence {verdict.head_sequence}: {verdict.message}[/red]")
            return 1

        console.print(
            f"\n[dim]{len(verdicts)} checkpoint(s) verified against the trusted key, and "
            "each still matches the chain it pinned.[/dim]"
        )
        return 0

    finally:
        await engine.dispose()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
