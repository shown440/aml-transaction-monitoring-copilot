"""v1 router aggregation.

Every domain mounts here, and only here. A domain router never mounts
itself on the app — that is what keeps the URL surface readable in one
file instead of scattered across packages.

Order is the order a reader would want to meet them: authentication, then
the engine, then case work, then oversight.
"""

from fastapi import APIRouter

from src.alerts.router import router as alerts_router
from src.audit.router import router as audit_router
from src.auth.admin_router import router as admin_users_router
from src.auth.router import router as auth_router
from src.screening.router import router as screening_router

api_router = APIRouter()
api_router.include_router(auth_router)
api_router.include_router(admin_users_router)
api_router.include_router(screening_router)
api_router.include_router(alerts_router)
api_router.include_router(audit_router)

__all__ = ["api_router"]
