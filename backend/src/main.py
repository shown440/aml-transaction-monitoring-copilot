"""Application factory and lifespan.

Everything expensive is built once, in ``lifespan``, and held on
``app.state``: the engine pool, the Redis pool, the HTTP client, the LLM
provider. Building any of them per request would add a TLS handshake and a
pool setup to every call.

Startup never dies on the LLM
-----------------------------
The provider is probed and, if unreachable, left as ``None``. The service
boots and screens transactions anyway, because the model only drafts prose
— the decisions are deterministic. A hard dependency on the model would
mean an unreachable Ollama container stops a bank from screening, which
inverts the whole point of the architecture.

The database is the opposite: without it there is no system of record, so
readiness fails and the instance stays out of the load balancer.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src import __version__
from src.api import meta
from src.api.v1.router import api_router
from src.common.cache import build_redis
from src.common.hashing import sha256_hex
from src.common.logging import configure_logging, get_logger
from src.config import Settings, get_settings
from src.constants import (
    CONTENT_DISPOSITION_HEADER,
    CONTENT_SHA256_HEADER,
    IDEMPOTENCY_KEY_HEADER,
    PREVIEW_SAMPLE_HEADER,
    PREVIEW_SUBSTITUTIONS_HEADER,
    RATE_LIMIT_LIMIT_HEADER,
    RATE_LIMIT_REMAINING_HEADER,
    RATE_LIMIT_RESET_HEADER,
    REQUEST_ID_HEADER,
)
from src.database import build_engine, build_session_factory
from src.exceptions import ConfigurationError, register_exception_handlers
from src.llm import build_http_client, build_provider
from src.middleware import register_middleware
from src.observability import MetricsService, set_build_info
from src.observability.metrics import build_metric_set, use_metric_set
from src.observability.router import router as metrics_router
from src.screening.rules import rule_ids

log = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Build shared resources on startup, release them on shutdown."""
    settings: Settings = app.state.settings

    app.state.engine = build_engine(settings)
    app.state.session_factory = build_session_factory(app.state.engine)
    app.state.redis = build_redis(settings)
    # Its own registry per application instance. The integration suite
    # builds several apps in one interpreter, and metrics registered
    # globally would collide on the second one — a test failure that says
    # "Duplicated timeseries" and means nothing to whoever hits it.
    app.state.metrics = build_metric_set()
    use_metric_set(app.state.metrics)
    app.state.metrics_service = MetricsService(app.state.session_factory, settings)
    set_build_info(
        version=__version__,
        environment=settings.app_env.value,
        # Identifies the rule set without a database read at startup: the
        # ids and nothing else, which is enough to tell two deployments
        # apart when one has a rule the other does not.
        rule_set_fingerprint=sha256_hex({"rules": sorted(rule_ids())}),
    )
    app.state.http_client = build_http_client(settings)
    app.state.llm_provider = None

    if settings.llm_enabled:
        try:
            provider = build_provider(settings, app.state.http_client)
            if await provider.health():
                app.state.llm_provider = provider
                log.info("llm reachable", provider=provider.name, model=provider.model)
            else:
                # Degraded, not failed. Narratives fall back to templates
                # built from the rule evidence.
                log.warning(
                    "llm unreachable at startup; narratives will use templates",
                    provider=settings.llm_provider,
                )
        except ConfigurationError as exc:
            log.warning("llm misconfigured; running rules-only", error=str(exc))
    else:
        log.info("llm disabled by configuration; rules-only mode")

    log.info(
        "service started",
        app=settings.app_short_name,
        version=__version__,
        environment=settings.app_env.value,
        rules=len(rule_ids()),
        jurisdiction=settings.jurisdiction,
    )

    try:
        yield
    finally:
        # Ordered teardown: HTTP client, then Redis, then the engine, so
        # an in-flight LLM call cannot outlive the pool it was using.
        await app.state.http_client.aclose()
        await app.state.redis.aclose()
        await app.state.engine.dispose()
        log.info("service stopped")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the application.

    A factory rather than a module-level singleton: tests construct an app
    with overridden settings — an in-memory configuration, a stub provider
    — without mutating global state or re-importing modules.
    """
    resolved = settings or get_settings()
    configure_logging(resolved.log_level, resolved.log_format)

    app = FastAPI(
        title=resolved.app_name,
        version=__version__,
        summary=resolved.app_tagline,
        description=_description(resolved),
        lifespan=lifespan,
        # Docs off in production: the schema maps every endpoint and role
        # requirement, which is reconnaissance for anything facing the
        # internet.
        docs_url="/docs" if resolved.enable_api_docs else None,
        redoc_url="/redoc" if resolved.enable_api_docs else None,
        openapi_url="/openapi.json" if resolved.enable_api_docs else None,
        contact={"name": resolved.author_name, "url": resolved.author_github_url},
        license_info={"name": "MIT", "url": "https://opensource.org/licenses/MIT"},
    )
    app.state.settings = resolved

    register_middleware(app, resolved)
    register_exception_handlers(app)

    app.add_middleware(
        CORSMiddleware,
        # Exact origins, never "*". Credentials are sent as cookies, and a
        # wildcard origin with credentials is both forbidden by the spec
        # and a CSRF vector.
        allow_origins=resolved.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", IDEMPOTENCY_KEY_HEADER, REQUEST_ID_HEADER],
        # Without this the browser hides these from JavaScript, so the
        # client cannot pace itself against the rate limit or surface a
        # request id in an error report.
        #
        # The document headers are here for a sharper reason: the console
        # is served from a different origin to the API, and a header that
        # is not exposed reads as absent rather than as an error. The
        # download screen would then "verify" every file against a missing
        # checksum and report success — a control that silently does
        # nothing is worse than no control, because somebody trusts it.
        expose_headers=[
            REQUEST_ID_HEADER,
            RATE_LIMIT_LIMIT_HEADER,
            RATE_LIMIT_REMAINING_HEADER,
            RATE_LIMIT_RESET_HEADER,
            CONTENT_DISPOSITION_HEADER,
            CONTENT_SHA256_HEADER,
            PREVIEW_SAMPLE_HEADER,
            PREVIEW_SUBSTITUTIONS_HEADER,
        ],
        max_age=600,
    )

    # Health and meta sit at the root: an orchestrator's probe should not
    # have to know the API version.
    app.include_router(meta.router)
    app.include_router(metrics_router)
    app.include_router(api_router, prefix=resolved.api_v1_prefix)

    return app


def _description(settings: Settings) -> str:
    prefix = settings.api_v1_prefix
    return f"""
