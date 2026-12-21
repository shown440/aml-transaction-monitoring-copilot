"""Upload acceptance: the checks that run before a byte is stored.

No database and no HTTP. Everything here is about one function, because
one function is where every rejection lives — and a rejection that moves
into a route handler is a rejection a second route handler will forget.
"""

from __future__ import annotations

import hashlib

import pytest

from src.casework.constants import ALLOWED_CONTENT_TYPES, MAX_FILENAME_LENGTH
from src.casework.upload import accept_upload, sanitise_filename
from src.exceptions import ValidationError

PDF = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32
CSV = b"account_no,amount\n0012345678,1500000.00\n"

ONE_MB = 1024 * 1024


def _accept(**overrides: object) -> object:
    payload: dict[str, object] = {
        "filename": "statement.pdf",
        "content_type": "application/pdf",
        "content": PDF,
        "max_bytes": ONE_MB,
    }
    payload.update(overrides)
    return accept_upload(**payload)  # type: ignore[arg-type]


class TestFilenames:
    """A filename is display text, and is treated as hostile input."""

    def test_a_path_is_reduced_to_its_last_component(self) -> None:
        assert sanitise_filename("../../etc/passwd.pdf") == "passwd.pdf"

    def test_a_windows_path_is_reduced_too(self) -> None:
        # Backslashes are normalised before the basename is taken, so a
        # Windows browser's path does not survive as one long name.
        assert sanitise_filename(r"C:\Users\analyst\statement.pdf") == "statement.pdf"

    def test_an_empty_name_is_refused(self) -> None:
        with pytest.raises(ValidationError):
            sanitise_filename("   ")

    def test_a_directory_only_name_is_refused(self) -> None:
        with pytest.raises(ValidationError):
            sanitise_filename("../../")

    def test_a_quote_is_refused_rather_than_stripped(self) -> None:
        # The name is echoed in a Content-Disposition header. A stripped
        # quote would silently differ from the uploader's own name.
        with pytest.raises(ValidationError):
            sanitise_filename('state"ment.pdf')

    def test_a_newline_is_refused(self) -> None:
        with pytest.raises(ValidationError):
            sanitise_filename("statement.pdf\r\nX-Injected: 1")

    def test_a_name_over_the_cap_is_refused(self) -> None:
        with pytest.raises(ValidationError):
            sanitise_filename("x" * (MAX_FILENAME_LENGTH + 1) + ".pdf")

    def test_unicode_is_normalised_to_one_spelling(self) -> None:
        # Two byte sequences, one visible name: decomposed and composed
        # forms must not produce two different rows.
        assert sanitise_filename("e\u0301tat.pdf") == sanitise_filename("état.pdf")


class TestSize:
    def test_an_empty_file_is_refused(self) -> None:
        with pytest.raises(ValidationError, match="empty"):
            _accept(content=b"")

    def test_a_file_over_the_cap_is_refused_before_anything_else(self) -> None:
        # Checked first: the cheapest rejection should not require
        # parsing, normalising or hashing several megabytes.
        with pytest.raises(ValidationError, match="larger than"):
            _accept(content=b"x" * (ONE_MB + 1), filename='bad"name.exe')

    def test_the_message_names_the_limit_in_megabytes(self) -> None:
        with pytest.raises(ValidationError, match="5 MB"):
            _accept(content=b"x" * (5 * ONE_MB + 1), max_bytes=5 * ONE_MB)


class TestTypeAllowlist:
    @pytest.mark.parametrize("media_type", sorted(ALLOWED_CONTENT_TYPES))
    def test_every_allowed_type_has_at_least_one_extension(self, media_type: str) -> None:
        assert ALLOWED_CONTENT_TYPES[media_type]

    def test_an_unlisted_type_is_refused_and_the_message_lists_the_accepted_ones(self) -> None:
        with pytest.raises(ValidationError, match="not an accepted document type"):
            _accept(filename="payload.exe", content_type="application/x-msdownload", content=b"MZ")

    def test_a_missing_content_type_is_refused(self) -> None:
        with pytest.raises(ValidationError):
            _accept(content_type="")

    def test_charset_parameters_are_ignored(self) -> None:
        accepted = _accept(
            filename="extract.csv", content_type="text/csv; charset=utf-8", content=CSV
        )
        assert accepted.content_type == "text/csv"  # type: ignore[attr-defined]


