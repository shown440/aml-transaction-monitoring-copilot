"""The narrative layer: turns a deterministic alert into readable output.

Contract
--------
**In:** an :class:`AlertOut` the rule engine has already decided on.
**Out:** an STR draft, a Bengali summary, a typology label, next actions.

Degradation is a feature, not an afterthought
---------------------------------------------
Four things can go wrong, and none of them loses an alert:

=========================  ====================================================
Failure                    Result
=========================  ====================================================
Model unreachable          Template narrative from the rule evidence
Model returns no JSON      Template narrative
Model invents a figure     Draft rejected by the guardrail, template filed
Model mislabels typology   Deterministic label from the rule ids is kept
=========================  ====================================================

In every case the analyst still receives the rules, the evidence and an
actionable case. That is the dividend of keeping the model out of the
decision path — if it were deciding, each row above would be a missed
filing instead of a prose downgrade.

Caching is the cost control
---------------------------
Narratives are keyed by ``evidence_hash``, so identical evidence never
pays for inference twice. Re-screening an unchanged portfolio — which an
operations team does routinely — costs nothing. And because the key is the
evidence rather than the alert id, a *changed* alert correctly misses the
cache and is redrafted.
"""

from __future__ import annotations

import time
from typing import Any

from src.alerts.constants import NarrativeStatus
from src.alerts.schemas import NarrativeOut
from src.common.cache import NarrativeCache
from src.common.clock import utc_now
from src.common.hashing import sha256_hex
from src.common.logging import get_logger
from src.common.money import MoneyError, format_money, parse_money
from src.config import Settings
from src.constants import Typology
from src.exceptions import LLMUnavailableError
from src.guardrails.service import check_narrative
from src.llm import CompletionRequest, LLMProvider
from src.llm.prompts.narrative import (
    build_narrative_prompt,
    build_system_prompt,
    render_evidence_block,
)
from src.observability import record_guardrail, record_narrative
from src.screening.schemas import AlertOut
from src.screening.typology import from_rule_hits, is_valid_for_hits

log = get_logger(__name__)

_MAX_ACTIONS = 5


