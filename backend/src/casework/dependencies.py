"""Case-file dependencies."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from src.auth.dependencies import AuditDep
from src.casework.service import CaseworkService
from src.common.dependencies import SessionDep, SettingsDep


def casework_service(
    session: SessionDep, settings: SettingsDep, audit: AuditDep
) -> CaseworkService:
    return CaseworkService(session, settings, audit)


CaseworkDep = Annotated[CaseworkService, Depends(casework_service)]