class TestExtensionAgreesWithType:
    def test_a_pdf_named_png_is_refused(self) -> None:
        with pytest.raises(ValidationError, match="must be named"):
            _accept(filename="statement.png", content_type="application/pdf", content=PDF)

    def test_both_jpeg_extensions_are_accepted(self) -> None:
        for name in ("scan.jpg", "scan.jpeg"):
            accepted = _accept(filename=name, content_type="image/jpeg", content=JPEG)
            assert accepted.filename == name  # type: ignore[attr-defined]

    def test_a_file_with_no_extension_is_refused(self) -> None:
        with pytest.raises(ValidationError, match="not nothing"):
            _accept(filename="statement", content_type="application/pdf", content=PDF)


class TestContentAgreesWithType:
    """The declared type is a claim; the leading bytes are the file."""

    def test_html_declared_as_pdf_is_refused(self) -> None:
        # The attack this closes: an uploaded document served back to a
        # browser on the console's own origin is stored XSS.
        with pytest.raises(ValidationError, match="does not look like"):
            _accept(content=b"<script>alert(1)</script>")

    def test_a_jpeg_declared_as_png_is_refused(self) -> None:
        with pytest.raises(ValidationError, match="does not look like"):
            _accept(filename="scan.png", content_type="image/png", content=JPEG)

    def test_a_real_png_is_accepted(self) -> None:
        accepted = _accept(filename="scan.png", content_type="image/png", content=PNG)
        assert accepted.byte_size == len(PNG)  # type: ignore[attr-defined]

    def test_binary_wearing_a_txt_extension_is_refused(self) -> None:
        with pytest.raises(ValidationError, match="null bytes"):
            _accept(filename="note.txt", content_type="text/plain", content=b"a\x00b")

    def test_text_that_is_not_utf8_is_refused(self) -> None:
        with pytest.raises(ValidationError, match="valid UTF-8"):
            _accept(filename="note.txt", content_type="text/plain", content=b"\xff\xfe\xfd")

    def test_a_text_file_has_no_magic_number_and_is_accepted_on_decoding(self) -> None:
        accepted = _accept(filename="note.txt", content_type="text/plain", content="টাকা".encode())
        assert accepted.content_type == "text/plain"  # type: ignore[attr-defined]


class TestWhatIsReturned:
    def test_the_digest_is_of_the_stored_bytes(self) -> None:
        accepted = _accept()
        assert accepted.content_sha256 == hashlib.sha256(PDF).hexdigest()  # type: ignore[attr-defined]

    def test_the_digest_is_stable_across_identical_uploads_with_different_names(self) -> None:
        # The duplicate guard is keyed on the digest, so renaming a file
        # must not make it a different document.
        first = _accept(filename="a.pdf")
        second = _accept(filename="b.pdf")
        assert first.content_sha256 == second.content_sha256  # type: ignore[attr-defined]

    def test_the_size_is_measured_not_trusted(self) -> None:
        accepted = _accept(content=PDF)
        assert accepted.byte_size == len(PDF)  # type: ignore[attr-defined]

    def test_the_declared_type_is_lower_cased(self) -> None:
        accepted = _accept(content_type="APPLICATION/PDF")
        assert accepted.content_type == "application/pdf"  # type: ignore[attr-defined]


class TestEveryRejectionNamesTheFileField:
    """So the console can render the message under the file input."""

    @pytest.mark.parametrize(
        "overrides",
        [
            {"content": b""},
            {"content": b"x" * (ONE_MB + 1)},
            {"filename": ""},
            {"content_type": "application/zip", "filename": "a.zip"},
            {"filename": "statement.png"},
            {"content": b"not a pdf"},
        ],
    )
    def test_the_details_carry_the_field(self, overrides: dict[str, object]) -> None:
        with pytest.raises(ValidationError) as caught:
            _accept(**overrides)
        assert caught.value.details == {"field": "file"}
