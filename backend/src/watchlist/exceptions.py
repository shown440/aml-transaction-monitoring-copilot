"""Watchlist domain errors.

Subclassed from the application's base error so the API renders them
through the same ``ErrorResponse`` shape as every other domain, rather
than each router inventing a status code.
"""

from __future__ import annotations

from src.exceptions import ConflictError, ValidationError

__all__ = [
    "ExemptionError",
    "ListActivationError",
    "WatchlistParseError",
]


class WatchlistParseError(ValidationError):
    """An uploaded file could not be read as a list.

    Carries the line or record that failed. An upload rejected with
    "invalid file" teaches the administrator nothing; one that names
    record 418 and the column it was missing can be fixed in a minute.
    """

    def __init__(self, detail: str, *, record: str | int | None = None) -> None:
        message = detail if record is None else f"{detail} (at record {record})"
        super().__init__(message)


class ListActivationError(ConflictError):
    """An activation that the lifecycle or maker-checker rules refuse."""


class ExemptionError(ConflictError):
    """A discounted match that cannot be recorded as requested.

    A conflict rather than a validation failure: the request is
    well-formed, the *state* refuses it — an exemption already exists, or
    the one being approved is not pending.
    """
