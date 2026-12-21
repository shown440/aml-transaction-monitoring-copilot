"""R009 — a name on a sanctions or watchlist.

Every other rule in this engine measures behaviour: an amount, a count, a
ratio, a window. This one measures identity, and that difference runs
through the whole design.

Why it outranks the behavioural rules
-------------------------------------
A structuring finding says the pattern looks like evasion and invites an
investigation. A sanctions match says the institution may be legally
forbidden to move this money at all. The obligation attaches to the name,
not to what the account did, so R009 sits at the top of the typology
precedence and carries ``CRITICAL`` severity — an analyst must see it
first whatever else the account was doing.

Why both sides of the transaction
---------------------------------
Screening only the account holder is the mistake that makes a screening
programme look complete and catch nothing: a customer the bank onboarded
has already been screened at onboarding, while the counterparty on an
inbound remittance has not been screened by anybody. Both are screened
here, each as its own finding, because "your customer matched" and "the
person who paid your customer matched" are two different investigations.

What the rule does **not** decide
---------------------------------
It does not block a payment, it does not call a list publisher, and it
does not declare anybody sanctioned. It records that a name on an active
list scored at or above the configured threshold, names the list and the
version, and says on what basis the two names were considered similar.
The decision is a human's, and the exemption mechanism is how that
decision is recorded so the same false positive does not return weekly.

Why silence when there is no list
---------------------------------
``ctx.watchlist`` is ``None`` when the caller screened without lists, and
empty when no version has been activated. Neither produces a finding and
neither produces a *negative* finding: "no sanctioned name was found" and
"no list was consulted" would otherwise be indistinguishable in the
evidence, and the second one is a control failure rather than a clean
result.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from src.config import Settings
from src.constants import RiskLevel, Typology
from src.screening.rules.base import (
    Comparison,
    ParamDirection,
    ParamKind,
    ParamSpec,
    Rule,
    RuleContext,
    TuningObservation,
    truncate_list,
)
from src.screening.rules.registry import register_rule
from src.screening.schemas import RuleHit
from src.watchlist.matching import (
    MatchCandidate,
    ScreenedName,
    WatchlistEntrySnapshot,
    WatchlistSnapshot,
    rank_candidates,
)

#: What the matched name was to the transaction. Reaches the evidence, so
#: an analyst reading a filing knows which party is on the list.
CUSTOMER_ROLE = "customer"
COUNTERPARTY_ROLE = "counterparty"


@dataclass(frozen=True, slots=True)
class _Subject:
    """One name to screen, and why it is in scope.

    Built before any scoring so the subjects can be ordered
    deterministically. Candidate ranking reaches the evidence hash, and
    an order that depended on dictionary insertion would make the hash
    depend on the order transactions arrived in.
    """

    raw: str
    role: str
    txn_ids: tuple[str, ...]


@register_rule
class WatchlistMatchRule(Rule):
    rule_id = "R009"
    rule_name = "Sanctions / Watchlist Name Match"
    severity = RiskLevel.CRITICAL
    typology = Typology.SANCTIONS_MATCH
    regulation_ref = (
        "UNSCR 1267/1373 via BFIU circulars / FATF Recommendation 6 — targeted financial sanctions"
    )
    description = (
        "The account holder's name, or a counterparty's, matches an entry on an active "
        "sanctions or watchlist at or above the configured similarity threshold. Reports "
        "the list, the version and the basis of the match; it does not decide the outcome."
    )
    template_id = "watchlist_match"
    parameters_spec = (
        ParamSpec(
            name="watchlist_match_threshold",
            label="Match threshold",
            kind=ParamKind.SIMILARITY,
            direction=ParamDirection.HIGHER_IS_LOOSER,
            minimum=Decimal("0.5000"),
            maximum=Decimal("1.0000"),
            unit="similarity",
            help_text=(
                "Similarity at or above which a name is reported. Raising it lets "
                "transliteration variants of a listed name pass unreviewed; lowering it "
                "fills the queue with coincidences, which is how a screening queue stops "
                "being read at all."
            ),
        ),
        ParamSpec(
            name="watchlist_strong_match_threshold",
            label="Strong-match band",
            kind=ParamKind.SIMILARITY,
            direction=ParamDirection.HIGHER_IS_LOOSER,
            minimum=Decimal("0.5000"),
            maximum=Decimal("1.0000"),
            unit="similarity",
            help_text=(
                "Score at or above which a match is presented as probable rather than as a "
                "lead. Presentation only — it never changes whether an alert is raised."
            ),
        ),
        ParamSpec(
            name="watchlist_score",
            label="Score contribution",
            kind=ParamKind.INTEGER,
            direction=ParamDirection.LOWER_IS_LOOSER,
            minimum=Decimal(0),
            maximum=Decimal(100),
            unit="points",
        ),
        ParamSpec(
            name="watchlist_max_hits",
            label="Matches reported per name",
            kind=ParamKind.INTEGER,
            direction=ParamDirection.LOWER_IS_LOOSER,
            minimum=Decimal(1),
            maximum=Decimal(50),
            unit="entries",
            help_text=(
                "Caps the candidates carried in one finding's evidence. A name matching "
                "hundreds of entries is a data problem, and hundreds of evidence rows make "
                "the alert unreadable without answering it."
            ),
        ),
    )

    tuning_observations = (
        TuningObservation(
            parameter="watchlist_match_threshold",
            evidence_key="best_score",
            comparison=Comparison.AT_OR_ABOVE,
            label="the strongest name-similarity score",
        ),
    )

    def score(self, settings: Settings) -> int:
        return settings.watchlist_score

    def threshold_summary(self, settings: Settings) -> str:
        return (
            "a customer or counterparty name scoring >= "
            f"{settings.watchlist_match_threshold} against an active sanctions or watchlist"
        )

    def parameters(self, settings: Settings) -> dict[str, str]:
        return {
            "match_threshold": format(settings.watchlist_match_threshold, "f"),
            "strong_match_threshold": format(settings.watchlist_strong_match_threshold, "f"),
            "max_hits_per_name": str(settings.watchlist_max_hits),
            "screens": "the account holder and every named counterparty",
            "comparison": ">= (the threshold itself is a match)",
            "bases": "exact, token_set (reordering), fuzzy (Jaro-Winkler), phonetic",
            "no_active_list": "no hit; an unconsulted list is unknown, not 'clean'",
            "exemptions": "an approved, unexpired exemption suppresses that pairing only",
        }

    def evaluate(self, ctx: RuleContext) -> list[RuleHit]:
        surface = ctx.watchlist
        # No snapshot and an empty snapshot are both "nothing was
        # screened". Neither is evidence that nothing matched.
        if surface is None or surface.is_empty:
            return []

        settings = ctx.settings
        threshold = settings.watchlist_match_threshold
        strong = settings.watchlist_strong_match_threshold
        per_name = settings.watchlist_max_hits

        hits: list[RuleHit] = []
        for subject in _subjects(ctx):
            name = ScreenedName.build(subject.raw)
            if not name.is_screenable:
                # A one-character counterparty name matches everything.
                # Refusing to screen it is the honest outcome.
                continue

            candidates = rank_candidates(
                name,
                surface.index,
                threshold=threshold,
                limit=per_name + surface.exempt_count_for(ctx.customer_id),
            )
            kept, exempted = _apply_exemptions(ctx.customer_id, candidates, surface)
            if not kept:
                continue
            kept = kept[:per_name]

            best = kept[0]
            hits.append(
                self.hit(
                    settings,
                    {
                        "screened_name": subject.raw,
                        "screened_role": subject.role,
                        "normalised_name": name.normalised,
                        "match_count": len(kept),
                        "best_score": format(best.score, "f"),
                        "best_basis": best.basis.value,
                        # Stated rather than left for the reader to infer
                        # from the score: the band is configurable, and an
                        # alert read a year later should not need today's
                        # configuration to be interpreted.
                        "is_strong_match": best.score >= strong,
                        "match_threshold": format(threshold, "f"),
                        "strong_match_threshold": format(strong, "f"),
                        "matches": [candidate.as_evidence() for candidate in kept],
                        # The exact lists consulted, so a filing can cite
                        # them and a replay can be checked against them.
                        "lists_screened": [
                            f"{code}@v{version}" for code, version in surface.versions
                        ],
                        "exempted_count": len(exempted),
                        "exempted_ids": truncate_list([entry.external_id for entry in exempted]),
                        "txn_ids": truncate_list(list(subject.txn_ids)),
                        "txn_count": len(subject.txn_ids),
                    },
                )
            )
            if len(hits) >= per_name:
                # The same cap bounds the findings per account. An account
                # whose every counterparty matches is a data-quality
                # incident, not forty alerts.
                break
        return hits


def _subjects(ctx: RuleContext) -> list[_Subject]:
    """Every name this account puts in scope, in a stable order.

    The account holder first, then counterparties by normalised name.
    Counterparties are grouped by the name as written: the same remitter
    across six transactions is one finding citing six transactions, not
    six findings.
    """
    subjects: list[_Subject] = []
    if ctx.profile is not None and ctx.profile.full_name.strip():
        subjects.append(
            _Subject(
                raw=ctx.profile.full_name,
                role=CUSTOMER_ROLE,
                txn_ids=tuple(txn.txn_id for txn in ctx.transactions),
            )
        )

    grouped: dict[str, list[str]] = {}
    for txn in ctx.transactions:
        counterparty = (txn.counterparty_name or "").strip()
        if counterparty:
            grouped.setdefault(counterparty, []).append(txn.txn_id)

    subjects.extend(
        _Subject(raw=raw, role=COUNTERPARTY_ROLE, txn_ids=tuple(txn_ids))
        for raw, txn_ids in sorted(grouped.items())
    )
    return subjects


def _apply_exemptions(
    customer_id: str,
    candidates: Iterable[MatchCandidate],
    surface: WatchlistSnapshot,
) -> tuple[list[MatchCandidate], list[WatchlistEntrySnapshot]]:
    """Split ranked candidates into reportable and discounted.

    The discounted ones are **counted and named** in the evidence rather
    than dropped silently. An alert that quietly omits a suppressed match
    hides the suppression from the person reviewing the alert, and the
    suppression is exactly the decision that needs reviewing.
    """
    kept: list[MatchCandidate] = []
    exempted: list[WatchlistEntrySnapshot] = []
    for candidate in candidates:
        if surface.is_exempt(customer_id, candidate):
            exempted.append(candidate.entry)
        else:
            kept.append(candidate)
    return kept, exempted
