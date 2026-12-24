"""The prompt layer: what the model is actually shown.

Why this suite exists
---------------------
The narrative layer was the thinnest-tested part of the system, and it is
the part where a silent failure is least visible. A prompt that renders an
empty evidence block still returns fluent, plausible prose — the guardrail
then rejects it for citing unsupported figures, the template fallback
fires, and the only symptom is a quietly worse narrative. Nothing crashes.

So the assertions here are about **what reaches the model**, per rule
type, rather than about what it replies:

* every rule's evidence is rendered, with its own keys and values, for all
  eleven rules rather than for the one a fixture happened to produce;
* the facts the architecture depends on — that the decision is already
  made, that the CTR flag is a threshold and not a suspicion — are in the
  system prompt rather than assumed;
* no figure is reformatted on the way through. The guardrail checks every
  monetary figure in the draft against the evidence, so a prompt that
  prettied up ``500000.00`` into ``5,00,000`` would make the model's
  faithful quotation fail its own check.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from src.common.hashing import canonical_json
from src.constants import RiskLevel
from src.llm.prompts.narrative import (
    build_narrative_prompt,
    build_system_prompt,
    render_evidence_block,
)
from src.screening.rules import all_rules, get_rule, rule_ids
from src.screening.schemas import AlertOut

AS_OF = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)

#: One representative evidence payload per rule, in the shapes the rules
#: really produce: exact decimal strings for money, integer minor units
#: beside them, lists of identifiers, and the scope notes the network and
#: baseline rules attach. Written out rather than generated so a change to
#: any rule's evidence contract shows up here as a deliberate edit.
EVIDENCE: dict[str, dict[str, object]] = {
    "R001": {"amount": "2500000.00", "amount_minor": 250000000, "threshold": "1000000.00"},
    "R002": {"count": 4, "total_amount": "3800000.00", "band_pct": "0.20"},
    "R003": {"country": "IR", "txn_count": 2, "total_amount": "900000.00"},
    "R004": {"credit": "5000000.00", "outflow_ratio": "0.92", "window_hours": 24},
    "R005": {
        "date": "2026-05-30",
        "txn_count": 241,
        "daily_limit": 240,
        "limit_basis": "baseline",
        "baseline_median_txn_per_day": 60,
        "baseline_multiplier": "4.0",
        "baseline_source": "history",
    },
    "R006": {"multiple_of": "100000.00", "count": 5, "amounts": ["500000.00", "700000.00"]},
    "R007": {
        "turnover": "40000000.00",
        "declared_monthly_income": "25000.00",
        "multiple": "133.3",
    },
    "R008": {"is_pep": True, "total_amount": "7000000.00", "window_hours": 720},
    "R009": {
        "matched_name": "Nasrin Akter",
        "similarity": "0.9200",
        "list_version": "demo-2026-05",
    },
    "R010": {"inbound_accounts": 9, "outflow_ratio": "0.95", "scope_note": "run-scoped graph"},
    "R011": {"cycle": ["ACC-1", "ACC-2", "ACC-3"], "hops": 3, "scope_note": "run-scoped graph"},
}


def _alert(hits, *, requires_ctr: bool = False, requires_str: bool = True) -> AlertOut:
    return AlertOut(
        alert_id="ALT-TEST-0001",
        account_no="ACC-000001",
        customer_id="CUST000001",
        created_at=AS_OF,
        as_of=AS_OF,
        txn_ids=["T1", "T2", "T3"],
        rule_hits=list(hits),
        total_score=sum(hit.score for hit in hits),
        risk_level=RiskLevel.HIGH,
        requires_ctr=requires_ctr,
        requires_str=requires_str,
        evidence_hash="0" * 64,
    )


# ══════════════════════════════════════════════════════════════════════
#  The evidence block, rule by rule
# ══════════════════════════════════════════════════════════════════════


class TestEvidenceBlockPerRule:
    def test_every_rule_has_a_representative_payload(self):
        """The table above must not fall behind the registry.

        A rule added without a row here would silently stop being covered
        by every parametrised test below, which is the failure mode a
        coverage percentage does not show.
        """
        assert set(EVIDENCE) == set(rule_ids())

    @pytest.mark.parametrize("rule_id", sorted(EVIDENCE))
    def test_the_rule_is_identified_in_the_block(self, rule_id, settings):
        rule = get_rule(rule_id)
        assert rule is not None
        block = render_evidence_block(_alert([rule.hit(settings, EVIDENCE[rule_id])]), settings)

        assert f"[{rule_id}] {rule.rule_name}" in block
        assert f"severity:   {rule.severity.value}" in block
        assert f"typology:   {rule.typology.value}" in block
        assert rule.regulation_ref in block

    @pytest.mark.parametrize("rule_id", sorted(EVIDENCE))
    def test_the_evidence_is_rendered_verbatim(self, rule_id, settings):
        """The exact canonical JSON, not a reformatting of it.

        The guardrail checks the draft's monetary figures against these
        strings. A block that rendered ``500000.00`` as ``5,00,000`` would
        make the model's faithful quotation fail its own check — a bug
        that looks like a hallucination.
        """
        rule = get_rule(rule_id)
        assert rule is not None
        evidence = EVIDENCE[rule_id]
        block = render_evidence_block(_alert([rule.hit(settings, evidence)]), settings)

        assert canonical_json(evidence) in block

    @pytest.mark.parametrize("rule_id", sorted(EVIDENCE))
    def test_no_float_reaches_the_prompt(self, rule_id, settings):
        """Money stays an exact decimal string all the way to the model.

        A float in the evidence would be refused by ``canonical_json``
        before this point; this asserts the renderer does not introduce
        one of its own by formatting.
        """
        rule = get_rule(rule_id)
        assert rule is not None
        block = render_evidence_block(_alert([rule.hit(settings, EVIDENCE[rule_id])]), settings)
        assert "e+" not in block.lower()
        assert ".0000000" not in block

    def test_several_rules_render_in_registry_order(self, settings):
        """An alert usually fires more than one rule.

        Order follows the hits, which the engine accumulates in sorted
        rule id order — a precondition for a stable evidence hash, and
        therefore something the prompt inherits rather than decides.
        """
        hits = [
            rule.hit(settings, EVIDENCE[rule.rule_id])
            for rule in all_rules()
            if rule.rule_id in {"R001", "R005", "R009"}
        ]
        block = render_evidence_block(_alert(hits), settings)
        assert block.index("[R001]") < block.index("[R005]") < block.index("[R009]")

    def test_the_block_names_the_screening_instant(self, settings):
        """``as_of`` is what makes the verdict reproducible.

        A narrative that cannot be tied to a screening instant cannot be
        checked against the alert it describes.
        """
        rule = get_rule("R001")
        assert rule is not None
        block = render_evidence_block(_alert([rule.hit(settings, EVIDENCE["R001"])]), settings)
        assert AS_OF.isoformat() in block

    def test_the_ctr_flag_is_labelled_as_a_threshold_not_a_suspicion(self, settings):
        """The distinction the whole narrative layer turns on.

        A mandatory cash report is a fact about an amount. Without this
        label the model describes a routine large withdrawal in the
        language of a laundering investigation, which is a filing that
        says something untrue about a customer.
        """
        rule = get_rule("R001")
        assert rule is not None
        block = render_evidence_block(
            _alert([rule.hit(settings, EVIDENCE["R001"])], requires_ctr=True), settings
        )
        assert "CTR REQUIRED:        True" in block
        assert "a fact, not a suspicion" in block
        assert "suspicion judgement made by the rule engine" in block

    def test_the_score_breakdown_is_canonical(self, settings):
        """Rendered through the same canonicaliser as the evidence.

        Two renderings of the same breakdown must be byte-identical, or a
        prompt cache keyed on the prompt would miss on every alert.
        """
        rule = get_rule("R001")
        assert rule is not None
        alert = _alert([rule.hit(settings, EVIDENCE["R001"])])
        block = render_evidence_block(alert, settings)
        assert canonical_json(alert.score_breakdown) in block

    def test_an_alert_with_no_hits_still_renders_a_well_formed_block(self, settings):
        """Defensive, and deliberately asserted.

        This cannot happen through the engine — an alert with no hits is
        never created — but a block that silently became "=== RULES
        TRIGGERED ===" and nothing else is the exact shape of failure that
        produces fluent, unsupported prose instead of an error.
        """
        block = render_evidence_block(_alert([]), settings)
        assert "=== ALERT" in block
        assert "=== RULES TRIGGERED ===" in block
        assert "ALT-TEST-0001" in block


# ══════════════════════════════════════════════════════════════════════
#  The system prompt
# ══════════════════════════════════════════════════════════════════════


class TestSystemPrompt:
    def test_it_states_that_the_decision_is_already_made(self, settings):
        """The architecture, in the prompt.

        "Rules decide, the model only writes" is not a slogan here: if the
        model is invited to reassess suspicion, the verdict stops being
        reproducible and stops being defensible to a regulator.
        """
        prompt = build_system_prompt(settings)
        assert "ALREADY decided" in prompt
        assert "Do NOT re-assess" in prompt

    def test_it_forbids_inventing_figures(self, settings):
        prompt = build_system_prompt(settings)
        assert "Cite ONLY figures that appear in the evidence" in prompt
        assert "checked against the evidence automatically" in prompt

    def test_it_requires_non_accusatory_language(self, settings):
        """A report records observations; it does not reach a verdict."""
        prompt = build_system_prompt(settings)
        assert "non-accusatory" in prompt
        assert "consistent with" in prompt

    def test_it_asks_for_thin_evidence_to_be_named(self, settings):
        prompt = build_system_prompt(settings)
        assert "evidence is thin" in prompt

    def test_the_jurisdiction_comes_from_configuration(self, settings):
        """The same prompt serves another country by changing ``.env``."""
        prompt = build_system_prompt(settings)
        assert settings.jurisdiction in prompt
        assert settings.regulator_name in prompt
        assert settings.currency_code in prompt

        elsewhere = settings.model_copy(
            update={
                "jurisdiction": "Kenya",
                "regulator_name": "FRC",
                "regulator_long_name": "Financial Reporting Centre",
                "currency_code": "KES",
            }
        )
        moved = build_system_prompt(elsewhere)
        assert "Kenya" in moved
        assert "FRC" in moved
        assert settings.jurisdiction not in moved

    def test_the_word_band_is_stated(self, settings):
        prompt = build_system_prompt(settings)
        assert str(settings.narrative_min_words) in prompt
        assert str(settings.narrative_max_words) in prompt


# ══════════════════════════════════════════════════════════════════════
#  The request
# ══════════════════════════════════════════════════════════════════════


class TestNarrativePrompt:
    def _prompt(self, settings, rule_id: str = "R001") -> str:
        rule = get_rule(rule_id)
        assert rule is not None
        return build_narrative_prompt(
            _alert([rule.hit(settings, EVIDENCE[rule_id])]), "Structuring", settings
        )

    def test_it_carries_the_whole_evidence_block(self, settings):
        prompt = self._prompt(settings)
        assert (
            render_evidence_block(
                _alert([get_rule("R001").hit(settings, EVIDENCE["R001"])]),  # type: ignore[union-attr]
                settings,
            )
            in prompt
        )

    def test_it_names_the_typology(self, settings):
        assert "IDENTIFIED TYPOLOGY: Structuring" in self._prompt(settings)

    def test_it_asks_for_every_field_the_parser_needs(self, settings):
        """The four keys the response schema requires.

        A missing key is not a parse error that fails loudly — the
        validator rejects the response and the template fallback produces
        a narrative instead, so the only symptom is a worse filing.
        """
        prompt = self._prompt(settings)
        for key in ("summary_en", "summary_bn", "str_draft_en", "recommended_actions"):
            assert f'"{key}"' in prompt

    def test_it_fixes_the_order_of_the_str_draft(self, settings):
        """Facts before interpretation.

        Left to itself a model opens with the interpretation, which is the
        opposite of what a regulator reading the filing needs.
        """
        prompt = self._prompt(settings)
        assert "(a) WHAT activity was observed" in prompt
        assert "(b) WHICH rules were triggered" in prompt
        assert "(c) WHY the pattern warrants reporting" in prompt

    def test_it_asks_for_real_bengali_rather_than_transliteration(self, settings):
        prompt = self._prompt(settings)
        assert "genuine Bengali prose, not transliteration" in prompt
        assert "Western digits" in prompt

    def test_it_asks_for_operational_actions(self, settings):
        prompt = self._prompt(settings)
        assert "concrete operational steps" in prompt
        assert "monitor the account" in prompt

    @pytest.mark.parametrize("rule_id", sorted(EVIDENCE))
    def test_it_is_built_for_every_rule_type(self, rule_id, settings):
        """No rule's evidence shape breaks prompt construction.

        A rule whose evidence held a value the canonicaliser refuses would
        raise here rather than in production on the first alert of that
        type.
        """
        prompt = self._prompt(settings, rule_id)
        assert canonical_json(EVIDENCE[rule_id]) in prompt
        assert "Produce exactly this JSON object" in prompt

    def test_the_prompt_is_deterministic(self, settings):
        """Identical inputs, identical bytes.

        The narrative cache is keyed on the evidence hash, so two
        screenings of the same account must produce the same prompt or the
        cache would be a cache in name only.
        """
        assert self._prompt(settings) == self._prompt(settings)

    def test_no_decimal_repr_leaks_into_the_prompt(self, settings):
        """``Decimal('500000.00')`` must never be what the model reads."""
        rule = get_rule("R001")
        assert rule is not None
        prompt = build_narrative_prompt(
            _alert([rule.hit(settings, {"amount": str(Decimal("500000.00"))})]),
            "Cash threshold",
            settings,
        )
        assert "Decimal(" not in prompt
        assert "500000.00" in prompt
