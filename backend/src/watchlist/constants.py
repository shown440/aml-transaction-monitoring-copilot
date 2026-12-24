"""Vocabulary and tuning constants for watchlist name screening.

Everything here is **data about names**, not policy. Thresholds and
scores are parameters of rule R009 and live in configuration, so an
administrator can retune them; the tables below describe how Bengali and
Arabic names arrive in a Latin-script banking feed, which is a property
of the data rather than a decision anyone should be changing from a
screen.
"""

from __future__ import annotations

from enum import StrEnum

__all__ = [
    "CANONICAL_GIVEN_NAMES",
    "MAX_ENTRY_NAME_LENGTH",
    "MAX_UPLOAD_BYTES",
    "NAME_PARTICLES",
    "PHONETIC_DIGRAPHS",
    "PHONETIC_VOWELS",
    "TITLES",
    "EntityType",
    "MatchBasis",
    "VersionStatus",
    "WatchlistSource",
]


class WatchlistSource(StrEnum):
    """Where a list came from.

    Recorded per list rather than per entry: a filing that says "matched
    the OFAC SDN list" has to name the list, and an examiner will ask
    which version of it.
    """

    OFAC = "ofac"
    UN = "un"
    EU = "eu"
    DOMESTIC = "domestic"
    INTERNAL = "internal"


class EntityType(StrEnum):
    """What kind of thing an entry names.

    Matching a person's name against a vessel is noise, so the type is
    stored and the rule can be scoped to the types that matter.
    """

    PERSON = "person"
    ORGANISATION = "organisation"
    VESSEL = "vessel"
    AIRCRAFT = "aircraft"
    UNKNOWN = "unknown"


class VersionStatus(StrEnum):
    """The lifecycle of one uploaded list version.

    ``PENDING`` exists because activating a list is a detection change: a
    version that has been parsed and counted but not yet approved screens
    nothing. ``SUPERSEDED`` is kept rather than deleted so an alert
    raised last month can still name the exact list that raised it.
    """

    PENDING = "pending"
    ACTIVE = "active"
    SUPERSEDED = "superseded"
    REJECTED = "rejected"


class MatchBasis(StrEnum):
    """Why a name matched, carried in the evidence.

    An analyst clearing a match needs to know whether it was exact, a
    reordering, a spelling variant or a phonetic guess — those are four
    different conversations with the customer.
    """

    EXACT = "exact"
    # S105 flags the *name* of this member as credential-like. It is a
    # match classification, not a secret.
    TOKEN_SET = "token_set"  # noqa: S105
    FUZZY = "fuzzy"
    PHONETIC = "phonetic"


#: Honorifics and titles stripped before comparison. Titles carry no
#: identity: "Mr Abdul Karim" and "Abdul Karim" are the same person, and
#: leaving the title in dilutes every similarity score by one token.
#:
#: Surnames are deliberately **not** here. "Khan", "Sheikh" and "Sardar"
#: are titles in some registers and family names in others; stripping
#: them would erase identity rather than noise.
TITLES: frozenset[str] = frozenset(
    {
        "mr",
        "mrs",
        "ms",
        "miss",
        "dr",
        "prof",
        "professor",
        "eng",
        "engr",
        "adv",
        "advocate",
        "hon",
        "honourable",
        "alhaj",
        "alhajj",
        "hajji",
        "haji",
        "mst",
        "most",
        "sri",
        "smt",
        "late",
    }
)

#: Connective particles dropped from token comparison. They survive in
#: the stored name — only the comparison ignores them.
NAME_PARTICLES: frozenset[str] = frozenset({"bin", "bint", "ibn", "al", "el", "de", "van", "von"})

#: Spelling families collapsed to one form before comparison.
#:
#: "Md", "Mohd", "Muhammad" and "Mohammed" are the same given name
#: written five ways, and in a Bangladeshi feed the abbreviation is the
#: most common form of the most common name in the country. Collapsing
#: rather than stripping is deliberate: stripping it would make
#: "Md Karim" and "Karim" identical, and they are not — one carries a
#: given name the other does not.
CANONICAL_GIVEN_NAMES: dict[str, str] = {
    "md": "mohammad",
    "mohd": "mohammad",
    "mohammed": "mohammad",
    "muhammad": "mohammad",
    "muhammed": "mohammad",
    "mohamad": "mohammad",
    "mohamed": "mohammad",
    "abdul": "abdul",
    "abdur": "abdul",
    "abdus": "abdul",
    "abdel": "abdul",
    "abd": "abdul",
}

#: Digraphs folded before the phonetic key is built, longest first.
#:
#: These are the transliteration choices that differ between one clerk
#: and the next for the same Bengali or Arabic name — "Khaled" and
#: "Khalid", "Fahim" and "Phahim", "Jahir" and "Zahir". Folding them is
#: what lets a phonetic key survive the difference.
PHONETIC_DIGRAPHS: tuple[tuple[str, str], ...] = (
    ("ph", "f"),
    ("kh", "k"),
    ("gh", "g"),
    ("ch", "c"),
    ("sh", "s"),
    ("th", "t"),
    ("dh", "d"),
    ("bh", "b"),
    ("jh", "j"),
    ("zh", "j"),
    ("ck", "k"),
    ("qu", "k"),
    ("ee", "i"),
    ("oo", "u"),
    ("aa", "a"),
)

#: Vowels dropped from the phonetic key after the first character.
#: Vowel choice is the least stable part of a transliterated name.
PHONETIC_VOWELS: frozenset[str] = frozenset("aeiouy")

#: Guards on an uploaded list. A 25 MB cap holds the full OFAC SDN file
#: with room to spare and refuses an accidental database dump.
MAX_UPLOAD_BYTES: int = 25 * 1024 * 1024
MAX_ENTRY_NAME_LENGTH: int = 300
