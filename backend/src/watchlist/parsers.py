"""Reading an uploaded list into entries.

Three formats, because three is what an administrator will actually be
handed:

**CSV** — what a compliance vendor exports and what a small domestic list
is maintained in. Column names are matched case-insensitively against a
table of accepted spellings, because "full_name", "Name" and "SDN_NAME"
all mean the same thing and refusing the file over a header is a support
ticket, not a control.

**OFAC SDN XML** — the US Treasury's published format. Entries carry a
``uid``, a first/last name pair, a program list and alias records.

**UN consolidated XML** — the Security Council's format, which names the
same concepts differently: ``DATAID``, ``FIRST_NAME`` through
``FOURTH_NAME``, and ``INDIVIDUAL_ALIAS``.

Why parsing is defensive to the point of pedantry
-------------------------------------------------
This is the one place in the system where a **file from outside** becomes
rows in the database. Everything downstream — screening, alerts, filings
— treats those rows as authoritative. So:

* XML is parsed with ``defusedxml``: the standard library's parser
  resolves external entities and expands nested ones, which turns an
  uploaded file into both an SSRF vector and a memory-exhaustion attack.
* A record missing a usable name is **skipped with its position
  recorded**, never silently dropped and never defaulted to an empty
  string. An empty normalised name would match every transaction.
* Duplicate publisher ids inside one file collapse to the first
  occurrence, so the uniqueness constraint cannot reject the whole upload
  over a publisher's own repetition.
* Nothing is written here. A parser returns entries and a report; the
  service decides whether they become a version.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

from defusedxml import ElementTree as DefusedElementTree

from src.watchlist.constants import MAX_ENTRY_NAME_LENGTH, EntityType
from src.watchlist.exceptions import WatchlistParseError
from src.watchlist.matching import (
    WatchlistSnapshot,
    comparison_tokens,
    normalise_name,
    phonetic_key,
    snapshots_for,
)

__all__ = ["ParseReport", "ParsedEntry", "parse_csv", "parse_upload", "parse_xml", "snapshot_of"]


@dataclass(frozen=True, slots=True)
class ParsedEntry:
    """One entry as read from a file, before it is stored.

    ``normalised``, ``tokens`` and ``phonetic`` are computed here rather
    than at screening time: a list is parsed once and screened millions of
    times, and doing the work per transaction would be the difference
    between a fast engine and a slow one.
    """

    external_id: str
    full_name: str
    entity_type: EntityType = EntityType.UNKNOWN
    country: str | None = None
    date_of_birth: date | None = None
    programs: tuple[str, ...] = ()
    aliases: tuple[str, ...] = ()
    remarks: str = ""

    @property
    def normalised(self) -> str:
        return normalise_name(self.full_name)

    @property
    def phonetic_keys(self) -> str:
        return " ".join(phonetic_key(token) for token in comparison_tokens(self.normalised))


@dataclass(slots=True)
class ParseReport:
    """What a parse produced, including what it refused.

    The skipped records are returned rather than logged. An administrator
    uploading a list needs to know that 12 of 4,000 rows had no name —
    silently importing 3,988 and reporting success is how a screening
    programme develops a hole nobody can account for.
    """

    entries: list[ParsedEntry] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    duplicate_ids: list[str] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.entries)


# ══════════════════════════════════════════════════════════════════════
#  CSV
# ══════════════════════════════════════════════════════════════════════

#: Accepted spellings for each field. Lower-cased on both sides before
#: comparison, so a header's capitalisation never decides an upload.
_CSV_COLUMNS: dict[str, tuple[str, ...]] = {
    "external_id": ("external_id", "uid", "id", "ent_num", "dataid", "reference"),
    "full_name": ("full_name", "name", "sdn_name", "fullname", "entity_name"),
    "entity_type": ("entity_type", "type", "sdn_type", "category"),
    "country": ("country", "country_code", "nationality", "iso2"),
    "date_of_birth": ("date_of_birth", "dob", "birth_date"),
    "programs": ("programs", "program", "program_list", "sanctions_program"),
    "aliases": ("aliases", "alias", "aka", "also_known_as"),
    "remarks": ("remarks", "notes", "comment", "remark"),
}

#: Separators accepted inside a multi-value cell. A publisher may use any
#: of them, sometimes two in the same file.
_MULTI_VALUE_SEPARATORS: tuple[str, ...] = (";", "|")

#: Stand-in ``as_of`` for a snapshot built from a file rather than from a
#: validity interval. Never compared against a transaction time.
_NO_INSTANT = datetime(1970, 1, 1, tzinfo=UTC)


def parse_csv(payload: bytes, *, filename: str = "") -> ParseReport:
    """Read a delimited list.

    The dialect is sniffed rather than assumed: a vendor exporting from
    Excel in a non-English locale produces semicolon-separated files, and
    rejecting those would be rejecting the most common real-world export.
    """
    text = _decode(payload)
    sample = text[:4096]
    try:
        dialect: type[csv.Dialect] | csv.Dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        # A single-column file gives the sniffer nothing to work with.
        # That is a valid list of names, so it falls back rather than
        # failing.
        dialect = csv.excel

    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    if reader.fieldnames is None:
        raise WatchlistParseError("The file has no header row.")

    mapping = _resolve_columns(reader.fieldnames)
    if "full_name" not in mapping:
        raise WatchlistParseError(
            "No name column found. One of: " + ", ".join(_CSV_COLUMNS["full_name"])
        )

    report = ParseReport()
    seen: set[str] = set()
    for position, row in enumerate(reader, start=2):  # row 1 is the header
        name = (row.get(mapping["full_name"]) or "").strip()
        if not name:
            report.skipped.append(f"row {position}: no name")
            continue
        if len(name) > MAX_ENTRY_NAME_LENGTH:
            report.skipped.append(f"row {position}: name longer than {MAX_ENTRY_NAME_LENGTH}")
            continue
        if not normalise_name(name):
            report.skipped.append(f"row {position}: name has no alphanumeric content")
            continue

        external_id = (row.get(mapping.get("external_id", "")) or "").strip() or f"ROW-{position}"
        if external_id in seen:
            report.duplicate_ids.append(external_id)
            continue
        seen.add(external_id)

        report.entries.append(
            ParsedEntry(
                external_id=external_id[:64],
                full_name=name,
                entity_type=_entity_type(row.get(mapping.get("entity_type", "")) or ""),
                country=_country(row.get(mapping.get("country", "")) or ""),
                date_of_birth=_date(row.get(mapping.get("date_of_birth", "")) or ""),
                programs=_multi(row.get(mapping.get("programs", "")) or ""),
                aliases=_multi(row.get(mapping.get("aliases", "")) or ""),
                remarks=(row.get(mapping.get("remarks", "")) or "").strip()[:1000],
            )
        )

    if not report.entries:
        raise WatchlistParseError("The file contained no usable entries.")
    return report


def _resolve_columns(fieldnames: Sequence[str]) -> dict[str, str]:
    """Field → the header that supplies it."""
    lowered = {(name or "").strip().lower(): name for name in fieldnames}
    resolved: dict[str, str] = {}
    for field_name, accepted in _CSV_COLUMNS.items():
        for candidate in accepted:
            if candidate in lowered:
                resolved[field_name] = lowered[candidate]
                break
    return resolved


# ══════════════════════════════════════════════════════════════════════
#  XML — OFAC SDN and UN consolidated
# ══════════════════════════════════════════════════════════════════════


def parse_xml(payload: bytes, *, filename: str = "") -> ParseReport:
    """Read an OFAC SDN or UN consolidated export.

    The format is detected from the root element rather than from the
    filename: an administrator renames files, and a mis-detected format
    would import an empty list and report success.
    """
    try:
        root = DefusedElementTree.fromstring(payload)
    except Exception as error:  # defusedxml raises several distinct types
        raise WatchlistParseError(f"The file is not well-formed XML: {error}") from error

    tag = _strip_namespace(root.tag).upper()
    if tag == "SDNLIST":
        return _parse_ofac(root)
    if tag == "CONSOLIDATED_LIST":
        return _parse_un(root)
    raise WatchlistParseError(
        f"Unrecognised XML root <{tag.lower()}>. Expected an OFAC sdnList or a UN "
        "CONSOLIDATED_LIST."
    )


def _parse_ofac(root: object) -> ParseReport:
    report = ParseReport()
    seen: set[str] = set()
    for position, node in enumerate(_children(root, "sdnEntry"), start=1):
        uid = _text(node, "uid") or f"OFAC-{position}"
        first, last = _text(node, "firstName"), _text(node, "lastName")
        name = " ".join(part for part in (first, last) if part).strip()
        if not name:
            report.skipped.append(f"sdnEntry {uid}: no name")
            continue
        if uid in seen:
            report.duplicate_ids.append(uid)
            continue
        seen.add(uid)

        programs = tuple(
            value
            for program_list in _children(node, "programList")
            for value in (_text(child, None) for child in _children(program_list, "program"))
            if value
        )
        aliases = tuple(
            alias
            for aka_list in _children(node, "akaList")
            for alias in (
                " ".join(
                    part for part in (_text(aka, "firstName"), _text(aka, "lastName")) if part
                ).strip()
                for aka in _children(aka_list, "aka")
            )
            if alias
        )

        report.entries.append(
            ParsedEntry(
                external_id=uid[:64],
                full_name=name[:MAX_ENTRY_NAME_LENGTH],
                entity_type=_entity_type(_text(node, "sdnType") or ""),
                programs=programs,
                aliases=aliases,
                remarks=(_text(node, "remarks") or "")[:1000],
            )
        )

    if not report.entries:
        raise WatchlistParseError("The OFAC file contained no usable entries.")
    return report


def _parse_un(root: object) -> ParseReport:
    report = ParseReport()
    seen: set[str] = set()
    individuals = list(_children(root, "INDIVIDUALS")) or [root]
    entities = list(_children(root, "ENTITIES"))

    for container, tag, kind in (
        (individuals, "INDIVIDUAL", EntityType.PERSON),
        (entities, "ENTITY", EntityType.ORGANISATION),
    ):
        for parent in container:
            for position, node in enumerate(_children(parent, tag), start=1):
                data_id = _text(node, "DATAID") or f"UN-{tag}-{position}"
                parts = [
                    _text(node, field_name)
                    for field_name in ("FIRST_NAME", "SECOND_NAME", "THIRD_NAME", "FOURTH_NAME")
                ]
                name = " ".join(part for part in parts if part).strip()
                if not name:
                    report.skipped.append(f"{tag} {data_id}: no name")
                    continue
                if data_id in seen:
                    report.duplicate_ids.append(data_id)
                    continue
                seen.add(data_id)

                report.entries.append(
                    ParsedEntry(
                        external_id=data_id[:64],
                        full_name=name[:MAX_ENTRY_NAME_LENGTH],
                        entity_type=kind,
                        programs=tuple(value for value in (_text(node, "UN_LIST_TYPE"),) if value),
                        aliases=tuple(
                            alias
                            for alias in (
                                _text(alias_node, "ALIAS_NAME")
                                for alias_node in _children(node, f"{tag}_ALIAS")
                            )
                            if alias
                        ),
                        remarks=(_text(node, "COMMENTS1") or "")[:1000],
                    )
                )

    if not report.entries:
        raise WatchlistParseError("The UN file contained no usable entries.")
    return report


# ══════════════════════════════════════════════════════════════════════
#  Entry point and shared helpers
# ══════════════════════════════════════════════════════════════════════


def parse_upload(payload: bytes, *, filename: str) -> tuple[ParseReport, str]:
    """Parse by content, then by extension.

    :returns: ``(report, format_label)`` — the label is stored on the
        version so an administrator can see what was actually read, not
        what the filename claimed.
    """
    if not payload.strip():
        raise WatchlistParseError("The uploaded file is empty.")

    stripped = payload.lstrip()
    if stripped.startswith(b"<"):
        return parse_xml(payload, filename=filename), "xml"
    return parse_csv(payload, filename=filename), "csv"


def _decode(payload: bytes) -> str:
    """Decode a text upload, tolerating a byte-order mark.

    ``utf-8-sig`` first: Excel writes one, and the BOM would otherwise
    become part of the first header name and break column resolution for
    a file that looks perfectly correct in a text editor.
    """
    for encoding in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            return payload.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise WatchlistParseError("The file is not valid UTF-8 or Windows-1252 text.")


def _strip_namespace(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _children(node: object, tag: str) -> Iterator[object]:
    """Direct children with a tag, ignoring namespaces."""
    for child in node:  # type: ignore[attr-defined]
        if _strip_namespace(child.tag).upper() == tag.upper():
            yield child


def _text(node: object, tag: str | None) -> str:
    """Trimmed text of a child element, or of the node itself."""
    if tag is None:
        return (getattr(node, "text", "") or "").strip()
    for child in _children(node, tag):
        return (getattr(child, "text", "") or "").strip()
    return ""


def _entity_type(raw: str) -> EntityType:
    value = raw.strip().lower()
    if value in {"individual", "person", "natural person"}:
        return EntityType.PERSON
    if value in {"entity", "organisation", "organization", "company", "corporate"}:
        return EntityType.ORGANISATION
    if value == "vessel":
        return EntityType.VESSEL
    if value == "aircraft":
        return EntityType.AIRCRAFT
    return EntityType.UNKNOWN


def _country(raw: str) -> str | None:
    value = raw.strip().upper()
    return value if len(value) == 2 and value.isalpha() else None


def _date(raw: str) -> date | None:
    """A birth date, if one of the common publisher formats is recognised.

    Unrecognised input returns ``None`` rather than raising. A date of
    birth is corroborating detail here, not an identifier — refusing an
    entire sanctions list because one record wrote the date differently
    would be the wrong trade in both directions.
    """
    value = raw.strip()
    if not value:
        return None
    for pattern in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%b-%Y", "%Y"):
        try:
            parsed = date.fromisoformat(value) if pattern == "%Y-%m-%d" else None
            if parsed is not None:
                return parsed

            return datetime.strptime(value, pattern).date()  # noqa: DTZ007
        except ValueError:
            continue
    return None


def _multi(raw: str) -> tuple[str, ...]:
    """Split a multi-value cell on any accepted separator."""
    value = raw.strip()
    if not value:
        return ()
    for separator in _MULTI_VALUE_SEPARATORS:
        if separator in value:
            return tuple(part.strip() for part in value.split(separator) if part.strip())
    return (value,)


def snapshot_of(
    entries: Iterable[ParsedEntry],
    *,
    watchlist_code: str,
    watchlist_name: str,
    version: int = 1,
    as_of: datetime | None = None,
) -> WatchlistSnapshot:
    """Turn parsed entries straight into a screening surface.

    For callers that have a file and no database: the synthetic portfolio
    generator, the rule's pre-activation checks, and a unit test that
    should not need a session to prove a match. The entries are expanded
    under exactly the same names the stored path expands them under.
    """
    snapshots = [
        snapshot
        for entry in entries
        for snapshot in snapshots_for(
            watchlist_code=watchlist_code,
            watchlist_name=watchlist_name,
            version=version,
            external_id=entry.external_id,
            full_name=entry.full_name,
            aliases=entry.aliases,
            entity_type=entry.entity_type,
            country=entry.country or "",
            programs=entry.programs,
        )
    ]
    # A parsed file carries no validity interval of its own, so a caller
    # that names no instant gets a fixed one rather than the wall clock:
    # a snapshot built from the same file twice must be identical, and
    # ``utc_now()`` here would quietly make it not.
    return WatchlistSnapshot.of(as_of or _NO_INSTANT, snapshots)
