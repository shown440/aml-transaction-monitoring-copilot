"""Output guardrail: reject a narrative that cites a figure it was not given.

The problem being solved
------------------------
Telling a model "cite only the figures in the evidence" reduces invention.
It does not prevent it. A hallucinated amount in an STR narrative is the
worst failure mode this system has — a document transmitted to the
regulator stating a figure that does not exist in the bank's records.

So the instruction is backed by a check. Every monetary figure in the
generated text is extracted and matched against the figures actually
present in the evidence. An unsupported one means the draft is rejected
and the deterministic template is filed in its place.

Why this is structural rather than hopeful
------------------------------------------
The model is never handed a path to an amount it may not use: the prompt
contains that alert's evidence and nothing else. The guardrail then
verifies the output against the same closed set. An invented figure cannot
reach an analyst, let alone the regulator.

Tolerances, and why they exist
------------------------------
Prose legitimately reformats numbers. ``1000000.00`` may be written as
"BDT 10,00,000", "10 lakh", "1,000,000" or "1 million", and a figure may
be a sum the model computed from several evidence amounts. The matcher
therefore accepts:

* any amount appearing anywhere in the evidence payloads;
* any **sum** of amounts from a single rule's evidence (an aggregate the
  model is explicitly asked to state);
* small integers and percentages, which are counts and ratios rather than
  money;
* a configured relative tolerance, for rounding in prose.

Each tolerance is a deliberate loosening, and together they are what keeps
the guardrail from rejecting correct drafts — a check that fires on good
output gets switched off, which would be worse than no check at all.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Final

from src.common.logging import get_logger
from src.screening.schemas import RuleHit

log = get_logger(__name__)

#: A number in prose: 1000000, 1,000,000, 10,00,000, 2500000.50
_NUMBER_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"\b\d{1,3}(?:,\d{2,3})*(?:\.\d{1,2})?\b|\b\d+(?:\.\d{1,2})?\b"
)

#: "10 lakh", "2.5 crore" — written-scale amounts common in South Asian prose.
_SCALE_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*(lakh|lac|crore|million|billion)\b", re.IGNORECASE
)
_SCALE_FACTORS: Final[dict[str, Decimal]] = {
    "lakh": Decimal("100000"),
    "lac": Decimal("100000"),
    "crore": Decimal("10000000"),
    "million": Decimal("1000000"),
    "billion": Decimal("1000000000"),
}

#: Below this, a number is a count, a percentage, a rule number or an hour
#: count — not an amount of money. Checking them would produce constant
#: false rejections on sentences like "four cash deposits within 48 hours".
_MONEY_FLOOR: Final[Decimal] = Decimal("1000")

#: Identifiers, stripped before any figure is extracted.
#:
#: An account number is not an amount of money, but its digits look
#: exactly like one. ``ACC-003149`` yields ``3149``, which clears the
#: money floor below, is checked against the evidence, is not found, and
#: rejects a perfectly accurate narrative. ``ACC-000136`` happens to yield
#: ``136`` and passes — so whether the control worked depended on how
#: large the account's serial number was, which is not a property anyone
#: would think to test for.
#:
#: The rule: a token containing **both** a letter and a digit is an
#: identifier. Money in this system is always pure digits with optional
#: separators (``2,500,000.00``), and the currency code is a separate
#: token (``BDT 2,500,000.00``), so neither is touched. This covers
#: account numbers, customer ids, alert ids, rule ids and txn ids in one
#: rule rather than one pattern per format.
_IDENTIFIER_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"\b(?=[\w-]*[A-Za-z])(?=[\w-]*\d)[\w-]+\b"
)

#: Dates, stripped before any figure is extracted.
#:
#: Evidence payloads carry ISO-8601 timestamps, so a correct narrative
#: says "on 2026-05-30". Left in place, the year clears the money floor
#: and is checked as an amount — and a guardrail that rejects an accurate
#: draft for quoting a date is a guardrail somebody switches off, which
#: is worse than not having one. A real amount keeps its decimal part or
#: its thousands separators, so the loss is limited to an invented bare
#: figure between 1900 and 2099: a few thousand taka, against a control
#: that stays usable.
_DATE_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?)?\b"
    r"|\b(?:19|20)\d{2}\b(?!\s*(?:\.\d)|,\d)"
)

#: Bengali-script digits mapped to their ASCII equivalents.
#:
#: The narrative carries a Bengali summary, and a model writing it uses
#: Bengali numerals for both amounts and dates. Every pattern above is
#: written against ASCII digits — ``\d`` happens to match both, but the
#: year alternative in the date pattern anchors on a literal ``19`` or
#: ``20`` and cannot. Scanning a normalised copy keeps one set of rules
#: for both scripts instead of a second pattern per script, which is the
#: version that drifts.
#:
#: One character maps to one character, so offsets are preserved and a
#: rejected figure is still reported in the script the model used.
_DIGIT_NORMALISATION: Final[dict[int, str]] = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

#: Relative tolerance for prose rounding ("approximately BDT 38 lakh").
_RELATIVE_TOLERANCE: Final[Decimal] = Decimal("0.01")

#: Cap on the subset-sum search. Evidence lists are already truncated, and
#: an unbounded powerset over a long list would be the slowest thing in the
#: request path.
_MAX_SUM_TERMS: Final[int] = 4


@dataclass(frozen=True, slots=True)
class GuardrailResult:
    """Outcome of checking one narrative."""

    passed: bool
    unsupported_figures: tuple[str, ...] = ()
    checked_figures: int = 0

    @property
    def notes(self) -> list[str]:
        """Human-readable findings, stored on the narrative record."""
        if self.passed:
            return []
        return [
            f"Figure '{figure}' is not present in, or derivable from, the rule evidence."
            for figure in self.unsupported_figures
        ]


def collect_evidence_figures(hits: list[RuleHit]) -> set[Decimal]:
    """Every monetary value the model was shown, plus derivable aggregates.

    Walks the evidence payloads recursively because amounts live at
    different depths — top-level keys, ``individual_amounts`` lists, and
    nested ``transactions`` entries.
    """
    allowed: set[Decimal] = set()

    for hit in hits:
        per_rule: set[Decimal] = set()
        summable: set[Decimal] = set()
        _harvest(hit.evidence, per_rule, summable)
        allowed |= per_rule
        # The model is asked to state aggregates, so sums of a rule's
        # *per-transaction* amounts are figures it derived, not invented.
        #
        # Only list-sourced amounts are summable. Scalar reference values
        # — the reporting threshold, a configured floor — must not enter
        # the subset-sum search: adding the threshold to three deposits
        # manufactures a total that matches no real activity, and the
        # guardrail would then accept a figure that is genuinely wrong.
        allowed |= _bounded_sums(summable)

    return allowed


def _harvest(
    node: Any, into: set[Decimal], summable: set[Decimal], *, in_list: bool = False
) -> None:
    """Depth-first collection of anything that parses as a number.

    ``summable`` receives only values found inside a list — the
    per-transaction amounts — which is what aggregates are legitimately
    built from.
    """
    if isinstance(node, dict):
        for value in node.values():
            _harvest(value, into, summable, in_list=in_list)
    elif isinstance(node, list | tuple):
        for value in node:
            _harvest(value, into, summable, in_list=True)
    elif isinstance(node, Decimal | int):
        value = Decimal(node)
        into.add(value)
        if in_list:
            summable.add(value)
    elif isinstance(node, str):
        try:
            value = Decimal(node)
        except (InvalidOperation, ValueError):
            # Ordinary: most strings here are ids, dates and country codes.
            return
        into.add(value)
        if in_list:
            summable.add(value)


def _bounded_sums(values: set[Decimal]) -> set[Decimal]:
    """Sums of up to ``_MAX_SUM_TERMS`` amounts from one rule's evidence."""
    material = sorted(v for v in values if v >= _MONEY_FLOOR)
    if len(material) < 2:
        return set()

    sums: set[Decimal] = set()
    frontier: set[tuple[Decimal, int]] = {(Decimal(0), 0)}
    for value in material:
        frontier |= {
            (running + value, used + 1) for running, used in frontier if used < _MAX_SUM_TERMS
        }
    sums.update(running for running, used in frontier if used >= 2)
    return sums


