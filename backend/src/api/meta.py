"""Health probes and the branding/configuration document.

Two health endpoints, not one, because Kubernetes asks two different
questions:

``/health/live``
    Is the process running? Never touches a dependency. A database blip
    must not get the container killed and restarted — restarting it will
    not fix PostgreSQL, and a restart loop turns a dependency outage into
    an outage of your own.

``/health/ready``
    Can it serve traffic? Checks the database and Redis. A failure here
    pulls the instance out of the load balancer without killing it, so it
    rejoins when the dependency returns.

The LLM is deliberately *not* part of readiness. Screening does not need
it — alerts are still raised and still actionable with the model down — so
treating it as a readiness dependency would take the service offline for a
capability it can degrade gracefully without.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request, Response, status
from redis.exceptions import RedisError

from src.common.dependencies import SettingsDep
from src.config import Settings
from src.database import check_connectivity
from src.screening.rules import rule_ids

router = APIRouter(tags=["meta"])


@router.get("/health/live", summary="Liveness — is the process up?")
async def liveness() -> dict[str, str]:
    return {"status": "alive"}


@router.get("/health/ready", summary="Readiness — can it serve traffic?")
async def readiness(request: Request, response: Response) -> dict[str, Any]:
    """Check the dependencies screening genuinely requires."""
    database_ok = await check_connectivity(request.app.state.engine)

    try:
        redis_ok = bool(await request.app.state.redis.ping())
    except RedisError:
        redis_ok = False

    # The database is non-negotiable. Redis is not: its loss costs cache
    # hits and rate limiting, not correctness, so the instance stays in
    # the load balancer and says so.
    ready = database_ok
    if not ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return {
        "status": "ready" if ready else "not_ready",
        "checks": {
            "database": "ok" if database_ok else "unavailable",
            "redis": "ok" if redis_ok else "degraded",
        },
        "degraded": not redis_ok,
    }


@router.get("/health", summary="Service and configuration status")
async def health(request: Request, settings: SettingsDep) -> dict[str, Any]:
    """Operational summary.

    Exposes thresholds and the provider in use, because a reviewer opening
    this endpoint should be able to see *how the engine is configured*
    without reading the source. No secret is ever included — only whether
    a credential is present.
    """
    llm_provider = getattr(request.app.state, "llm_provider", None)
    return {
        "status": "ok",
        "app": settings.app_short_name,
        "version": _version(),
        "environment": settings.app_env.value,
        "rules": {"count": len(rule_ids()), "ids": list(rule_ids())},
        "llm": {
            "enabled": settings.llm_enabled,
            "provider": settings.llm_provider,
            "model": llm_provider.model if llm_provider else None,
            "reachable_at_startup": llm_provider is not None,
            # Never the key itself.
            "credential_present": _credential_present(settings),
            "guardrail_enabled": settings.narrative_guardrail_enabled,
        },
        "thresholds": {
            "currency": settings.currency_code,
            "ctr_threshold": format(settings.ctr_threshold, "f"),
            "structuring_window_hours": settings.structuring_window_hours,
            "structuring_min_count": settings.structuring_min_count,
            "high_risk_countries": sorted(settings.high_risk_country_set),
            "velocity_max_txn_per_day": settings.velocity_max_txn_per_day,
            "narrate_from_level": settings.narrate_min_risk_level.value,
        },
        "data_notice": (
            "Demo data in this deployment is synthetic. No real customer, "
            "account or transaction data is used."
        ),
    }


@router.get("/meta", summary="Branding and locale, for the frontend")
async def meta(settings: SettingsDep) -> dict[str, Any]:
    """Everything the UI needs that is configuration rather than code.

    The frontend renders the institution name, regulator, currency and
    jurisdiction from here rather than hardcoding them, so rebranding or
    re-targeting a jurisdiction is an environment change on one service
    and no redeploy of the other.
    """
    return {
        "branding": settings.branding(),
        "locale": {
            "currency_code": settings.currency_code,
            "currency_symbol": settings.currency_symbol,
            "display_timezone": settings.display_timezone,
        },
        "capabilities": {
            "llm_enabled": settings.llm_enabled,
            "maker_checker_enforced": settings.enforce_maker_checker,
            "guardrail_enabled": settings.narrative_guardrail_enabled,
        },
        "risk_bands": {
            "medium_from": settings.risk_band_medium,
            "high_from": settings.risk_band_high,
            "critical_from": settings.risk_band_critical,
            "score_cap": settings.risk_score_cap,
        },
    }


def _version() -> str:
    from src import __version__

    return __version__


def _credential_present(settings: Settings) -> bool:
    """Is a credential configured for the active provider?

    Ollama is local and needs none, so it reports ``True``.
    """
    return {
        "ollama": True,
        "gemini": bool(settings.gemini_api_key),
        "openai": bool(settings.openai_api_key),
        "anthropic": bool(settings.anthropic_api_key),
    }.get(settings.llm_provider, False)