class NarrativeService:
    """Drafts narratives for alerts. Never decides anything."""

    def __init__(
        self,
        *,
        settings: Settings,
        provider: LLMProvider | None,
        cache: NarrativeCache | None = None,
    ) -> None:
        self.settings = settings
        #: ``None`` means the LLM layer is disabled or failed to start.
        #: Not an error state: every method below handles it.
        self.provider = provider
        self.cache = cache

    @property
    def is_llm_available(self) -> bool:
        return self.provider is not None and self.settings.llm_enabled

    # ── Public API ───────────────────────────────────────────────────

    async def generate(self, alert: AlertOut, *, use_cache: bool = True) -> NarrativeOut:
        """Produce the narrative package for one alert.

        Never raises on a model failure. The worst outcome is a template
        narrative with ``status=FALLBACK``, which the UI labels so an
        analyst always knows which they are reading.

        Every exit from this method is counted, in one place at the end
        rather than at each ``return``: the outcomes that matter — a cache
        hit, a guardrail rejection, a template fallback — are exactly the
        ones a scattered counter would miss on the path somebody added
        later.
        """
        started = time.perf_counter()
        provider_name = self.provider.name if self.provider is not None else "none"

        # The cache read happens here rather than in `_generate` so a hit
        # is reported as a hit. Counting it by the cached narrative's
        # status would file it under `generated` and make the cache — the
        # largest cost control in the system — invisible in the metrics.
        if use_cache and self.cache is not None:
            cached = await self.cache.get(alert.evidence_hash)
            if cached is not None:
                log.debug("narrative cache hit", alert_id=alert.alert_id)
                record_narrative(
                    provider=provider_name,
                    outcome="cache_hit",
                    duration=time.perf_counter() - started,
                )
                return cached

        narrative = await self._generate(alert)
        record_narrative(
            provider=provider_name,
            outcome=narrative.status.value,
            duration=time.perf_counter() - started,
        )
        return narrative

    async def _generate(self, alert: AlertOut) -> NarrativeOut:
        """The generation itself. See ``generate`` for the contract."""
        started = time.perf_counter()

        if not self.is_llm_available:
            return self._template(alert, started, reason="llm_disabled")

        typology = await self._resolve_typology(alert)

        try:
            drafted = await self._draft(alert, typology)
        except LLMUnavailableError as exc:
            log.warning(
                "narrative generation failed, using template",
                alert_id=alert.alert_id,
                error=str(exc)[:200],
            )
            return self._template(alert, started, reason="llm_unavailable")

        narrative = self._assemble(alert, typology, drafted, started)

        if narrative.status is NarrativeStatus.GUARDRAIL_REJECTED:
            # A rejected draft is not cached: the next attempt may well
            # produce a clean one, and caching a rejection would make the
            # failure permanent for that evidence.
            return narrative

        if self.cache is not None:
            await self.cache.set(alert.evidence_hash, narrative)
        return narrative

    # ── Typology ─────────────────────────────────────────────────────

    async def _resolve_typology(self, alert: AlertOut) -> Typology:
        """Deterministic label, optionally refined by the model.

        The rule-derived label is the floor. A model suggestion is adopted
        only if the evidence supports it, so a confident wrong answer
        cannot put the wrong typology on a filing or send an analyst after
        a pattern the engine never found.
        """
        deterministic = from_rule_hits(alert.rule_hits)
        if self.provider is None:
            return deterministic

        valid = ", ".join(t.value for t in Typology)
        prompt = (
            f"{render_evidence_block(alert, self.settings)}\n\n"
            "Classify the DOMINANT AML typology for this alert.\n\n"
            f"Valid values: {valid}\n\n"
            'Return JSON: {"typology": "<one valid value>", '
            '"confidence": <0.0-1.0>, "reason": "<one sentence>"}'
        )
        try:
            data = await self.provider.complete_json(
                CompletionRequest(
                    prompt=prompt,
                    system=build_system_prompt(self.settings),
                    max_tokens=256,
                )
            )
            suggested = Typology(str(data.get("typology", "")).strip().lower())
        except (LLMUnavailableError, ValueError):
            return deterministic

        if not is_valid_for_hits(suggested, alert.rule_hits):
            log.info(
                "typology suggestion rejected, keeping deterministic label",
                alert_id=alert.alert_id,
                suggested=suggested.value,
                deterministic=deterministic.value,
            )
            return deterministic
        return suggested

    # ── Drafting ─────────────────────────────────────────────────────

    async def _draft(self, alert: AlertOut, typology: Typology) -> dict[str, Any]:
        assert self.provider is not None  # guarded by is_llm_available
        return await self.provider.complete_json(
            CompletionRequest(
                prompt=build_narrative_prompt(alert, typology.value, self.settings),
                system=build_system_prompt(self.settings),
                temperature=self.settings.llm_temperature,
                max_tokens=self.settings.llm_max_tokens,
            )
        )

    def _assemble(
        self,
        alert: AlertOut,
        typology: Typology,
        drafted: dict[str, Any],
        started: float,
    ) -> NarrativeOut:
        """Validate the model's output and apply the guardrail."""
        assert self.provider is not None

        summary_en = str(drafted.get("summary_en", "")).strip()
        summary_bn = str(drafted.get("summary_bn", "")).strip()
        str_draft = str(drafted.get("str_draft_en", "")).strip()
        actions = [
            str(action).strip()
            for action in (drafted.get("recommended_actions") or [])
            if str(action).strip()
        ][:_MAX_ACTIONS]

        # Every figure the analyst could read, checked in one pass.
        verdict = check_narrative(
            text=f"{summary_en}\n{summary_bn}\n{str_draft}",
            hits=list(alert.rule_hits),
            enabled=self.settings.narrative_guardrail_enabled,
        )

        record_guardrail(passed=verdict.passed)

        if not verdict.passed:
            template = self._template(alert, started, reason="guardrail_rejected")
            return template.model_copy(
                update={
                    "status": NarrativeStatus.GUARDRAIL_REJECTED,
                    "guardrail_notes": verdict.notes,
                }
            )

        if not str_draft:
            return self._template(alert, started, reason="empty_draft")

        return NarrativeOut(
            alert_id=alert.alert_id,
            typology=typology,
            typology_confidence=self._confidence(drafted),
            summary_en=summary_en or str_draft[:400],
            summary_bn=summary_bn,
            str_draft_en=str_draft,
            recommended_actions=actions,
            status=NarrativeStatus.GENERATED,
            model_used=f"{self.provider.name}:{self.provider.model}",
            evidence_hash=alert.evidence_hash,
            generated_at=utc_now(),
            generation_ms=(time.perf_counter() - started) * 1000,
        )

    @staticmethod
    def _confidence(drafted: dict[str, Any]) -> float:
        try:
            return max(0.0, min(float(drafted.get("confidence", 0.8)), 1.0))
        except (TypeError, ValueError):
            return 0.8

    # ── Deterministic fallback ───────────────────────────────────────

    def _template(self, alert: AlertOut, started: float, *, reason: str) -> NarrativeOut:
        """Narrative built from the rule hits alone. No model involved.

        Not a stub. It names the account, the risk level, the score, every
        rule that fired and the key figures — enough for an analyst to open
        the case and work it. The polish is missing; the information is not.

        This is the concrete payoff of keeping the model out of the decision
        path: with the model down, the system degrades from "drafted prose"
        to "structured facts", not from "working" to "broken".
        """
        symbol = self.settings.currency_symbol
        rule_list = ", ".join(f"{hit.rule_id} ({hit.rule_name})" for hit in alert.rule_hits)
        highlights = self._highlights(alert, symbol)

        summary_en = (
            f"Account {alert.account_no} was flagged at risk level "
            f"{alert.risk_level.value.upper()} with a score of "
            f"{alert.total_score}/{self.settings.risk_score_cap}. "
            f"Rules triggered: {rule_list}. "
            f"Transactions in scope: {len(alert.txn_ids)}."
        )
        str_draft = (
            f"{summary_en} "
            + (f"Key figures: {highlights}. " if highlights else "")
            + (
                f"A cash transaction report is required under "
                f"{self.settings.regulator_name} threshold rules. "
                if alert.requires_ctr
                else ""
            )
            + "Automated narrative drafting was unavailable, so this summary was "
            "generated from the rule evidence. Manual analyst review and "
            "narrative completion are required before submission."
        )

        return NarrativeOut(
            alert_id=alert.alert_id,
            typology=from_rule_hits(alert.rule_hits),
            # 1.0 — the rule-derived label is a fact about which rules
            # fired, not a probabilistic guess.
            typology_confidence=1.0,
            summary_en=summary_en,
            summary_bn=(
                f"অ্যাকাউন্ট {alert.account_no} — ঝুঁকির মাত্রা "
                f"{alert.risk_level.value.upper()}, স্কোর {alert.total_score}/"
                f"{self.settings.risk_score_cap}। "
                f"ট্রিগার হওয়া রুল: {', '.join(alert.rule_ids)}। "
                f"মোট লেনদেন: {len(alert.txn_ids)}টি। "
                "স্বয়ংক্রিয় ন্যারেটিভ পাওয়া যায়নি — ম্যানুয়াল পর্যালোচনা প্রয়োজন।"
            ),
            str_draft_en=str_draft,
            recommended_actions=[
                "Review the rule evidence and the full transaction history",
                "Request source-of-funds documentation from the customer",
                "Verify the KYC profile against observed account activity",
            ],
            status=NarrativeStatus.FALLBACK,
            model_used=f"fallback:template({reason})",
            evidence_hash=alert.evidence_hash,
            generated_at=utc_now(),
            generation_ms=(time.perf_counter() - started) * 1000,
        )

    @staticmethod
    def _highlights(alert: AlertOut, symbol: str) -> str:
        """Pull the headline figure out of each rule's evidence.

        Keys are tried in priority order so the template surfaces the most
        meaningful number each rule produced rather than whichever key
        happens to come first.
        """
        preferred = (
            "aggregate_amount",
            "credit_amount",
            "amount",
            "observed_turnover",
            "day_total_amount",
        )
        parts: list[str] = []
        for hit in alert.rule_hits:
            for key in preferred:
                raw = hit.evidence.get(key)
                if raw is None:
                    continue
                try:
                    amount = parse_money(raw)
                except (MoneyError, ArithmeticError, TypeError, ValueError) as exc:
                    log.debug("skipped unparseable evidence figure", key=key, error=str(exc))
                    continue
                parts.append(f"{hit.rule_id} {format_money(amount, symbol=symbol)}")
                break
        return "; ".join(dict.fromkeys(parts))


def narrative_cache_key(evidence_hash: str, model_id: str) -> str:
    """Cache key: evidence plus model identity.

    The model is part of the key because a narrative is an artefact of a
    specific model. Switching provider should produce a fresh draft, not
    serve prose written by a model the deployment no longer uses.
    """
    return sha256_hex({"evidence_hash": evidence_hash, "model": model_id})
