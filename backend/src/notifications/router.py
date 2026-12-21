"""Notification endpoints.

Mounted under ``/notifications``. Eight operations:

``GET /notifications/events``
    The event vocabulary, with its labels, so the console renders the
    subscription checkboxes from the server's list rather than from a
    copy that drifts.

``GET /notifications/channels`` · ``GET /notifications/channels/{id}``
    Configured destinations. ``compliance_officer`` and above — who is
    told about a critical alert is oversight information, not a setting.

``POST /notifications/channels``
    Create one, always disabled. ``admin``.

``PUT /notifications/channels/{id}``
    Replace name, events and configuration. ``admin``.

``POST /notifications/channels/{id}/enable``
    Start or stop delivery; disabling needs a reason. ``admin``.

``POST /notifications/channels/{id}/test``
    Send one test message now and report the result inline. ``admin``.

``GET /notifications/outbox`` · ``POST /notifications/outbox/{id}/retry``
    What was owed, what was sent, and what died. Reading is oversight;
    retrying is administration.

Why a channel's secret never appears in a response
--------------------------------------------------
Every response describes configuration through ``_channel_out``, which
builds its output field by field from a known list. A serialiser that
excluded secrets by filtering them out would leak the first time somebody
added a key — so secrets are not excluded, they are simply never
included, and the two booleans ``has_secret`` and ``has_password`` tell
the console what it needs to render the form.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query, status
from pydantic import Field

from src.auth.dependencies import RequireAdmin, RequireComplianceOfficer
from src.common.schemas.base import Schema
from src.notifications.constants import (
    ALL_EVENTS,
    ChannelKind,
    DeliveryStatus,
)
from src.notifications.dependencies import NotificationDep
from src.notifications.models import NotificationChannel, NotificationDelivery
from src.notifications.service import NotificationService

router = APIRouter(prefix="/notifications", tags=["notifications"])


class ChannelRequest(Schema):
    """A channel as the console submits it.

    ``config`` is deliberately a free-form object rather than a union of
    two typed models. The valid keys differ per kind, the service checks
    them against a closed set and rejects anything else with a message
    naming the offending key — which is a better error than a 422 listing
    a discriminated union's branches.
    """

    name: str
    kind: ChannelKind
    events: list[str]
    config: dict[str, Any] = Field(default_factory=dict)


class EnableRequest(Schema):
    """Turn delivery on or off. A reason is required to turn it off."""

    enabled: bool
    reason: str = ""


def _channel_out(channel: NotificationChannel) -> dict[str, Any]:
    """Serialise one channel. Secrets are never added — see the module docstring."""
    config = dict(channel.config)
    public = {key: value for key, value in config.items() if key not in {"secret", "password"}}
    return {
        "id": channel.id,
        "name": channel.name,
        "kind": channel.kind.value,
        "enabled": channel.enabled,
        "events": list(channel.events or []),
        "config": public,
        "has_secret": NotificationService.has_secret(config, "secret"),
        "has_password": NotificationService.has_secret(config, "password"),
        "last_success_at": (
            channel.last_success_at.isoformat() if channel.last_success_at else None
        ),
        "last_failure_at": (
            channel.last_failure_at.isoformat() if channel.last_failure_at else None
        ),
        "last_error": channel.last_error,
        "created_at": channel.created_at.isoformat(),
        "updated_at": channel.updated_at.isoformat(),
    }


def _delivery_out(delivery: NotificationDelivery) -> dict[str, Any]:
    return {
        "id": delivery.id,
        "channel_id": delivery.channel_id,
        "event": delivery.event.value,
        "entity_type": delivery.entity_type,
        "entity_id": delivery.entity_id,
        "status": delivery.status.value,
        "attempts": delivery.attempts,
        "next_attempt_at": delivery.next_attempt_at.isoformat(),
        "delivered_at": (delivery.delivered_at.isoformat() if delivery.delivered_at else None),
        "last_error": delivery.last_error,
        "created_at": delivery.created_at.isoformat(),
    }


@router.get("/events", summary="The events a channel can subscribe to")
async def events(user: RequireComplianceOfficer) -> dict[str, Any]:
    return {
        "count": len(ALL_EVENTS),
        "events": [{"event": event.value, "label": event.label} for event in ALL_EVENTS],
    }


@router.get("/channels", summary="Configured notification destinations")
async def list_channels(
    notifications: NotificationDep, user: RequireComplianceOfficer
) -> dict[str, Any]:
    channels = await notifications.channels(actor=user)
    return {"count": len(channels), "channels": [_channel_out(c) for c in channels]}


@router.get("/channels/{channel_id}", summary="One notification destination")
async def get_channel(
    channel_id: str, notifications: NotificationDep, user: RequireComplianceOfficer
) -> dict[str, Any]:
    return _channel_out(await notifications.channel(channel_id, actor=user))


@router.post(
    "/channels",
    status_code=status.HTTP_201_CREATED,
    summary="Configure a destination (created disabled)",
)
async def create_channel(
    payload: ChannelRequest, notifications: NotificationDep, user: RequireAdmin
) -> dict[str, Any]:
    draft = notifications.draft_from(
        name=payload.name, kind=payload.kind, events=payload.events, config=payload.config
    )
    channel = await notifications.create_channel(draft, actor=user)
    return _channel_out(channel)


@router.put("/channels/{channel_id}", summary="Replace a destination's configuration")
async def update_channel(
    channel_id: str,
    payload: ChannelRequest,
    notifications: NotificationDep,
    user: RequireAdmin,
) -> dict[str, Any]:
    draft = notifications.draft_from(
        name=payload.name, kind=payload.kind, events=payload.events, config=payload.config
    )
    channel = await notifications.update_channel(channel_id, draft, actor=user)
    return _channel_out(channel)


@router.post("/channels/{channel_id}/enable", summary="Start or stop delivery")
async def enable_channel(
    channel_id: str,
    payload: EnableRequest,
    notifications: NotificationDep,
    user: RequireAdmin,
) -> dict[str, Any]:
    channel = await notifications.set_enabled(
        channel_id, enabled=payload.enabled, reason=payload.reason, actor=user
    )
    return _channel_out(channel)


@router.post("/channels/{channel_id}/test", summary="Send a test message now")
async def test_channel(
    channel_id: str, notifications: NotificationDep, user: RequireAdmin
) -> dict[str, Any]:
    """Attempt one delivery inline and report it.

    Always 200, including when the send failed: the request succeeded in
    doing what was asked, and the failure is the answer. A 502 here would
    be read as "the console is broken" rather than "your SMTP password is
    wrong", and would be retried by a browser rather than by a human.
    """
    outcome = await notifications.test_channel(channel_id, actor=user)
    return {
        "delivered": outcome.delivered,
        "detail": outcome.detail,
        "retryable": outcome.retryable,
    }


@router.get("/outbox", summary="Queued, delivered and dead notifications")
async def outbox(
    notifications: NotificationDep,
    user: RequireComplianceOfficer,
    delivery_status: Annotated[DeliveryStatus | None, Query(alias="status")] = None,
    channel_id: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    page = await notifications.outbox(
        actor=user,
        status=delivery_status,
        channel_id=channel_id,
        limit=limit,
        offset=offset,
    )
    return {
        "total": page.total,
        "counts": page.counts,
        "limit": limit,
        "offset": offset,
        "deliveries": [_delivery_out(row) for row in page.items],
    }


@router.post("/outbox/{delivery_id}/retry", summary="Queue a dead delivery again")
async def retry_delivery(
    delivery_id: str, notifications: NotificationDep, user: RequireAdmin
) -> dict[str, Any]:
    return _delivery_out(await notifications.retry(delivery_id, actor=user))
