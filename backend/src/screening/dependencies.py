"""Screening-domain dependencies: the screening and rule-admin services."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from src.alerts.dependencies import NarrativeDep
from src.auth.dependencies import AuditDep
from src.common.dependencies import SessionDep, SettingsDep
from src.notifications.dependencies import EmitterDep
from src.screening.rule_repository import RuleRepository
from src.screening.rule_service import RuleService
from src.screening.service import ScreeningService


def screening_service(
    session: SessionDep,
    settings: SettingsDep,
    narrative: NarrativeDep,
    audit: AuditDep,
    emitter: EmitterDep,
) -> ScreeningService:
    return ScreeningService(
        session=session,
        settings=settings,
        narrative=narrative,
        audit=audit,
        emitter=emitter,
    )


ScreeningDep = Annotated[ScreeningService, Depends(screening_service)]


def rule_repository(session: SessionDep) -> RuleRepository:
    return RuleRepository(session)


RuleRepositoryDep = Annotated[RuleRepository, Depends(rule_repository)]


def rule_service(
    repository: RuleRepositoryDep,
    audit: AuditDep,
    settings: SettingsDep,
    emitter: EmitterDep,
) -> RuleService:
    return RuleService(repository, audit, settings, emitter)


RuleServiceDep = Annotated[RuleService, Depends(rule_service)]
