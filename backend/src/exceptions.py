"""Domain exceptions and the single error shape the API returns.

Services raise domain errors; they never raise ``HTTPException``. One
handler in :mod:`src.exceptions` maps them to responses. That
keeps the rule engine and the case workflow importable from a script, a
worker or a test without dragging in FastAPI, and it means every error a
client sees has the same envelope:

.. code-block:: json

    {
      "error": {
        "code": "maker_checker_violation",
        "message": "An STR draft cannot be approved by its author.",
        "details": {"alert_id": "ALT9F2C1D8B4E7A"},
        "request_id": "01JD..."
      }
    }

A stable machine-readable ``code`` is what lets the frontend react to a
specific failure — mapping a field error onto a form, say — instead of
string-matching a prose message that may be reworded at any time.
"""

from __future__ import annotations

from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from src.common.logging import get_logger, request_id_ctx
from src.constants import RETRY_AFTER_HEADER

__all__ = [
    "AppError",
    "AuthenticationError",
    "AuthorizationError",
    "ConfigurationError",
    "ConflictError",
    "ExternalServiceError",
    "GuardrailViolationError",
    "IdempotencyConflictError",
    "InvalidStateTransitionError",
    "LLMUnavailableError",
    "MakerCheckerError",
    "NotFoundError",
    "RateLimitExceededError",
    "ValidationError",
]


