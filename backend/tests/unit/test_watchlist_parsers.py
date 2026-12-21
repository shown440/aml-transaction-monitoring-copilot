"""Parsing uploaded lists.

A sanctions list arrives as somebody else's file. It will have a BOM, or
CRLF endings, or a header spelled ``SDN_Name``, or three rows with no name
at all — and the failure mode that matters is not a crash. It is importing
3,988 of 4,000 rows and reporting success, which leaves a hole in the
screening programme that nobody can account for afterwards.

So these tests fix two behaviours: every publisher dialect this accepts,
and everything the parser *refuses*, including the refusals that have to
be reported rather than logged.
"""

from __future__ import annotations

import pytest

from src.watchlist.constants import EntityType
from src.watchlist.demo import DEMO_ROWS, demo_csv
from src.watchlist.exceptions import WatchlistParseError
from src.watchlist.parsers import parse_csv, parse_upload, parse_xml, snapshot_of

CSV_HEADER = "external_id,full_name,entity_type,country,date_of_birth,programs,aliases\n"


# ══════════════════════════════════════════════════════════════════════
#  CSV
# ══════════════════════════════════════════════════════════════════════


class TestCsv:
    def test_reads_a_plain_file(self):
        report = parse_csv(
            (CSV_HEADER + "E1,Abdul Karim,person,BD,1970-01-01,PROG-A;PROG-B,AK\n").encode()
        )
        assert report.count == 1
        entry = report.entries[0]
        assert entry.external_id == "E1"
        assert entry.entity_type is EntityType.PERSON
        assert entry.programs == ("PROG-A", "PROG-B")
        assert entry.aliases == ("AK",)

    @pytest.mark.parametrize(
        "header",
        [
            "uid,sdn_name,sdn_type\n",
            "ID,Name,Type\n",
            "dataid,entity_name,category\n",
        ],
    )
    def test_accepts_the_spellings_publishers_actually_use(self, header):
        """One alias table, not a transformation step per publisher.

        A header's capitalisation must never decide whether an upload
        works, because the person uploading cannot fix the publisher's
        export.
        """
        report = parse_csv((header + "E1,Abdul Karim,individual\n").encode())
        assert report.count == 1
        assert report.entries[0].full_name == "Abdul Karim"

    def test_tolerates_a_byte_order_mark_and_crlf(self):
        """What a Windows export looks like, which is most of them."""
        payload = ("﻿" + CSV_HEADER + "E1,Abdul Karim,person,BD,,,\n").encode("utf-8-sig")
        assert parse_csv(payload.replace(b"\n", b"\r\n")).count == 1

    def test_a_row_with_no_name_is_reported_not_dropped(self):
        """The rows a file lost are what an approver cannot reconstruct."""
        report = parse_csv(
            (CSV_HEADER + "E1,,person,BD,,,\nE2,Abdul Karim,person,BD,,,\n").encode()
        )
        assert report.count == 1
        assert len(report.skipped) == 1
        assert "E1" in report.skipped[0] or "row" in report.skipped[0].lower()

    def test_a_repeated_publisher_id_is_counted(self):
        """Keeping the first is a choice; hiding that it happened is not."""
        report = parse_csv(
            (
                CSV_HEADER + "E1,Abdul Karim,person,BD,,,\nE1,Abdul Karim Sheikh,person,BD,,,\n"
            ).encode()
        )
        assert report.count == 1
        assert report.duplicate_ids == ["E1"]

    def test_an_unparseable_date_does_not_lose_the_entry(self):
        """A date of birth is corroboration, not identity.

        Refusing the whole entry over a malformed date would remove a
        listed name from screening to protect a field no rule reads.
        """
        report = parse_csv((CSV_HEADER + "E1,Abdul Karim,person,BD,not-a-date,,\n").encode())
        assert report.count == 1
        assert report.entries[0].date_of_birth is None

    def test_a_file_with_no_recognisable_columns_is_refused(self):
        with pytest.raises(WatchlistParseError):
            parse_csv(b"alpha,beta\n1,2\n")


# ══════════════════════════════════════════════════════════════════════
#  XML
# ══════════════════════════════════════════════════════════════════════


OFAC_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<sdnList>
  <sdnEntry>
    <uid>9999</uid>
    <firstName>Yusuf</firstName>
    <lastName>Al-Mansoori</lastName>
    <sdnType>Individual</sdnType>
    <programList><program>SYN-A</program><program>SYN-B</program></programList>
    <akaList><aka><firstName>Yousef</firstName><lastName>Almansouri</lastName></aka></akaList>
  </sdnEntry>
