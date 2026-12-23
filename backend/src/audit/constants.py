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
    # Rule administration. Each act is its own action rather than one
    # "rule changed": the question an examiner asks is not whether a rule
    # moved but whether somebody switched detection off, and a single
    # action label would bury that among retunings.
    RULE_CREATED = "rule_created"
    RULE_UPDATED = "rule_updated"
    RULE_ENABLED = "rule_enabled"
    RULE_DISABLED = "rule_disabled"
    RULE_CHANGE_REQUESTED = "rule_change_requested"
    RULE_CHANGE_APPROVED = "rule_change_approved"
    RULE_CHANGE_REJECTED = "rule_change_rejected"
    #: Threshold tuning. Generating a recommendation changes no rule, and
    #: it is still audited: "the system suggested this and nobody acted on
    #: it for five months" is a finding, and it is only answerable if the
    #: suggestion itself left a trace.
    TUNING_RECOMMENDED = "tuning_recommended"
    TUNING_RECOMMENDATION_APPLIED = "tuning_recommendation_applied"
    TUNING_RECOMMENDATION_DISMISSED = "tuning_recommendation_dismissed"
    # Watchlists. Separated from the rule actions for the same reason the
    # rule actions are separated from each other: "a list changed" is not
    # the question. An examiner asks who put a version of a sanctions
    # list into force, who discounted a match against a named customer,
    # and when screening against a list stopped.
    WATCHLIST_CREATED = "watchlist_created"
    WATCHLIST_UPDATED = "watchlist_updated"
    WATCHLIST_ENABLED = "watchlist_enabled"
    WATCHLIST_DISABLED = "watchlist_disabled"
    WATCHLIST_VERSION_UPLOADED = "watchlist_version_uploaded"
    WATCHLIST_VERSION_ACTIVATED = "watchlist_version_activated"
    WATCHLIST_VERSION_REJECTED = "watchlist_version_rejected"
    WATCHLIST_EXEMPTION_REQUESTED = "watchlist_exemption_requested"
    WATCHLIST_EXEMPTION_APPROVED = "watchlist_exemption_approved"
    WATCHLIST_EXEMPTION_REVOKED = "watchlist_exemption_revoked"
    # Filing export. Authoring a template and putting it into force are
    # separate labels because they are separate people: "who approved the
    # template this report was built from" is a question an examiner asks
    # directly, and it should not have to be inferred from a generic
    # "template changed".
    FILING_TEMPLATE_CREATED = "filing_template_created"
    FILING_TEMPLATE_ENABLED = "filing_template_enabled"
    FILING_TEMPLATE_DISABLED = "filing_template_disabled"
    FILING_TEMPLATE_VERSION_AUTHORED = "filing_template_version_authored"
    FILING_TEMPLATE_VERSION_ACTIVATED = "filing_template_version_activated"
    FILING_TEMPLATE_VERSION_REJECTED = "filing_template_version_rejected"
    FILING_EXPORTED = "filing_exported"
    FILING_EXPORT_DOWNLOADED = "filing_export_downloaded"
    # Notification delivery. Configuring where a compliance signal is sent
    # is a control, not a preference: the destination of a critical alert
    # is as auditable as the alert. Enabling and disabling are separate
    # labels from editing because they are the two that change whether
    # anybody is told at all.
    NOTIFICATION_CHANNEL_CREATED = "notification_channel_created"
    NOTIFICATION_CHANNEL_UPDATED = "notification_channel_updated"
    NOTIFICATION_CHANNEL_ENABLED = "notification_channel_enabled"
    NOTIFICATION_CHANNEL_DISABLED = "notification_channel_disabled"
    NOTIFICATION_CHANNEL_TESTED = "notification_channel_tested"
    NOTIFICATION_DELIVERY_RETRIED = "notification_delivery_retried"
    # Case file. The download label is the one that earns its place: the
    # bytes of a customer's bank statement leaving the system is a read
    # worth recording, and a read is exactly what a conventional audit
    # trail does not capture. Retraction and withdrawal are reversals of
    # a record and are labelled separately from the act of adding one.
    CASE_NOTE_ADDED = "case_note_added"
    CASE_NOTE_RETRACTED = "case_note_retracted"
    CASE_ATTACHMENT_ADDED = "case_attachment_added"
    CASE_ATTACHMENT_DOWNLOADED = "case_attachment_downloaded"
    CASE_ATTACHMENT_WITHDRAWN = "case_attachment_withdrawn"
    # Regulator correspondence. One label, with the state in the
    # payload: "what did the regulator say about this filing" is a
    # question about a thread, and four labels would make it four
    # queries.
    FILING_ACKNOWLEDGEMENT_RECORDED = "filing_acknowledgement_recorded"
    DATA_EXPORTED = "data_exported"
    # The audit trail auditing itself. Signing a checkpoint is an event in
    # the chain it pins — which is deliberate: the next checkpoint covers
    # the record that the previous one was made, so a checkpoint that was
    # silently skipped leaves a hole the chain itself describes.
    AUDIT_CHECKPOINT_SIGNED = "audit_checkpoint_signed"
