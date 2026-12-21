"""Threshold tuning over HTTP, against real alerts, hits and dispositions.

What only an integration test can establish here:

* the SQL actually groups what it claims to — precision per rule, from
  the *latest* disposition per alert, over alerts raised in the window;
* applying a recommendation really does go through rule administration,
  so a detection-reducing proposal comes back **staged**, not applied;
* a proposal whose rule has moved underneath it is refused rather than
  applied to a threshold nobody reviewed.

The alerts are planted directly rather than screened, because what is
under test is the feedback loop, not the engine: a planted hit with a
known figure in its evidence is the only way to assert the arithmetic
against a number the test chose.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import timedelta

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select, update

from src.alerts.constants import AlertStatus, DispositionOutcome
from src.alerts.models import Alert, Disposition, RuleHitRecord
from src.auth.constants import UserRole
from src.auth.dependencies import current_user
from src.auth.models import User
from src.auth.security import hash_password
from src.common.clock import utc_now
from src.config import Settings
from src.constants import RiskLevel, Typology
from src.database import build_engine, build_session_factory
from src.main import create_app
from src.screening.rule_models import RuleChangeRequest
from src.tuning.models import TuningRecommendation

pytestmark = [
    pytest.mark.integration,
    pytest.mark.asyncio(loop_scope="session"),
]

PASSWORD = "Str0ng#Passw0rd!"
PREFIX = "/api/v1/tuning"
ACCOUNT = "ACC-TUNING-001"
CUSTOMER = "CUS-TUNING-001"

#: Alert ids are 32 characters, derived from an evidence hash in the real
#: engine. These are planted, so they are simply distinct and obvious.
FALSE_POSITIVE_IDS = tuple(f"TUNEFP{index:026d}" for index in range(1, 9))
TRUE_POSITIVE_IDS = tuple(f"TUNETP{index:026d}" for index in range(1, 5))

#: The figures the planted hits carry. Every false positive sits at or
#: below 12 lakh; every true positive is far above it, so one threshold
#: separates them cleanly and the proposal is predictable.
FALSE_POSITIVE_AMOUNT = "1200000.00"
TRUE_POSITIVE_AMOUNT = "7500000.00"


@pytest_asyncio.fixture(scope="module", loop_scope="session", autouse=True)
async def _restore_single_admin(db_settings) -> AsyncIterator[None]:
    """Leave the administrator population as this module found it.

    The users created here are committed, so they outlive the per-test
    rollback — and a second active administrator makes the "the last
    administrator cannot be deactivated" guard in ``test_user_admin``
    untestable against the same database. They are deactivated rather
    than deleted because rule versions and recommendations reference them
    with ``ON DELETE RESTRICT``, which is the right constraint: an audit
    trail that can lose its actor is not one.
    """
    yield
    engine = build_engine(db_settings)
    factory = build_session_factory(engine)
    async with factory() as cleanup:
        await cleanup.execute(
            update(User).where(User.email.like("tuning-%@example.com")).values(is_active=False)
        )
        await cleanup.commit()
    await engine.dispose()


async def _user(session, settings: Settings, role: UserRole, email: str) -> User:
    existing = await session.scalar(select(User).where(User.email == email))
    if existing is not None:
        return existing
    user = User(
        email=email,
        full_name=email.split("@")[0],
        password_hash=hash_password(PASSWORD, settings),
        role=role,
        is_active=True,
        must_change_password=False,
    )
    session.add(user)
    await session.commit()
    return user


@pytest_asyncio.fixture(loop_scope="session")
async def tuning_admin(session, db_settings) -> User:
    return await _user(session, db_settings, UserRole.ADMIN, "tuning-admin@example.com")


@pytest_asyncio.fixture(loop_scope="session")
async def tuning_officer(session, db_settings) -> User:
    return await _user(
        session, db_settings, UserRole.COMPLIANCE_OFFICER, "tuning-officer@example.com"
    )


@pytest_asyncio.fixture(loop_scope="session")
async def tuning_analyst(session, db_settings) -> User:
    return await _user(session, db_settings, UserRole.ANALYST, "tuning-analyst@example.com")


@pytest_asyncio.fixture(loop_scope="session")
async def app(db_settings):
    application = create_app(db_settings)
    async with (
        application.router.lifespan_context(application),
        AsyncClient(
            transport=ASGITransport(app=application), base_url="http://testserver"
        ) as client,
    ):
        yield application, client
    application.dependency_overrides.clear()


def as_user(application, user: User) -> None:
    application.dependency_overrides[current_user] = lambda: user


@pytest_asyncio.fixture(loop_scope="session", autouse=True)
async def planted_history(db_settings, tuning_analyst) -> AsyncIterator[None]:
    """Twelve dispositioned R001 alerts, eight of them false positives.

    Committed, because the application under test opens its own sessions.
    Cleared afterwards so the rest of the suite sees the alert population
    it expects — these rows would otherwise change every per-rule count in
    the metrics tests.
    """
    engine = build_engine(db_settings)
    factory = build_session_factory(engine)
    async with factory() as setup:
        as_of = utc_now() - timedelta(days=1)
        for index, alert_id in enumerate(FALSE_POSITIVE_IDS + TRUE_POSITIVE_IDS):
            is_false_positive = alert_id in FALSE_POSITIVE_IDS
            amount = FALSE_POSITIVE_AMOUNT if is_false_positive else TRUE_POSITIVE_AMOUNT
            setup.add(
                Alert(
                    id=alert_id,
                    account_no=ACCOUNT,
                    customer_id=CUSTOMER,
                    as_of=as_of,
                    txn_ids=[f"TXN-TUNING-{index:04d}"],
                    rule_ids=["R001"],
                    total_score=25,
                    risk_level=RiskLevel.MEDIUM,
                    requires_ctr=True,
                    requires_str=False,
                    evidence_hash=f"{index:064d}",
                    status=AlertStatus.CLOSED_FALSE_POSITIVE
                    if is_false_positive
                    else AlertStatus.FILED,
                )
            )
            setup.add(
                RuleHitRecord(
                    alert_id=alert_id,
                    rule_id="R001",
                    rule_name="CTR Threshold Breach",
                    severity=RiskLevel.MEDIUM,
                    score=25,
                    typology=Typology.THRESHOLD_BREACH,
                    evidence={
                        "amount": amount,
                        "threshold": "1000000.00",
                        "txn_id": f"TXN-TUNING-{index:04d}",
                    },
                    regulation_ref="BFIU Circular — Cash Transaction Report (CTR)",
                )
            )
            setup.add(
                Disposition(
                    alert_id=alert_id,
                    decided_by=tuning_analyst.id,
                    outcome=DispositionOutcome.FALSE_POSITIVE
                    if is_false_positive
                    else DispositionOutcome.TRUE_POSITIVE,
                    rationale="Planted by the tuning integration suite for a known figure.",
                    previous_status=AlertStatus.IN_REVIEW,
                    new_status=AlertStatus.CLOSED_FALSE_POSITIVE
                    if is_false_positive
                    else AlertStatus.FILED,
                )
            )
        await setup.commit()

    yield

    async with factory() as cleanup:
        planted = list(FALSE_POSITIVE_IDS + TRUE_POSITIVE_IDS)
        await cleanup.execute(
            delete(TuningRecommendation).where(TuningRecommendation.rule_id == "R001")
        )
        await cleanup.execute(delete(Disposition).where(Disposition.alert_id.in_(planted)))
        await cleanup.execute(delete(RuleHitRecord).where(RuleHitRecord.alert_id.in_(planted)))
        await cleanup.execute(delete(RuleChangeRequest).where(RuleChangeRequest.rule_id == "R001"))
        await cleanup.execute(delete(Alert).where(Alert.id.in_(planted)))
        await cleanup.commit()
    await engine.dispose()


@pytest_asyncio.fixture(loop_scope="session")
async def fresh_recommendations(db_settings) -> AsyncIterator[None]:
    """R001 starts each test with no recommendation and nothing pending.

    The pending change request matters as much as the recommendation: a
    rule with a change already awaiting approval refuses a second one, by
    design, and a test about applying a recommendation would otherwise be
    testing that unrelated guard.
    """
    engine = build_engine(db_settings)
    factory = build_session_factory(engine)
    async with factory() as cleanup:
        await cleanup.execute(
            delete(TuningRecommendation).where(TuningRecommendation.rule_id == "R001")
        )
        await cleanup.execute(delete(RuleChangeRequest).where(RuleChangeRequest.rule_id == "R001"))
        await cleanup.commit()
    await engine.dispose()
    yield


async def _generate(client) -> dict:
    response = await client.post(f"{PREFIX}/recommendations")
    assert response.status_code == 201, response.text
    return response.json()


def _r001(payload: dict) -> dict:
    return next(row for row in payload["rules"] if row["rule_id"] == "R001")


# ══════════════════════════════════════════════════════════════════════
#  The review
# ══════════════════════════════════════════════════════════════════════


class TestReview:
    async def test_precision_is_computed_from_the_planted_verdicts(self, app, tuning_analyst):
        application, client = app
        as_user(application, tuning_analyst)

        response = await client.get(f"{PREFIX}/review")
        assert response.status_code == 200, response.text
        rule = _r001(response.json())

        assert rule["alerts"] == 12
        assert rule["dispositioned"] == 12
        assert rule["true_positives"] == 4
        assert rule["false_positives"] == 8
        # 4 / 12 — well under the reporting floor, so the rule is flagged.
        assert rule["precision"] == "0.3333"
        assert rule["is_noisy"] is True

    async def test_the_proposal_clears_every_false_positive_by_one_paisa(self, app, tuning_analyst):
        application, client = app
        as_user(application, tuning_analyst)

        rule = _r001((await client.get(f"{PREFIX}/review")).json())
        proposal = next(p for p in rule["proposals"] if p["parameter"] == "ctr_threshold")

        assert proposal["current"] == "1000000.00"
        assert proposal["proposed"] == "1200000.01"
        assert proposal["reduces_detection"] is True
        assert proposal["true_positives_retained"] == 4
        assert proposal["hits_excluded"] == 8
        assert sorted(proposal["alerts_that_would_not_exist"]) == sorted(FALSE_POSITIVE_IDS)

    async def test_a_rule_nobody_dispositioned_reports_why_not_silence(self, app, tuning_analyst):
        application, client = app
        as_user(application, tuning_analyst)

        payload = (await client.get(f"{PREFIX}/review")).json()
        quiet = next(row for row in payload["rules"] if row["rule_id"] == "R007")
        assert quiet["proposals"] == []
        assert quiet["no_proposal"], "a rule with no proposal must say why"
        assert quiet["precision"] is None

    async def test_an_analyst_may_read_the_review(self, app, tuning_analyst):
        application, client = app
        as_user(application, tuning_analyst)
        assert (await client.get(f"{PREFIX}/review")).status_code == 200

    async def test_an_analyst_may_not_generate(self, app, tuning_analyst):
        application, client = app
        as_user(application, tuning_analyst)
        assert (await client.post(f"{PREFIX}/recommendations")).status_code == 403


# ══════════════════════════════════════════════════════════════════════
#  Generating and deciding
# ══════════════════════════════════════════════════════════════════════


class TestGenerate:
    async def test_generating_stores_the_evidence_and_the_effect(
        self, app, tuning_admin, fresh_recommendations
    ):
        application, client = app
        as_user(application, tuning_admin)

        created = await _generate(client)
        stored = next(row for row in created["recommendations"] if row["rule_id"] == "R001")

        assert stored["status"] == "open"
        assert stored["proposed_parameters"] == {"ctr_threshold": "1200000.01"}
        assert stored["basis"]["false_positives"] == 8
        assert stored["basis"]["precision"] == "0.3333"
        assert stored["expected_effect"]["true_positives_excluded"] == 0
        assert stored["expected_effect"]["hits_excluded"] == 8

    async def test_a_second_generation_supersedes_the_first(
        self, app, tuning_admin, fresh_recommendations
    ):
        """Two open proposals for one rule would be two people's arithmetic."""
        application, client = app
        as_user(application, tuning_admin)

        first = next(
            r for r in (await _generate(client))["recommendations"] if r["rule_id"] == "R001"
        )
        second = next(
            r for r in (await _generate(client))["recommendations"] if r["rule_id"] == "R001"
        )
        assert first["id"] != second["id"]

        listing = (await client.get(f"{PREFIX}/recommendations", params={"rule_id": "R001"})).json()
        by_id = {row["id"]: row["status"] for row in listing["recommendations"]}
        assert by_id[first["id"]] == "superseded"
        assert by_id[second["id"]] == "open"