Hybrid AML transaction monitoring for {settings.jurisdiction}
({settings.regulator_name}).

**A deterministic rule engine makes every decision. The LLM only drafts the
narrative.**

In a regulated context a non-deterministic classifier is a liability: you
cannot explain to an examiner why the same transaction scored differently on
two days. So {len(rule_ids())} pure-Python rules decide, each returning
structured evidence and a regulation reference, and the model is handed a
decision that has already been made and asked to write it up.

| Path | What it does |
|------|--------------|
| `POST {prefix}/screen/rules-only` | Deterministic only — no model, no network, no writes |
| `POST {prefix}/screen` | Full pipeline: ingest, rules, persist, narrate HIGH+ |
| `POST {prefix}/screening/verify/{{alert_id}}` | Replay an alert, compare evidence hashes |
| `GET {prefix}/rules` | Self-describing catalogue with the thresholds in force |
| `POST {prefix}/audit/verify` | Re-walk the audit hash chain, report tampering |

**All demo data is synthetic**, generated with a fixed seed and a fixed time
anchor. No real customer, account or transaction data is used anywhere.

Thresholds default to {settings.regulator_name} values and are configurable
for any jurisdiction — every regulatory limit is an environment variable, not
a constant in the source.
""".strip()


#: ASGI entry point: ``uvicorn src.main:app``.
app = create_app()
