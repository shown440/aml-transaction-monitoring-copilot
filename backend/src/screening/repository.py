"""Transaction persistence and the screening read path.

Ingest is an upsert
-------------------
``ON CONFLICT (txn_id, occurred_at) DO NOTHING``. Re-posting a batch is a
normal operational event — a retried HTTP call, a replayed file, an
overlapping daily extract — and it must not duplicate rows. Duplicates
would not merely waste space: they would inflate turnover, trip R007 on
clean accounts and corrupt every detection metric.

``DO NOTHING`` rather than ``DO UPDATE`` because a transaction is
immutable once recorded. A correction is a new record plus an adjustment,
never a rewrite of history that a past screening run already depended on.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.common.logging import get_logger
from src.constants import BULK_INSERT_CHUNK_SIZE
from src.screening.models import Transaction
from src.screening.schemas import TransactionIn

log = get_logger(__name__)


class TransactionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def bulk_upsert(
        self, transactions: Sequence[TransactionIn], *, is_synthetic: bool = False
    ) -> int:
        """Insert transactions, skipping any already present.

        :returns: the number of rows actually inserted, which the caller
            compares against the batch size to report how many were
            duplicates. A silent "accepted 5,000" that inserted 12 is the
            kind of thing that hides a broken feed for weeks.
        """
        if not transactions:
            return 0

        inserted = 0
        # Chunked: a single multi-megabyte INSERT statement risks the
        # server's parameter limit and holds one long lock instead of
        # several short ones.
        for start in range(0, len(transactions), BULK_INSERT_CHUNK_SIZE):
            chunk = transactions[start : start + BULK_INSERT_CHUNK_SIZE]
            statement = (
                pg_insert(Transaction)
                .values(
                    [
                        {
                            "txn_id": txn.txn_id,
                            "occurred_at": txn.occurred_at,
                            "account_no": txn.account_no,
                            "customer_id": txn.customer_id,
                            "amount": txn.amount,
                            "txn_type": txn.txn_type,
                            "channel": txn.channel,
                            "counterparty_country": txn.counterparty_country,
                            "counterparty_name": txn.counterparty_name,
                            "branch_code": txn.branch_code,
                            "narration": txn.narration,
                            "is_synthetic": is_synthetic,
                        }
                        for txn in chunk
                    ]
                )
                .on_conflict_do_nothing(index_elements=["txn_id", "occurred_at"])
            )
            result = await self._session.execute(statement)
            inserted += result.rowcount or 0

        duplicates = len(transactions) - inserted
        if duplicates:
            log.info("ingest skipped duplicates", submitted=len(transactions), skipped=duplicates)
        return inserted

    async def for_accounts(
        self,
        *,
        account_numbers: Sequence[str] | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> list[TransactionIn]:
        """Transactions for screening, chronological.

        ``since`` is what makes partition pruning possible. Without a lower
        bound the planner must scan every monthly partition; with one it
        touches only the months in range — which is the entire reason the
        table is partitioned.
        """
        statement = select(Transaction)
        if account_numbers:
            statement = statement.where(Transaction.account_no.in_(account_numbers))
        if since:
            statement = statement.where(Transaction.occurred_at >= since)
        if until:
            statement = statement.where(Transaction.occurred_at <= until)

        rows = await self._session.scalars(
            statement.order_by(Transaction.account_no, Transaction.occurred_at)
        )
        return [_to_dto(row) for row in rows]

    async def for_alert(self, txn_ids: Sequence[str]) -> list[TransactionIn]:
        """The transactions an alert was raised on — the replay input."""
        if not txn_ids:
            return []
        rows = await self._session.scalars(
            select(Transaction)
            .where(Transaction.txn_id.in_(txn_ids))
            .order_by(Transaction.occurred_at)
        )
        return [_to_dto(row) for row in rows]

    async def distinct_accounts(self, *, since: datetime | None = None) -> list[str]:
        statement = select(Transaction.account_no).distinct()
        if since:
            statement = statement.where(Transaction.occurred_at >= since)
        return list(await self._session.scalars(statement.order_by(Transaction.account_no)))

    async def count(self) -> int:
        return int(await self._session.scalar(select(func.count()).select_from(Transaction)) or 0)

    async def summary(self) -> dict[str, object]:
        """Portfolio totals for the dashboard.

        One aggregate query, not four. Each extra round trip to a
        partitioned table is a planning pass over every partition.
        """
        row = (
            await self._session.execute(
                select(
                    func.count().label("txn_count"),
                    func.count(func.distinct(Transaction.account_no)).label("accounts"),
                    func.coalesce(func.sum(Transaction.amount), 0).label("total_amount"),
                    func.min(Transaction.occurred_at).label("earliest"),
                    func.max(Transaction.occurred_at).label("latest"),
                )
            )
        ).one()
        return {
            "transaction_count": int(row.txn_count),
            "account_count": int(row.accounts),
            "total_amount": row.total_amount,
            "earliest": row.earliest,
            "latest": row.latest,
        }


def _to_dto(row: Transaction) -> TransactionIn:
    """ORM row → domain DTO.

    The rule engine takes DTOs, not ORM instances. That keeps it importable
    without a database — the whole test suite runs with no PostgreSQL — and
    stops a rule from triggering a lazy load mid-evaluation, which in async
    code would raise rather than silently work.
    """
    return TransactionIn(
        txn_id=row.txn_id,
        account_no=row.account_no,
        customer_id=row.customer_id,
        occurred_at=row.occurred_at,
        amount=row.amount,
        txn_type=row.txn_type,
        counterparty_country=row.counterparty_country,
        counterparty_name=row.counterparty_name,
        channel=row.channel,
        branch_code=row.branch_code,
        narration=row.narration,
    )
