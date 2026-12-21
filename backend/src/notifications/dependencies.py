"""Notification-domain dependencies."""

from __future__ import annotations

from typing import Annotated

import httpx
from fastapi import Depends, Request

from src.auth.dependencies import AuditDep
from src.common.dependencies import SessionDep, SettingsDep
from src.notifications.emitter import NotificationEmitter
from src.notifications.service import NotificationService


def http_client(request: Request) -> httpx.AsyncClient:
    """The application's shared HTTP client.

    Reused rather than created per request: a new client per webhook test
    would open a fresh TLS connection every time and throw away the pool
    the application already maintains for the model provider.
    """
    return request.app.state.http_client


def notification_service(
    session: SessionDep,
    settings: SettingsDep,
    audit: AuditDep,
    client: Annotated[httpx.AsyncClient, Depends(http_client)],
) -> NotificationService:
    return NotificationService(session, settings, audit, client)


def notification_emitter(session: SessionDep, settings: SettingsDep) -> NotificationEmitter:
    """The producer side, for services that raise events.

    Separate from the service because the two have opposite shapes: the
    emitter is held by other domains and writes rows, the service is held
    by the router and administers them. A domain that only needs to say
    "this happened" should not acquire the ability to reconfigure where
    it goes.
    """
    return NotificationEmitter(session, settings)


NotificationDep = Annotated[NotificationService, Depends(notification_service)]
EmitterDep = Annotated[NotificationEmitter, Depends(notification_emitter)]
