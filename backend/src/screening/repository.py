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
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.common.logging import get_logger
from src.constants import BULK_INSERT_CHUNK_SIZE
from src.screening.models import Customer, Transaction
from src.screening.schemas import CustomerIn, TransactionIn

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
                            "counterparty_account_no": txn.counterparty_account_no,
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

    async def transfers_in_window(self, *, since: datetime, until: datetime) -> list[TransactionIn]:
        """Transfers that can form an edge of the counterparty graph.

        Only rows that carry a counterparty account, because only those
        describe a relationship between two parties — the partial index
        ``ix_transactions_counterparty_account`` covers exactly this
        predicate, so the scan is over the transfer population rather than
        the whole table.

        Both bounds are given by the caller rather than defaulted: the
        lower bound is what prunes the partitions, and a graph query with
        no lower bound would plan across every month the table holds.
        """
        rows = await self._session.scalars(
            select(Transaction)
            .where(
                Transaction.counterparty_account_no.is_not(None),
                Transaction.occurred_at >= since,
                Transaction.occurred_at <= until,
            )
            .order_by(Transaction.occurred_at, Transaction.txn_id)
        )
        return [_to_dto(row) for row in rows]

    async def daily_counts_in_window(
        self, *, accounts: Sequence[str], since: datetime, until: datetime
    ) -> list[tuple[str, str, int]]:
        """Per-account, per-day transaction counts, for the R005 baseline.

        One aggregate query for the whole run. The alternative — a count
        per account per day — is thousands of round trips to a partitioned
        table, each one a planning pass over every partition, to compute a
        number that is the same for every rule reading it.

        **The day comes back with the count.** The median itself does not
        care which calendar day produced which count, but the caller does:
        it has to add the days of a batch that is not persisted yet, and a
        batch covering a day the table already holds part of has to be
        *summed* into that day rather than recorded beside it. Two entries
        of five and seven are a different median from one entry of twelve.

        Grouped on the stored ``occurred_on`` column rather than on
        ``(occurred_at AT TIME ZONE 'UTC')::date``. The cast is the same
        value either way, but an expression cannot be indexed usefully
        here, so grouping on it meant reading every row in the window and
        recomputing it once per run. ``ix_transactions_account_day``
        covers ``(account_no, occurred_on)``, which is exactly the shape of
        this question. The column is maintained by a trigger holding the
        SQL spelling of :func:`~src.common.clock.day_bucket`, so the
        baseline and the day a rule compares against it cannot mean
        different twenty-four hours — see migration ``0017``.

        Both bounds are still expressed over ``occurred_at``, and that is
        deliberate: ``occurred_at`` is the **partition key**, so those two
        predicates are what prune the partitions. Filtering on
        ``occurred_on`` instead would be correct and would read every
        partition the table holds.
        """
        if not accounts:
            return []

        rows = await self._session.execute(
            select(
                Transaction.account_no,
                Transaction.occurred_on,
                func.count().label("txn_count"),
            )
            .where(
                Transaction.account_no.in_(accounts),
                Transaction.occurred_at >= since,
                Transaction.occurred_at <= until,
            )
            .group_by(Transaction.account_no, Transaction.occurred_on)
        )
        return [(row.account_no, row.occurred_on.isoformat(), int(row.txn_count)) for row in rows]

    async def stored_ids_in_window(
        self, txn_ids: Sequence[str], *, since: datetime, until: datetime
    ) -> set[str]:
        """Which of these transaction ids the table already holds.

        Why this exists: screening runs *before* the batch is persisted,
        so the baseline has to add the batch's own days to what the
        database returned. Re-posting a batch — a retried call, a replayed
        extract, all normal events this module's upsert is built for —
        would otherwise count those rows twice and quietly raise the
        account's median, loosening the very rule the data should have
        tripped. Loosening a control by accident is the failure mode worth
        one indexed query to avoid.

        Ids only, bounded by the same window as the counts, so the result
        is at most the size of the batch.
        """
        if not txn_ids:
            return set()
        rows = await self._session.scalars(
            select(Transaction.txn_id).where(
                Transaction.txn_id.in_(txn_ids),
                Transaction.occurred_at >= since,
                Transaction.occurred_at <= until,
            )
        )
        return set(rows)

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


