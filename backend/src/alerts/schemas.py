"""Alert case-management schemas: narratives, dispositions, filings."""

from __future__ import annotations

from pydantic import Field, computed_field

from src.alerts.constants import (
    AlertStatus,
    DispositionOutcome,
    FilingStatus,
    FilingType,
    NarrativeStatus,
)
from src.common.schemas.base import Schema, UtcDatetime
from src.constants import Typology


class NarrativeOut(Schema):
    """Output of the LLM layer.

    Note what is absent: no ``is_suspicious``, no ``should_file``, no
    score. The model never makes those calls — the alert already did. It
    is handed a decision and asked to write it up.
    """

    alert_id: str
    typology: Typology
    typology_confidence: float = Field(ge=0.0, le=1.0)
    summary_en: str
    summary_bn: str = Field(description="Bengali summary for local case review")
    str_draft_en: str
    recommended_actions: list[str] = Field(default_factory=list, max_length=5)
    status: NarrativeStatus
    model_used: str
    evidence_hash: str = Field(
        description="Evidence this narrative describes; a change invalidates it"
    )
    generated_at: UtcDatetime
    generation_ms: float = Field(ge=0)
    guardrail_notes: list[str] = Field(
        default_factory=list,
        description="Figures the model cited that were absent from the evidence",
    )

    @computed_field  # type: ignore[prop-decorator]
    @property
    def is_model_generated(self) -> bool:
        """False for the deterministic template fallback.

        Surfaced in the UI so an analyst always knows whether they are
        reading model prose or a rule-built template.
        """
        return self.status is NarrativeStatus.GENERATED


class DispositionIn(Schema):
    """An analyst's conclusion on an alert.

    Recorded as structured data because it is the feedback signal for rule
    tuning: a rule with a high false-positive rate is visible in the
    dispositions long before anyone complains about queue volume.
    """

    outcome: DispositionOutcome
    rationale: str = Field(min_length=10, max_length=4000)
    next_status: AlertStatus


class AlertStatusChangeIn(Schema):
    next_status: AlertStatus
    note: str = Field(default="", max_length=2000)


class FilingOut(Schema):
    """A CTR or STR filing under maker-checker control."""

    filing_id: str
    filing_ref: str
    alert_id: str
    filing_type: FilingType
    status: FilingStatus
    narrative_text: str
    drafted_by: str
    drafted_at: UtcDatetime
    approved_by: str | None = None
    approved_at: UtcDatetime | None = None
    submitted_at: UtcDatetime | None = None
    rejection_reason: str | None = None