def extract_figures(text: str) -> list[tuple[str, Decimal]]:
    """Monetary-looking figures in the narrative, as ``(as_written, value)``.

    Written scales are expanded first ("10 lakh" → 1000000) so the number
    inside them is not also checked as a bare ``10``.
    """
    found: list[tuple[str, Decimal]] = []

    # Scan a digit-normalised copy, not the text itself. ``\d`` already
    # matches Bengali-script digits, so ``৩৮,০০,০০০`` is read as a figure
    # and verified — but the date pattern below anchors its year on the
    # literal ``19``/``20``, which ``২০২৬`` is not. The result was an
    # asymmetry between the two scripts: an English draft quoting
    # "on 2026-05-30" passed, while the Bengali summary of the same alert
    # was rejected for the year it had every reason to mention. Normalising
    # first makes every rule below script-independent.
    #
    # The translation is one character for one character, so every offset
    # in ``scanned`` is the same offset in ``text`` and the figure can still
    # be reported exactly as the model wrote it.
    scanned = text.translate(_DIGIT_NORMALISATION)

    def blank(match: re.Match[str]) -> str:
        """Erase a match while preserving every offset after it."""
        return " " * (match.end() - match.start())

    # Identifiers first, then dates. Both are stripped before any figure is
    # read, because both look like money to a digit scanner and neither is:
    # an account number rejected a correct narrative, and a year did too.
    # Order matters — an id like ``ACC-2026-01`` would otherwise lose its
    # middle to the date pattern and leave ``ACC-`` and ``01`` behind.
    remaining = _IDENTIFIER_PATTERN.sub(blank, scanned)
    remaining = _DATE_PATTERN.sub(blank, remaining)

    for match in _SCALE_PATTERN.finditer(remaining):
        magnitude, scale = match.group(1), match.group(2).lower()
        try:
            value = Decimal(magnitude) * _SCALE_FACTORS[scale]
        except (InvalidOperation, KeyError):
            continue
        found.append((text[match.start() : match.end()], value))
        # Blank by position rather than by value: two identical amounts in
        # one sentence would otherwise have the first one erased twice.
        remaining = remaining[: match.start()] + blank(match) + remaining[match.end() :]

    for match in _NUMBER_PATTERN.finditer(remaining):
        try:
            value = Decimal(match.group(0).replace(",", ""))
        except InvalidOperation:
            continue
        if value >= _MONEY_FLOOR:
            found.append((text[match.start() : match.end()], value))

    return found