class AppError(Exception):
    """Base class for every expected failure in this application.

    "Expected" is the operative word. An ``AppError`` is a condition the
    design anticipated — a missing record, a forbidden transition — and is
    logged at ``warning``. Anything else is a bug, becomes a ``500``, and
    is logged at ``error`` with a stack trace.
    """

    code: str = "internal_error"
    status: int = HTTPStatus.INTERNAL_SERVER_ERROR
    message: str = "An unexpected error occurred."

    def __init__(
        self,
        message: str | None = None,
        *,
        details: dict[str, Any] | None = None,
        code: str | None = None,
    ) -> None:
        self.message = message or self.message
        self.details: dict[str, Any] = details or {}
        if code:
            self.code = code
        super().__init__(self.message)

    def to_payload(self, request_id: str | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.details:
            body["details"] = self.details
        if request_id:
            body["request_id"] = request_id
        return {"error": body}


# ── Client errors ─────────────────────────────────────────────────────


class ValidationError(AppError):
    """Input was syntactically valid but semantically wrong.

    Distinct from Pydantic's 422: that one guards the schema, this one
    guards the business rule (a window end before its start, a batch over
    the configured ceiling).
    """

    code = "validation_error"
    status = HTTPStatus.UNPROCESSABLE_ENTITY
    message = "The request payload is not valid."


class AuthenticationError(AppError):
    """No valid credential was presented.

    The message stays deliberately vague. Telling a caller whether the
    email or the password was wrong hands them a user-enumeration oracle.
    """

    code = "authentication_failed"
    status = HTTPStatus.UNAUTHORIZED
    message = "Invalid credentials."


class AuthorizationError(AppError):
    """Authenticated, but the role is insufficient for this action."""

    code = "authorization_failed"
    status = HTTPStatus.FORBIDDEN
    message = "Your role does not permit this action."


class NotFoundError(AppError):
    code = "not_found"
    status = HTTPStatus.NOT_FOUND
    message = "The requested resource does not exist."

    def __init__(self, resource: str, identifier: str | None = None) -> None:
        label = f"{resource} '{identifier}'" if identifier else resource
        super().__init__(f"{label} was not found.", details={"resource": resource})


class ConflictError(AppError):
    code = "conflict"
    status = HTTPStatus.CONFLICT
    message = "The resource is in a conflicting state."


class InvalidStateTransitionError(ConflictError):
    """An alert was moved along a path ``ALERT_FLOW`` does not allow.

    Encoding the lifecycle as data and refusing anything outside it is why
    a case cannot jump straight from ``open`` to ``filed`` and bypass
    review — a control, not a convenience.
    """

    code = "invalid_state_transition"

    def __init__(self, current: str, requested: str, allowed: list[str]) -> None:
        super().__init__(
            f"Cannot move from '{current}' to '{requested}'.",
            details={"current": current, "requested": requested, "allowed": allowed},
        )


class MakerCheckerError(AuthorizationError):
    """Separation of duties was breached.

    Whoever drafts a filing may not approve it. Enforced here for a clear
    message, and again by a ``CHECK`` constraint in PostgreSQL so it holds
    even against a direct SQL write.
    """

    code = "maker_checker_violation"
    message = "A filing cannot be approved by the user who drafted it."


class IdempotencyConflictError(ConflictError):
    """An ``Idempotency-Key`` was replayed with a different payload.

    Returning the first response would be wrong — the caller asked for
    something else. Retrying the same payload is safe and returns the
    stored result.
    """

    code = "idempotency_key_reused"
    message = "This Idempotency-Key was already used with a different payload."


class RateLimitExceededError(AppError):
    code = "rate_limit_exceeded"
    status = HTTPStatus.TOO_MANY_REQUESTS
    message = "Too many requests. Please retry shortly."

    def __init__(self, retry_after_seconds: int) -> None:
        self.retry_after_seconds = retry_after_seconds
        super().__init__(details={"retry_after_seconds": retry_after_seconds})


# ── Server / dependency errors ────────────────────────────────────────


class ConfigurationError(AppError):
    """A setting is missing or contradictory.

    Raised at startup, and on the one path where a setting is only needed
    once a request asks for it: reading or writing an encrypted
    notification-channel secret needs ``NOTIFICATIONS_SECRET_KEY``, and a
    deployment that never configures a channel never needs the key at all.
    Refusing that request with a configuration error — rather than a
    validation error about the channel — points the reader at the
    environment, which is where the fix is.
    """

    code = "configuration_error"
    status = HTTPStatus.INTERNAL_SERVER_ERROR
    message = "The service is misconfigured."


class ExternalServiceError(AppError):
    code = "external_service_error"
    status = HTTPStatus.BAD_GATEWAY
    message = "An upstream dependency failed."


class LLMUnavailableError(ExternalServiceError):
    """The model could not be reached or did not answer usably.

    Never fatal to a screening run. The pipeline falls back to a template
    narrative built from the rule evidence, because the decision was
    already made deterministically — the model was only drafting prose.
    """

    code = "llm_unavailable"
    status = HTTPStatus.SERVICE_UNAVAILABLE
    message = "The narrative model is unavailable; rule output is unaffected."


class GuardrailViolationError(AppError):
    """A generated narrative cited a figure absent from the evidence.

    The strongest anti-hallucination control in the system: a draft that
    invents an amount is rejected outright rather than shown to an analyst
    who might transmit it to the regulator.
    """

    code = "narrative_guardrail_violation"
    status = HTTPStatus.UNPROCESSABLE_ENTITY
    message = "The drafted narrative cited figures not present in the evidence."


# ══════════════════════════════════════════════════════════════════════
#  HTTP handlers
#
#  Services raise the domain exceptions above; they never raise
#  ``HTTPException``. These handlers are the single place that turns one
#  into a response, which is what keeps the rule engine and the case
#  workflow importable from a script, a worker or a test with no FastAPI
#  in the dependency graph.
# ══════════════════════════════════════════════════════════════════════


log = get_logger(__name__)

log = get_logger(__name__)


def register_exception_handlers(app: FastAPI) -> None:
    """Install every handler. Called once by the app factory."""

    @app.exception_handler(AppError)
    async def handle_app_error(_: Request, exc: AppError) -> JSONResponse:
        """Expected failures: logged at warning, no stack trace.

        An ``AppError`` is a condition the design anticipated. Logging it
        with a traceback would bury the genuine 500s in noise.
        """
        log.warning("request rejected", code=exc.code, message=exc.message, details=exc.details)
        headers: dict[str, str] = {}
        if isinstance(exc, RateLimitExceededError):
            headers[RETRY_AFTER_HEADER] = str(exc.retry_after_seconds)
        return JSONResponse(
            status_code=exc.status,
            content=exc.to_payload(request_id_ctx.get()),
            headers=headers,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        """Schema validation, reshaped into the standard envelope.

        Field paths are flattened to dotted strings so the frontend can map
        an error straight onto a form field without walking FastAPI's
        nested ``loc`` arrays.
        """
        fields = [
            {
                # Drop the leading "body"/"query" segment: the client knows
                # where it put the value.
                "field": ".".join(str(part) for part in error["loc"][1:]) or "payload",
                "message": error["msg"],
                "type": error["type"],
            }
            for error in exc.errors()
        ]
        log.info("payload validation failed", field_count=len(fields))
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={
                "error": {
                    "code": "schema_validation_error",
                    "message": "The request payload failed validation.",
                    "details": {"fields": fields},
                    "request_id": request_id_ctx.get(),
                }
            },
        )

    @app.exception_handler(IntegrityError)
    async def handle_integrity_error(_: Request, exc: IntegrityError) -> JSONResponse:
        """A database constraint rejected the write.

        Reaching here means a control held at the last line of defence —
        typically the maker-checker constraint, or a unique index under a
        race the service layer did not serialise. Logged as an error
        because the service should normally have caught it first, and
        returned as 409 because the state, not the syntax, is the problem.

        The driver message is never echoed: it contains table and column
        names, and on some drivers the offending values.
        """
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        log.error("database constraint violated", constraint=constraint)
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={
                "error": {
                    "code": "constraint_violation",
                    "message": _constraint_message(constraint),
                    "details": {"constraint": constraint} if constraint else {},
                    "request_id": request_id_ctx.get(),
                }
            },
        )

    @app.exception_handler(SQLAlchemyError)
    async def handle_database_error(_: Request, exc: SQLAlchemyError) -> JSONResponse:
        log.exception("database error", error_type=type(exc).__name__)
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "error": {
                    "code": "database_unavailable",
                    "message": "The service is temporarily unable to reach its database.",
                    "request_id": request_id_ctx.get(),
                }
            },
        )

    @app.exception_handler(Exception)
    async def handle_unexpected(_: Request, exc: Exception) -> JSONResponse:
        """Anything unanticipated: a bug.

        Full stack trace to the log, nothing but a request id to the
        client. An exception message can disclose a file path, a query or
        a configuration value, and in a financial service that is an
        information-disclosure finding, not a debugging aid.
        """
        log.exception("unhandled exception", error_type=type(exc).__name__)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error": {
                    "code": "internal_error",
                    "message": (
                        "An unexpected error occurred. Quote the request id when reporting it."
                    ),
                    "request_id": request_id_ctx.get(),
                }
            },
        )


def _constraint_message(constraint: str | None) -> str:
    """Translate a constraint name into something a user can act on.

    The named constraints are the business controls, so a violation
    deserves a real explanation rather than a generic conflict.
    """
    messages = {
        "ck_filings_maker_checker_distinct_actors": (
            "A filing cannot be approved by the user who drafted it."
        ),
        "uq_filings_alert_type_live": ("A filing of this type already exists for this alert."),
        "ck_filings_submission_requires_approval": (
            "A filing must be approved before it can be submitted."
        ),
        "ck_filings_rejection_requires_reason": "A rejection must include a reason.",
        "uq_alerts_account_evidence": (
            "An alert already exists for this account with identical evidence."
        ),
        "uq_users_email_lower": "An account with that email already exists.",
        "ck_alert_dispositions_rationale_substantive": (
            "The disposition rationale must be at least 10 characters."
        ),
        "ck_transactions_amount_positive": (
            "Transaction amounts must be positive; direction is carried by txn_type."
        ),
    }
    return messages.get(
        constraint or "", "The request conflicts with the current state of the resource."
    )
