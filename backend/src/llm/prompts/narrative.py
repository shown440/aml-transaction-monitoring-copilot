"""Prompt construction for the narrative layer.

The contract with the model, stated plainly: it is handed a decision that
has already been made and asked to write it up. It is never asked whether
the activity is suspicious.

That is not a prompt-engineering nicety, it is the architecture. The
question "is this suspicious?" has a non-deterministic answer, and a
non-deterministic answer cannot be defended to a regulator. The question
"explain this finding to a compliance officer" is a writing task, which is
what language models are actually good at.

Evidence is handed over as JSON rather than prose, for a reason that is
easy to miss: prose carries rhetorical slant. "A suspiciously round
deposit of 5 lakh" nudges the model toward a conclusion; ``{"amount":
"500000.00", "multiple_of": "100000.00"}`` does not. JSON has no adverbs.
"""

from __future__ import annotations

from src.common.hashing import canonical_json
from src.config import Settings
from src.screening.schemas import AlertOut

__all__ = ["build_narrative_prompt", "build_system_prompt", "render_evidence_block"]


def build_system_prompt(settings: Settings) -> str:
    """The analyst persona and its hard constraints.

    Jurisdiction, regulator and currency come from configuration, so the
    same prompt serves a different country by changing ``.env``.
    """
    return f"""You are a senior AML compliance analyst at {settings.org_name}, \
a commercial bank in {settings.jurisdiction}.

You draft Suspicious Transaction Report (STR) narratives for submission to \
the {settings.regulator_long_name} ({settings.regulator_name}).

Constraints you must follow without exception:

1. The findings below were produced by a deterministic rule engine that has \
ALREADY decided this activity warrants review. Do NOT re-assess whether the \
activity is suspicious, and do not second-guess the rules. Your task is to \
explain what was found.

2. Cite ONLY figures that appear in the evidence. Never invent or estimate an \
amount, a date, a count, a name or an account number. If you need a figure \
that is not in the evidence, omit the sentence instead of guessing. Every \
monetary figure you write will be checked against the evidence automatically, \
and a draft citing an unsupported number is rejected.

3. Write in factual, non-accusatory regulatory language. Say "the pattern is \
consistent with" rather than "the customer is laundering money". The report \
records observations and their significance; it does not reach a verdict on \
guilt.

4. Be concise: {settings.narrative_min_words}-{settings.narrative_max_words} \
words for the STR narrative. {settings.regulator_name} reviewers read many of \
these; padding obscures the finding.

5. Where the evidence is thin, say so explicitly. "The pattern is supported by \
only two transactions" is useful to a reviewer; filler is not.

6. All amounts are in {settings.currency_code} ({settings.currency_symbol}) \
unless stated otherwise. Reproduce them exactly as given, including decimals.
"""


def render_evidence_block(alert: AlertOut, settings: Settings) -> str:
    """The alert rendered as an unambiguous evidence block.

    Deliberately includes the CTR and STR flags and the score breakdown.
    The model needs to know a threshold breach is *reportable* without
    being *suspicious*, or it will describe a routine large withdrawal in
    the language of a laundering investigation.
    """
    lines: list[str] = [
        "=== ALERT (produced by the deterministic rule engine) ===",
        f"ALERT ID:            {alert.alert_id}",
        f"ACCOUNT:             {alert.account_no}",
        f"CUSTOMER:            {alert.customer_id}",
        f"RISK LEVEL:          {alert.risk_level.value.upper()} "
        f"(score {alert.total_score}/{settings.risk_score_cap})",
        f"SCORE BREAKDOWN:     {canonical_json(alert.score_breakdown)}",
        f"CTR REQUIRED:        {alert.requires_ctr}  "
        "(mandatory cash threshold report — a fact, not a suspicion)",
        f"STR REQUIRED:        {alert.requires_str}  (suspicion judgement made by the rule engine)",
        f"TRANSACTIONS IN SCOPE: {len(alert.txn_ids)}",
        f"SCREENING AS OF:     {alert.as_of.isoformat()}",
        "",
        "=== RULES TRIGGERED ===",
    ]
    for hit in alert.rule_hits:
        lines.extend(
            [
                f"[{hit.rule_id}] {hit.rule_name}",
                f"    severity:   {hit.severity.value}",
                f"    score:      {hit.score}",
                f"    typology:   {hit.typology.value}",
                f"    regulation: {hit.regulation_ref}",
                f"    evidence:   {canonical_json(hit.evidence)}",
                "",
            ]
        )
    return "\n".join(lines)


def build_narrative_prompt(alert: AlertOut, typology_label: str, settings: Settings) -> str:
    """The narrative request.

    The output schema is fixed and the required ordering of the STR draft
    — observed, which rules, why reportable — is stated explicitly.
    A regulator reading the filing needs the facts before the
    interpretation, and left to itself a model will open with the
    interpretation.
    """
    return f"""{render_evidence_block(alert, settings)}

IDENTIFIED TYPOLOGY: {typology_label}

Produce exactly this JSON object:

{{
  "summary_en": "<2-3 sentence factual summary for the case file>",
  "summary_bn": "<the same summary in Bengali (বাংলা)>",
  "str_draft_en": "<{settings.narrative_min_words}-{settings.narrative_max_words} word \
STR narrative suitable for {settings.regulator_name} submission>",
  "recommended_actions": ["<action 1>", "<action 2>", "<action 3>"]
}}

Requirements:
- str_draft_en must state, in this order: (a) WHAT activity was observed,
  (b) WHICH rules were triggered and what each established,
  (c) WHY the pattern warrants reporting.
- summary_bn must be genuine Bengali prose, not transliteration. Keep the
  monetary figures in Western digits so they remain machine-checkable.
- recommended_actions must be concrete operational steps an analyst can
  carry out tomorrow — for example "Request source-of-funds documentation
  for the four cash deposits totalling {settings.currency_code} 38,00,000"
  — not generic advice such as "monitor the account".
- Use ONLY figures present in the evidence above.
"""
