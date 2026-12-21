"""Filing-domain dependencies."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from src.auth.dependencies import AuditDep
from src.common.dependencies import SessionDep, SettingsDep
from src.filing.acknowledgement import AcknowledgementService
from src.filing.service import FilingService
from src.notifications.dependencies import EmitterDep


def filing_service(
    session: SessionDep,
    settings: SettingsDep,
    audit: AuditDep,
    emitter: EmitterDep,
) -> FilingService:
    """The filing service, wired to the notification outbox.

    The emitter shares this request's session, which is what makes a
    queued notification roll back with the filing change that produced
    it.
    """
    return FilingService(session, settings, audit, emitter)


def acknowledgement_service(
    session: SessionDep,
    settings: SettingsDep,
    audit: AuditDep,
    emitter: EmitterDep,
) -> AcknowledgementService:
    """The regulator's side of a filing.

    A separate service from ``FilingService`` and deliberately not a
    dependency of it: the two write to the same row but at different
    moments and under different roles, and a service that could do both
    would let one request approve a filing and record the regulator's
    reply to it.
    """
    return AcknowledgementService(session, settings, audit, emitter)


FilingDep = Annotated[FilingService, Depends(filing_service)]
AcknowledgementDep = Annotated[AcknowledgementService, Depends(acknowledgement_service)]
