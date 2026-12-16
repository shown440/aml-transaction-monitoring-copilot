"""Time, as an injectable dependency.

Two deliberate constraints.

**Everything is UTC and timezone-aware.** A naive ``datetime.now()`` in a
48-hour structuring window is a real detection bug: across a DST change or
a server in a different region, "within 48 hours" silently becomes 47 or
49. PostgreSQL columns are ``TIMESTAMPTZ``, Python values are
``datetime`` with ``tzinfo=UTC``, and the display timezone
(``DISPLAY_TIMEZONE``) is applied in the UI only.

**The clock is a parameter, not a global.** Rules receive ``as_of`` from
their context instead of calling ``now()`` themselves. That is what makes
a screening run replayable: an auditor re-running last month's data with
last month's ``as_of`` gets byte-identical output.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

__all__ = ["day_bucket", "ensure_utc", "hours", "to_display_tz", "utc_now"]


def utc_now() -> datetime:
    """Current instant, timezone-aware, in UTC.

    The single sanctioned entry point for "what time is it". Call it at the
    edge of a request, pass the value down, and the whole call tree stays
    reproducible.
    """
    return datetime.now(UTC)


def ensure_utc(moment: datetime) -> datetime:
    """Normalise any ``datetime`` to timezone-aware UTC.

    A naive value is *assumed* to be UTC rather than rejected, because
    client payloads and CSV imports routinely omit the offset. The
    assumption is stated here, once, instead of being made differently by
    each caller.
    """
    if moment.tzinfo is None:
        return moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC)


def to_display_tz(moment: datetime, timezone_name: str) -> datetime:
    """Convert to a display timezone (e.g. ``Asia/Dhaka``).

    Presentation only. No rule, threshold or stored value is ever computed
    from the result.
    """
    return ensure_utc(moment).astimezone(ZoneInfo(timezone_name))


def hours(count: int | float) -> timedelta:
    """Readable window literal: ``hours(48)`` instead of a magic 172800."""
    return timedelta(hours=count)


def day_bucket(moment: datetime) -> str:
    """ISO calendar date of an instant, in UTC — the key for daily rollups.

    Bucketing in UTC rather than local time is a trade-off worth naming:
    it keeps buckets stable and comparable across regions, at the cost of
    a Dhaka "day" starting at 06:00 local. R005 reports the bucket it used
    in its evidence so an analyst is never guessing which day is meant.
    """
    return ensure_utc(moment).date().isoformat()
