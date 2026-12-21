"""Failures specific to drafting, templating and exporting a filing.

Three types rather than one, because each one obliges the caller to do
something different:

``FilingRenderError``
    The template and the data disagree — a field the template marked
    required that this filing cannot supply, or a source the catalogue no
    longer has. **No document was produced**, and the message names the
    field. The fix is in the template or the KYC record.
``TemplateValidationError``
    The template itself is not renderable. Carries *every* problem found,
    in ``details``, so an author fixes them in one pass.
``FilingLifecycleError``
    The act is not available from the filing's current state — approving
    something nobody submitted, submitting something unapproved, drafting
    a second live filing of a type that already has one. A conflict, not
    a validation failure: the request is well-formed and the state
    refuses it.

All three subclass the application's own errors, so the API renders them
through the same ``ErrorResponse`` shape as every other domain instead of
each router inventing a status code.
"""

from __future__ import annotations

from src.exceptions import ConflictError, ValidationError

__all__ = ["FilingLifecycleError", "FilingRenderError", "TemplateValidationError"]


class FilingRenderError(ValidationError):
    """A filing could not be rendered from this template."""

    code = "filing_render_failed"


class TemplateValidationError(ValidationError):
    """A template version is not renderable, with every reason it is not."""

    code = "filing_template_invalid"

    def __init__(self, problems: tuple[str, ...]) -> None:
        self.problems = problems
        summary = (
            f"{len(problems)} problem(s) in this template: {problems[0]}"
            if problems
            else "The template is not valid."
        )
        super().__init__(summary, details={"problems": list(problems)})


class FilingLifecycleError(ConflictError):
    """The filing is not in a state where this act is available."""

    code = "filing_state_invalid"
