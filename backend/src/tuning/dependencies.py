"""Tuning-domain dependencies."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from src.auth.dependencies import AuditDep
from src.common.dependencies import SessionDep, SettingsDep
from src.screening.dependencies import RuleServiceDep
from src.tuning.service import TuningService


def tuning_service(
    session: SessionDep,
    settings: SettingsDep,
    audit: AuditDep,
    rules: RuleServiceDep,
) -> TuningService:
    """The tuning service, holding the rule service rather than reimplementing it.

    Applying a recommendation has to run the same checks and the same
    maker-checker control as any other rule change, so the dependency is
    on the service that owns them.
    """
    return TuningService(session, settings, audit, rules)


TuningDep = Annotated[TuningService, Depends(tuning_service)]
