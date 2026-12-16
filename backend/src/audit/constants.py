"""The audit action vocabulary.

Every action written to the append-only, hash-chained audit log."""

from __future__ import annotations

from enum import StrEnum, unique


@unique
class AuditAction(StrEnum):
    """Every action written to the append-only, hash-chained audit log."""

    LOGIN_SUCCEEDED = "login_succeeded"
    LOGIN_FAILED = "login_failed"
    LOGOUT = "logout"
    TOKEN_REFRESHED = "token_refreshed"
    USER_CREATED = "user_created"
    USER_UPDATED = "user_updated"
    USER_DEACTIVATED = "user_deactivated"
    TRANSACTIONS_INGESTED = "transactions_ingested"
    SCREENING_RUN = "screening_run"
    ALERT_RAISED = "alert_raised"
    ALERT_STATUS_CHANGED = "alert_status_changed"
    ALERT_ASSIGNED = "alert_assigned"
    DISPOSITION_RECORDED = "disposition_recorded"
    NARRATIVE_GENERATED = "narrative_generated"
    NARRATIVE_REGENERATED = "narrative_regenerated"
    FILING_DRAFTED = "filing_drafted"
    FILING_APPROVED = "filing_approved"
    FILING_REJECTED = "filing_rejected"
    FILING_SUBMITTED = "filing_submitted"
    THRESHOLD_CHANGED = "threshold_changed"
    DATA_EXPORTED = "data_exported"
