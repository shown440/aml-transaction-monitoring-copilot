"""The rules around a regulator's response, without a database.

The endpoints and the locking are exercised in
``tests/integration/test_acknowledgement_api.py``. What is worth testing
in isolation is the arithmetic and the refusals, because each of them
encodes a decision that would otherwise be invisible:

* the deadline is computed from the SLA **in force at submission**, so a
  later change to the setting cannot make last month's filings late;
* ``awaiting`` is a state a submission starts in, never a response;
* an acknowledgement or a rejection carries the regulator's reference,
  a query carries the question;
* their date governs — it may not be in the future, and it may not
  predate the transmission it answers;
* a rejection closes the thread, because a refused report is re-filed
  rather than appended to.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.alerts.constants import AcknowledgementState, FilingStatus
from src.alerts.filing_models import Filing
from src.config import Settings
from src.exceptions import ValidationError
from src.filing.acknowledgement import (
    MIN_NOTE_LENGTH,
    AcknowledgementService,
    ack_due_at,
)
from src.filing.exceptions import FilingLifecycleError

SUBMITTED_AT = datetime(2026, 3, 1, 9, 30, tzinfo=UTC)


def _settings(days: int = 5) -> Settings:
    return Settings(_env_file=None, filing_ack_sla_days=days)  # type: ignore[call-arg]


def _filing(
    *,
    status: FilingStatus = FilingStatus.SUBMITTED,
    ack_state: AcknowledgementState | None = AcknowledgementState.AWAITING,
    submitted_at: datetime | None = SUBMITTED_AT,
) -> Filing:
    """A filing with only the columns these checks read.

    Built directly rather than through the service: every attribute below
    is one the checks actually look at, and a fixture that also populated
    the narrative and the evidence hash would hide which ones those are.
    """
    filing = Filing()
    filing.id = "FIL-TEST"
    filing.filing_ref = "STR-2026-000001"
    filing.status = status
    filing.ack_state = ack_state
    filing.submitted_at = submitted_at
    filing.ack_due_at = None if submitted_at is None else submitted_at + timedelta(days=5)
    return filing


class TestDeadline:
    def test_measured_in_days_from_the_submission(self) -> None:
        assert ack_due_at(SUBMITTED_AT, _settings(5)) == SUBMITTED_AT + timedelta(days=5)

    def test_carries_the_submission_time_of_day(self) -> None:
        """Not rounded to midnight.

        A filing sent at 09:30 on the 1st is due at 09:30 on the 6th, not
        at 00:00 — rounding either way would silently give or take most of
        a working day on every filing.
        """
        assert ack_due_at(SUBMITTED_AT, _settings(5)).time() == SUBMITTED_AT.time()

    def test_a_longer_window_moves_only_new_filings(self) -> None:
        """The point of storing the deadline rather than deriving it.

        Both calls use the same submission; only the setting differs. The
        value is computed once at submission and stored, so a filing
        submitted under the five-day window keeps the five-day deadline
        after somebody changes the setting to ten.
        """
        assert ack_due_at(SUBMITTED_AT, _settings(10)) - ack_due_at(
            SUBMITTED_AT, _settings(5)
        ) == timedelta(days=5)

    @pytest.mark.parametrize("days", [0, 91, -1])
    def test_the_window_itself_is_bounded(self, days: int) -> None:
        """A zero-day or decade-long SLA is a misconfiguration, not a policy."""
        with pytest.raises(ValueError):
            _settings(days)


class TestOutstandingState:
    @pytest.mark.parametrize(
        ("state", "expected"),
        [
            (AcknowledgementState.AWAITING, True),
            (AcknowledgementState.QUERIED, True),
            (AcknowledgementState.ACKNOWLEDGED, False),
            (AcknowledgementState.REJECTED, False),
        ],
    )
    def test_only_awaiting_and_queried_are_open(
        self, state: AcknowledgementState, expected: bool
    ) -> None:
        """A rejection is closed on *this* filing and open as an obligation.

        It is deliberately not "outstanding": the obligation moves to a
        replacement filing, and leaving the refused one on the chase list
        forever would mean the list could never be worked to zero.
        """
        assert state.is_outstanding is expected

    def test_every_state_has_wording_of_its_own(self) -> None:
        labels = {state.label for state in AcknowledgementState}
        assert len(labels) == len(AcknowledgementState)

    def test_a_filing_never_submitted_is_not_outstanding(self) -> None:
        assert _filing(status=FilingStatus.APPROVED, ack_state=None).is_outstanding is False

    def test_a_submitted_filing_awaiting_a_reply_is(self) -> None:
        assert _filing().is_outstanding is True


class TestLifecycleChecks:
    @pytest.mark.parametrize(
        "status",
        [FilingStatus.DRAFT, FilingStatus.PENDING_APPROVAL, FilingStatus.APPROVED],
    )
    def test_nothing_can_answer_a_filing_that_was_never_sent(self, status: FilingStatus) -> None:
        with pytest.raises(FilingLifecycleError, match="never sent"):
            AcknowledgementService._check_submitted(_filing(status=status))

    def test_a_submitted_filing_passes(self) -> None:
        AcknowledgementService._check_submitted(_filing())

    def test_a_rejected_filing_takes_nothing_further(self) -> None:
        with pytest.raises(FilingLifecycleError, match="Re-file"):
            AcknowledgementService._check_not_closed(
                _filing(ack_state=AcknowledgementState.REJECTED)
            )

    @pytest.mark.parametrize(
        "state",
        [
            AcknowledgementState.AWAITING,
            AcknowledgementState.QUERIED,
            AcknowledgementState.ACKNOWLEDGED,
        ],
    )
    def test_everything_else_can_be_followed_by_more_correspondence(
        self, state: AcknowledgementState
    ) -> None:
        """Including an acknowledgement.

        A regulator that accepts a report and then queries it a week later
        is ordinary, and refusing the second letter would leave the
        console contradicting the file on the desk.
        """
        AcknowledgementService._check_not_closed(_filing(ack_state=state))


class TestPayloadChecks:
    @pytest.mark.parametrize(
        "state", [AcknowledgementState.ACKNOWLEDGED, AcknowledgementState.REJECTED]
    )
    def test_an_outcome_needs_the_regulators_reference(self, state: AcknowledgementState) -> None:
        with pytest.raises(ValidationError, match="reference"):
            AcknowledgementService._check_payload(state, "", "their letter")

    @pytest.mark.parametrize(
        "state", [AcknowledgementState.ACKNOWLEDGED, AcknowledgementState.REJECTED]
    )
    def test_an_outcome_needs_no_note(self, state: AcknowledgementState) -> None:
        AcknowledgementService._check_payload(state, "BFIU/2026/1", "")

    def test_a_query_needs_the_question_rather_than_a_reference(self) -> None:
        """A query often arrives as a phone call with no reference at all.

        What it always has is a question, and the question is the only
        record of what was asked — so the floor is on the note.
        """
        AcknowledgementService._check_payload(
            AcknowledgementState.QUERIED, "", "Asked for the account opening file."
        )

    def test_a_query_with_no_detail_is_refused(self) -> None:
        with pytest.raises(ValidationError, match=str(MIN_NOTE_LENGTH)):
            AcknowledgementService._check_payload(AcknowledgementState.QUERIED, "REF-1", "called")

    def test_awaiting_is_not_something_a_regulator_sends(self) -> None:
        with pytest.raises(ValidationError, match="not a response"):
            AcknowledgementService._check_payload(
                AcknowledgementState.AWAITING, "REF-1", "still nothing"
            )


class TestReceivedAt:
    def test_their_date_may_precede_todays_date(self) -> None:
        """The whole reason the field is typed in rather than defaulted."""
        AcknowledgementService._check_received_at(_filing(), SUBMITTED_AT + timedelta(days=2))

    def test_a_future_date_is_refused(self) -> None:
        with pytest.raises(ValidationError, match="future"):
            AcknowledgementService._check_received_at(
                _filing(), datetime.now(tz=UTC) + timedelta(days=1)
            )

    def test_a_response_cannot_predate_the_filing_it_answers(self) -> None:
        with pytest.raises(ValidationError, match="predate"):
            AcknowledgementService._check_received_at(
                _filing(), SUBMITTED_AT - timedelta(minutes=1)
            )

    def test_the_submission_instant_itself_is_allowed(self) -> None:
        """An over-strict boundary would refuse a same-moment confirmation
        from an intake system that answers immediately."""
        AcknowledgementService._check_received_at(_filing(), SUBMITTED_AT)


class TestWaiting:
    @pytest.mark.parametrize(
        ("elapsed", "expected"),
        [(timedelta(hours=1), 0), (timedelta(days=1, hours=3), 1), (timedelta(days=12), 12)],
    )
    def test_waiting_is_whole_days(self, elapsed: timedelta, expected: int) -> None:
        """Days, not seconds: the SLA is expressed in days, and a figure in
        seconds invites false precision about a deadline nobody measures to
        the minute."""
        now = SUBMITTED_AT + elapsed
        assert AcknowledgementService._days_waiting(_filing(), now) == expected

    def test_overdue_is_measured_against_the_stored_deadline(self) -> None:
        service = AcknowledgementService.__new__(AcknowledgementService)
        filing = _filing()
        just_before = service._outstanding(filing, SUBMITTED_AT + timedelta(days=5, seconds=-1))
        just_after = service._outstanding(filing, SUBMITTED_AT + timedelta(days=5, seconds=1))
        assert (just_before.overdue, just_after.overdue) == (False, True)

    def test_a_filing_with_no_deadline_is_never_late(self) -> None:
        """Rows submitted before this feature existed carry no deadline.

        The migration backfills a state for them but cannot invent a
        deadline that was never agreed, so they appear on the list as
        waiting and never as overdue.
        """
        service = AcknowledgementService.__new__(AcknowledgementService)
        filing = _filing()
        filing.ack_due_at = None
        assert service._outstanding(filing, SUBMITTED_AT + timedelta(days=400)).overdue is False