class TestApply:
    async def test_applying_a_loosening_is_staged_for_a_second_person(
        self, app, tuning_admin, fresh_recommendations
    ):
        """The whole point of routing through rule administration."""
        application, client = app
        as_user(application, tuning_admin)

        created = next(
            r for r in (await _generate(client))["recommendations"] if r["rule_id"] == "R001"
        )
        response = await client.post(
            f"{PREFIX}/recommendations/{created['id']}/apply",
            json={"reason": "Analysts confirmed eight false positives below 12 lakh."},
        )
        assert response.status_code == 200, response.text
        payload = response.json()

        # Raising a threshold reduces detection, so it must not take
        # effect on one signature.
        assert payload["staged_for_approval"] is True
        assert payload["change_request_id"]
        assert payload["recommendation"]["status"] == "applied"
        assert payload["recommendation"]["applied_version"] is None

        queued = await client.get("/api/v1/rules/change-requests", params={"status": "pending"})
        staged = [row for row in queued.json()["change_requests"] if row["rule_id"] == "R001"]
        assert staged, "the change must be waiting in the rule-admin queue"
        assert staged[0]["proposed"]["parameters"]["ctr_threshold"] == "1200000.01"

        # And the live rule has not moved.
        definitions = (await client.get("/api/v1/rules/definitions")).json()["definitions"]
        live = next(row for row in definitions if row["rule_id"] == "R001")
        assert live["parameters"]["ctr_threshold"] == "1000000.00"

    async def test_applying_twice_is_refused(self, app, tuning_admin, fresh_recommendations):
        application, client = app
        as_user(application, tuning_admin)

        created = next(
            r for r in (await _generate(client))["recommendations"] if r["rule_id"] == "R001"
        )
        body = {"reason": "Confirmed noise below the band; raising the floor."}
        first = await client.post(f"{PREFIX}/recommendations/{created['id']}/apply", json=body)
        assert first.status_code == 200, first.text

        again = await client.post(f"{PREFIX}/recommendations/{created['id']}/apply", json=body)
        assert again.status_code == 409
        assert "already applied" in again.text

    async def test_a_recommendation_whose_rule_moved_is_refused(
        self, app, tuning_admin, db_settings, fresh_recommendations
    ):
        """Stale arithmetic must not reach a threshold nobody reviewed."""
        application, client = app
        as_user(application, tuning_admin)

        created = next(
            r for r in (await _generate(client))["recommendations"] if r["rule_id"] == "R001"
        )

        # Move the rule underneath the proposal, exactly as a hand edit
        # through the rules screen would.
        engine = build_engine(db_settings)
        factory = build_session_factory(engine)
        async with factory() as mover:
            await mover.execute(
                update(TuningRecommendation)
                .where(TuningRecommendation.id == created["id"])
                .values(rule_version=TuningRecommendation.rule_version - 1)
            )
            await mover.commit()
        await engine.dispose()

        response = await client.post(
            f"{PREFIX}/recommendations/{created['id']}/apply",
            json={"reason": "Attempting to apply a stale recommendation."},
        )
        assert response.status_code == 409
        assert "changed since the recommendation was generated" in response.text

    async def test_an_officer_may_not_apply(self, app, tuning_officer, fresh_recommendations):
        application, client = app
        as_user(application, tuning_officer)
        response = await client.post(
            f"{PREFIX}/recommendations/{'0' * 36}/apply",
            json={"reason": "A compliance officer is not an author."},
        )
        assert response.status_code == 403


