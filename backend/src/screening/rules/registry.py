"""The rule registry — one list of rules, consumed by everything.

Before this existed, the rule set was written out three times: once as
engine calls, once as a hand-maintained ``GET /rules`` catalogue, and once
in the README table. Three copies of the same truth, and the catalogue was
the one that drifted — it kept quoting a threshold the engine had stopped
using.

Now a rule registers itself on import and the engine, the API catalogue,
the OpenAPI schema and the frontend reference all read from here. Adding a
rule means adding one file.

Registration is by explicit import in ``rules/__init__.py``, not directory
scanning. A rule that silently fails to load is a detection gap, and an
import you can read is worth more than the convenience of magic.
"""

from __future__ import annotations

from typing import TypeVar

from src.config import Settings
from src.screening.rules.base import Rule, RuleBinding
from src.screening.schemas import RuleDescriptor

__all__ = [
    "all_rules",
    "bind",
    "get_rule",
    "get_template",
    "register_rule",
    "rule_catalogue",
    "rule_ids",
    "templates",
]

#: Rule id → singleton instance. Rules are stateless, so one instance is
#: enough and the engine allocates nothing per account.
_REGISTRY: dict[str, Rule] = {}

RuleT = TypeVar("RuleT", bound=type[Rule])


def register_rule(cls: RuleT) -> RuleT:
    """Class decorator that adds a rule to the registry.

    :raises ValueError: on a duplicate rule id. Two rules sharing an id
        would make an alert's audit trail ambiguous — the error is far
        cheaper than the investigation.
    """
    rule_id = cls.rule_id
    if rule_id in _REGISTRY:
        existing = type(_REGISTRY[rule_id]).__name__
        raise ValueError(f"Duplicate rule id '{rule_id}': {cls.__name__} collides with {existing}")
    _REGISTRY[rule_id] = cls()
    return cls


def all_rules() -> tuple[Rule, ...]:
    """Every registered rule, ordered by id.

    Deterministic ordering matters: rule hits are appended in this order,
    and ``evidence_hash`` is computed over the result. A set-ordered
    iteration would make the hash vary between processes and destroy the
    reproducibility guarantee.
    """
    return tuple(_REGISTRY[rule_id] for rule_id in sorted(_REGISTRY))


def rule_ids() -> tuple[str, ...]:
    return tuple(sorted(_REGISTRY))


def get_rule(rule_id: str) -> Rule | None:
    return _REGISTRY.get(rule_id.upper())


def templates() -> tuple[type[Rule], ...]:
    """Every rule template, as a class, ordered by template id.

    The classes rather than the registered instances: a template is
    instantiated once per stored definition, so the admin screen offers
    classes and the engine binds them.
    """
    return tuple(sorted((type(rule) for rule in _REGISTRY.values()), key=lambda c: c.template_id))


def get_template(template_id: str) -> type[Rule] | None:
    """Look a template up by its stable id.

    Returns ``None`` rather than raising: a stored definition naming a
    template that no longer exists is a resolution failure the caller
    should report with the rule id attached, not a bare ``KeyError``.
    """
    return next((cls for cls in templates() if cls.template_id == template_id), None)


def bind(binding: RuleBinding) -> Rule:
    """Instantiate the template a stored definition names.

    :raises ValueError: when the template is unknown. Screening with a
        rule the engine cannot evaluate must stop loudly — silently
        skipping it is a detection gap that looks like a clean run.
    """
    template = get_template(binding.template_id) if binding.template_id else None
    if template is None:
        raise ValueError(
            f"Rule {binding.rule_id} names template '{binding.template_id}', "
            "which this build does not provide."
        )
    return template(binding)


def rule_catalogue(settings: Settings) -> list[RuleDescriptor]:
    """The self-describing catalogue behind ``GET /rules``.

    Generated from the live rule objects and the live settings, so what is
    documented is by construction what is enforced.
    """
    return [rule.describe(settings) for rule in all_rules()]