</sdnList>
"""

UN_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<CONSOLIDATED_LIST>
  <INDIVIDUALS>
    <INDIVIDUAL>
      <DATAID>6908</DATAID>
      <FIRST_NAME>Nikolai</FIRST_NAME>
      <SECOND_NAME>Volkov</SECOND_NAME>
      <UN_LIST_TYPE>SYN</UN_LIST_TYPE>
      <INDIVIDUAL_ALIAS><ALIAS_NAME>Nikolay Volkov</ALIAS_NAME></INDIVIDUAL_ALIAS>
    </INDIVIDUAL>
  </INDIVIDUALS>
</CONSOLIDATED_LIST>
"""

BILLION_LAUGHS = b"""<?xml version="1.0"?>
<!DOCTYPE lolz [
  <!ENTITY lol "lol">
  <!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;">
]>
<sdnList><sdnEntry><uid>1</uid><lastName>&lol2;</lastName></sdnEntry></sdnList>
"""


class TestXml:
    def test_reads_an_ofac_style_export(self):
        report = parse_xml(OFAC_XML)
        assert report.count == 1
        entry = report.entries[0]
        assert entry.external_id == "9999"
        assert entry.full_name == "Yusuf Al-Mansoori"
        assert entry.programs == ("SYN-A", "SYN-B")
        assert entry.aliases == ("Yousef Almansouri",)

    def test_reads_a_un_style_export(self):
        report = parse_xml(UN_XML)
        assert report.count == 1
        assert report.entries[0].external_id == "6908"
        assert report.entries[0].aliases == ("Nikolay Volkov",)

    def test_an_unknown_root_element_is_refused(self):
        """Named rather than guessed.

        Guessing at an unrecognised schema is how a file imports as three
        entries when it holds three thousand.
        """
        with pytest.raises(WatchlistParseError):
            parse_xml(b"<somethingElse><row/></somethingElse>")

    def test_an_entity_expansion_attack_is_refused(self):
        """Parsed with ``defusedxml``: the upload is attacker-controlled.

        An entity-expansion bomb in a 400-byte file is the cheapest way to
        take a service down, and the only safe answer is a parser that
        does not expand entities at all.
        """
        with pytest.raises(WatchlistParseError):
            parse_xml(BILLION_LAUGHS)

    def test_malformed_xml_is_refused_with_a_message(self):
        with pytest.raises(WatchlistParseError):
            parse_xml(b"<sdnList><sdnEntry>")


# ══════════════════════════════════════════════════════════════════════
#  Format detection and the demo list
# ══════════════════════════════════════════════════════════════════════


class TestUpload:
    def test_format_is_sniffed_from_the_bytes_not_the_name(self):
        """A publisher's ``.txt`` is still XML, and a browser lies about types."""
        _, csv_format = parse_upload(
            CSV_HEADER.encode() + b"E1,Abdul Karim,person,BD,,,\n", filename="list.dat"
        )
        xml_report, xml_format = parse_upload(OFAC_XML, filename="list.dat")
        assert csv_format == "csv"
        assert xml_format == "xml"
        assert xml_report.count == 1

    def test_the_demo_list_round_trips_through_the_real_parser(self):
        """The demo path and the upload path are one path.

        Seeding by inserting rows would let a parser defect hide behind
        the shortcut, and the seeded version would carry a checksum over
        bytes nobody parsed.
        """
        report = parse_csv(demo_csv(), filename="demo.csv")
        assert report.count == len(DEMO_ROWS)
        assert report.skipped == []
        assert report.duplicate_ids == []

    def test_a_parsed_file_becomes_a_screening_surface(self):
        snapshot = snapshot_of(
            parse_csv(demo_csv()).entries, watchlist_code="DEMO", watchlist_name="Demo"
        )
        assert len(snapshot.index) > len(DEMO_ROWS)
        assert snapshot.versions == (("DEMO", 1),)

    def test_two_snapshots_of_one_file_are_identical(self):
        """No wall clock inside the parse.

        A surface built twice from the same bytes must be the same
        surface, or a backtest is not reproducible.
        """
        first = snapshot_of(parse_csv(demo_csv()).entries, watchlist_code="D", watchlist_name="D")
        second = snapshot_of(parse_csv(demo_csv()).entries, watchlist_code="D", watchlist_name="D")
        assert first.as_of == second.as_of
        assert [e.normalised for e in first.index.entries] == [
            e.normalised for e in second.index.entries
        ]
