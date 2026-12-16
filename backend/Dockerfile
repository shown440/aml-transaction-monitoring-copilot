# ═══════════════════════════════════════════════════════════════════
#  Backend image — multi-stage.
#
#  The builder compiles wheels; the runtime ships none of the toolchain.
#  That is not only about size: a production container with a compiler and
#  development headers in it gives anyone who gets a shell the tools to
#  build whatever they like.
# ═══════════════════════════════════════════════════════════════════

# ── Stage 1: build wheels ──────────────────────────────────────────
FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Build-only dependencies. asyncpg and argon2-cffi have C extensions, and
# wheels are not published for every platform.
RUN apt-get update \
 && apt-get install --no-install-recommends -y build-essential libpq-dev \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /build

# pyproject first, so the dependency layer is cached and a source-only
# change does not reinstall the world.
COPY pyproject.toml ./
COPY src/ src/

RUN pip install --upgrade pip setuptools wheel \
 && pip wheel --wheel-dir /wheels ".[local]"


# ── Stage 2: runtime ───────────────────────────────────────────────
FROM python:3.12-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app

# libpq for asyncpg, curl for the health check. No compiler.
RUN apt-get update \
 && apt-get install --no-install-recommends -y libpq5 curl \
 && rm -rf /var/lib/apt/lists/* \
 # Non-root, with no login shell and no home-directory surprises. A
 # container process that does not need root should not have it.
 && groupadd --system --gid 1001 app \
 && useradd --system --uid 1001 --gid app --create-home --shell /usr/sbin/nologin app

WORKDIR /app

COPY --from=builder /wheels /wheels
RUN pip install --no-index --find-links=/wheels aml-transaction-copilot \
 && rm -rf /wheels

# Source is copied as well as installed: Alembic needs the migration
# scripts, and the operational scripts (seed, benchmark, verify_audit) are
# run inside this container.
COPY --chown=app:app src/ src/
COPY --chown=app:app alembic/ alembic/
COPY --chown=app:app alembic.ini ./
COPY --chown=app:app scripts/ scripts/

# Writable only where it must be.
RUN mkdir -p /app/data && chown -R app:app /app/data

USER app
EXPOSE 8000

# Readiness, not liveness: the orchestrator should route traffic only once
# the database is actually reachable.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl --fail --silent http://localhost:8000/health/ready || exit 1

# One worker per container. Scaling is the orchestrator's job, and a
# single process per container keeps logs, metrics and restarts
# attributable to one thing.
CMD ["uvicorn", "src.main:app", \
     "--host", "0.0.0.0", \
     "--port", "8000", \
     "--workers", "1", \
     "--proxy-headers", \
     "--forwarded-allow-ips", "*", \
     "--no-server-header"]
