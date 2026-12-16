"""Alerts-domain dependencies: the narrative service."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from src.alerts.narrative import NarrativeService
from src.common.cache import NarrativeCache
from src.common.dependencies import SettingsDep


def narrative_service(request: Request, settings: SettingsDep) -> NarrativeService:
    """The narrative service, with the process-wide provider and cache.

    ``llm_provider`` is ``None`` when the model could not be reached at
    startup. Not an error: the service falls back to template narratives,
    and screening is unaffected.
    """
    return NarrativeService(
        settings=settings,
        provider=getattr(request.app.state, "llm_provider", None),
        cache=NarrativeCache(request.app.state.redis, settings),
    )


NarrativeDep = Annotated[NarrativeService, Depends(narrative_service)]
