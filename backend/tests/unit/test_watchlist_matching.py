"""Name-matching tests. The part of sanctions screening that is hard.

The plumbing — upload, version, activate — either works or raises. The
matcher is where screening quietly fails: a threshold that looks sensible
and misses every transliteration, or one that matches half the portfolio.
So these tests fix the behaviour at the places a change would do damage:
the separation between a true variant and a coincidence, the stability of
the ordering that reaches the evidence hash, and the refusal to screen a
name too short to mean anything.

No floats anywhere. Scores land in hashed evidence and ``canonical_json``
refuses a float outright, so every assertion here is against ``Decimal``
or a string.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from src.common.hashing import canonical_json
from src.watchlist.constants import EntityType, MatchBasis
from src.watchlist.demo import DEMO_LIST_CODE, demo_snapshot
from src.watchlist.matching import (
    NameIndex,
    ScreenedName,
    WatchlistSnapshot,
    comparison_tokens,
    jaro_winkler,
    normalise_name,
    phonetic_key,
    rank_candidates,
    score_pair,
    snapshots_for,
    token_alignment,
)

THRESHOLD = Decimal("0.88")


def entry(
    name: str,
    *,
    external_id: str = "E1",
    aliases: tuple[str, ...] = (),
    entity_type: EntityType = EntityType.PERSON,
    code: str = "TEST-LIST",
):
    """One listed entry, expanded exactly as the engine expands it."""
    return snapshots_for(
        watchlist_code=code,
        watchlist_name="Test List",
        version=1,
        external_id=external_id,
        full_name=name,
        aliases=aliases,
        entity_type=entity_type,
        country="BD",
        programs=("TEST",),
    )


# ══════════════════════════════════════════════════════════════════════
#  Normalisation
# ══════════════════════════════════════════════════════════════════════


class TestNormalisation:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("Mohammad Khaled Hossain", "mohammad khaled hossain"),
            ("  MOHAMMAD   KHALED  ", "mohammad khaled"),
            ("Mohammad-Khaled, Hossain.", "mohammad khaled hossain"),
            ("Hüseyin Çelik", "huseyin celik"),
        ],
    )
    def test_casefolds_strips_accents_and_punctuation(self, raw, expected):
        """Accents are stripped rather than mapped through a table.

        "Hüseyin" and "Huseyin" are the same name in a banking feed, and a
        per-language table would need maintaining for every script the
        feed can carry.
        """
        assert normalise_name(raw) == expected

    def test_titles_are_dropped_from_comparison(self):
        """A title carries no identity and dilutes every score by a token."""
        assert comparison_tokens(normalise_name("Mr Abdul Karim")) == ("abdul", "karim")

    def test_a_surname_that_reads_as_a_title_is_kept(self):
        """ "Khan" and "Sheikh" are family names in some registers.

        Stripping them would erase identity rather than noise, which is
        why only honorifics are in the title set.
        """
        assert "sheikh" in comparison_tokens(normalise_name("Abdul Karim Sheikh"))

    def test_transliteration_variants_canonicalise_to_one_token(self):
        """Md, Mohd, Mohammed and Muhammad are one name in six spellings."""
        spellings = ("Md", "Mohd", "Muhammad")
        canonical = {comparison_tokens(normalise_name(raw))[0] for raw in spellings}
        assert canonical == {"mohammad"}

    def test_phonetic_key_collapses_spelling_noise(self):
        assert phonetic_key("hossain") == phonetic_key("hussain")
        assert phonetic_key("khaled") == phonetic_key("khalid")


# ══════════════════════════════════════════════════════════════════════
#  Similarity
# ══════════════════════════════════════════════════════════════════════


class TestSimilarity:
    def test_scores_are_decimal_and_quantised(self):
        """Four places, always — including an exact match.

        A score of "1" beside a score of "0.9492" in the same evidence
        payload reads as two different measurements, and the figures are
        compared by eye far more often than by code.
        """
        score = jaro_winkler("abdul", "abdul")
        assert isinstance(score, Decimal)
        assert format(score, "f") == "1.0000"

    def test_alignment_is_measured_over_the_longer_name(self):
        """Otherwise a single name matches everybody who bears it.

        "Karim" against "Mohammad Khaled Karim" has a perfect partner for
        every token of the shorter name. Scoring over the shorter one
        would call that a perfect match.
        """
        partial = token_alignment(("karim",), ("mohammad", "khaled", "karim"))
        full = token_alignment(("mohammad", "khaled", "karim"), ("mohammad", "khaled", "karim"))
        assert partial < THRESHOLD < full

    def test_identical_token_sets_score_one(self):
        assert token_alignment(("a", "b"), ("b", "a")) == Decimal("1.0000")


# ══════════════════════════════════════════════════════════════════════
#  Bases
# ══════════════════════════════════════════════════════════════════════


class TestMatchBasis:
    def test_the_same_name_is_an_exact_match(self):
        candidate = score_pair(
            ScreenedName.build("Mohammad Khaled Hossain"), entry("Mohammad Khaled Hossain")[0]
        )
        assert candidate is not None
        assert candidate.basis is MatchBasis.EXACT
        assert candidate.score == Decimal("1.0000")

    def test_a_reordered_name_is_not_a_weaker_match(self):
        """A feed that sends surname-first is not reporting a different person.

        Edit distance rates this near zero, which is why the token set is
        compared before any distance is computed.
        """
        candidate = score_pair(
            ScreenedName.build("Hossain Mohammad Khaled"), entry("Mohammad Khaled Hossain")[0]
        )
        assert candidate is not None
        assert candidate.basis is MatchBasis.TOKEN_SET
        assert candidate.score == Decimal("1.0000")

    def test_a_transliteration_variant_is_a_fuzzy_match_above_the_threshold(self):
        """The case the whole matcher exists for."""
        candidate = score_pair(
            ScreenedName.build("Md Khalid Hussain"), entry("Mohammad Khaled Hossain")[0]
        )
        assert candidate is not None
        assert candidate.score >= THRESHOLD

    def test_an_unrelated_name_scores_below_the_threshold(self):
        """Measured, not asserted by construction.

        "Rahim Uddin Ahmed" and "Mohammad Khaled Hossain" are both
        ordinary Bangladeshi names. If the matcher cannot separate them it
        is a queue generator, not a control.
        """
        candidate = score_pair(
            ScreenedName.build("Rahim Uddin Ahmed"), entry("Mohammad Khaled Hossain")[0]
        )
        assert candidate is None or candidate.score < THRESHOLD

    def test_a_name_too_short_to_screen_is_refused(self):
        """A match on "A" is not a finding."""
        assert ScreenedName.build("A").is_screenable is False
        assert score_pair(ScreenedName.build("A"), entry("Abdul Karim Sheikh")[0]) is None


# ══════════════════════════════════════════════════════════════════════
#  Index and ranking
# ══════════════════════════════════════════════════════════════════════


class TestRanking:
    def test_an_alias_match_reports_the_same_entry_once(self):
        """Aliases share the entry's identity, so they are one finding.

        A list exists largely because of its aliases; an entry reported
        twice because its alias also matched would double-count one
        listed person in the evidence.
        """
        index = NameIndex(entry("Mohammad Khaled Hossain", aliases=("Md Khalid Hussain",)))
        hits = rank_candidates(ScreenedName.build("Md Khalid Hussain"), index, threshold=THRESHOLD)
        assert len(hits) == 1
        assert hits[0].score == Decimal("1.0000")

    def test_ranking_is_stable_regardless_of_index_order(self):
        """The order reaches the evidence hash, so it must be total."""
        first = entry("Abdul Karim Sheikh", external_id="A1")
        second = entry("Abdul Karim Shaikh", external_id="A2")
        forward = rank_candidates(
            ScreenedName.build("Abdul Karim Sheikh"),
            NameIndex([*first, *second]),
            threshold=Decimal("0.5"),
        )
        backward = rank_candidates(
            ScreenedName.build("Abdul Karim Sheikh"),
            NameIndex([*second, *first]),
            threshold=Decimal("0.5"),
        )
        assert [hit.entry.external_id for hit in forward] == [
            hit.entry.external_id for hit in backward
        ]

    def test_the_limit_keeps_the_best_matches(self):
        rows = [
            *entry("Abdul Karim Sheikh", external_id="A1"),
            *entry("Abdul Karim", external_id="A2"),
        ]
        hits = rank_candidates(
            ScreenedName.build("Abdul Karim Sheikh"),
            NameIndex(rows),
            threshold=Decimal("0.5"),
            limit=1,
        )
        assert len(hits) == 1
        assert hits[0].entry.external_id == "A1"

    def test_entity_type_scoping_excludes_a_vessel(self):
        """Matching a person against a ship is noise, not a finding."""
        rows = entry("Padma Star", entity_type=EntityType.VESSEL)
        hits = rank_candidates(
            ScreenedName.build("Padma Star"),
            NameIndex(rows),
            threshold=THRESHOLD,
            entity_types=frozenset({EntityType.PERSON}),
        )
        assert hits == []

    def test_blocking_does_not_change_the_verdict(self):
        """An entry sharing no token sound cannot reach the threshold.

        Which is what makes the index safe: it changes the cost of
        screening, never the answer.
        """
        rows = [
            *entry("Mohammad Khaled Hossain", external_id="A1"),
            *entry("Nikolai Petrovich Volkov", external_id="A2"),
        ]
        hits = rank_candidates(
            ScreenedName.build("Md Khalid Hussain"), NameIndex(rows), threshold=THRESHOLD
        )
        assert [hit.entry.external_id for hit in hits] == ["A1"]


# ══════════════════════════════════════════════════════════════════════
#  Evidence
# ══════════════════════════════════════════════════════════════════════


class TestEvidence:
    def test_a_candidate_serialises_without_a_float(self):
        """``canonical_json`` refuses floats, and this payload is hashed."""
        candidate = score_pair(
            ScreenedName.build("Md Khalid Hussain"), entry("Mohammad Khaled Hossain")[0]
        )
        assert candidate is not None
        payload = candidate.as_evidence()
        canonical_json(payload)
        assert isinstance(payload["score"], str)

    def test_evidence_names_the_list_and_the_version(self):
        """A filing has to cite which list, and an examiner asks which version."""
        candidate = score_pair(
            ScreenedName.build("Abdul Karim Sheikh"), entry("Abdul Karim Sheikh")[0]
        )
        assert candidate is not None
        payload = candidate.as_evidence()
        assert payload["watchlist"] == "TEST-LIST"
        assert payload["list_version"] == 1


# ══════════════════════════════════════════════════════════════════════
#  The snapshot
# ══════════════════════════════════════════════════════════════════════


class TestSnapshot:
    def test_an_empty_snapshot_is_explicit(self):
        """Not ``None``: a rule testing for a missing snapshot gets written
        once with the test and once without."""
        snapshot = WatchlistSnapshot.empty(as_of=None)  # type: ignore[arg-type]
        assert snapshot.is_empty is True

    def test_the_demo_list_indexes_its_aliases(self):
        snapshot = demo_snapshot()
        assert snapshot.is_empty is False
        assert snapshot.versions == ((DEMO_LIST_CODE, 1),)
        # Ten entries, more index names: every alias screens too.
        assert len(snapshot.index) > 10

    def test_an_exemption_suppresses_exactly_one_pairing(self):
        """Scoped to one customer and one listed id.

        An exemption that suppressed a name for everybody would be a
        deletion from the list wearing a different name.
        """
        rows = entry("Abdul Karim Sheikh", external_id="A1")
        snapshot = WatchlistSnapshot.of(
            as_of=None,  # type: ignore[arg-type]
            entries=rows,
            exemptions=frozenset({("CUST1", "TEST-LIST", "A1")}),
        )
        candidate = score_pair(ScreenedName.build("Abdul Karim Sheikh"), rows[0])
        assert candidate is not None
        assert snapshot.is_exempt("CUST1", candidate) is True
        assert snapshot.is_exempt("CUST2", candidate) is False
