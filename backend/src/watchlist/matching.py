"""Name matching: normalisation, phonetics, similarity and blocking.

Pure functions and frozen data. No database, no clock, no randomness —
the same discipline as the rule engine, and for the same reason: a
sanctions match reaches a filing, and a filing has to be reproducible
from its stored inputs years later.

Why the scores are ``Decimal`` and not ``float``
------------------------------------------------
A similarity score lands in the rule's evidence, the evidence is hashed,
and ``canonical_json`` refuses floats outright. That refusal is not
fussiness: ``0.1 + 0.2`` differs from ``0.3``, platform float formatting
has differed historically, and an ``evidence_hash`` that depends on the
machine makes the whole determinism claim false. Every ratio here is
computed in ``Decimal`` from integer counts and quantised to four places,
so two runs on two machines produce the same bytes.

Why both fuzzy and phonetic
---------------------------
Bengali and Arabic names reach a Latin-script banking feed through a
clerk's ear. "Mohammad Khaled Hossain" is also written Md Khalid Hussain,
Mohd Khaleed Hosain and Muhammad Kaled Hussein. Edit distance catches the
first kind of variation (a letter added or swapped) and misses the second
(a different but equally valid transliteration). A phonetic key catches
the second and is far too generous on its own. Neither alone is honest;
the rule requires fuzzy similarity **or** phonetic agreement with a
token-level anchor, and records which one fired so the analyst clearing
it knows what they are looking at.

Why blocking
------------
The OFAC SDN list is around 17,000 entries. Screening 60,000
transactions against it pairwise is 10^9 comparisons. Entries are indexed
by the phonetic key of each of their tokens, so a candidate name is
compared only against entries that share at least one token's sound — a
few dozen, not seventeen thousand. Blocking changes the cost, never the
verdict: an entry sharing no token sound cannot reach the threshold.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Final, Self

from src.watchlist.constants import (
    CANONICAL_GIVEN_NAMES,
    NAME_PARTICLES,
    PHONETIC_DIGRAPHS,
    PHONETIC_VOWELS,
    TITLES,
    EntityType,
    MatchBasis,
)

__all__ = [
    "NAME_TEST_LIMIT",
    "MatchCandidate",
    "NameIndex",
    "ScreenedName",
    "WatchlistEntrySnapshot",
    "WatchlistSnapshot",
    "comparison_tokens",
    "jaro_winkler",
    "normalise_name",
    "phonetic_key",
    "rank_candidates",
    "score_pair",
    "snapshots_for",
    "token_alignment",
]

#: Similarity is reported to four decimal places. Enough to order
#: candidates, few enough that the figure reads as a score rather than as
#: false precision in an evidence payload.
_SCORE_PLACES: Final = Decimal("0.0001")
#: Quantised to the same places as a computed score. An exact match
#: reporting "1" where a fuzzy one reports "0.9492" reads as two
#: different measurements in the same evidence payload, and the figures
#: are compared by eye far more often than by code.
_ONE: Final = Decimal(1).quantize(_SCORE_PLACES)
_ZERO: Final = Decimal(0).quantize(_SCORE_PLACES)

#: Winkler's prefix bonus: up to four leading characters, weighted 0.1
#: each. The standard constants, stated here rather than inlined so the
#: formula in :func:`jaro_winkler` can be checked against the literature.
_WINKLER_PREFIX_MAX: Final = 4
_WINKLER_WEIGHT: Final = Decimal("0.1")


# ══════════════════════════════════════════════════════════════════════
#  Normalisation
# ══════════════════════════════════════════════════════════════════════


def normalise_name(raw: str) -> str:
    """Casefold, strip accents and punctuation, collapse whitespace.

    Accents go through NFKD decomposition rather than a replacement
    table: "Hüseyin" and "Huseyin" are the same name, and a table would
    have to enumerate every diacritic anyone has ever typed.

    Punctuation becomes a space, not nothing. "Al-Qaeda" must tokenise as
    two tokens; deleting the hyphen would weld it into one token that
    matches neither "al" nor "qaeda".
    """
    decomposed = unicodedata.normalize("NFKD", raw)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = "".join(ch if ch.isalnum() else " " for ch in stripped.casefold())
    return " ".join(cleaned.split())


def comparison_tokens(normalised: str) -> tuple[str, ...]:
    """The tokens a comparison actually uses.

    Titles and connective particles are dropped and spelling families are
    collapsed, so "Mr Md Khaled" and "Mohammad Khaleed" meet on the same
    ground. The *stored* name keeps everything — only the comparison is
    reduced, because an analyst must still see the name as the feed sent
    it.

    Returns the tokens in their original order. Order is preserved rather
    than sorted so a caller can tell "Karim Rahman" from "Rahman Karim"
    when it wants to, and sort them itself when it does not.
    """
    tokens: list[str] = []
    for token in normalised.split():
        if token in TITLES or token in NAME_PARTICLES:
            continue
        tokens.append(CANONICAL_GIVEN_NAMES.get(token, token))
    # A name that is nothing but titles keeps them: "Dr" alone is a
    # terrible name to screen on, and an empty token tuple would silently
    # match nothing rather than being visibly useless.
    return tuple(tokens) if tokens else tuple(normalised.split())


def phonetic_key(token: str) -> str:
    """A transliteration-tolerant sound key for one token.

    Three steps, each justified by how these names actually vary:

    1. **Digraph folding.** ``ph→f``, ``kh→k``, ``sh→s`` — the choices
       that differ between two clerks writing the same name.
    2. **Vowel dropping after the first character.** Vowel choice is the
       least stable part of a transliterated name ("Hossain", "Hussain",
       "Hussein"). The first character is kept because losing it makes
       "Amin" and "Momin" collide.
    3. **Run collapsing.** "Rahhman" and "Rahman" must agree.

    This is deliberately *not* Soundex or Double Metaphone. Both are
    tuned for English and Anglo-European surnames: Soundex codes
    ``Khaled`` and ``Khalid`` alike but also collapses distinctions that
    matter here, and neither knows that ``ph`` and ``f`` are the same
    sound in a Bengali transliteration. A short, documented key whose
    behaviour can be read off the table in ``constants.py`` is worth more
    than an imported black box nobody on the team can explain to an
    auditor.
    """
    folded = token
    for digraph, replacement in PHONETIC_DIGRAPHS:
        folded = folded.replace(digraph, replacement)
    if not folded:
        return ""

    head, tail = folded[0], folded[1:]
    consonants = "".join(ch for ch in tail if ch not in PHONETIC_VOWELS)

    collapsed: list[str] = []
    for char in head + consonants:
        if not collapsed or collapsed[-1] != char:
            collapsed.append(char)
    return "".join(collapsed)


# ══════════════════════════════════════════════════════════════════════
#  Similarity
# ══════════════════════════════════════════════════════════════════════


def jaro_winkler(left: str, right: str) -> Decimal:
    """Jaro-Winkler similarity in ``[0, 1]``, exact to four places.

    Computed in ``Decimal`` throughout. The standard algorithm is defined
    over integer counts — matches, transpositions, prefix length — so the
    only place a float could creep in is the division, and doing those in
    ``Decimal`` costs a little speed and buys a score that is identical on
    every machine that will ever recompute this evidence.
    """
    if left == right:
        return _ONE
    if not left or not right:
        return _ZERO

    window = max(len(left), len(right)) // 2 - 1
    if window < 0:
        window = 0

    left_matched = [False] * len(left)
    right_matched = [False] * len(right)
    matches = 0

    for index, char in enumerate(left):
        start = max(0, index - window)
        stop = min(index + window + 1, len(right))
        for other in range(start, stop):
            if right_matched[other] or right[other] != char:
                continue
            left_matched[index] = True
            right_matched[other] = True
            matches += 1
            break

    if matches == 0:
        return _ZERO

    # Transpositions: matched characters that appear in a different order.
    transpositions = 0
    right_index = 0
    for index, matched in enumerate(left_matched):
        if not matched:
            continue
        while not right_matched[right_index]:
            right_index += 1
        if left[index] != right[right_index]:
            transpositions += 1
        right_index += 1
    half_transpositions = Decimal(transpositions) / Decimal(2)

    matches_decimal = Decimal(matches)
    jaro = (
        matches_decimal / Decimal(len(left))
        + matches_decimal / Decimal(len(right))
        + (matches_decimal - half_transpositions) / matches_decimal
    ) / Decimal(3)

    prefix = 0
    for left_char, right_char in zip(left, right, strict=False):
        if left_char != right_char or prefix == _WINKLER_PREFIX_MAX:
            break
        prefix += 1

    score = jaro + Decimal(prefix) * _WINKLER_WEIGHT * (_ONE - jaro)
    return min(score, _ONE).quantize(_SCORE_PLACES, rounding=ROUND_HALF_UP)


# ══════════════════════════════════════════════════════════════════════
#  Entries, candidates and the blocking index
# ══════════════════════════════════════════════════════════════════════


@dataclass(frozen=True, slots=True)
class WatchlistEntrySnapshot:
    """One listed name, in the form screening reads it.

    Frozen, and built once when a list version is loaded. The rule
    receives these rather than ORM rows so it stays importable without a
    database and cannot trigger a lazy load mid-evaluation.
    """

    entry_id: str
    watchlist_code: str
    watchlist_name: str
    version: int
    external_id: str
    full_name: str
    entity_type: EntityType
    country: str
    programs: tuple[str, ...]
    #: Precomputed so a portfolio screening normalises each listed name
    #: once rather than once per transaction.
    normalised: str
    tokens: tuple[str, ...]
    phonetic: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class MatchCandidate:
    """A scored pairing of a screened name with a listed name."""

    entry: WatchlistEntrySnapshot
    score: Decimal
    basis: MatchBasis
    #: Tokens the two names share after normalisation. An analyst reads
    #: this first: two names sharing no token at all are a phonetic
    #: coincidence, however high the score.
    shared_tokens: tuple[str, ...]

    def as_evidence(self) -> dict[str, object]:
        """The match as it appears in a rule hit.

        Every value is a string, an int or a list of strings. No floats,
        because this dictionary is hashed.
        """
        return {
            "entry_id": self.entry_id_for_evidence,
            "watchlist": self.entry.watchlist_code,
            "watchlist_name": self.entry.watchlist_name,
            "list_version": self.entry.version,
            "listed_name": self.entry.full_name,
            "listed_id": self.entry.external_id,
            "entity_type": self.entry.entity_type.value,
            "listed_country": self.entry.country,
            "programs": list(self.entry.programs),
            "score": format(self.score, "f"),
            "basis": self.basis.value,
            "shared_tokens": list(self.shared_tokens),
        }

    @property
    def entry_id_for_evidence(self) -> str:
        """The stable identifier an exemption is recorded against."""
        return self.entry.entry_id


class NameIndex:
    """Blocked index over one or more active list versions.

    Built once per screening run and shared across every account, so the
    cost of indexing 17,000 names is paid once rather than per
    transaction.
    """

    __slots__ = ("_by_exact", "_by_phonetic", "_entries")

    def __init__(self, entries: Iterable[WatchlistEntrySnapshot]) -> None:
        self._entries: tuple[WatchlistEntrySnapshot, ...] = tuple(entries)
        by_exact: dict[str, list[WatchlistEntrySnapshot]] = {}
        by_phonetic: dict[str, list[WatchlistEntrySnapshot]] = {}
        for entry in self._entries:
            by_exact.setdefault(entry.normalised, []).append(entry)
            # Indexed under every token's sound, not just the first. A
            # feed that sends "Hossain, Mohammad Khaled" reversed must
            # still reach the same entry.
            for key in set(entry.phonetic):
                if key:
                    by_phonetic.setdefault(key, []).append(entry)
        self._by_exact: Mapping[str, tuple[WatchlistEntrySnapshot, ...]] = {
            key: tuple(rows) for key, rows in by_exact.items()
        }
        self._by_phonetic: Mapping[str, tuple[WatchlistEntrySnapshot, ...]] = {
            key: tuple(rows) for key, rows in by_phonetic.items()
        }

    def __len__(self) -> int:
        return len(self._entries)

    @property
    def entries(self) -> tuple[WatchlistEntrySnapshot, ...]:
        return self._entries

    def candidates_for(self, phonetic: Sequence[str]) -> tuple[WatchlistEntrySnapshot, ...]:
        """Entries worth comparing against a name with these token sounds.

        Deduplicated by entry id and returned in a stable order: the
        candidate order reaches the evidence through the ranking, so it
        must not depend on dictionary iteration order across runs.
        """
        seen: dict[str, WatchlistEntrySnapshot] = {}
        for key in phonetic:
            for entry in self._by_phonetic.get(key, ()):
                seen.setdefault(entry.entry_id, entry)
        return tuple(sorted(seen.values(), key=lambda entry: entry.entry_id))

    def exact(self, normalised: str) -> tuple[WatchlistEntrySnapshot, ...]:
        return self._by_exact.get(normalised, ())


@dataclass(frozen=True, slots=True)
class ScreenedName:
    """A name to screen, normalised once."""

    raw: str
    normalised: str = field(default="")
    tokens: tuple[str, ...] = field(default=())
    phonetic: tuple[str, ...] = field(default=())

    @classmethod
    def build(cls, raw: str) -> ScreenedName:
        normalised = normalise_name(raw)
        tokens = comparison_tokens(normalised)
        return cls(
            raw=raw,
            normalised=normalised,
            tokens=tokens,
            phonetic=tuple(phonetic_key(token) for token in tokens),
        )

    @property
    def is_screenable(self) -> bool:
        """Is there enough name here to screen at all?

        A single character, or an empty string once punctuation is
        stripped, produces matches against everything. Refusing to screen
        it is the honest outcome — a match on "A" is not a finding.
        """
        return bool(self.tokens) and len("".join(self.tokens)) >= 3


def token_alignment(left: Sequence[str], right: Sequence[str]) -> Decimal:
    """Mean best-token similarity, measured over the **longer** name.

    Why the longer name is the denominator. Scoring over the shorter one
    would rate "Karim" against "Mohammad Khaled Karim" a perfect match,
    because every token of the shorter name has a perfect partner. Taking
    the longer name as the denominator makes each token the shorter name
    *cannot* account for cost something, which is exactly how a human
    reads a partial name match: two of three names agreeing is strong,
    one of three is not.

    Greedy rather than optimal assignment. Finding the best global
    pairing is the Hungarian algorithm; on name-length token lists the
    greedy result differs only when two tokens of one name are near
    duplicates, which for a personal name means the same token twice.
    The cost of being wrong in that case is a score a hundredth too low,
    and the cost of the optimal version is an implementation nobody can
    check against the literature in review.
    """
    if not left or not right:
        return _ZERO
    longer, shorter = (left, right) if len(left) >= len(right) else (right, left)

    total = _ZERO
    for token in longer:
        best = max((jaro_winkler(token, other) for other in shorter), default=_ZERO)
        total += best
    return (total / Decimal(len(longer))).quantize(_SCORE_PLACES, rounding=ROUND_HALF_UP)


def score_pair(name: ScreenedName, entry: WatchlistEntrySnapshot) -> MatchCandidate | None:
    """Score one screened name against one listed name.

    The basis is decided before the score is reported, in order of how
    much an analyst can trust it:

    * **exact** — identical once normalised. Score 1.
    * **token set** — the same tokens in a different order. "Hossain
      Mohammad Khaled" is the same person as "Mohammad Khaled Hossain"
      and a feed that sends surname-first is not a weaker match, so this
      scores 1 as well. String distance would rate it near zero, which is
      why reordering is handled before any edit distance is computed.
    * **fuzzy** — mean best-token Jaro-Winkler, measured over the longer
      name. This is the workhorse: it is what catches "Md Khalid Hussain"
      against "Mohammad Khaled Hossain", where the whole-string distance
      is diluted by every token differing a little.
    * **phonetic** — the token similarity is too weak to stand on, but
      the token sounds agree. The weakest basis, and the one an analyst
      should read with the shared tokens in hand.

    ``None`` when there is no shared ground at all. Returning a zero
    score instead would put thousands of non-matches in front of a human.
    """
    if not name.is_screenable:
        return None

    entry_set = set(entry.tokens)
    name_set = set(name.tokens)
    shared = tuple(sorted(name_set & entry_set))

    if name.normalised == entry.normalised:
        return MatchCandidate(entry=entry, score=_ONE, basis=MatchBasis.EXACT, shared_tokens=shared)

    if name_set == entry_set:
        return MatchCandidate(
            entry=entry, score=_ONE, basis=MatchBasis.TOKEN_SET, shared_tokens=shared
        )

    aligned = token_alignment(name.tokens, entry.tokens)
    phonetic_agrees = bool(set(name.phonetic) & set(entry.phonetic))

    # 0.5 is a floor on *reporting*, not the decision threshold. The rule
    # applies its own configured threshold; this only keeps pairings with
    # no plausible relationship out of the candidate list entirely.
    if aligned >= Decimal("0.5"):
        return MatchCandidate(
            entry=entry, score=aligned, basis=MatchBasis.FUZZY, shared_tokens=shared
        )
    if phonetic_agrees:
        return MatchCandidate(
            entry=entry, score=aligned, basis=MatchBasis.PHONETIC, shared_tokens=shared
        )
    return None


# ══════════════════════════════════════════════════════════════════════
#  The screening surface
# ══════════════════════════════════════════════════════════════════════

#: Hits one ranking returns by default. The administrator's test screen
#: answers "would this name alert?", which the top handful answers; a
#: thousand rows answer nothing.
NAME_TEST_LIMIT: Final = 25


@dataclass(frozen=True, slots=True)
class WatchlistSnapshot:
    """Every list in force at one instant, indexed and ready to screen.

    Lives here, with the matcher, rather than with the service that reads
    the database. The rule engine must be able to take a screening
    surface without importing a session, a repository or an audit log —
    the whole engine is testable from frozen data, and a rule that could
    reach a service would be a rule that could reach the clock.
    """

    as_of: datetime
    index: NameIndex
    #: ``(customer_id, watchlist_code, entry_external_id)`` in force.
    exemptions: frozenset[tuple[str, str, str]] = frozenset()
    #: ``(code, version)`` pairs, for the evidence header: an alert has
    #: to name the exact list version that raised it.
    versions: tuple[tuple[str, int], ...] = ()

    @property
    def is_empty(self) -> bool:
        """No active list — the rule stays silent rather than guessing."""
        return len(self.index) == 0

    def is_exempt(self, customer_id: str, candidate: MatchCandidate) -> bool:
        key = (customer_id, candidate.entry.watchlist_code, candidate.entry.external_id)
        return key in self.exemptions

    def exempt_count_for(self, customer_id: str) -> int:
        """How many pairings this customer has cleared.

        A caller that wants *n* reportable matches has to rank *n plus
        this* candidates, or a customer with cleared matches would get a
        short list — the suppressed entries would eat the limit before
        the reportable ones were reached.
        """
        return sum(1 for key in self.exemptions if key[0] == customer_id)

    @classmethod
    def empty(cls, as_of: datetime) -> WatchlistSnapshot:
        """The surface of a bank that has activated no list yet.

        An explicit empty snapshot rather than ``None``: a rule that has
        to test for a missing snapshot gets written once with the test
        and once without.
        """
        return cls(as_of=as_of, index=NameIndex(()))

    @classmethod
    def of(cls, as_of: datetime, entries: Iterable[WatchlistEntrySnapshot], **kwargs: Any) -> Self:
        """Build from entries, deriving the version header from them."""
        materialised = tuple(entries)
        return cls(
            as_of=as_of,
            index=NameIndex(materialised),
            versions=tuple(sorted({(row.watchlist_code, row.version) for row in materialised})),
            **kwargs,
        )


def rank_candidates(
    name: ScreenedName,
    index: NameIndex,
    *,
    threshold: Decimal,
    limit: int = NAME_TEST_LIMIT,
    entity_types: frozenset[EntityType] | None = None,
) -> list[MatchCandidate]:
    """Score a name against the blocked index and return the best matches.

    One function, used by rule R009 and by the administrator's test
    screen. Written once because two implementations of "what matches
    this name" diverge, and the first anyone notices is a filing citing a
    match the screen cannot reproduce.

    Ties are broken by list code and listed id. Score alone is not a
    total order — two entries can score identically — and an unstable
    order would reach the evidence hash and break reproducibility.

    One listed entry appears at most once, at its **best** scoring name.
    A list entry is indexed once per screenable name — the primary plus
    every alias — and those names share the entry's identity, so an
    alias hit and a primary hit are the same finding about the same
    person. Keeping the best of them is what makes an alias worth
    indexing; keeping the first would make the answer depend on which
    name the blocking index happened to reach first.
    """
    best_by_entry: dict[str, MatchCandidate] = {}

    for entry in (*index.exact(name.normalised), *index.candidates_for(name.phonetic)):
        if entity_types is not None and entry.entity_type not in entity_types:
            continue
        candidate = score_pair(name, entry)
        if candidate is None or candidate.score < threshold:
            continue
        incumbent = best_by_entry.get(entry.entry_id)
        if incumbent is None or candidate.score > incumbent.score:
            best_by_entry[entry.entry_id] = candidate

    scored = sorted(
        best_by_entry.values(),
        key=lambda hit: (-hit.score, hit.entry.watchlist_code, hit.entry.external_id),
    )
    return scored[:limit]


def snapshots_for(
    *,
    watchlist_code: str,
    watchlist_name: str,
    version: int,
    external_id: str,
    full_name: str,
    aliases: Sequence[str] = (),
    entity_type: EntityType = EntityType.UNKNOWN,
    country: str = "",
    programs: Sequence[str] = (),
) -> list[WatchlistEntrySnapshot]:
    """One listed entry → one snapshot per screenable name.

    The primary name and every alias become separate index entries that
    share the entry's identity, so a match on an alias names the same
    listed person, the same evidence row and the same exemption key as a
    match on the primary name.

    Written once and used by both the database read path and the
    file-parsing path. Two implementations of "which names does this
    entry screen under" would differ on aliases first, and the symptom
    would be an alias that matches in the administrator's test screen and
    not in the engine.
    """
    return [
        WatchlistEntrySnapshot(
            entry_id=external_id,
            watchlist_code=watchlist_code,
            watchlist_name=watchlist_name,
            version=version,
            external_id=external_id,
            full_name=name,
            entity_type=entity_type,
            country=country,
            programs=tuple(programs),
            normalised=(normalised := normalise_name(name)),
            tokens=(tokens := comparison_tokens(normalised)),
            phonetic=tuple(phonetic_key(token) for token in tokens),
        )
        for name in (full_name, *aliases)
        if name.strip()
    ]