class TestDismiss:
    async def test_dismissing_records_the_reason(
        self, app, tuning_admin, tuning_officer, fresh_recommendations
    ):
        application, client = app
        as_user(application, tuning_admin)
        created = next(
            r for r in (await _generate(client))["recommendations"] if r["rule_id"] == "R001"
        )

        as_user(application, tuning_officer)
        response = await client.post(
            f"{PREFIX}/recommendations/{created['id']}/dismiss",
            json={"reason": "CTR reporting is mandatory; the noise is accepted by policy."},
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["status"] == "dismissed"
        assert payload["decided_by"] == tuning_officer.id
        assert "mandatory" in payload["decision_reason"]

    async def test_a_dismissal_without_a_reason_is_refused(
        self, app, tuning_admin, tuning_officer, fresh_recommendations
    ):
        application, client = app
        as_user(application, tuning_admin)
        created = next(
            r for r in (await _generate(client))["recommendations"] if r["rule_id"] == "R001"
        )

        as_user(application, tuning_officer)
        response = await client.post(
            f"{PREFIX}/recommendations/{created['id']}/dismiss",
            json={"reason": "noise"},
        )
        assert response.status_code == 422

    async def test_an_analyst_may_not_dismiss(self, app, tuning_analyst):
        application, client = app
        as_user(application, tuning_analyst)
        response = await client.post(
            f"{PREFIX}/recommendations/{'0' * 36}/dismiss",
            json={"reason": "An analyst may not accept a rule's noise."},
        )
        assert response.status_code == 403
