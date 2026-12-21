"""Narrative service tests, with a stubbed provider.

What is being protected here is **graceful degradation**. Four things can
go wrong with the model, and none of them may lose an alert:

* unreachable            → template narrative
* unparseable response   → template narrative
* invented figure        → draft rejected, template filed
* wrong typology         → deterministic label kept

Every row is a test below. This is the concrete payoff of keeping the
model out of the decision path: with it misbehaving, the system degrades
from "drafted prose" to "structured facts", not from "working" to
"broken".
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from src.alerts.constants import NarrativeStatus
from src.alerts.narrative import NarrativeService
from src.constants import RiskLevel, Typology
from src.exceptions import LLMUnavailableError
from src.llm.client import CompletionRequest
from src.screening.rules.registry import rule_ids
from src.screening.schemas import AlertOut, RuleHit
from src.screening.typology import TYPOLOGY_PRECEDENCE, from_rule_hits, is_valid_for_hits

AS_OF = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)

STRUCTURING_EVIDENCE = {
    "txn_count": 4,
    "aggregate_amount": "3800000.00",
    "individual_amounts": ["950000.00", "960000.00", "940000.00", "950000.00"],
    "threshold": "1000000.00",
    "distinct_branches": 3,
}

GOOD_DRAFT = {
    "summary_en": "Four cash deposits totalling 3800000.00 were identified.",
    "summary_bn": "চারটি নগদ জমা মোট 3800000.00 শনাক্ত করা হয়েছে।",
    "str_draft_en": (
        "Account ACC-000001 made four cash deposits totalling 3800000.00, each below "
        "the 1000000.00 reporting threshold, across 3 branches. The pattern is "
        "consistent with structuring to avoid mandatory reporting."
    ),
    "recommended_actions": ["Request source-of-funds documentation", "Review KYC profile"],
    "confidence": 0.9,
}


class StubProvider:
    """Stands in for a real provider, with scripted behaviour."""

    name = "stub"
    model = "stub-model"

    def __init__(
        self,
        *,
        json_responses: list[Any] | None = None,
        raises: Exception | None = None,
    ) -> None:
        self._responses = list(json_responses or [])
        self._raises = raises
        self.calls = 0

    async def complete_json(self, request: CompletionRequest) -> dict[str, Any]:
        self.calls += 1
        if self._raises is not None:
            raise self._raises
        if not self._responses:
            return {}
        response = self._responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def alert(hits: list[RuleHit] | None = None, *, score: int = 45) -> AlertOut:
    rule_hits = hits or [
        RuleHit(
            rule_id="R002",
            rule_name="Structuring / Smurfing Pattern",
            severity=RiskLevel.HIGH,
            score=45,
            typology=Typology.STRUCTURING,
            evidence=STRUCTURING_EVIDENCE,
            regulation_ref="BFIU — STR, structuring",
        )
    ]
    return AlertOut(
        alert_id="ALT0123456789AB",
        account_no="ACC-000001",
        customer_id="CUST000001",
        created_at=AS_OF,
        as_of=AS_OF,
        txn_ids=["T1", "T2", "T3", "T4"],
        rule_hits=rule_hits,
        total_score=score,
        risk_level=RiskLevel.HIGH,
        requires_str=True,
        evidence_hash="a" * 64,
    )


def service(settings, provider) -> NarrativeService:
    """Build the service with the narrative layer switched on.

    The shared ``settings`` fixture keeps ``llm_enabled=False`` so the API
    tests never probe a model. These tests are specifically about the
    narrative layer, so it is enabled here — and ``cache=None`` because
    Redis is not what is under test.
    """
    return NarrativeService(
        settings=settings.model_copy(update={"llm_enabled": True}),
        provider=provider,
        cache=None,
    )


# ══════════════════════════════════════════════════════════════════════
#  Happy path
# ══════════════════════════════════════════════════════════════════════


class TestSuccessfulGeneration:
    async def test_produces_a_model_narrative(self, settings):
        provider = StubProvider(
            json_responses=[{"typology": "structuring", "confidence": 0.95}, GOOD_DRAFT]
        )
        narrative = await service(settings, provider).generate(alert())

        assert narrative.status is NarrativeStatus.GENERATED
        assert narrative.is_model_generated is True
        assert narrative.model_used == "stub:stub-model"
        assert narrative.typology is Typology.STRUCTURING
        assert "3800000.00" in narrative.str_draft_en
        assert narrative.guardrail_notes == []

    async def test_includes_a_bengali_summary(self, settings):
        """Local case review happens in Bengali."""
        provider = StubProvider(
            json_responses=[{"typology": "structuring", "confidence": 0.9}, GOOD_DRAFT]
        )
        narrative = await service(settings, provider).generate(alert())
        assert "নগদ" in narrative.summary_bn

    async def test_records_the_evidence_it_describes(self, settings):
        """A narrative is stale the moment the evidence hash changes."""
        provider = StubProvider(
            json_responses=[{"typology": "structuring", "confidence": 0.9}, GOOD_DRAFT]
        )
        subject = alert()
        narrative = await service(settings, provider).generate(subject)
        assert narrative.evidence_hash == subject.evidence_hash

    async def test_caps_recommended_actions(self, settings):
        draft = dict(GOOD_DRAFT, recommended_actions=[f"Action {i}" for i in range(12)])
        provider = StubProvider(
            json_responses=[{"typology": "structuring", "confidence": 0.9}, draft]
        )
        narrative = await service(settings, provider).generate(alert())
        assert len(narrative.recommended_actions) <= 5


# ══════════════════════════════════════════════════════════════════════
#  Degradation
# ══════════════════════════════════════════════════════════════════════


class TestDegradation:
    async def test_unreachable_model_yields_a_template(self, settings):
        """The alert survives. This is the architectural dividend."""
        provider = StubProvider(raises=LLMUnavailableError("connection refused"))
        narrative = await service(settings, provider).generate(alert())

        assert narrative.status is NarrativeStatus.FALLBACK
        assert narrative.is_model_generated is False
        assert "llm_unavailable" in narrative.model_used

    async def test_template_still_names_the_rules_and_the_score(self, settings):
        """Not a stub — enough for an analyst to open and work the case."""
        provider = StubProvider(raises=LLMUnavailableError("down"))
        narrative = await service(settings, provider).generate(alert())

        assert "ACC-000001" in narrative.summary_en
        assert "R002" in narrative.str_draft_en or "Structuring" in narrative.str_draft_en
        assert "45" in narrative.summary_en
        assert narrative.recommended_actions

    async def test_template_carries_a_bengali_summary_too(self, settings):
        provider = StubProvider(raises=LLMUnavailableError("down"))
        narrative = await service(settings, provider).generate(alert())
        assert "অ্যাকাউন্ট" in narrative.summary_bn

    async def test_template_typology_comes_from_the_rules(self, settings):
        """Correct even with no model: the rule that fired says what it is."""
        provider = StubProvider(raises=LLMUnavailableError("down"))
        narrative = await service(settings, provider).generate(alert())
        assert narrative.typology is Typology.STRUCTURING
        # A fact about which rules fired, not a probabilistic guess.
        assert narrative.typology_confidence == 1.0

    async def test_disabled_llm_yields_a_template_without_calling_out(self, settings):
        narrative = await service(settings, None).generate(alert())
        assert narrative.status is NarrativeStatus.FALLBACK
        assert "llm_disabled" in narrative.model_used

    async def test_unparseable_draft_yields_a_template(self, settings):
        provider = StubProvider(
            json_responses=[
                {"typology": "structuring", "confidence": 0.9},
                LLMUnavailableError("no JSON object in reply"),
            ]
        )
        narrative = await service(settings, provider).generate(alert())
        assert narrative.status is NarrativeStatus.FALLBACK

    async def test_empty_draft_yields_a_template(self, settings):
        provider = StubProvider(
            json_responses=[
                {"typology": "structuring", "confidence": 0.9},
                dict(GOOD_DRAFT, str_draft_en="   "),
            ]
        )
        narrative = await service(settings, provider).generate(alert())
        assert narrative.status is NarrativeStatus.FALLBACK


# ══════════════════════════════════════════════════════════════════════
#  Guardrail integration
# ══════════════════════════════════════════════════════════════════════


class TestGuardrailIntegration:
    async def test_invented_figure_is_rejected(self, settings):
        """The worst failure mode, blocked.

        A hallucinated amount in an STR narrative would be a document sent
        to the regulator stating a figure that does not exist in the bank's
        records.
        """
        hallucinating = dict(
            GOOD_DRAFT,
            str_draft_en=(
                "Account ACC-000001 received a wire transfer of 75000000.00 from an "
                "offshore entity before the deposits were made."
            ),
        )
        provider = StubProvider(
            json_responses=[{"typology": "structuring", "confidence": 0.9}, hallucinating]
        )
        narrative = await service(settings, provider).generate(alert())

        assert narrative.status is NarrativeStatus.GUARDRAIL_REJECTED
        assert narrative.guardrail_notes
        assert "75000000.00" in narrative.guardrail_notes[0]

    async def test_rejected_draft_still_returns_a_usable_narrative(self, settings):
        """The analyst gets the template, not an error page."""
        hallucinating = dict(GOOD_DRAFT, str_draft_en="A deposit of 99999999.00 was seen.")
        provider = StubProvider(
            json_responses=[{"typology": "structuring", "confidence": 0.9}, hallucinating]
        )
        narrative = await service(settings, provider).generate(alert())
        assert narrative.str_draft_en
        assert "ACC-000001" in narrative.summary_en

    async def test_guardrail_can_be_disabled(self, settings):
        """Switchable for debugging — never silently."""
        permissive = settings.model_copy(update={"narrative_guardrail_enabled": False})
        hallucinating = dict(GOOD_DRAFT, str_draft_en="A deposit of 99999999.00 was seen.")
        provider = StubProvider(
            json_responses=[{"typology": "structuring", "confidence": 0.9}, hallucinating]
        )
        narrative = await service(permissive, provider).generate(alert())
        assert narrative.status is NarrativeStatus.GENERATED


# ══════════════════════════════════════════════════════════════════════
#  Typology resolution
# ══════════════════════════════════════════════════════════════════════


class TestTypologyResolution:
    async def test_unsupported_suggestion_is_rejected(self, settings):
        """A confident wrong label must not reach a filing.

        The model is asked to *name what the rules found*. A typology the
        evidence does not support would send an analyst after a pattern the
        engine never detected.
        """
        provider = StubProvider(
            json_responses=[
                {"typology": "dormant_reactivation", "confidence": 0.99},
                GOOD_DRAFT,
            ]
        )
        narrative = await service(settings, provider).generate(alert())
        assert narrative.typology is Typology.STRUCTURING

    async def test_supported_suggestion_is_accepted(self, settings):
        """R001 fired, so threshold_breach is a legitimate refinement."""
        threshold_hit = RuleHit(
            rule_id="R001",
            rule_name="CTR Threshold Breach",
            severity=RiskLevel.MEDIUM,
            score=25,
            typology=Typology.THRESHOLD_BREACH,
            evidence={"amount": "2500000.00", "threshold": "1000000.00"},
            regulation_ref="BFIU CTR",
        )
        provider = StubProvider(
            json_responses=[
                {"typology": "threshold_breach", "confidence": 0.9},
                dict(
                    GOOD_DRAFT,
                    summary_en="A cash deposit of 2500000.00 exceeded the threshold.",
                    str_draft_en=(
                        "A single cash deposit of 2500000.00 exceeded the 1000000.00 "
                        "reporting threshold and is reportable."
                    ),
                ),
            ]
        )
        narrative = await service(settings, provider).generate(alert([threshold_hit], score=25))
        assert narrative.typology is Typology.THRESHOLD_BREACH

    async def test_garbage_typology_falls_back_to_the_rules(self, settings):
        provider = StubProvider(
            json_responses=[{"typology": "money_magic", "confidence": 0.99}, GOOD_DRAFT]
        )
        narrative = await service(settings, provider).generate(alert())
        assert narrative.typology is Typology.STRUCTURING


class TestDeterministicTypology:
    def test_derives_from_rule_ids(self):
        hits = [
            RuleHit(
                rule_id="R002",
                rule_name="Structuring",
                severity=RiskLevel.HIGH,
                score=45,
                typology=Typology.STRUCTURING,
                evidence={},
                regulation_ref="ref",
            )
        ]
        assert from_rule_hits(hits) is Typology.STRUCTURING

    def test_no_hits_yields_none(self):
        assert from_rule_hits([]) is Typology.NONE

    def test_precedence_prefers_the_most_specific_finding(self):
        """Structuring outranks the threshold breach it produces.

        The breach is usually a *consequence* of the aggregated deposits,
        so labelling the consequence would send the analyst down the wrong
        investigative path.
        """

        def hit(rule_id: str, typology: Typology) -> RuleHit:
            return RuleHit(
                rule_id=rule_id,
                rule_name=rule_id,
                severity=RiskLevel.HIGH,
                score=25,
                typology=typology,
                evidence={},
                regulation_ref="ref",
            )

        hits = [
            hit("R001", Typology.THRESHOLD_BREACH),
            hit("R002", Typology.STRUCTURING),
        ]
        assert from_rule_hits(hits) is Typology.STRUCTURING

    def test_precedence_covers_every_rule(self):
        """A rule missing from the table would silently get no typology.

        Read from the registry rather than written out here: a hard-coded
        list makes adding a rule fail this test for the wrong reason — the
        defect is a rule with no typology, not a list nobody updated.
        """
        covered = {rule_id for rule_id, _ in TYPOLOGY_PRECEDENCE}
        assert covered == set(rule_ids())

    def test_validation_accepts_a_supported_label(self):
        hits = [
            RuleHit(
                rule_id="R003",
                rule_name="Jurisdiction",
                severity=RiskLevel.HIGH,
                score=40,
                typology=Typology.HIGH_RISK_JURISDICTION,
                evidence={},
                regulation_ref="ref",
            )
        ]
        assert is_valid_for_hits(Typology.HIGH_RISK_JURISDICTION, hits) is True
        assert is_valid_for_hits(Typology.STRUCTURING, hits) is False

    def test_none_is_always_valid(self):
        assert is_valid_for_hits(Typology.NONE, []) is True