class CustomerRepository:
    """KYC profiles: the read path the rules need and one write path.

    Why this exists at all. ``customers`` was a table with no repository:
    the seed script inserted into it directly and nothing ever read it
    back, so a rule could not see a customer attribute even though the
    column, the data and an index — ``ix_customers_risk_pep`` — were all
    in place. Every rule that reasons about *who* the account holder is
    rather than *what* the account did reads through here.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def bulk_upsert(
        self, customers: Sequence[CustomerIn], *, is_synthetic: bool = False
    ) -> int:
        """Insert KYC records, skipping any already present.

        Chunked multi-row inserts rather than one statement per customer:
        the seed loop it replaces cost one network round trip per record,
        which is the difference between one statement and two hundred for
        a demo portfolio.

        :returns: rows actually inserted, so the caller can report how
            many were already known rather than claiming it wrote them all.
        """
        if not customers:
            return 0

        inserted = 0
        for start in range(0, len(customers), BULK_INSERT_CHUNK_SIZE):
            chunk = customers[start : start + BULK_INSERT_CHUNK_SIZE]
            statement = (
                pg_insert(Customer)
                .values(
                    [_customer_values(customer, is_synthetic=is_synthetic) for customer in chunk]
                )
                .on_conflict_do_nothing(index_elements=[Customer.customer_id])
            )
            result = await self._session.execute(statement)
            inserted += result.rowcount or 0
        await self._session.flush()
        return inserted

    async def profiles_for(self, customer_ids: Sequence[str]) -> dict[str, CustomerIn]:
        """The KYC profiles for a set of customers, keyed by ``customer_id``.

        One query for the whole batch. Fetching per account would turn a
        portfolio screening into an N+1, and on the persisted path N is
        the account count.
        """
        if not customer_ids:
            return {}
        rows = await self._session.scalars(
            select(Customer).where(Customer.customer_id.in_(set(customer_ids)))
        )
        return {row.customer_id: _customer_dto(row) for row in rows}

    async def get(self, customer_id: str) -> CustomerIn | None:
        """One profile, for replaying a single alert."""
        profiles = await self.profiles_for([customer_id])
        return profiles.get(customer_id)

    async def count(self) -> int:
        return int(await self._session.scalar(select(func.count()).select_from(Customer)) or 0)


def _customer_values(customer: CustomerIn, *, is_synthetic: bool) -> dict[str, object]:
    """DTO → insert values.

    ``declared_monthly_income`` is the one field that is not a copy: zero
    in the DTO means *not declared*, and it is stored as NULL so R007
    reads it as unknown rather than as an income of nothing.
    """
    return {
        "customer_id": customer.customer_id,
        "full_name": customer.full_name,
        "account_opened_at": customer.account_opened_at,
        "kyc_risk_rating": customer.kyc_risk_rating,
        "occupation": customer.occupation,
        "declared_monthly_income": (
            customer.declared_monthly_income if customer.declared_monthly_income > 0 else None
        ),
        "is_pep": customer.is_pep,
        "country": customer.country,
        "national_id": customer.national_id,
        "date_of_birth": customer.date_of_birth,
        "branch_code": customer.branch_code,
        "is_synthetic": is_synthetic,
    }


def _customer_dto(row: Customer) -> CustomerIn:
    """ORM row → domain DTO, mirroring ``_customer_values``.

    NULL becomes zero again, which is the DTO's own encoding of "not
    declared" — the round trip is lossless in both directions.
    """
    return CustomerIn(
        customer_id=row.customer_id,
        full_name=row.full_name,
        account_opened_at=row.account_opened_at,
        kyc_risk_rating=row.kyc_risk_rating,
        occupation=row.occupation,
        declared_monthly_income=row.declared_monthly_income or Decimal("0.00"),
        is_pep=row.is_pep,
        country=row.country,
        national_id=row.national_id,
        date_of_birth=row.date_of_birth,
        branch_code=row.branch_code,
    )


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
        counterparty_account_no=row.counterparty_account_no,
        channel=row.channel,
        branch_code=row.branch_code,
        narration=row.narration,
    )
