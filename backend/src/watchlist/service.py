"""Watchlist administration: who may change the screening surface.

A watchlist is the one piece of detection configuration that arrives as a
file from outside the bank, which makes it the easiest thing in the
system to get wrong quietly. Three controls answer the three ways that
happens.

**Nothing screens until somebody approves it.** An upload is parsed,
counted, diffed against what is live, and stored as a ``PENDING``
version. Pending entries are in the database and screen nothing: the
read path resolves by validity interval, and a pending version has no
``valid_from``. Activation is a separate act by a different person, which
is the same shape as a rule change, for the same reason — a list that
dropped 4,000 names overnight should not start missing them because an
import job succeeded.

**A removal is reported before it takes effect.** The diff against the
active version is computed at upload time and stored on the version row,
so the person approving sees "3 added, 1,812 removed" rather than a file
name. A publisher's truncated feed and a legitimate de-listing look
identical in the file and nothing else in the pipeline can tell them
apart.

**Discounting a match needs two people and an end date.** An exemption
is how a false positive stops recurring; it is also how a true positive
is made to disappear. Requesting and approving are separate roles, the
approver cannot be the requester, and an exemption without an expiry
defaults to one with a term, because a permanent exemption is a
permanent blind spot that nobody revisits.

Who may do what
---------------
Uploading and authoring lists is ``admin``. Activating, rejecting,
switching a list off, and approving an exemption need
``compliance_officer`` or above, and never the person who asked.
Requesting an exemption is open to an ``analyst``: the analyst is who
reads the match, and routing the request through a supervisor loses the
reasoning that makes it reviewable.

Why switching a list off is not a change request
------------------------------------------------
Disabling a rule is staged through the rule module's own change-request
queue. A list is not: it carries no parameters and no versions of intent,
so a second queue with its own approval table would duplicate that
machinery to govern a single boolean. Instead the act itself is
restricted to an approver role, requires a stated reason, and is audited.

The limit of that, stated rather than glossed: roles are ranked, so an
administrator outranks the approver floor and can switch a list off
alone. The compensating controls are the audit entry, which names who did
it and why, and the drop in screened names that the metrics expose — not
a second signature. Where a second signature *is* required is the thing
that changes continuously: the list's contents, which only arrive through
an upload somebody else activates.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from src.audit.constants import AuditAction
from src.audit.service import AuditService
from src.auth.constants import UserRole
from src.auth.models import User
from src.common.clock import utc_now
from src.common.logging import get_logger
from src.config import Settings
from src.exceptions import AuthorizationError, ConflictError, NotFoundError, ValidationError
from src.notifications.constants import NotificationEvent
from src.notifications.emitter import NotificationEmitter
from src.watchlist.constants import MAX_UPLOAD_BYTES, VersionStatus, WatchlistSource
from src.watchlist.exceptions import ExemptionError, ListActivationError, WatchlistParseError
from src.watchlist.matching import (
    NAME_TEST_LIMIT,
    MatchCandidate,
    ScreenedName,
    WatchlistSnapshot,
    rank_candidates,
)
from src.watchlist.models import (
    Watchlist,
    WatchlistEntry,
    WatchlistExemption,
    WatchlistVersion,
)
from src.watchlist.parsers import ParseReport, parse_upload
from src.watchlist.repository import WatchlistRepository

log = get_logger(__name__)

__all__ = ["DEFAULT_EXEMPTION_DAYS", "UploadOutcome", "WatchlistService"]

#: Authoring lists and uploading versions is an administrator's job.
AUTHOR_ROLE = UserRole.ADMIN
#: Activating, rejecting, disabling and approving need a second person
#: with compliance authority.
APPROVER_ROLE = UserRole.COMPLIANCE_OFFICER
#: Requesting an exemption is open to whoever reads the alert.
REQUESTER_ROLE = UserRole.ANALYST

#: How long an exemption lasts when the requester names no end date.
#: A year is long enough that clearing a known customer is not busywork
#: and short enough that the decision is revisited while the person who
#: made it is still reachable.
DEFAULT_EXEMPTION_DAYS = 365


@dataclass(frozen=True, slots=True)
class UploadOutcome:
    """A stored upload and everything the approver has to see.

    The parse report travels with the version rather than being logged,
    because the rows a file *lost* are the part an approver cannot
    reconstruct later.
    """

    version: WatchlistVersion
    report: ParseReport
    added: tuple[str, ...]
    removed: tuple[str, ...]

    @property
    def is_shrinking(self) -> bool:
        """Does this upload remove more than it adds?

        Surfaced on the approval screen as a warning. Legitimate
        de-listings happen; so do truncated downloads, and they look the
        same in a file.
        """
        return len(self.removed) > len(self.added)


class WatchlistService:
    """Transactional watchlist administration and the screening read."""

    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        audit: AuditService | None = None,
        emitter: NotificationEmitter | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._repo = WatchlistRepository(session)
        self._audit = audit or AuditService(session)
        # Nullable: the demo loader and the screening path build this
        # service to *read* lists, and reading must not need a
        # notification surface.
        self._emitter = emitter

    # ── Lists ────────────────────────────────────────────────────────

    async def lists(self, *, enabled_only: bool = False) -> list[Watchlist]:
        return await self._repo.lists(enabled_only=enabled_only)

    async def find_list(self, code: str) -> Watchlist | None:
        """The list, or ``None``. For callers deciding whether to create it."""
        return await self._repo.by_code(code.strip().upper())

    async def get_list(self, code: str) -> Watchlist:
        watchlist = await self.find_list(code)
        if watchlist is None:
            raise NotFoundError(f"No watchlist with code {code!r}.")
        return watchlist

    async def create_list(
        self,
        *,
        actor: User,
        code: str,
        name: str,
        source: WatchlistSource,
        description: str = "",
    ) -> Watchlist:
        """Register a list. It screens nothing until a version is active.

        Created enabled but with ``current_version`` 0, which is the
        honest state: the institution intends to screen against this
        list, and has not yet been given its names.
        """
        _require_author(actor)
        normalised_code = code.strip().upper()
        if await self.find_list(normalised_code) is not None:
            raise ConflictError(f"A watchlist with code {normalised_code!r} already exists.")

        watchlist = await self._repo.add_list(
            Watchlist(
                code=normalised_code,
                name=name.strip(),
                source=source,
                description=description.strip(),
                is_enabled=True,
                current_version=0,
                created_by=actor.id,
            )
        )
        await self._record(
            AuditAction.WATCHLIST_CREATED,
            actor,
            watchlist.code,
            {"name": watchlist.name, "source": watchlist.source.value},
        )
        return watchlist

    async def set_list_enabled(
        self, *, actor: User, code: str, enabled: bool, reason: str
    ) -> Watchlist:
        """Switch a whole list in or out of screening.

        Needs an approver role in both directions. Switching a list *on*
        can only raise vigilance, but it also starts raising alerts
        against names nobody at the bank has reviewed, and the reason
        recorded here is what explains the step change in the alert count
        to whoever investigates it next week.
        """
        _require_approver(actor, "Switching a watchlist on or off")
        if not reason.strip():
            raise ValidationError("Changing a list's screening state needs a stated reason.")

        watchlist = await self.get_list(code)
        if watchlist.is_enabled == enabled:
            state = "enabled" if enabled else "disabled"
            raise ConflictError(f"Watchlist {code!r} is already {state}.")

        updated = await self._repo.set_list_enabled(watchlist, enabled=enabled)
        await self._record(
            AuditAction.WATCHLIST_ENABLED if enabled else AuditAction.WATCHLIST_DISABLED,
            actor,
            updated.code,
            {"reason": reason.strip(), "current_version": updated.current_version},
        )
        return updated

    # ── Versions ─────────────────────────────────────────────────────

    async def versions(self, code: str) -> list[WatchlistVersion]:
        watchlist = await self.get_list(code)
        return await self._repo.versions(watchlist.id)

    async def get_version(self, version_id: str) -> WatchlistVersion:
        version = await self._repo.version(version_id)
        if version is None:
            raise NotFoundError("That watchlist version does not exist.")
        return version

    async def upload_version(
        self,
        *,
        actor: User,
        code: str,
        payload: bytes,
        filename: str,
        notes: str = "",
    ) -> UploadOutcome:
        """Parse a file into a pending version.

        Order matters and is the reason this is one method rather than a
        router assembling the steps: the file is sized, parsed, refused
        if it is empty, checksummed, diffed against the live version, and
        only then written. A parse failure after a version row existed
        would leave an empty pending version that an approver could
        activate.

        The checksum is over the raw bytes. Re-uploading a byte-identical
        file is refused while a pending version is open, which is the
        common accident — a double-submitted form — and is cheap to catch
        here.
        """
        _require_author(actor)
        if len(payload) > MAX_UPLOAD_BYTES:
            raise ValidationError(
                f"That file is {len(payload)} bytes; the limit is {MAX_UPLOAD_BYTES}."
            )
        if not payload.strip():
            raise WatchlistParseError("The uploaded file is empty.")

        watchlist = await self.get_list(code)
        if await self._repo.pending_version(watchlist.id) is not None:
            raise ListActivationError(
                f"Watchlist {code!r} already has an upload awaiting a decision. "
                "Activate or reject it before uploading another."
            )

        report, source_format = parse_upload(payload, filename=filename)
        if not report.entries:
            raise WatchlistParseError(
                "No usable entries were found in that file.",
                record=report.skipped[0] if report.skipped else None,
            )

        active = await self._repo.active_version(watchlist.id)
        live_ids = await self._repo.external_ids(active.id) if active is not None else set()
        uploaded_ids = {entry.external_id for entry in report.entries}
        added = tuple(sorted(uploaded_ids - live_ids))
        removed = tuple(sorted(live_ids - uploaded_ids))

        version = await self._repo.add_version(
            WatchlistVersion(
                watchlist_id=watchlist.id,
                version=await self._repo.next_version_number(watchlist.id),
                status=VersionStatus.PENDING,
                entry_count=report.count,
                added_count=len(added),
                removed_count=len(removed),
                checksum=hashlib.sha256(payload).hexdigest(),
                source_filename=filename[:255],
                source_format=source_format,
                uploaded_by=actor.id,
                upload_notes=notes.strip()[:500],
            )
        )
        written = await self._repo.bulk_insert_entries(version.id, report.entries)

        await self._record(
            AuditAction.WATCHLIST_VERSION_UPLOADED,
            actor,
            watchlist.code,
            {
                "version": version.version,
                "entries": written,
                "added": len(added),
                "removed": len(removed),
                "skipped": len(report.skipped),
                "duplicate_ids": len(report.duplicate_ids),
                "checksum": version.checksum,
                "format": source_format,
                "filename": version.source_filename,
            },
        )
        # The names in this version are not being screened against until
        # somebody activates it, which is exactly why it is worth saying.
        if self._emitter is not None:
            await self._emitter.emit(
                event=NotificationEvent.WATCHLIST_VERSION_PENDING,
                entity_type="watchlist_version",
                entity_id=version.id,
                detail={
                    "watchlist": watchlist.code,
                    "version": version.version,
                    "entries": written,
                    "added": len(added),
                    "removed": len(removed),
                },
            )
        log.info(
            "watchlist.version.uploaded",
            watchlist=watchlist.code,
            version=version.version,
            entries=written,
            added=len(added),
            removed=len(removed),
        )
        return UploadOutcome(version=version, report=report, added=added, removed=removed)

    async def activate_version(
        self, *, actor: User, version_id: str, reason: str = ""
    ) -> WatchlistVersion:
        """Put a pending version into force, by a second person.

        Closes whatever was active at the same instant the new version
        opens. Using one timestamp for both sides of the handover is what
        keeps the validity intervals contiguous: a gap would make a
        replay of an alert raised in that gap screen against no list at
        all, and an overlap would screen against two.
        """
        version = await self.get_version(version_id)
        _require_approver(actor, "Activating a watchlist version")
        if version.status is not VersionStatus.PENDING:
            raise ListActivationError(
                f"That version is {version.status.value}; only a pending version can be activated."
            )
        if version.uploaded_by is not None and version.uploaded_by == actor.id:
            # Also a CHECK constraint. Said twice because the message
            # matters here and the guarantee matters there.
            raise ListActivationError(
                "A watchlist version cannot be activated by the person who uploaded it."
            )

        watchlist = await self._list_of(version)
        at = utc_now()
        await self._repo.close_active_versions(watchlist.id, at=at)

        version.status = VersionStatus.ACTIVE
        version.activated_by = actor.id
        version.decided_at = at
        version.decision_reason = reason.strip()[:500]
        version.valid_from = at
        version.valid_to = None
        watchlist.current_version = version.version
        await self._session.flush()

        await self._record(
            AuditAction.WATCHLIST_VERSION_ACTIVATED,
            actor,
            watchlist.code,
            {
                "version": version.version,
                "entries": version.entry_count,
                "added": version.added_count,
                "removed": version.removed_count,
                "checksum": version.checksum,
                "reason": version.decision_reason,
            },
        )
        log.info(
            "watchlist.version.activated",
            watchlist=watchlist.code,
            version=version.version,
            entries=version.entry_count,
        )
        return version

    async def reject_version(
        self, *, actor: User, version_id: str, reason: str
    ) -> WatchlistVersion:
        """Refuse a pending version and drop its names.

        The entries go; the version row stays. The row is the record that
        a file was uploaded and refused, which is the question an examiner
        asks after a missed filing — deleting it would leave the refusal
        provable only from the audit log.
        """
        version = await self.get_version(version_id)
        _require_approver(actor, "Rejecting a watchlist version")
        if version.status is not VersionStatus.PENDING:
            raise ListActivationError(
                f"That version is {version.status.value}; only a pending version can be rejected."
            )
        if not reason.strip():
            raise ValidationError("Rejecting an uploaded list needs a stated reason.")
        if version.uploaded_by is not None and version.uploaded_by == actor.id:
            # An administrator outranks the approver floor, so without
            # this an administrator could upload and bin their own file.
            # The CHECK constraint would refuse the write; this refuses
            # it with a sentence somebody can act on.
            raise ListActivationError(
                "A watchlist version cannot be decided by the person who uploaded it."
            )

        watchlist = await self._list_of(version)
        removed = await self._repo.delete_entries(version.id)

        version.status = VersionStatus.REJECTED
        version.activated_by = actor.id
        version.decided_at = utc_now()
        version.decision_reason = reason.strip()[:500]
        version.entry_count = 0
        await self._session.flush()

        await self._record(
            AuditAction.WATCHLIST_VERSION_REJECTED,
            actor,
            watchlist.code,
            {
                "version": version.version,
                "entries_discarded": removed,
                "reason": version.decision_reason,
            },
        )
        return version

    async def entries(
        self,
        version_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
        search: str | None = None,
    ) -> tuple[list[WatchlistEntry], int]:
        """One version's names, paged.

        Validated against the version existing rather than returning an
        empty page for an unknown id: an empty list reads as "this
        version has no names", which is a different and alarming claim.
        """
        await self.get_version(version_id)
        return await self._repo.entries_page(version_id, limit=limit, offset=offset, search=search)

    # ── Exemptions ───────────────────────────────────────────────────

    async def exemptions(
        self, *, customer_id: str | None = None, active_only: bool = False
    ) -> list[WatchlistExemption]:
        return await self._repo.exemptions(customer_id=customer_id, active_only=active_only)

    async def request_exemption(
        self,
        *,
        actor: User,
        customer_id: str,
        watchlist_code: str,
        entry_external_id: str,
        listed_name: str,
        reason: str,
        expires_at: datetime | None = None,
    ) -> WatchlistExemption:
        """Ask for one customer to be discounted against one listed name.

        Created inactive. Until somebody approves it the match keeps
        alerting, which is the correct behaviour for a decision that has
        been argued but not accepted.
        """
        if not actor.role.at_least(REQUESTER_ROLE):
            raise AuthorizationError("Only a case worker may request an exemption.")
        cleaned = reason.strip()
        if len(cleaned) < 8:
            # Mirrors the CHECK constraint. A reason of "ok" is how a
            # cleared match becomes unreviewable a year later.
            raise ValidationError(
                "An exemption needs a reason of at least 8 characters explaining the evidence."
            )

        await self.get_list(watchlist_code)
        existing = [
            row
            for row in await self._repo.exemptions(customer_id=customer_id)
            if row.entry_external_id == entry_external_id and row.watchlist_code == watchlist_code
        ]
        if existing:
            raise ExemptionError(
                "An exemption for that customer and listed name already exists.",
            )

        exemption = await self._repo.add_exemption(
            WatchlistExemption(
                customer_id=customer_id,
                entry_external_id=entry_external_id,
                watchlist_code=watchlist_code,
                listed_name=listed_name[:300],
                reason=cleaned[:500],
                is_active=False,
                requested_by=actor.id,
                expires_at=expires_at,
            )
        )
        await self._record(
            AuditAction.WATCHLIST_EXEMPTION_REQUESTED,
            actor,
            watchlist_code,
            {
                "exemption_id": exemption.id,
                "customer_id": customer_id,
                "listed_id": entry_external_id,
                "reason": exemption.reason,
            },
        )
        if self._emitter is not None:
            # Neither the customer id nor the listed name travels: an
            # exemption is a decision not to treat a named person as a
            # sanctions match, and that name is the most sensitive fact in
            # the system. The list code and the fact that a second
            # signature is owed are enough to act on.
            await self._emitter.emit(
                event=NotificationEvent.EXEMPTION_PENDING,
                entity_type="watchlist_exemption",
                entity_id=exemption.id,
                detail={"watchlist": watchlist_code},
            )
        return exemption

    async def approve_exemption(
        self, *, actor: User, exemption_id: str, expires_at: datetime | None = None
    ) -> WatchlistExemption:
        """Accept a discounted match, with a term on it.

        The expiry is defaulted here rather than required on the form.
        Requiring it produces a date typed to clear a validation message;
        defaulting it produces one the service can explain.
        """
        exemption = await self._repo.exemption(exemption_id)
        if exemption is None:
            raise NotFoundError("That exemption does not exist.")
        _require_approver(actor, "Approving an exemption")
        if exemption.is_active:
            raise ExemptionError("That exemption is already in force.")
        if exemption.requested_by is not None and exemption.requested_by == actor.id:
            raise ExemptionError("An exemption cannot be approved by the person who requested it.")

        approved_at = utc_now()
        exemption.is_active = True
        exemption.approved_by = actor.id
        exemption.approved_at = approved_at
        exemption.expires_at = (
            expires_at
            or exemption.expires_at
            or (approved_at + timedelta(days=DEFAULT_EXEMPTION_DAYS))
        )
        await self._session.flush()

        await self._record(
            AuditAction.WATCHLIST_EXEMPTION_APPROVED,
            actor,
            exemption.watchlist_code,
            {
                "exemption_id": exemption.id,
                "customer_id": exemption.customer_id,
                "listed_id": exemption.entry_external_id,
                "expires_at": exemption.expires_at.isoformat()
                if exemption.expires_at is not None
                else None,
            },
        )
        return exemption

    async def revoke_exemption(
        self, *, actor: User, exemption_id: str, reason: str
    ) -> WatchlistExemption:
        """Put a customer back in scope.

        Open to an approver and takes effect immediately. Revoking only
        ever increases detection, so making it wait for a second
        signature would be a control that teaches people to leave stale
        exemptions in place.
        """
        exemption = await self._repo.exemption(exemption_id)
        if exemption is None:
            raise NotFoundError("That exemption does not exist.")
        _require_approver(actor, "Revoking an exemption")
        if not exemption.is_active:
            raise ExemptionError("That exemption is not in force.")
        if not reason.strip():
            raise ValidationError("Revoking an exemption needs a stated reason.")

        exemption.is_active = False
        exemption.expires_at = utc_now()
        await self._session.flush()

        await self._record(
            AuditAction.WATCHLIST_EXEMPTION_REVOKED,
            actor,
            exemption.watchlist_code,
            {
                "exemption_id": exemption.id,
                "customer_id": exemption.customer_id,
                "listed_id": exemption.entry_external_id,
                "reason": reason.strip()[:500],
            },
        )
        return exemption

    # ── The screening read path ──────────────────────────────────────

    async def snapshot(self, as_of: datetime) -> WatchlistSnapshot:
        """Build the screening surface for one run.

        Two queries, whatever the portfolio size. The alternative — a
        similarity query per name — is the design that makes a screening
        engine too slow to run before the cut-off and is why banks end up
        screening weekly instead of per transaction.
        """
        entries = await self._repo.snapshot_entries(as_of)
        exemptions = await self._repo.active_exemption_keys(as_of)
        return WatchlistSnapshot.of(as_of, entries, exemptions=frozenset(exemptions))

    async def screen_name(
        self,
        raw_name: str,
        *,
        as_of: datetime | None = None,
        threshold: Decimal | None = None,
        limit: int = NAME_TEST_LIMIT,
        snapshot: WatchlistSnapshot | None = None,
    ) -> list[MatchCandidate]:
        """Score one name against the live lists — the name-test screen.

        Reads the same index the rule reads and applies the rule's own
        configured threshold by default, so the answer the screen gives
        is the answer the engine would give. A test screen with its own
        threshold is worse than no test screen: it tells an officer a
        name is clear when the engine would have alerted on it.
        """
        name = ScreenedName.build(raw_name)
        if not name.is_screenable:
            raise ValidationError(
                "That is too little name to screen. Three characters or more, please."
            )

        surface = snapshot or await self.snapshot(as_of or utc_now())
        floor = threshold if threshold is not None else self._settings.watchlist_match_threshold
        return rank_candidates(name, surface.index, threshold=floor, limit=limit)

    # ── Internals ────────────────────────────────────────────────────

    async def _list_of(self, version: WatchlistVersion) -> Watchlist:
        watchlist = await self._session.get(Watchlist, version.watchlist_id)
        if watchlist is None:  # pragma: no cover - foreign key makes this unreachable
            raise NotFoundError("That version's watchlist no longer exists.")
        return watchlist

    async def _record(
        self, action: AuditAction, actor: User, code: str, payload: dict[str, object]
    ) -> None:
        await self._audit.record(
            action=action,
            entity_type="watchlist",
            entity_id=code,
            payload=payload,
            actor_id=actor.id,
            actor_email=actor.email,
            actor_role=actor.role.value,
        )


# ══════════════════════════════════════════════════════════════════════
#  Guards
# ══════════════════════════════════════════════════════════════════════


def _require_author(actor: User) -> None:
    if not actor.role.at_least(AUTHOR_ROLE):
        raise AuthorizationError("Only an administrator may change watchlists.")


def _require_approver(actor: User, act: str) -> None:
    if not actor.role.at_least(APPROVER_ROLE):
        raise AuthorizationError(f"{act} needs a compliance officer or administrator.")
