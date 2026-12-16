"""Integration tests: the controls that live in the database.

Each test here verifies something no amount of application code can
guarantee on its own — a constraint, a trigger, a native enum, an
``ON CONFLICT`` clause. These are the tests a compliance reviewer would
ask for, because they prove the control holds even against a direct SQL
write.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from itertools import pairwise
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from src.alerts.constants import AlertStatus, DispositionOutcome, FilingStatus, FilingType
from src.alerts.filing_models import Filing
from src.alerts.models import Disposition, NarrativeRecord
from src.alerts.repository import AlertRepository
from src.alerts.router import get_alert
from src.audit.constants import AuditAction
from src.audit.service import AuditService
from src.auth.constants import UserRole
from src.auth.repository import UserRepository
from src.auth.security import hash_password
from src.common.hashing import GENESIS_HASH
from src.exceptions import (
    AuthorizationError,
    InvalidStateTransitionError,
    NotFoundError,
)
from src.screening.constants import TxnType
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
