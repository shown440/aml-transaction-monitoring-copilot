"""Screening-domain dependencies: the screening service."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from src.alerts.dependencies import NarrativeDep
from src.auth.dependencies import AuditDep
from src.common.dependencies import SessionDep, SettingsDep
from src.screening.service import ScreeningService


def screening_service(
    session: SessionDep,
    settings: SettingsDep,
    narrative: NarrativeDep,
    audit: AuditDep,
) -> ScreeningService:
    return ScreeningService(session=session, settings=settings, narrative=narrative, audit=audit)


ScreeningDep = Annotated[ScreeningService, Depends(screening_service)]
