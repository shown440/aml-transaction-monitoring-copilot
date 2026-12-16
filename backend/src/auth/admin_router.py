"""User administration endpoints.

Every route here requires ``admin``. This is the module whose absence made
``admin`` a rank with no capability of its own: the role existed, outranked
everyone, and guarded nothing.

Separated from ``auth/router.py`` on purpose. That module is the
unauthenticated edge — login, refresh, logout — and is reachable before a
caller has any role at all. Mixing the two would put the most privileged
endpoints in the file whose other routes must stay open, which is the kind
of adjacency that eventually produces a missing dependency.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.audit.service import AuditService
from src.auth.admin_service import MAX_PAGE_SIZE, UserAdminService
from src.auth.constants import UserRole
from src.auth.dependencies import AuditDep, RequireAdmin
from src.auth.mappers import user_dto
from src.auth.schemas import (
    TemporaryPasswordOut,
    UserCreateIn,
    UserOut,
    UserPageOut,
    UserUpdateIn,
)
from src.common.dependencies import SessionDep, SettingsDep
from src.config import Settings

router = APIRouter(prefix="/admin/users", tags=["user administration"])


def _service(session: AsyncSession, settings: Settings, audit: AuditService) -> UserAdminService:
    """Assemble the service from the three request-scoped dependencies.

    A plain function rather than a FastAPI dependency: it takes exactly
    what the routes already receive, so it adds no second place where the
    service could be constructed differently.
    """
    return UserAdminService(session=session, settings=settings, audit=audit)


@router.get("", response_model=UserPageOut, summary="List users")
async def list_users(
    actor: RequireAdmin,
    session: SessionDep,
    settings: SettingsDep,
    audit: AuditDep,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    role: UserRole | None = None,
    is_active: bool | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
) -> UserPageOut:
    """A page of users, newest privilege first.

    ``is_active`` is tri-state on purpose: unset means *both*. Defaulting
    it to true would quietly hide deactivated accounts from the one screen
    an administrator uses to find them.
    """
    users, total = await _service(session, settings, audit).page(
        limit=limit, offset=offset, role=role, is_active=is_active, query=q
    )
    return UserPageOut(users=[user_dto(u) for u in users], total=total, limit=limit, offset=offset)


@router.get("/{user_id}", response_model=UserOut, summary="One user")
async def get_user(
    user_id: str,
    actor: RequireAdmin,
    session: SessionDep,
    settings: SettingsDep,
    audit: AuditDep,
) -> UserOut:
    return user_dto(await _service(session, settings, audit).get(user_id))


@router.post(
    "",
    response_model=TemporaryPasswordOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create a user and issue a one-time password",
)
async def create_user(
    payload: UserCreateIn,
    actor: RequireAdmin,
    session: SessionDep,
    settings: SettingsDep,
    audit: AuditDep,
) -> TemporaryPasswordOut:
    """Create an account. The generated password is returned **once**.

    It is not stored in plaintext and there is no endpoint that returns it
    again; a lost one is replaced by a reset. The account is flagged
    ``must_change_password``, so the administrator's knowledge of the
    credential expires the first time its owner signs in.
    """
    issued = await _service(session, settings, audit).create(
        email=payload.email,
        full_name=payload.full_name,
        role=payload.role,
        actor=actor,
    )
    return TemporaryPasswordOut(
        user=user_dto(issued.user), temporary_password=issued.temporary_password
    )


@router.patch("/{user_id}", response_model=UserOut, summary="Change name or role")
async def update_user(
    user_id: str,
    payload: UserUpdateIn,
    actor: RequireAdmin,
    session: SessionDep,
    settings: SettingsDep,
    audit: AuditDep,
) -> UserOut:
    """Rename a user, change their role, or both.

    Refused when it would demote the last active administrator, or when an
    administrator aims it at their own role — both end with nobody able to
    administer the system.
    """
    updated = await _service(session, settings, audit).update(
        user_id=user_id, full_name=payload.full_name, role=payload.role, actor=actor
    )
    return user_dto(updated)


@router.post("/{user_id}/deactivate", response_model=UserOut, summary="Deactivate")
async def deactivate_user(
    user_id: str,
    actor: RequireAdmin,
    session: SessionDep,
    settings: SettingsDep,
    audit: AuditDep,
) -> UserOut:
    """Revoke access without deleting the account.

    Deletion is never offered. Historical dispositions and filings name
    their author, and a deleted row would leave those records pointing at
    nothing — a hole in exactly the trail an examiner follows. The next
    request from any live session fails, because ``current_user`` reloads
    the row rather than trusting the token.
    """
    updated = await _service(session, settings, audit).set_active(
        user_id=user_id, is_active=False, actor=actor
    )
    return user_dto(updated)


@router.post("/{user_id}/reactivate", response_model=UserOut, summary="Reactivate")
async def reactivate_user(
    user_id: str,
    actor: RequireAdmin,
    session: SessionDep,
    settings: SettingsDep,
    audit: AuditDep,
) -> UserOut:
    """Restore access for a previously deactivated account.

    The password is untouched: someone returning from leave keeps the
    credential they already know. If it was a departure rather than a
    leave, reset it as well.
    """
    updated = await _service(session, settings, audit).set_active(
        user_id=user_id, is_active=True, actor=actor
    )
    return user_dto(updated)


@router.post(
    "/{user_id}/reset-password",
    response_model=TemporaryPasswordOut,
    summary="Issue a new one-time password",
)
async def reset_password(
    user_id: str,
    actor: RequireAdmin,
    session: SessionDep,
    settings: SettingsDep,
    audit: AuditDep,
) -> TemporaryPasswordOut:
    """The forgotten-password path, with no mail server in the stack.

    The new password is returned once for the administrator to pass on
    over a channel they trust. Two things then happen automatically: every
    existing session for that user stops working, and the account can do
    nothing but change its password until the owner has set one.
    """
    issued = await _service(session, settings, audit).reset_password(user_id=user_id, actor=actor)
    return TemporaryPasswordOut(
        user=user_dto(issued.user), temporary_password=issued.temporary_password
    )


@router.post("/{user_id}/unlock", response_model=UserOut, summary="Clear a lockout")
async def unlock_user(
    user_id: str,
    actor: RequireAdmin,
    session: SessionDep,
    settings: SettingsDep,
    audit: AuditDep,
) -> UserOut:
    """Release a failed-login lockout, leaving the password alone.

    Use this when the user still knows their password. Resetting instead
    would force an unnecessary rotation and, worse, erase the signal that
    somebody was guessing at the account.
    """
    updated = await _service(session, settings, audit).unlock(user_id=user_id, actor=actor)
    return user_dto(updated)
