"""Accepting a file: the checks that run before any byte is stored.

An attachment is the only payload in this system that arrives as opaque
bytes from a browser and is later handed back to another browser. That
round trip is where document stores grow their security defects, so the
checks are collected here, in one module, with the reason for each stated
next to it — rather than spread through a route handler where a later
change can quietly drop one.

The order is deliberate: size first, because the cheapest rejection comes
first; then the name, then the declared type, then the bytes themselves.
Nothing is written until all four agree.
"""

from __future__ import annotations

import hashlib
import unicodedata
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Final

from src.casework.constants import ALLOWED_CONTENT_TYPES, MAX_FILENAME_LENGTH
from src.exceptions import ValidationError

__all__ = ["AcceptedUpload", "accept_upload", "sanitise_filename"]


#: Leading bytes that each binary format must start with. Text formats are
#: not in here — they have no magic number, and are checked by decoding
#: instead, which is a stronger test for them than any prefix would be.
_MAGIC: Final[dict[str, tuple[bytes, ...]]] = {
    "application/pdf": (b"%PDF-",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    # JPEG: SOI marker, then any of the APPn / JFIF / Exif variants.
    "image/jpeg": (b"\xff\xd8\xff",),
}

#: Attached to every rejection so the console can render the message
#: under the file input rather than as a page-level banner.
_FILE_FIELD: Final[dict[str, str]] = {"field": "file"}

#: Characters a filename may not contain once reduced to a basename.
#: Separators are already gone by then; these are the ones that break a
#: header or a terminal rather than a path.
_FORBIDDEN_IN_NAME: Final = frozenset('"\\\r\n\t\x00')


@dataclass(frozen=True, slots=True)
class AcceptedUpload:
    """A file that passed every check, with the facts worth storing."""

    filename: str
    content_type: str
    content: bytes
    byte_size: int
    content_sha256: str


def _human_size(byte_count: int) -> str:
    """``5242880`` → ``5 MB``. Whole units, no false precision."""
    if byte_count >= 1024 * 1024:
        return f"{byte_count / (1024 * 1024):.0f} MB"
    return f"{byte_count / 1024:.0f} KB"


def sanitise_filename(raw: str) -> str:
    """Reduce a browser-supplied name to safe display text.

    Three reductions, each closing something specific:

    * ``PurePosixPath(...).name`` discards every directory component, so
      ``../../etc/passwd`` becomes ``passwd``. Nothing in this system
      builds a path from the result, but a name that *looks* like a path
      invites a future change that does.
    * NFC normalisation collapses the several Unicode spellings of the
      same visible name, so two uploads that look identical in a table
      are identical in the column too.
    * Control characters and quotes are refused rather than stripped,
      because a stripped name silently differs from the one the uploader
      chose, and that name ends up in a ``Content-Disposition`` header.
    """
    candidate = PurePosixPath(raw.replace("\\", "/")).name.strip()
    candidate = unicodedata.normalize("NFC", candidate)

    if not candidate:
        raise ValidationError("A file name is required.", details=_FILE_FIELD)
    # ``PurePosixPath("../../").name`` is ``".."``, not the empty string,
    # so the basename reduction alone lets a pure traversal through as a
    # name. Both relative markers are refused outright: neither is a
    # document, and neither should ever be written into the column that
    # ends up in a Content-Disposition header.
    if candidate in {".", ".."}:
        raise ValidationError("That is not a file name.", details=_FILE_FIELD)
    if len(candidate) > MAX_FILENAME_LENGTH:
        raise ValidationError(
            f"File name is longer than {MAX_FILENAME_LENGTH} characters.", details=_FILE_FIELD
        )
    if any(character in _FORBIDDEN_IN_NAME for character in candidate):
        raise ValidationError(
            "File name contains characters that are not allowed.", details=_FILE_FIELD
        )
    if any(unicodedata.category(character) == "Cc" for character in candidate):
        raise ValidationError("File name contains control characters.", details=_FILE_FIELD)

    return candidate


def _declared_type(content_type: str) -> str:
    """The MIME type without its parameters, lower-cased.

    A browser sends ``text/csv; charset=utf-8``; the allowlist is keyed by
    the type alone, and comparing the whole header against it would reject
    a perfectly ordinary upload.
    """
    return content_type.split(";", 1)[0].strip().lower()


def _check_extension(filename: str, media_type: str) -> None:
    suffix = PurePosixPath(filename).suffix.lower()
    allowed = ALLOWED_CONTENT_TYPES[media_type]
    if suffix not in allowed:
        raise ValidationError(
            f"A {media_type} file must be named {' or '.join(allowed)}, not {suffix or 'nothing'}.",
            details=_FILE_FIELD,
        )


def _check_bytes(content: bytes, media_type: str) -> None:
    """Make the file's own content agree with what it claims to be.

    This is the check that matters. The declared content type comes from
    the browser and the extension comes from the uploader, so both are
    assertions by the client; the leading bytes are the file. A PDF whose
    first bytes are ``<script`` is not a PDF, however it is labelled, and
    storing it means serving it back later to somebody's browser.
    """
    magic = _MAGIC.get(media_type)
    if magic is not None:
        if not any(content.startswith(prefix) for prefix in magic):
            raise ValidationError(
                f"The file content does not look like {media_type}.", details=_FILE_FIELD
            )
        return

    # Text formats: it must decode as UTF-8 and contain no NUL byte. A NUL
    # in "plain text" means the file is binary wearing a .txt extension.
    if b"\x00" in content:
        raise ValidationError("A text file may not contain null bytes.", details=_FILE_FIELD)
    try:
        content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValidationError("A text file must be valid UTF-8.", details=_FILE_FIELD) from exc


def accept_upload(
    *,
    filename: str,
    content_type: str,
    content: bytes,
    max_bytes: int,
) -> AcceptedUpload:
    """Validate an upload and return what should be stored.

    Raises :class:`ValidationError` with a field of ``file`` on the first
    failure, so the console can put every message under the file input
    rather than in a banner.
    """
    if not content:
        raise ValidationError("The file is empty.", details=_FILE_FIELD)
    if len(content) > max_bytes:
        # Stated in the unit the limit is actually expressed in. A raw
        # byte count tells an uploader nothing about how much to remove,
        # and rounding a sub-megabyte limit to "0 MB" tells them less.
        raise ValidationError(
            f"The file is larger than {_human_size(max_bytes)}.", details=_FILE_FIELD
        )

    safe_name = sanitise_filename(filename)
    media_type = _declared_type(content_type)

    if media_type not in ALLOWED_CONTENT_TYPES:
        accepted = ", ".join(sorted(ALLOWED_CONTENT_TYPES))
        raise ValidationError(
            f"{media_type or 'An unknown type'} is not an accepted document type. "
            f"Accepted: {accepted}.",
            details=_FILE_FIELD,
        )

    _check_extension(safe_name, media_type)
    _check_bytes(content, media_type)

    return AcceptedUpload(
        filename=safe_name,
        content_type=media_type,
        content=content,
        byte_size=len(content),
        content_sha256=hashlib.sha256(content).hexdigest(),
    )
