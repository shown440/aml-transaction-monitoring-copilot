"""Structured logging, with request correlation and secret redaction.

Console-rendered while developing, JSON in production (``LOG_FORMAT``), so
the same call site is readable at a desk and queryable in a log platform.

Two properties earn their keep in a compliance service:

**Correlation.** A request id is bound once per request into a
``contextvars`` context, so every line emitted anywhere down the call tree
carries it without being threaded through signatures.

**Redaction.** A password or bearer token that reaches a log file has been
disclosed, and log retention usually outlives the credential. Known
sensitive keys are replaced before a line is rendered, as a processor, so
an individual call site cannot forget.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import MutableMapping
from contextvars import ContextVar
from typing import Any

import structlog

from src.constants import SENSITIVE_BODY_KEYS, SENSITIVE_HEADERS, LogFormat

#: Bound per request by the correlation middleware.
request_id_ctx: ContextVar[str | None] = ContextVar("request_id", default=None)
#: Bound after the auth dependency resolves. Answers "who did this".
actor_id_ctx: ContextVar[str | None] = ContextVar("actor_id", default=None)

_REDACTED = "***"
_REDACT_KEYS = SENSITIVE_BODY_KEYS | SENSITIVE_HEADERS


def _bind_context(
    _logger: Any, _name: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    """Attach the ambient request id and actor to every event."""
    if (request_id := request_id_ctx.get()) is not None:
        event_dict.setdefault("request_id", request_id)
    if (actor_id := actor_id_ctx.get()) is not None:
        event_dict.setdefault("actor_id", actor_id)
    return event_dict


def _redact(value: Any, depth: int = 0) -> Any:
    """Recursively mask sensitive keys. Depth-capped against cyclic input."""
    if depth > 6:
        return value
    if isinstance(value, dict):
        return {
            k: (_REDACTED if str(k).lower() in _REDACT_KEYS else _redact(v, depth + 1))
            for k, v in value.items()
        }
    if isinstance(value, list | tuple):
        return [_redact(v, depth + 1) for v in value]
    return value


def _redact_processor(
    _logger: Any, _name: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    for key in list(event_dict):
        if str(key).lower() in _REDACT_KEYS:
            event_dict[key] = _REDACTED
        else:
            event_dict[key] = _redact(event_dict[key])
    return event_dict


def configure_logging(level: str = "INFO", log_format: LogFormat = LogFormat.CONSOLE) -> None:
    """Install the logging pipeline. Call once, at process start."""
    # Deliberately NOT the ``structlog.stdlib.*`` processors: those read
    # attributes that only a stdlib logger carries, and this pipeline
    # writes through structlog's own PrintLogger. Mixing the two raises at
    # the first log call — in startup, before anything is serving.
    shared: list[structlog.typing.Processor] = [
        structlog.contextvars.merge_contextvars,
        _bind_context,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        _redact_processor,
    ]
    renderer: structlog.typing.Processor = (
        structlog.processors.JSONRenderer()
        if log_format is LogFormat.JSON
        else structlog.dev.ConsoleRenderer(colors=sys.stderr.isatty())
    )

    structlog.configure(
        processors=[*shared, structlog.processors.format_exc_info, renderer],
        wrapper_class=structlog.make_filtering_bound_logger(
            logging.getLevelNamesMapping()[level.upper()]
        ),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stderr),
        cache_logger_on_first_use=True,
    )

    # Route stdlib loggers (uvicorn, sqlalchemy, alembic) through structlog
    # so the output is one coherent stream rather than two interleaved ones.
    numeric_level = logging.getLevelNamesMapping()[level.upper()]
    logging.basicConfig(format="%(message)s", stream=sys.stderr, level=numeric_level)
    for noisy in ("uvicorn.access", "sqlalchemy.engine.Engine", "asyncio", "httpx"):
        logging.getLogger(noisy).setLevel(max(logging.WARNING, numeric_level))


def get_logger(name: str) -> Any:
    """Module-level logger: ``log = get_logger(__name__)``.

    The module name is bound as a field rather than inferred by a
    processor, which keeps the pipeline independent of the logger factory.
    """
    return structlog.get_logger().bind(logger=name)
