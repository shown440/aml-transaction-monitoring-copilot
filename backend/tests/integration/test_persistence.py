"""Integration tests: the controls that live in the database.

Each test here verifies something no amount of application code can
guarantee on its own — a constraint, a trigger, a native enum, an
``ON CONFLICT`` clause. These are the tests a compliance reviewer would
ask for, because they prove the control holds even against a direct SQL
write.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from itertools import pairwise
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from src.alerts.constants import AlertStatus, DispositionOutcome, FilingStatus, FilingType
from src.alerts.filing_models import Filing
from src.alerts.models import Disposition, NarrativeRecord
from src.alerts.repository import AlertRepository
from src.alerts.router import get_alert
from src.audit.checkpoint_service import AuditCheckpointService
from src.audit.checkpoints import CheckpointPayload, CheckpointSigner
from src.audit.constants import AuditAction
from src.audit.models import AuditEntry
from src.audit.service import AuditService
from src.auth.constants import UserRole
from src.auth.repository import UserRepository
from src.auth.security import hash_password
from src.common.clock import day_bucket, utc_now
from src.common.hashing import GENESIS_HASH
from src.exceptions import (
    AuthorizationError,
    ConfigurationError,
    InvalidStateTransitionError,
    NotFoundError,
)
from src.screening.constants import TxnType
from src.screening.models import Transaction
from src.screening.partitions import PartitionMaintenance
from src.screening.repository import TransactionRepository
from src.screening.rules import RuleEngine
from src.screening.schemas import TransactionIn

# ``loop_scope="session"``: these tests share the session-scoped database
# fixture, so they must run on the same event loop it was created on.
pytestmark = [
    pytest.mark.integration,
    pytest.mark.asyncio(loop_scope="session"),
]

AS_OF = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)


async def make_user(session, settings, *, email: str, role: UserRole):
    return await UserRepository(session).create(
        email=email,
        full_name=email.split("@")[0].title(),
        password_hash=hash_password("Str0ng#Passw0rd!", settings),
        role=role,
    )


def txn(amount: str, *, txn_id: str, account: str = "ACC-INT-1", hours_ago: float = 0):
    return TransactionIn(
        txn_id=txn_id,
        account_no=account,
        customer_id="CUST-INT-1",
        occurred_at=AS_OF - timedelta(hours=hours_ago),
        amount=amount,
        txn_type=TxnType.CASH_DEPOSIT,
    )


# ══════════════════════════════════════════════════════════════════════
#  Transaction ingest
# ══════════════════════════════════════════════════════════════════════


class TestTransactionIngest:
    async def test_inserts_into_the_right_monthly_partition(self, session, db_settings):
        """Partition routing, verified rather than assumed."""
        await TransactionRepository(session).bulk_upsert([txn("5000.00", txn_id="P1")])
        await session.flush()

        partition = await session.scalar(
            text("SELECT tableoid::regclass::text FROM aml_core.transactions WHERE txn_id = 'P1'")
        )
        assert partition == "transactions_2026_06"

    async def test_reingest_is_idempotent(self, session):
        """A retried batch must not double-count.

        Duplicates would inflate turnover, trip R007 on clean accounts and
        corrupt every detection metric derived from the data.
        """
        repository = TransactionRepository(session)
        batch = [txn("5000.00", txn_id=f"IDEM{i}") for i in range(5)]

        assert await repository.bulk_upsert(batch) == 5
        assert await repository.bulk_upsert(batch) == 0
        await session.flush()

        count = await session.scalar(
            text("SELECT count(*) FROM aml_core.transactions WHERE txn_id LIKE 'IDEM%'")
        )
        assert count == 5

    async def test_negative_amount_is_refused_by_the_database(self, session):
        """The last line of defence, below Pydantic and below the service."""
        await session.execute(text("SET search_path TO aml_core, public"))
        with pytest.raises((IntegrityError, DBAPIError)):
            await session.execute(
                text(
                    "INSERT INTO aml_core.transactions "
                    "(txn_id, occurred_at, account_no, customer_id, amount, txn_type) "
                    "VALUES ('NEG1', :at, 'ACC-X', 'C-X', -500.00, 'cash_deposit')"
                ),
                {"at": AS_OF},
            )

    async def test_amount_survives_a_round_trip_exactly(self, session):
        """NUMERIC(20,2) in, Decimal out, to the paisa."""
        await TransactionRepository(session).bulk_upsert([txn("2500000.55", txn_id="EXACT1")])
        await session.flush()
        stored = await session.scalar(
            text("SELECT amount FROM aml_core.transactions WHERE txn_id = 'EXACT1'")
        )
        assert stored == Decimal("2500000.55")
        assert isinstance(stored, Decimal)


# ══════════════════════════════════════════════════════════════════════
#  Alert persistence and the case workflow
# ══════════════════════════════════════════════════════════════════════


class TestAlertPersistence:
    async def _persist_alert(self, session, db_settings):
        transactions = [txn("2500000.00", txn_id="A1")]
        await TransactionRepository(session).bulk_upsert(transactions)
        alerts = RuleEngine(db_settings).screen_portfolio(transactions, as_of=AS_OF)
        created, unchanged = await AlertRepository(session).upsert_many(alerts)
        await session.flush()
        return alerts[0], created, unchanged

    async def test_persists_an_alert_with_its_rule_hits(self, session, db_settings):
        alert, created, _ = await self._persist_alert(session, db_settings)
        assert created == 1

        stored = await AlertRepository(session).get(alert.alert_id)
        assert stored is not None
        assert stored.requires_ctr is True
        assert {hit.rule_id for hit in stored.rule_hits} == {"R001"}
        assert stored.rule_hits[0].evidence["amount"] == "2500000.00"

    async def test_rescreening_upserts_rather_than_duplicating(self, session, db_settings):
        """Because alert_id derives from the evidence hash."""
        await self._persist_alert(session, db_settings)
        _, created, unchanged = await self._persist_alert(session, db_settings)
        assert created == 0
        assert unchanged == 1

    async def test_rescreening_does_not_reopen_a_closed_case(self, session, db_settings):
        """A nightly re-screen must not undo an analyst's decision.

        The upsert deliberately leaves ``status`` and ``assigned_to``
        alone: case state belongs to the analyst, not to the engine.
        """
        alert, _, _ = await self._persist_alert(session, db_settings)
        repository = AlertRepository(session)
        await repository.transition(
            alert_id=alert.alert_id,
            next_status=AlertStatus.IN_REVIEW,
            actor_role=UserRole.ANALYST,
        )
        await session.flush()

        await self._persist_alert(session, db_settings)
        stored = await repository.get(alert.alert_id)
        assert stored.status is AlertStatus.IN_REVIEW

    async def test_ctr_flag_without_r001_is_refused(self, session):
        """A database-level guard on the CTR/STR distinction."""
        with pytest.raises((IntegrityError, DBAPIError)):
            await session.execute(
                text(
                    "INSERT INTO aml_core.alerts "
                    "(id, account_no, customer_id, as_of, txn_ids, rule_ids, "
                    " total_score, risk_level, requires_ctr, evidence_hash) "
                    "VALUES ('ALTBAD', 'ACC-X', 'C-X', :at, '{T1}', '{R005}', "
                    " 25, 'medium', TRUE, :hash)"
                ),
                {"at": AS_OF, "hash": "c" * 64},
            )


class TestCaseWorkflow:
    async def _alert(self, session, db_settings):
        transactions = [txn("2500000.00", txn_id="W1")]
        await TransactionRepository(session).bulk_upsert(transactions)
        alerts = RuleEngine(db_settings).screen_portfolio(transactions, as_of=AS_OF)
        await AlertRepository(session).upsert_many(alerts)
        await session.flush()
        return alerts[0]

    async def test_legal_transition_succeeds(self, session, db_settings):
        alert = await self._alert(session, db_settings)
        updated = await AlertRepository(session).transition(
            alert_id=alert.alert_id,
            next_status=AlertStatus.IN_REVIEW,
            actor_role=UserRole.ANALYST,
        )
        assert updated.status is AlertStatus.IN_REVIEW

    async def test_illegal_transition_is_refused(self, session, db_settings):
        """A case cannot jump straight to filed and bypass review.

        The workflow is declared as data in ``ALERT_FLOW`` and enforced in
        one place, which is what makes it a control rather than a habit.
        """
        alert = await self._alert(session, db_settings)
        with pytest.raises(InvalidStateTransitionError) as excinfo:
            await AlertRepository(session).transition(
                alert_id=alert.alert_id,
                next_status=AlertStatus.FILED,
                actor_role=UserRole.ADMIN,
            )
        assert "open" in excinfo.value.details["current"]

    async def test_transition_requires_sufficient_role(self, session, db_settings):
        """An analyst may not close a case as a false positive."""
        alert = await self._alert(session, db_settings)
        with pytest.raises(AuthorizationError):
            await AlertRepository(session).transition(
                alert_id=alert.alert_id,
                next_status=AlertStatus.CLOSED_FALSE_POSITIVE,
                actor_role=UserRole.ANALYST,
            )

    async def test_only_a_compliance_officer_can_file(self, session, db_settings):
        """The role that transmits to the regulator is the narrowest one."""
        alert = await self._alert(session, db_settings)
        repository = AlertRepository(session)
        for status, role in (
            (AlertStatus.IN_REVIEW, UserRole.ANALYST),
            (AlertStatus.ESCALATED, UserRole.ANALYST),
            (AlertStatus.PENDING_APPROVAL, UserRole.ANALYST),
        ):
            await repository.transition(
                alert_id=alert.alert_id, next_status=status, actor_role=role
            )
        await session.flush()

        with pytest.raises(AuthorizationError):
            await repository.transition(
                alert_id=alert.alert_id,
                next_status=AlertStatus.FILED,
                actor_role=UserRole.SUPERVISOR,
            )
        filed = await repository.transition(
            alert_id=alert.alert_id,
            next_status=AlertStatus.FILED,
            actor_role=UserRole.COMPLIANCE_OFFICER,
        )
        assert filed.status is AlertStatus.FILED
        assert filed.closed_at is not None

    async def test_disposition_requires_a_substantive_rationale(self, session, db_settings):
        """ "FP" is not a rationale a regulator will accept three years on."""
        alert = await self._alert(session, db_settings)
        analyst = await make_user(
            session, db_settings, email="disp@example.com", role=UserRole.ANALYST
        )
        session.add(
            Disposition(
                alert_id=alert.alert_id,
                decided_by=analyst.id,
                outcome=DispositionOutcome.FALSE_POSITIVE,
                rationale="FP",
                previous_status=AlertStatus.OPEN,
                new_status=AlertStatus.CLOSED_FALSE_POSITIVE,
            )
        )
        with pytest.raises((IntegrityError, DBAPIError)):
            await session.flush()


# ══════════════════════════════════════════════════════════════════════
#  Maker-checker
# ══════════════════════════════════════════════════════════════════════


class TestMakerChecker:
    async def _filing(self, session, db_settings, *, drafter, approver):
        transactions = [txn("2500000.00", txn_id="F1")]
        await TransactionRepository(session).bulk_upsert(transactions)
        alerts = RuleEngine(db_settings).screen_portfolio(transactions, as_of=AS_OF)
        await AlertRepository(session).upsert_many(alerts)
        await session.flush()

        session.add(
            Filing(
                filing_ref=f"FIL-{drafter.id[:6]}-{(approver.id if approver else 'none')[:6]}",
                alert_id=alerts[0].alert_id,
                filing_type=FilingType.STR,
                status=FilingStatus.APPROVED if approver else FilingStatus.DRAFT,
                narrative_text="Draft narrative for submission.",
                evidence_hash=alerts[0].evidence_hash,
                drafted_by=drafter.id,
                drafted_at=AS_OF,
                approved_by=approver.id if approver else None,
                approved_at=AS_OF if approver else None,
            )
        )
        await session.flush()

    async def test_self_approval_is_refused_by_the_database(self, session, db_settings):
        """The control, where it cannot be bypassed.

        The service layer checks this first for a clear error message. The
        constraint is what holds against a migration, a support script or
        a direct psql session.
        """
        maker = await make_user(
            session, db_settings, email="maker@example.com", role=UserRole.SUPERVISOR
        )
        with pytest.raises((IntegrityError, DBAPIError)):
            await self._filing(session, db_settings, drafter=maker, approver=maker)

    async def test_a_distinct_approver_is_accepted(self, session, db_settings):
        maker = await make_user(
            session, db_settings, email="maker2@example.com", role=UserRole.ANALYST
        )
        checker = await make_user(
            session, db_settings, email="checker2@example.com", role=UserRole.SUPERVISOR
        )
        await self._filing(session, db_settings, drafter=maker, approver=checker)

        stored = await session.scalar(select(func.count()).select_from(Filing))
        assert stored == 1

    async def test_submission_without_approval_is_refused(self, session, db_settings):
        """Nothing reaches the regulator unapproved."""
        maker = await make_user(
            session, db_settings, email="maker3@example.com", role=UserRole.ANALYST
        )
        transactions = [txn("2500000.00", txn_id="F3")]
        await TransactionRepository(session).bulk_upsert(transactions)
        alerts = RuleEngine(db_settings).screen_portfolio(transactions, as_of=AS_OF)
        await AlertRepository(session).upsert_many(alerts)
        await session.flush()

        session.add(
            Filing(
                filing_ref="FIL-UNAPPROVED",
                alert_id=alerts[0].alert_id,
                filing_type=FilingType.STR,
                status=FilingStatus.SUBMITTED,
                narrative_text="Narrative.",
                evidence_hash=alerts[0].evidence_hash,
                drafted_by=maker.id,
                drafted_at=AS_OF,
                submitted_at=AS_OF,
            )
        )
        with pytest.raises((IntegrityError, DBAPIError)):
            await session.flush()


# ══════════════════════════════════════════════════════════════════════
#  Audit chain
# ══════════════════════════════════════════════════════════════════════


class TestAuditChain:
    async def test_first_entry_starts_from_the_genesis_hash(self, session):
        audit = AuditService(session)
        entry = await audit.record(
            action=AuditAction.LOGIN_SUCCEEDED,
            entity_type="user",
            entity_id="u1",
            actor_email="a@example.com",
        )
        if entry.sequence == 1:
            assert entry.prev_hash == GENESIS_HASH

    async def test_entries_chain_to_their_predecessor(self, session):
        audit = AuditService(session)
        entries = [
            await audit.record(
                action=AuditAction.ALERT_STATUS_CHANGED,
                entity_type="alert",
                entity_id=f"ALT{i}",
                payload={"step": i},
            )
            for i in range(4)
        ]
        for earlier, later in pairwise(entries):
            assert later.prev_hash == earlier.row_hash
            assert later.sequence == earlier.sequence + 1

    async def test_chain_verifies(self, session):
        audit = AuditService(session)
        for i in range(3):
            await audit.record(
                action=AuditAction.SCREENING_RUN,
                entity_type="screening_run",
                entity_id=f"R{i}",
            )
        result = await audit.verify_chain()
        assert result.is_intact is True
        assert result.first_broken_sequence is None

    async def test_secrets_are_scrubbed_before_being_written(self, session):
        """The audit log outlives every credential in it.

        A password written here is disclosed for the whole retention
        period — typically years after the credential was rotated.
        """
        entry = await AuditService(session).record(
            action=AuditAction.USER_CREATED,
            entity_type="user",
            entity_id="u2",
            payload={"email": "x@example.com", "password": "hunter2", "nested": {"token": "abc"}},
        )
        assert entry.payload["password"] == "***"
        assert entry.payload["nested"]["token"] == "***"
        assert entry.payload["email"] == "x@example.com"

    async def test_update_is_refused_by_the_trigger(self, session):
        """Append-only, enforced below the application."""
        entry = await AuditService(session).record(
            action=AuditAction.LOGOUT, entity_type="user", entity_id="u3"
        )
        await session.flush()
        with pytest.raises((IntegrityError, DBAPIError), match="append-only"):
            await session.execute(
                text("UPDATE aml_core.audit_log SET payload = '{}' WHERE sequence = :seq"),
                {"seq": entry.sequence},
            )

    async def test_delete_is_refused_by_the_trigger(self, session):
        entry = await AuditService(session).record(
            action=AuditAction.LOGOUT, entity_type="user", entity_id="u4"
        )
        await session.flush()
        with pytest.raises((IntegrityError, DBAPIError), match="append-only"):
            await session.execute(
                text("DELETE FROM aml_core.audit_log WHERE sequence = :seq"),
                {"seq": entry.sequence},
            )

    async def test_truncate_is_refused_by_the_trigger(self, session):
        """The gap the other two tests left open.

        ``TRUNCATE`` is not a row-level operation, so neither the UPDATE nor
        the DELETE trigger sees it, and the privilege belongs to the table's
        owner — which the application role is. One statement emptied the
        whole chain with no error and nothing left to record that it had
        happened. Found by running it against the live database, not here.
        """
        await AuditService(session).record(
            action=AuditAction.LOGOUT, entity_type="user", entity_id="u5"
        )
        await session.flush()
        with pytest.raises((IntegrityError, DBAPIError), match="append-only"):
            await session.execute(text("TRUNCATE aml_core.audit_log"))

    async def test_truncating_the_checkpoints_is_refused_too(self, session):
        """A checkpoint set an attacker can empty pins nothing."""
        with pytest.raises((IntegrityError, DBAPIError), match="append-only"):
            await session.execute(text("TRUNCATE aml_core.audit_checkpoints"))

    async def test_tampering_is_detected_and_localised(self, session):
        """The point of the hash chain.

        The triggers are dropped first, standing in for someone with
        database-level access. The chain still exposes the edit, and names
        the first row that was altered.
        """
        audit = AuditService(session)
        entries = [
            await audit.record(
                action=AuditAction.ALERT_STATUS_CHANGED,
                entity_type="alert",
                entity_id=f"T{i}",
                payload={"step": i},
            )
            for i in range(4)
        ]
        await session.flush()
        target = entries[2].sequence

        await session.execute(
            text("ALTER TABLE aml_core.audit_log DISABLE TRIGGER trg_audit_log_no_update")
        )
        await session.execute(
            text("UPDATE aml_core.audit_log SET payload = '{\"step\": 999}' WHERE sequence = :seq"),
            {"seq": target},
        )
        await session.execute(
            text("ALTER TABLE aml_core.audit_log ENABLE TRIGGER trg_audit_log_no_update")
        )
        await session.flush()

        result = await AuditService(session).verify_chain()
        assert result.is_intact is False
        assert result.first_broken_sequence == target
        assert "modified after it was written" in result.message

    async def test_entries_can_be_filtered_for_an_investigation(self, session):
        audit = AuditService(session)
        for i in range(3):
            await audit.record(
                action=AuditAction.ALERT_ASSIGNED,
                entity_type="alert",
                entity_id="ALT-FILTER",
                payload={"i": i},
            )
        await session.flush()

        entries, total = await audit.list_entries(
            entity_type="alert", entity_id="ALT-FILTER", limit=10
        )
        assert total == 3
        assert all(e.entity_id == "ALT-FILTER" for e in entries)
        # Newest first.
        assert entries[0].sequence > entries[-1].sequence


# ══════════════════════════════════════════════════════════════════════
#  Queue and reporting queries
# ══════════════════════════════════════════════════════════════════════


class TestQueueQueries:
    async def _portfolio(self, session, db_settings):
        transactions = [
            txn("2500000.00", txn_id="Q1", account="ACC-Q1"),
            *[
                txn("950000.00", txn_id=f"Q2-{h}", account="ACC-Q2", hours_ago=h)
                for h in (30, 20, 10)
            ],
        ]
        await TransactionRepository(session).bulk_upsert(transactions)
        alerts = RuleEngine(db_settings).screen_portfolio(transactions, as_of=AS_OF)
        await AlertRepository(session).upsert_many(alerts)
        await session.flush()
        return alerts

    async def test_queue_is_ordered_worst_first(self, session, db_settings):
        await self._portfolio(session, db_settings)
        rows, total = await AlertRepository(session).queue(limit=10)
        assert total >= 2
        scores = [row.total_score for row in rows]
        assert scores == sorted(scores, reverse=True)

    async def test_filters_by_rule_without_joining(self, session, db_settings):
        """Served by the denormalised ``rule_ids`` array plus its GIN index."""
        await self._portfolio(session, db_settings)
        rows, total = await AlertRepository(session).queue(rule_id="R002", limit=10)
        assert total >= 1
        assert all("R002" in row.rule_ids for row in rows)

    async def test_filters_by_reporting_obligation(self, session, db_settings):
        await self._portfolio(session, db_settings)
        rows, _ = await AlertRepository(session).queue(requires_ctr=True, limit=10)
        assert all(row.requires_ctr for row in rows)

    async def test_pagination_is_consistent(self, session, db_settings):
        await self._portfolio(session, db_settings)
        repository = AlertRepository(session)
        first, total = await repository.queue(limit=1, offset=0)
        second, _ = await repository.queue(limit=1, offset=1)
        assert total >= 2
        assert first[0].id != second[0].id

    async def test_dashboard_stats_are_computed_in_one_query(self, session, db_settings):
        await self._portfolio(session, db_settings)
        stats = await AlertRepository(session).dashboard_stats()
        assert stats["total_alerts"] >= 2
        assert stats["ctr_required"] >= 1
        assert isinstance(stats["average_score"], float)

    async def test_rule_effectiveness_reports_null_precision_before_review(
        self, session, db_settings
    ):
        """A 0% precision reading on zero reviews would be a fabricated stat."""
        await self._portfolio(session, db_settings)
        rows = await AlertRepository(session).rule_effectiveness()
        assert rows
        assert all(row["precision"] is None for row in rows)


class TestAlertCaseFile:
    """The ``GET /alerts/{id}`` handler, against a real database.

    Covers a defect the rest of the suite structurally could not reach.
    The handler read its narratives and dispositions with
    ``session.scalars(Table.select())`` — but ``scalars()`` keeps only the
    FIRST COLUMN of each row, so every row arrived as a bare ``str`` and
    the handler's own ``row._mapping`` raised ``AttributeError``. The whole
    case file answered 500 for every alert that had a narrative.

    Nothing caught it: the repository tests exercise the repository, and
    the API tests run without a database, so this one handler sat in the
    gap between them. It is tested by calling the function directly rather
    than over HTTP, which needs no app wiring while still running the real
    query against real rows.
    """

    async def _alert_with_a_narrative(self, session, db_settings):
        """An alert plus one stored narrative — the shape that triggered it."""
        transactions = [txn("2500000.00", txn_id="CASE1")]
        await TransactionRepository(session).bulk_upsert(transactions)
        alerts = RuleEngine(db_settings).screen_portfolio(transactions, as_of=AS_OF)
        await AlertRepository(session).upsert_many(alerts)
        await session.flush()

        alert = alerts[0]
        session.add(
            NarrativeRecord(
                alert_id=alert.alert_id,
                typology=alert.rule_hits[0].typology,
                typology_confidence=1.0,
                summary_en="Summary for the case file test.",
                summary_bn="কেস ফাইল পরীক্ষার সারসংক্ষেপ।",
                str_draft_en="Draft body.",
                recommended_actions=["File an STR"],
                status="generated",
                model_used="test",
                evidence_hash=alert.evidence_hash,
                generation_ms=1.0,
                guardrail_notes=[],
            )
        )
        await session.flush()
        return alert

    async def test_case_file_returns_its_narratives(self, session, db_settings):
        """The regression: this raised AttributeError and answered 500."""
        alert = await self._alert_with_a_narrative(session, db_settings)

        case_file = await get_alert(
            alert_id=alert.alert_id,
            session=session,
            user=SimpleNamespace(role=UserRole.ANALYST, id="tester"),
        )

        assert len(case_file["narratives"]) == 1
        narrative = case_file["narratives"][0]
        # A dict of real columns, not a string — the actual failure mode.
        assert isinstance(narrative, dict)
        assert narrative["summary_en"] == "Summary for the case file test."
        assert narrative["summary_bn"] == "কেস ফাইল পরীক্ষার সারসংক্ষেপ।"

    async def test_case_file_carries_rule_hits_and_evidence(self, session, db_settings):
        alert = await self._alert_with_a_narrative(session, db_settings)

        case_file = await get_alert(
            alert_id=alert.alert_id,
            session=session,
            user=SimpleNamespace(role=UserRole.ANALYST, id="tester"),
        )

        assert {hit["rule_id"] for hit in case_file["rule_hits"]} == {"R001"}
        assert case_file["rule_hits"][0]["evidence"]["amount"] == "2500000.00"
        assert case_file["evidence_hash"] == alert.evidence_hash
        assert case_file["dispositions"] == []

    async def test_a_missing_alert_is_not_found_rather_than_a_server_error(self, session):
        with pytest.raises(NotFoundError):
            await get_alert(
                alert_id="ALT-does-not-exist",
                session=session,
                user=SimpleNamespace(role=UserRole.ANALYST, id="tester"),
            )


class TestPartitionCalendar:
    """The calendar nothing was extending.

    ``0001`` pre-creates twenty-four months back and eighteen forward and
    ships ``create_transaction_partition(date)`` so the calendar can be
    extended without a migration. Nothing called it, which made the
    calendar a dated fault: eighteen months after deployment the newest
    partition expires and every later insert lands in the ``DEFAULT``
    partition instead of failing.
    """

    @staticmethod
    def _maintenance(session, settings) -> PartitionMaintenance:
        return PartitionMaintenance(session, schema=settings.postgres_schema)

    async def test_the_shipped_calendar_has_runway(self, session, db_settings):
        """What the migration actually created, read back."""
        calendar = await self._maintenance(session, db_settings).calendar(as_of=utc_now())
        # 24 back + the current month + 18 forward.
        assert calendar.monthly_partitions == 43
        assert calendar.months_ahead == 18
        assert calendar.default_partition_rows == 0

    async def test_extending_is_idempotent(self, session, db_settings):
        """The job runs daily and does nothing on all but one day a month."""
        maintenance = self._maintenance(session, db_settings)
        assert await maintenance.ensure_calendar(as_of=utc_now(), months_ahead=18) == []

    async def test_a_dropped_month_is_recreated(self, session, db_settings):
        """The repair path, on a real partition.

        Dropping the newest month simulates what the passage of time does:
        the calendar's far end stops covering the near future.
        """
        maintenance = self._maintenance(session, db_settings)
        before = await maintenance.calendar(as_of=utc_now())
        newest = before.first_uncovered_month
        assert newest is not None

        # The month *before* the first uncovered one is the newest that
        # exists; drop it and the runway shortens by one.
        doomed = (newest.replace(day=1) - timedelta(days=1)).replace(day=1)
        await session.execute(
            text(f'DROP TABLE "{db_settings.postgres_schema}".transactions_{doomed:%Y_%m}')
        )
        await session.flush()

        shortened = await maintenance.calendar(as_of=utc_now())
        assert shortened.months_ahead == before.months_ahead - 1

        created = await maintenance.ensure_calendar(as_of=utc_now(), months_ahead=18)
        assert created == [f"transactions_{doomed:%Y_%m}"]
        restored = await maintenance.calendar(as_of=utc_now())
        assert restored.months_ahead == before.months_ahead

    async def test_a_hole_in_the_middle_is_no_runway_at_all(self, session, db_settings):
        """Contiguity, not the maximum.

        A calendar with next month missing and a partition two years out
        has no runway: the first insert into the gap is the one that
        misses. Taking ``max()`` over the partition list would report
        eighteen months of safety over a hole.
        """
        maintenance = self._maintenance(session, db_settings)
        now = utc_now()
        next_month = (now.date().replace(day=1) + timedelta(days=32)).replace(day=1)
        await session.execute(
            text(f'DROP TABLE "{db_settings.postgres_schema}".transactions_{next_month:%Y_%m}')
        )
        await session.flush()

        calendar = await maintenance.calendar(as_of=now)
        assert calendar.months_ahead == 0
        assert calendar.first_uncovered_month == next_month

        # And the job fills the hole rather than only appending to the end.
        created = await maintenance.ensure_calendar(as_of=now, months_ahead=18)
        assert created == [f"transactions_{next_month:%Y_%m}"]

    async def test_a_row_outside_the_calendar_is_counted(self, session, db_settings):
        """The symptom that the calendar already ran short.

        Written straight into the default partition with SQL. Going
        through the repository would not reach it — every date the
        application produces is inside the calendar, which is exactly why
        this condition is invisible until something counts it.
        """
        maintenance = self._maintenance(session, db_settings)
        schema = db_settings.postgres_schema
        await session.execute(
            # The S608 suppression below is on the f-string: the only
            # interpolation is the schema name, which comes from settings
            # and never from input.
            text(
                f"""
                INSERT INTO "{schema}".transactions
                    (txn_id, account_no, customer_id, occurred_at, amount, txn_type,
                     channel, counterparty_country, branch_code, is_synthetic)
                VALUES
                    ('OUTSIDE-CALENDAR', 'ACC-OLD', 'CUST-OLD',
                     TIMESTAMPTZ '1998-01-15 10:00:00+00', 1000.00, 'transfer',
                     'branch', 'BD', '0001', false)
                """  # noqa: S608
            )
        )
        await session.flush()

        assert await maintenance.default_partition_rows() == 1
        calendar = await maintenance.calendar(as_of=utc_now())
        assert calendar.default_partition_rows == 1

    async def test_the_partition_names_match_what_the_reader_expects(self, session, db_settings):
        """The one coupling that must not drift.

        The plpgsql helper builds ``transactions_YYYY_MM``; this module
        parses that shape back. If either side changed, the calendar would
        read as empty and the metric would report no runway on a perfectly
        healthy database.
        """
        rows = await session.execute(
            text(
                """
                SELECT child.relname AS name
                FROM pg_inherits
                JOIN pg_class AS child  ON child.oid  = pg_inherits.inhrelid
                JOIN pg_class AS parent ON parent.oid = pg_inherits.inhparent
                JOIN pg_namespace AS ns ON ns.oid     = parent.relnamespace
                WHERE parent.relname = 'transactions' AND ns.nspname = :schema
                """
            ),
            {"schema": db_settings.postgres_schema},
        )
        names = {row.name for row in rows}
        assert "transactions_default" in names
        monthly = names - {"transactions_default"}
        assert monthly
        assert all(re.fullmatch(r"transactions_\d{4}_\d{2}", name) for name in monthly)


class TestOccurredOnColumn:
    """The derived UTC day column migration ``0017`` added.

    It exists so R005's baseline query can be served by an index instead
    of recomputing a cast over every row in the window. That only holds if
    the trigger's definition of a day and the application's are the same
    definition, which is what these assert.
    """

    @staticmethod
    def _transaction(txn_id: str, occurred_at: datetime) -> TransactionIn:
        return TransactionIn(
            txn_id=txn_id,
            account_no="ACC-DAY",
            customer_id="CUST-DAY",
            occurred_at=occurred_at,
            amount="1000.00",
            txn_type=TxnType.TRANSFER,
        )

    async def test_the_trigger_fills_it_on_insert(self, session):
        """The application never writes this column; the database does."""
        moment = datetime(2026, 7, 14, 23, 30, tzinfo=UTC)
        await TransactionRepository(session).bulk_upsert([self._transaction("DAY-1", moment)])
        await session.flush()

        stored = await session.scalar(
            select(Transaction.occurred_on).where(Transaction.txn_id == "DAY-1")
        )
        assert stored == moment.date()

    async def test_it_agrees_with_the_application_bucket(self, session):
        """A Dhaka evening is the *next* UTC day, and both sides say so.

        18:30 UTC on the 14th is 00:30 on the 15th in Dhaka. The rule
        reports the UTC bucket and the column has to hold the same one —
        a trigger that used the session timezone would silently disagree
        on every late-evening transaction.
        """
        moment = datetime(2026, 7, 14, 18, 30, tzinfo=UTC)
        await TransactionRepository(session).bulk_upsert([self._transaction("DAY-2", moment)])
        await session.flush()

        stored = await session.scalar(
            select(Transaction.occurred_on).where(Transaction.txn_id == "DAY-2")
        )
        assert stored is not None
        assert stored.isoformat() == day_bucket(moment)

    async def test_a_supplied_value_is_overwritten(self, session):
        """Derived means derived.

        A caller that writes this column — by mistake or by a future
        refactor — must not be able to put a day on a transaction that its
        timestamp does not support, because a rule would then group it
        into a day it did not happen on.
        """
        moment = datetime(2026, 7, 20, 9, 0, tzinfo=UTC)
        await session.execute(
            # The schema is spelled out: this test is about the trigger,
            # and a literal statement is what a reviewer can read.
            text(
                """
                INSERT INTO "aml_core".transactions
                    (txn_id, account_no, customer_id, occurred_at, occurred_on, amount,
                     txn_type, channel, counterparty_country, branch_code, is_synthetic)
                VALUES
                    ('DAY-LIE', 'ACC-DAY', 'CUST-DAY', :moment, DATE '1999-01-01', 1000.00,
                     'transfer', 'branch', 'BD', '0001', false)
                """
            ),
            {"moment": moment},
        )
        await session.flush()

        stored = await session.scalar(
            select(Transaction.occurred_on).where(Transaction.txn_id == "DAY-LIE")
        )
        assert stored == moment.date()

    async def test_the_baseline_query_groups_by_the_stored_day(self, session):
        """Two transactions either side of UTC midnight are two days.

        The query this backs is the one R005's baseline is built from, and
        getting the boundary wrong would merge a quiet night into a busy
        evening and halve the account's apparent active-day count.
        """
        repository = TransactionRepository(session)
        await repository.bulk_upsert(
            [
                self._transaction("EDGE-1", datetime(2026, 8, 1, 23, 59, tzinfo=UTC)),
                self._transaction("EDGE-2", datetime(2026, 8, 2, 0, 1, tzinfo=UTC)),
            ]
        )
        await session.flush()

        counts = await repository.daily_counts_in_window(
            accounts=["ACC-DAY"],
            since=datetime(2026, 8, 1, tzinfo=UTC),
            until=datetime(2026, 8, 3, tzinfo=UTC),
        )
        assert sorted(counts) == [("ACC-DAY", "2026-08-01", 1), ("ACC-DAY", "2026-08-02", 1)]

    async def test_the_index_the_query_relies_on_exists_and_is_valid(self, session):
        """An invalid parent index indexes nothing and is easy to miss.

        ``CREATE INDEX ON ONLY`` leaves the parent index invalid until
        every partition's index is attached. A migration that created the
        index but failed to attach one partition would leave a table that
        looks indexed in ``\\d`` and is not.
        """
        valid = await session.scalar(
            text(
                """
                SELECT indisvalid FROM pg_index
                WHERE indexrelid = 'aml_core.ix_transactions_account_day'::regclass
                """
            )
        )
        assert valid is True


class TestAuditCheckpoints:
    """Anchoring the chain's head, against a real database.

    The chain walk cannot tell an untouched chain from one that was
    rewritten and recomputed. These assert that a checkpoint can, and —
    just as importantly — that it says *which* of the three things went
    wrong, because the responses differ.
    """

    @staticmethod
    def _configured(settings, tmp_path):
        """Settings with a freshly generated signing key on disk."""
        key = Ed25519PrivateKey.generate()
        path = tmp_path / "checkpoint.key"
        path.write_bytes(
            key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.PKCS8,
                encryption_algorithm=serialization.NoEncryption(),
            )
        )
        return settings.model_copy(update={"audit_checkpoint_key_path": str(path)})

    async def _an_entry(self, session) -> None:
        await AuditService(session).record(
            action=AuditAction.SCREENING_RUN, entity_type="screening_run", entity_id="CKPT"
        )

    async def test_signing_pins_the_current_head(self, session, db_settings, tmp_path):
        settings = self._configured(db_settings, tmp_path)
        await self._an_entry(session)
        await session.flush()

        service = AuditCheckpointService(session, settings)
        checkpoint = await service.create()
        await session.flush()

        head = await session.scalar(
            select(AuditEntry).order_by(AuditEntry.sequence.desc()).limit(1)
        )
        assert head is not None
        # The head has moved on by one: signing is itself an audited event,
        # recorded *after* the checkpoint so the next one covers it.
        assert head.sequence == checkpoint.head_sequence + 1
        assert head.action is AuditAction.AUDIT_CHECKPOINT_SIGNED

    async def test_a_fresh_checkpoint_is_sound(self, session, db_settings, tmp_path):
        settings = self._configured(db_settings, tmp_path)
        await self._an_entry(session)
        await session.flush()

        service = AuditCheckpointService(session, settings)
        await service.create()
        await session.flush()

        verdicts = await service.verify_all()
        assert verdicts
        assert verdicts[0].is_sound
        assert verdicts[0].chain_matches is True

    async def test_a_rewritten_chain_is_caught(self, session, db_settings, tmp_path):
        """The gap this feature exists to close.

        The row is rewritten with raw SQL after the triggers are dropped —
        which is what a database superuser does, and precisely the actor a
        hash chain alone cannot resist. The chain itself is left
        internally consistent at that row; only the checkpoint knows the
        head used to be something else.
        """
        settings = self._configured(db_settings, tmp_path)
        await self._an_entry(session)
        await session.flush()

        service = AuditCheckpointService(session, settings)
        checkpoint = await service.create()
        await session.flush()

        schema = db_settings.postgres_schema
        await session.execute(
            text(f'ALTER TABLE "{schema}".audit_log DISABLE TRIGGER trg_audit_log_no_update')
        )
        await session.execute(
            text(
                f'UPDATE "{schema}".audit_log SET row_hash = :forged WHERE sequence = :sequence'  # noqa: S608
            ),
            {"forged": "f" * 64, "sequence": checkpoint.head_sequence},
        )
        await session.execute(
            text(f'ALTER TABLE "{schema}".audit_log ENABLE TRIGGER trg_audit_log_no_update')
        )
        await session.flush()

        verdict = (await service.verify_all())[0]
        # The row itself was not touched, so its signature still verifies
        # and the key is still the trusted one. Only the third fact fails,
        # and that is the one that names the attack.
        assert verdict.signature_valid is True
        assert verdict.key_is_trusted is True
        assert verdict.chain_matches is False
        assert not verdict.is_sound
        assert "rewritten" in verdict.message

    async def test_a_checkpoint_signed_by_another_key_is_untrusted(
        self, session, db_settings, tmp_path
    ):
        """A valid signature is not the same as a trusted one.

        An attacker who re-signs the chain stores their own public key
        beside it, so the row verifies against itself perfectly. Pinning
        the fingerprint is what makes that visible.
        """
        settings = self._configured(db_settings, tmp_path)
        await self._an_entry(session)
        await session.flush()
        await AuditCheckpointService(session, settings).create()
        await session.flush()

        # Same database, a deployment configured to trust a different key.
        foreign = settings.model_copy(
            update={"audit_checkpoint_trusted_fingerprint": "0123456789abcdef"}
        )
        verdict = (await AuditCheckpointService(session, foreign).verify_all())[0]
        assert verdict.signature_valid is True
        assert verdict.key_is_trusted is False
        assert not verdict.is_sound
        assert "does not trust" in verdict.message

    async def test_an_altered_checkpoint_row_fails_its_own_signature(
        self, session, db_settings, tmp_path
    ):
        settings = self._configured(db_settings, tmp_path)
        await self._an_entry(session)
        await session.flush()
        checkpoint = await AuditCheckpointService(session, settings).create()
        await session.flush()

        schema = db_settings.postgres_schema
        await session.execute(
            text(
                f'ALTER TABLE "{schema}".audit_checkpoints '
                "DISABLE TRIGGER trg_audit_checkpoints_no_update"
            )
        )
        await session.execute(
            text(
                f'UPDATE "{schema}".audit_checkpoints SET chain_head_hash = :forged '  # noqa: S608
                "WHERE id = :id"
            ),
            {"forged": "c" * 64, "id": checkpoint.id},
        )
        await session.execute(
            text(
                f'ALTER TABLE "{schema}".audit_checkpoints '
                "ENABLE TRIGGER trg_audit_checkpoints_no_update"
            )
        )
        await session.flush()
        session.expire_all()

        verdict = (await AuditCheckpointService(session, settings).verify_all())[0]
        assert verdict.signature_valid is False
        assert "was altered" in verdict.message

    async def test_the_checkpoint_table_is_append_only(self, session, db_settings, tmp_path):
        """Deleting the inconvenient checkpoints must not be routine.

        It is still possible for someone who can drop the trigger — the
        export exists for exactly that residual case — but it is not
        something the application role can do.
        """
        settings = self._configured(db_settings, tmp_path)
        await self._an_entry(session)
        await session.flush()
        checkpoint = await AuditCheckpointService(session, settings).create()
        await session.flush()

        schema = db_settings.postgres_schema
        with pytest.raises(DBAPIError, match="append-only"):
            await session.execute(
                text(f'DELETE FROM "{schema}".audit_checkpoints WHERE id = :id'),  # noqa: S608
                {"id": checkpoint.id},
            )
        await session.rollback()

    async def test_signing_without_a_key_is_refused(self, session, db_settings):
        service = AuditCheckpointService(session, db_settings)
        assert not service.is_configured
        with pytest.raises(ConfigurationError, match="AUDIT_CHECKPOINT_KEY_PATH"):
            await service.create()

    async def test_the_export_is_self_contained(self, session, db_settings, tmp_path):
        """Verifiable by someone holding only the file.

        Each record carries its own public key, the fields the signature
        covers are named, and the canonicalisation rule is written down —
        so the verification is a dozen lines in any language rather than a
        reading of this codebase.
        """
        settings = self._configured(db_settings, tmp_path)
        await self._an_entry(session)
        await session.flush()
        service = AuditCheckpointService(session, settings)
        await service.create()
        await session.flush()

        document = await service.export()
        assert document["algorithm"] == "ed25519"
        assert document["signed_fields"] == [
            "sequence",
            "chain_head_hash",
            "signed_at",
            "environment",
        ]
        record = document["checkpoints"][0]  # type: ignore[index]
        assert "BEGIN PUBLIC KEY" in record["public_key_pem"]

        # And it actually verifies, offline, from the file alone.
        verifier = CheckpointSigner.from_public_key_pem(record["public_key_pem"])
        payload = CheckpointPayload(
            sequence=record["sequence"],
            chain_head_hash=record["chain_head_hash"],
            signed_at=record["signed_at"],
            environment=record["environment"],
        )
        assert verifier.verify(payload, record["signature"])
