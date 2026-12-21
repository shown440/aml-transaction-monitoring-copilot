"""Watchlist-domain dependencies."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from src.auth.dependencies import AuditDep
from src.common.dependencies import SessionDep, SettingsDep
from src.notifications.dependencies import EmitterDep
from src.watchlist.service import WatchlistService


def watchlist_service(
    session: SessionDep,
    settings: SettingsDep,
    audit: AuditDep,
    emitter: EmitterDep,
) -> WatchlistService:
    return WatchlistService(session, settings, audit, emitter)


WatchlistDep = Annotated[WatchlistService, Depends(watchlist_service)]
