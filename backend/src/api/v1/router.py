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
from src.casework.router import router as casework_router
from src.filing.router import router as filing_router
from src.notifications.router import router as notifications_router
from src.screening.router import router as screening_router
from src.screening.rule_admin_router import router as rule_admin_router
from src.tuning.router import router as tuning_router
from src.watchlist.router import router as watchlist_router

api_router = APIRouter()
api_router.include_router(auth_router)
api_router.include_router(admin_users_router)
api_router.include_router(screening_router)
api_router.include_router(rule_admin_router)
api_router.include_router(tuning_router)
api_router.include_router(filing_router)
api_router.include_router(watchlist_router)
api_router.include_router(alerts_router)
api_router.include_router(casework_router)
api_router.include_router(audit_router)
api_router.include_router(notifications_router)

__all__ = ["api_router"]