def _is_supported(value: Decimal, allowed: set[Decimal]) -> bool:
    """Exact match, or within the relative tolerance of an allowed figure."""
    if value in allowed:
        return True
    for candidate in allowed:
        if candidate == 0:
            continue
        if abs(value - candidate) / candidate <= _RELATIVE_TOLERANCE:
            return True
    return False


def check_narrative(*, text: str, hits: list[RuleHit], enabled: bool = True) -> GuardrailResult:
    """Verify that every monetary figure in ``text`` traces to the evidence.

    :param text: the generated prose to check — concatenate the summary and
        the STR draft so one call covers the whole narrative.
    :param hits: the rule hits the narrative was generated from.
    :param enabled: when false, returns a pass without checking. Exists so
        the control can be disabled for debugging, never silently.
    """
    if not enabled:
        return GuardrailResult(passed=True)

    allowed = collect_evidence_figures(hits)
    figures = extract_figures(text)

    unsupported = tuple(written for written, value in figures if not _is_supported(value, allowed))
    if unsupported:
        log.warning(
            "narrative guardrail rejected a draft",
            unsupported=list(unsupported),
            figures_checked=len(figures),
            evidence_figures=len(allowed),
        )

    return GuardrailResult(
        passed=not unsupported,
        unsupported_figures=unsupported,
        checked_figures=len(figures),
    )
