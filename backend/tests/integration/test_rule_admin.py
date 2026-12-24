"""Rule administration against a real database.

These exercise the controls, not the happy path: who may author, who may
approve, what gets staged rather than applied, and whether the version
history stays resolvable by ``as_of`` afterwards. The rule *logic* is
already covered by seven hand-written suites; what is new here is the
machinery that decides which version of that logic runs.

Everything runs on the throwaway database the integration conftest builds
with the real migrations, so the seeded built-ins, the ``CHECK``
constraints and the partial unique indexes are all the live ones.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest
import pytest_asyncio

from src.audit.constants import AuditAction
from src.audit.service import AuditService
from src.auth.constants import UserRole
from src.auth.models import User
from src.auth.security import hash_password
from src.common.clock import utc_now
from src.exceptions import (
    AuthorizationError,
    ConflictError,
    MakerCheckerError,
    NotFoundError,
    ValidationError,
)
from src.screening.rule_constants import ChangeStatus, RuleScope
from src.screening.rule_repository import RuleRepository
from src.screening.rule_service import RuleService
from src.screening.rules.registry import rule_ids
from tests.conftest import VELOCITY_DEFAULTS

pytestmark = [
    pytest.mark.integration,
    # The database fixtures are session-scoped, so these must share that
    # loop; a function-scoped loop closes the connection out from under
    # them and the teardown fails with "attached to a different loop".
    pytest.mark.asyncio(loop_scope="session"),
]

PASSWORD = "Str0ng#Passw0rd!"


def rule_service(session, settings) -> RuleService:
    return RuleService(RuleRepository(session), AuditService(session), settings)


async def make_user(session, settings, role: UserRole, email: str):
    """A real user row, because maker-checker compares user ids.

    Inserted directly rather than through ``AuthService``, which would pull
    in Redis for the login throttle — irrelevant here, where the user
    exists only to be an actor id on a change request. Stub objects would
    not do: the approver-is-not-requester rule is also a foreign key and a
    ``CHECK`` constraint, so these have to be rows.
    """
    user = User(
        email=email,
        full_name=email.split("@")[0],
        password_hash=hash_password(PASSWORD, settings),
        role=role,
        is_active=True,
        must_change_password=False,
    )
    session.add(user)
    await session.flush()
    return user


@pytest_asyncio.fixture(loop_scope="session")
async def admin(session, db_settings):
    return await make_user(session, db_settings, UserRole.ADMIN, "rule-admin@example.com")


@pytest_asyncio.fixture(loop_scope="session")
async def officer(session, db_settings):
    return await make_user(
        session, db_settings, UserRole.COMPLIANCE_OFFICER, "rule-officer@example.com"
    )


@pytest_asyncio.fixture(loop_scope="session")
async def analyst(session, db_settings):
    return await make_user(session, db_settings, UserRole.ANALYST, "rule-analyst@example.com")


# ══════════════════════════════════════════════════════════════════════
#  What the migration seeded
# ══════════════════════════════════════════════════════════════════════


class TestSeededBuiltIns:
    async def test_every_built_in_is_present_and_enabled(self, session, db_settings):
        rules = rule_service(session, db_settings)
        # Scoped to the built-ins: other suites in the same session may
        # have created custom rules against this database, and asserting a
        # global count would make this test depend on their order.
        builtins = [row for row in await rules.list_definitions() if row.is_builtin]
        assert [row.rule_id for row in builtins] == list(rule_ids())
        assert all(row.is_enabled for row in builtins)

    async def test_money_parameters_are_stored_as_exact_strings(self, session, db_settings):
        """Not JSON numbers.

        A threshold that round-trips through a float comes back as
        ``999999.9999999999`` and the comparison that was meant to be exact
        silently stops being so.
        """
        rules = rule_service(session, db_settings)
        definition = await rules.require_definition("R001")
        assert definition.parameters["ctr_threshold"] == str(db_settings.ctr_threshold)
        assert isinstance(definition.parameters["ctr_threshold"], str)

    async def test_each_built_in_has_an_open_version(self, session, db_settings):
        rules = rule_service(session, db_settings)
        versions = await rules.versions("R001")
        assert len(versions) == 1
        assert versions[0].version == 1
        assert versions[0].valid_to is None

    async def test_scope_filters_the_listing(self, session, db_settings):
        rules = rule_service(session, db_settings)
        enabled = {row.rule_id for row in await rules.list_definitions(RuleScope.ENABLED)}
        disabled = {row.rule_id for row in await rules.list_definitions(RuleScope.DISABLED)}
        assert enabled.isdisjoint(disabled)
        assert set(rule_ids()) <= enabled


# ══════════════════════════════════════════════════════════════════════
#  Who may author
# ══════════════════════════════════════════════════════════════════════


class TestAuthorisation:
    async def test_an_analyst_cannot_create_a_rule(self, session, db_settings, analyst):
        rules = rule_service(session, db_settings)
        with pytest.raises(AuthorizationError):
            await rules.create_rule(
                actor=analyst,
                template_id="cash_threshold",
                rule_name="Analyst's rule",
                description="",
                regulation_ref="",
                parameters={"ctr_threshold": "900000.00", "ctr_score": 25},
                reason="should not be allowed",
            )

    async def test_a_compliance_officer_cannot_author_either(self, session, db_settings, officer):
        """Approving and authoring are different privileges.

        An officer who could also author could write a rule and approve it
        themselves across two steps, which is the separation of duties
        defeated by patience rather than by permission.
        """
        rules = rule_service(session, db_settings)
        with pytest.raises(AuthorizationError):
            await rules.set_enabled(
                actor=officer, rule_id="R001", enabled=False, reason="not my job"
            )

    async def test_an_analyst_may_still_read(self, session, db_settings, analyst):
        """Reading is open on purpose: an alert must stay explainable."""
        rules = rule_service(session, db_settings)
        assert len(await rules.list_definitions()) >= 7


# ══════════════════════════════════════════════════════════════════════
#  Creating
# ══════════════════════════════════════════════════════════════════════


class TestCreate:
    async def test_a_custom_rule_takes_the_next_free_id_and_goes_live(
        self, session, db_settings, admin
    ):
        rules = rule_service(session, db_settings)
        definition, report = await rules.create_rule(
            actor=admin,
            template_id="cash_threshold",
            rule_name="Cash at 700k",
            description="A tighter local threshold.",
            regulation_ref="Internal — enhanced monitoring",
            parameters={"ctr_threshold": "700000.00", "ctr_score": 30},
            reason="Board asked for a tighter local limit",
        )
        # The custom range, not a specific id: another suite sharing this
        # database may already hold R100.
        assert definition.rule_id >= "R100"
        assert definition.is_enabled and not definition.is_builtin
        assert report.passed
        # Creating never queues: a new rule can only add alerts.
        pending, _ = await rules.change_requests(status=ChangeStatus.PENDING)
        assert definition.rule_id not in [row.rule_id for row in pending]

    async def test_the_check_report_is_stored_on_the_version(self, session, db_settings, admin):
        """A live rule must be able to show it was checked."""
        rules = rule_service(session, db_settings)
        definition, _ = await rules.create_rule(
            actor=admin,
            template_id="velocity_spike",
            rule_name="Velocity at 8",
            description="",
            regulation_ref="Internal",
            parameters={**VELOCITY_DEFAULTS, "velocity_max_txn_per_day": 8},
            reason="high-velocity retail segment",
        )
        versions = await rules.versions(definition.rule_id)
        report = versions[0].check_report
        assert report is not None
        assert report["passed"] is True
        assert report["backtest"]["accounts_screened"] > 0

    async def test_creating_writes_an_audit_entry(self, session, db_settings, admin):
        rules = rule_service(session, db_settings)
        audit = AuditService(session)
        definition, _ = await rules.create_rule(
            actor=admin,
            template_id="cash_threshold",
            rule_name="Audited rule",
            description="",
            regulation_ref="Internal",
            parameters={"ctr_threshold": "800000.00", "ctr_score": 25},
            reason="audit trail check",
        )
        entries, total = await audit.list_entries(entity_type="rule", entity_id=definition.rule_id)
        assert total >= 1
        entry = entries[0]
        # ``AuditEntryOut`` serialises the action to its value.
        assert entry.action == AuditAction.RULE_CREATED.value
        assert entry.payload["reason"] == "audit trail check"

    async def test_an_out_of_bounds_parameter_is_refused(self, session, db_settings, admin):
        rules = rule_service(session, db_settings)
        with pytest.raises(ValidationError):
            await rules.create_rule(
                actor=admin,
                template_id="cash_threshold",
                rule_name="Negative threshold",
                description="",
                regulation_ref="",
                parameters={"ctr_threshold": "-1.00", "ctr_score": 25},
                reason="nonsense",
            )

    async def test_a_float_money_value_is_refused(self, session, db_settings, admin):
        """JSON numbers never become money. See ``ParamSpec.coerce``."""
        rules = rule_service(session, db_settings)
        with pytest.raises(ValidationError):
            await rules.create_rule(
                actor=admin,
                template_id="cash_threshold",
                rule_name="Float threshold",
                description="",
                regulation_ref="",
                parameters={"ctr_threshold": 900000.01, "ctr_score": 25},
                reason="nonsense",
            )

    async def test_a_parameter_the_template_does_not_declare_is_refused(
        self, session, db_settings, admin
    ):
        """Otherwise a stored row could overwrite any setting at all."""
        rules = rule_service(session, db_settings)
        with pytest.raises(ValidationError) as caught:
            await rules.create_rule(
                actor=admin,
                template_id="cash_threshold",
                rule_name="Injection",
                description="",
                regulation_ref="",
                parameters={
                    "ctr_threshold": "900000.00",
                    "ctr_score": 25,
                    "jwt_secret_key": "stolen",
                },
                reason="nonsense",
            )
        assert "jwt_secret_key" in str(caught.value)

    async def test_a_missing_parameter_is_refused(self, session, db_settings, admin):
        """Half a configuration is not a rule."""
        rules = rule_service(session, db_settings)
        with pytest.raises(ValidationError):
            await rules.create_rule(
                actor=admin,
                template_id="structuring",
                rule_name="Partial",
                description="",
                regulation_ref="",
                parameters={"structuring_min_count": 3},
                reason="nonsense",
            )

    async def test_an_unknown_template_is_refused(self, session, db_settings, admin):
        rules = rule_service(session, db_settings)
        with pytest.raises(ValidationError):
            await rules.create_rule(
                actor=admin,
                template_id="not_a_template",
                rule_name="Ghost",
                description="",
                regulation_ref="",
                parameters={},
                reason="nonsense",
            )

    async def test_a_duplicate_rule_id_is_refused(self, session, db_settings, admin):
        rules = rule_service(session, db_settings)
        with pytest.raises(ConflictError):
            await rules.create_rule(
                actor=admin,
                template_id="cash_threshold",
                rule_name="Clash",
                description="",
                regulation_ref="",
                parameters={"ctr_threshold": "900000.00", "ctr_score": 25},
                reason="nonsense",
                rule_id="R001",
            )


# ══════════════════════════════════════════════════════════════════════
#  Tightening applies; loosening waits
# ══════════════════════════════════════════════════════════════════════


class TestUpdate:
    async def test_tightening_applies_immediately(self, session, db_settings, admin):
        """A lower cash threshold can only produce more alerts."""
        rules = rule_service(session, db_settings)
        proposal = await rules.propose_update(
            actor=admin,
            rule_id="R001",
            parameters={"ctr_threshold": "800000.00", "ctr_score": 25},
        )
        assert proposal.loosenings == []
        assert not proposal.needs_approval

        outcome = await rules.apply_or_stage(proposal, actor=admin, reason="tighter limit")
        definition = await rules.require_definition("R001")
        assert definition.parameters["ctr_threshold"] == "800000.00"
        assert definition.current_version == 2
        assert outcome is definition

    async def test_loosening_is_staged_not_applied(self, session, db_settings, admin):
        """The control that matters.

        Raising a reporting threshold stops alerts being raised at all, and
        nothing appears in any queue to reveal it. So it waits.
        """
        rules = rule_service(session, db_settings)
        proposal = await rules.propose_update(
            actor=admin,
            rule_id="R001",
            parameters={"ctr_threshold": "5000000.00", "ctr_score": 25},
        )
        assert proposal.needs_approval
        assert [row["parameter"] for row in proposal.loosenings] == ["ctr_threshold"]

        request = await rules.apply_or_stage(proposal, actor=admin, reason="regulator raised it")
        # Unchanged until somebody else agrees.
        definition = await rules.require_definition("R001")
        assert definition.parameters["ctr_threshold"] == str(db_settings.ctr_threshold)
        assert definition.current_version == 1
        assert request.status is ChangeStatus.PENDING

    async def test_removing_a_high_risk_country_counts_as_loosening(
        self, session, db_settings, admin
    ):
        """Direction is declared per parameter, not guessed from its name.

        Shortening a country list stops screening the countries dropped —
        a loosening even though no number went up.
        """
        rules = rule_service(session, db_settings)
        current = (await rules.require_definition("R003")).parameters["high_risk_countries"]
        shortened = ",".join(current.split(",")[:-1])
        proposal = await rules.propose_update(
            actor=admin,
            rule_id="R003",
            parameters={"high_risk_countries": shortened, "high_risk_score": 40},
        )
        assert proposal.needs_approval
        assert proposal.loosenings[0]["parameter"] == "high_risk_countries"

    async def test_adding_a_country_applies_at_once(self, session, db_settings, admin):
        rules = rule_service(session, db_settings)
        current = (await rules.require_definition("R003")).parameters["high_risk_countries"]
        proposal = await rules.propose_update(
            actor=admin,
            rule_id="R003",
            parameters={"high_risk_countries": f"{current},PK", "high_risk_score": 40},
        )
        assert not proposal.needs_approval

    async def test_a_no_op_update_is_refused(self, session, db_settings, admin):
        rules = rule_service(session, db_settings)
        definition = await rules.require_definition("R001")
        with pytest.raises(ValidationError):
            await rules.propose_update(
                actor=admin, rule_id="R001", parameters=dict(definition.parameters)
            )

    async def test_only_one_change_may_be_in_flight_per_rule(self, session, db_settings, admin):
        """Two pending changes would be applied in an order nobody chose."""
        rules = rule_service(session, db_settings)
        proposal = await rules.propose_update(
            actor=admin,
            rule_id="R001",
            parameters={"ctr_threshold": "5000000.00", "ctr_score": 25},
        )
        await rules.apply_or_stage(proposal, actor=admin, reason="first")
        with pytest.raises(ConflictError):
            await rules.propose_update(
                actor=admin,
                rule_id="R001",
                parameters={"ctr_threshold": "6000000.00", "ctr_score": 25},
            )

    async def test_an_unknown_rule_is_a_not_found(self, session, db_settings, admin):
        rules = rule_service(session, db_settings)
        with pytest.raises(NotFoundError):
            await rules.propose_update(actor=admin, rule_id="R999", rule_name="Ghost")


# ══════════════════════════════════════════════════════════════════════
#  Enable and disable
# ══════════════════════════════════════════════════════════════════════


class TestEnableDisable:
    async def test_disabling_requires_approval(self, session, db_settings, admin):
        rules = rule_service(session, db_settings)
        request = await rules.set_enabled(
            actor=admin, rule_id="R002", enabled=False, reason="false positive storm"
        )
        assert request.status is ChangeStatus.PENDING
        assert (await rules.require_definition("R002")).is_enabled is True
        # The loosening is spelled out for the approver to read.
        assert request.loosenings[0]["parameter"] == "is_enabled"

    async def test_disabling_without_a_reason_is_refused(self, session, db_settings, admin):
        rules = rule_service(session, db_settings)
        with pytest.raises(ValidationError):
            await rules.set_enabled(actor=admin, rule_id="R002", enabled=False, reason="   ")

    async def test_enabling_an_enabled_rule_is_a_conflict(self, session, db_settings, admin):
        rules = rule_service(session, db_settings)
        with pytest.raises(ConflictError):
            await rules.set_enabled(actor=admin, rule_id="R001", enabled=True, reason="already on")

    async def test_a_disabled_rule_stops_being_resolved(self, session, db_settings, admin, officer):
        """The end-to-end effect: approval, then absence from the rule set."""
        rules = rule_service(session, db_settings)
        request = await rules.set_enabled(
            actor=admin, rule_id="R006", enabled=False, reason="noise"
        )
        await rules.approve(actor=officer, request_id=request.id, reason="agreed, it is noise")

        in_force = await rules.bindings_in_force(utc_now() + timedelta(seconds=1))
        assert "R006" not in [binding.rule_id for binding in in_force]
        assert (await rules.require_definition("R006")).is_enabled is False

    async def test_re_enabling_applies_at_once(self, session, db_settings, admin, officer):
        rules = rule_service(session, db_settings)
        request = await rules.set_enabled(
            actor=admin, rule_id="R005", enabled=False, reason="noise"
        )
        await rules.approve(actor=officer, request_id=request.id, reason="agreed")
        definition = await rules.set_enabled(
            actor=admin, rule_id="R005", enabled=True, reason="tuned, bringing it back"
        )
        assert definition.is_enabled is True


# ══════════════════════════════════════════════════════════════════════
#  Maker-checker
# ══════════════════════════════════════════════════════════════════════


class TestMakerChecker:
    async def test_the_requester_cannot_approve_their_own_change(self, session, db_settings, admin):
        """An admin outranks the approver floor, and still may not."""
        rules = rule_service(session, db_settings)
        request = await rules.set_enabled(
            actor=admin, rule_id="R004", enabled=False, reason="too noisy"
        )
        with pytest.raises(MakerCheckerError):
            await rules.approve(actor=admin, request_id=request.id, reason="I agree with myself")

    async def test_an_analyst_cannot_approve(self, session, db_settings, admin, analyst):
        rules = rule_service(session, db_settings)
        request = await rules.set_enabled(
            actor=admin, rule_id="R004", enabled=False, reason="too noisy"
        )
        with pytest.raises(AuthorizationError):
            await rules.approve(actor=analyst, request_id=request.id, reason="sure")

    async def test_approval_applies_the_change_and_records_both_people(
        self, session, db_settings, admin, officer
    ):
        rules = rule_service(session, db_settings)
        proposal = await rules.propose_update(
            actor=admin,
            rule_id="R001",
            parameters={"ctr_threshold": "2000000.00", "ctr_score": 25},
        )
        request = await rules.apply_or_stage(proposal, actor=admin, reason="regulator raised it")
        definition = await rules.approve(
            actor=officer, request_id=request.id, reason="circular 2026/14 confirms it"
        )

        assert definition.parameters["ctr_threshold"] == "2000000.00"
        versions = await rules.versions("R001")
        newest = versions[0]
        # The maker is recorded as the author, the checker as the approver.
        assert newest.changed_by == admin.id
        assert newest.approved_by == officer.id
        assert newest.approved_at is not None

    async def test_rejection_leaves_the_rule_alone(self, session, db_settings, admin, officer):
        rules = rule_service(session, db_settings)
        request = await rules.set_enabled(
            actor=admin, rule_id="R007", enabled=False, reason="noisy"
        )
        decided = await rules.reject(
            actor=officer, request_id=request.id, reason="income mismatch is a board metric"
        )
        assert decided.status is ChangeStatus.REJECTED
        assert (await rules.require_definition("R007")).is_enabled is True

    async def test_a_decided_request_cannot_be_decided_twice(
        self, session, db_settings, admin, officer
    ):
        rules = rule_service(session, db_settings)
        request = await rules.set_enabled(
            actor=admin, rule_id="R007", enabled=False, reason="noisy"
        )
        await rules.reject(actor=officer, request_id=request.id, reason="no")
        with pytest.raises(ConflictError):
            await rules.approve(actor=officer, request_id=request.id, reason="changed my mind")

    async def test_approval_and_rejection_are_both_audited(
        self, session, db_settings, admin, officer
    ):
        rules = rule_service(session, db_settings)
        audit = AuditService(session)
        request = await rules.set_enabled(
            actor=admin, rule_id="R006", enabled=False, reason="noisy"
        )
        await rules.approve(actor=officer, request_id=request.id, reason="agreed")
        entries, _ = await audit.list_entries(entity_type="rule", entity_id="R006", limit=20)
        actions = [entry.action for entry in entries]
        assert AuditAction.RULE_CHANGE_REQUESTED.value in actions
        assert AuditAction.RULE_CHANGE_APPROVED.value in actions


# ══════════════════════════════════════════════════════════════════════
#  Versioning and as-of resolution
# ══════════════════════════════════════════════════════════════════════


class TestVersionHistory:
    async def test_an_update_opens_a_version_and_closes_the_previous_one(
        self, session, db_settings, admin
    ):
        rules = rule_service(session, db_settings)
        proposal = await rules.propose_update(
            actor=admin,
            rule_id="R001",
            parameters={"ctr_threshold": "900000.00", "ctr_score": 25},
        )
        await rules.apply_or_stage(proposal, actor=admin, reason="tighter")

        versions = await rules.versions("R001")
        assert [row.version for row in versions] == [2, 1]
        assert versions[0].valid_to is None
        assert versions[1].valid_to is not None
        # Half-open and contiguous: no instant falls in both or neither.
        assert versions[1].valid_to == versions[0].valid_from

    async def test_the_old_threshold_is_still_resolvable_at_its_own_time(
        self, session, db_settings, admin
    ):
        """What makes replay of a historical alert honest.

        Screening March's data must use March's threshold. If the resolver
        returned today's rules, retuning any rule would silently falsify
        every verdict it had already produced.
        """
        rules = rule_service(session, db_settings)
        before = utc_now()
        proposal = await rules.propose_update(
            actor=admin,
            rule_id="R001",
            parameters={"ctr_threshold": "900000.00", "ctr_score": 25},
        )
        await rules.apply_or_stage(proposal, actor=admin, reason="tighter")

        then = {b.rule_id: b for b in await rules.bindings_in_force(before)}
        now = {
            b.rule_id: b for b in await rules.bindings_in_force(utc_now() + timedelta(minutes=1))
        }
        assert then["R001"].params["ctr_threshold"] == db_settings.ctr_threshold
        assert now["R001"].params["ctr_threshold"] == Decimal("900000.00")

    async def test_stored_parameters_come_back_typed(self, session, db_settings):
        """``Decimal``, not the string the database holds.

        A rule body formats and compares its threshold as a number; a
        string reaching it raises deep inside evaluation.
        """
        rules = rule_service(session, db_settings)
        bindings = {b.rule_id: b for b in await rules.bindings_in_force(utc_now())}
        assert isinstance(bindings["R001"].params["ctr_threshold"], Decimal)
        assert isinstance(bindings["R002"].params["structuring_min_count"], int)

    async def test_bindings_are_ordered_by_rule_id(self, session, db_settings):
        """Hit order feeds the evidence hash, so it must never vary."""
        rules = rule_service(session, db_settings)
        ids = [b.rule_id for b in await rules.bindings_in_force(utc_now())]
        assert ids == sorted(ids)
