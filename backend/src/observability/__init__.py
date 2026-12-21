"""Metrics: what the process is doing and what the system currently holds.

Consumers import the `record_*` functions from here, never a metric
object. That keeps the instrument definitions in one module and means a
caller cannot accidentally create a second series for the same event
under a slightly different name.
"""

from src.observability.metrics import (
    record_alert,
    record_case_document,
    record_case_note,
    record_filing_export,
    record_filing_transition,
    record_guardrail,
    record_http_request,
    record_login_failure,
    record_narrative,
    record_screening_run,
    set_build_info,
)
from src.observability.service import MetricsService

__all__ = [
    "MetricsService",
    "record_alert",
    "record_case_document",
    "record_case_note",
    "record_filing_export",
    "record_filing_transition",
    "record_guardrail",
    "record_http_request",
    "record_login_failure",
    "record_narrative",
    "record_screening_run",
    "set_build_info",
]
