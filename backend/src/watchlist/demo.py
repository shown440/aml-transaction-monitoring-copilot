"""A synthetic watchlist, for demonstrations and for the backtest.

Why this file exists at all
---------------------------
Screening has to be demonstrable without the bank holding a real
sanctions list. Three alternatives were considered and rejected:

* **Fetch OFAC/UN/EU at startup.** An outbound call from a system that
  must be reproducible years later, to a URL that will move, returning a
  file whose format changes without notice. A screening engine that
  cannot replay last March's list is not auditable.
* **Vendor a real list into the repository.** Publishing real listed
  persons' names, dates of birth and programmes in a public repository
  misrepresents the source — the copy is stale the day it is committed
  and anyone reading it would take it as current.
* **Generate random strings.** They demonstrate the plumbing and nothing
  about the matcher. The hard part of name screening is transliteration,
  reordering and honorifics, and random strings exercise none of it.

So the demo list is written by hand, entirely fictional, and shaped like
the data the matcher has to cope with: names that arrive in a Latin-script
feed from Bengali and Arabic originals, plus two organisations and a
vessel, because entity type scoping needs something to scope.

Every entry is marked synthetic in its own ``remarks``. A list that could
be mistaken for a real sanctions list is worse than no demo list: somebody
would eventually screen a live portfolio against it.

How it is loaded
----------------
As a CSV, through the same :func:`~src.watchlist.parsers.parse_csv` the
upload endpoint uses, rather than by inserting rows. The demo path and the
real path are then the same path, so a parser defect cannot hide behind a
seeding shortcut — and the seeded version carries a genuine checksum over
genuine bytes.
"""

from __future__ import annotations

import csv
import io
from functools import cache
from typing import Final

from src.watchlist.constants import EntityType, WatchlistSource
from src.watchlist.matching import WatchlistSnapshot
from src.watchlist.parsers import parse_csv, snapshot_of

__all__ = [
    "DEMO_LIST_CODE",
    "DEMO_LIST_DESCRIPTION",
    "DEMO_LIST_NAME",
    "DEMO_LIST_SOURCE",
    "DEMO_ROWS",
    "demo_csv",
    "demo_names",
    "demo_snapshot",
]

DEMO_LIST_CODE: Final = "DEMO-SDN"
DEMO_LIST_NAME: Final = "Demonstration Designated Persons List"
DEMO_LIST_SOURCE: Final = WatchlistSource.INTERNAL
DEMO_LIST_DESCRIPTION: Final = (
    "Fictional entries for demonstration and backtesting. Not a sanctions list, "
    "not derived from one, and not safe to screen a live portfolio against."
)

#: ``(external_id, full_name, entity_type, country, date_of_birth,
#: programs, aliases)``. Aliases are the point of several rows: an alias
#: that is stored but never compared is the most expensive kind of dead
#: data, and the snapshot indexes them as screening names.
DEMO_ROWS: Final[tuple[tuple[str, str, EntityType, str, str, str, str], ...]] = (
    (
        "SYN-0001",
        "Mohammad Khaled Hossain",
        EntityType.PERSON,
        "BD",
        "1971-04-18",
        "SYN-DEMO",
        "Md Khalid Hussain;Mohd Khaleed Hosain",
    ),
    (
        "SYN-0002",
        "Abdul Karim Sheikh",
        EntityType.PERSON,
        "BD",
        "1965-11-02",
        "SYN-DEMO",
        "Abdur Karim Shaikh",
    ),
    (
        "SYN-0003",
        "Farhana Begum Chowdhury",
        EntityType.PERSON,
        "BD",
        "1983-07-29",
        "SYN-DEMO;SYN-TERROR",
        "Farhana Begum",
    ),
    (
        "SYN-0004",
        "Yusuf Ibrahim Al-Mansoori",
        EntityType.PERSON,
        "AE",
        "1978-02-14",
        "SYN-DEMO",
        "Yousef Ibrahim Almansouri;Yusef Al Mansoori",
    ),
    (
        "SYN-0005",
        "Nikolai Petrovich Volkov",
        EntityType.PERSON,
        "RU",
        "1969-09-05",
        "SYN-DEMO;SYN-PROLIF",
        "Nikolay Volkov",
    ),
    (
        "SYN-0006",
        "Rashidul Islam Talukder",
        EntityType.PERSON,
        "BD",
        "",
        "SYN-DEMO",
        "Rashidul Islam",
    ),
    (
        "SYN-0007",
        "Zahra Hossein Nejad",
        EntityType.PERSON,
        "IR",
        "1990-01-23",
        "SYN-DEMO;SYN-PROLIF",
        "Zahra Hosseinnejad",
    ),
    (
        "SYN-0008",
        "Meghna Trading and Logistics Limited",
        EntityType.ORGANISATION,
        "BD",
        "",
        "SYN-DEMO",
        "Meghna Trading Ltd;Meghna T&L",
    ),
    (
        "SYN-0009",
        "Crescent Horizon General Trading FZE",
        EntityType.ORGANISATION,
        "AE",
        "",
        "SYN-DEMO;SYN-PROLIF",
        "Crescent Horizon Gen Trading",
    ),
    (
        "SYN-0010",
        "MV Padma Star",
        EntityType.VESSEL,
        "PA",
        "",
        "SYN-DEMO",
        "Padma Star",
    ),
)

#: The header the demo file is written with. Deliberately the publisher
#: spellings rather than the internal column names, so the demo exercises
#: the parser's alias table too.
_HEADER: Final = ("uid", "name", "type", "country", "dob", "programs", "aka", "remarks")

_SYNTHETIC_REMARK: Final = "SYNTHETIC — fictional entry for demonstration only"


def demo_csv() -> bytes:
    """The demo list as upload bytes.

    UTF-8 with CRLF line endings, which is what a Windows-exported
    publisher file looks like and therefore what the parser should be
    proved against.
    """
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(_HEADER)
    for uid, name, entity_type, country, dob, programs, aliases in DEMO_ROWS:
        writer.writerow(
            (uid, name, entity_type.value, country, dob, programs, aliases, _SYNTHETIC_REMARK)
        )
    return buffer.getvalue().encode("utf-8")


def demo_names() -> tuple[str, ...]:
    """Primary names only, for a generator that needs one to plant.

    Primary rather than alias: an injected case should be findable at the
    exact-match basis, so a failure in the backtest points at the wiring
    rather than at the similarity threshold.
    """
    return tuple(row[1] for row in DEMO_ROWS)


@cache
def demo_snapshot() -> WatchlistSnapshot:
    """The demo list as a screening surface, parsed once per process.

    Cached because it is built from a constant and the construction walks
    every alias of every entry. The result is frozen data, so sharing one
    instance across callers cannot let one of them affect another.
    """
    return snapshot_of(
        parse_csv(demo_csv(), filename=f"{DEMO_LIST_CODE.lower()}.csv").entries,
        watchlist_code=DEMO_LIST_CODE,
        watchlist_name=DEMO_LIST_NAME,
    )
