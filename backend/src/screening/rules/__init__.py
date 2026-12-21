"""Deterministic AML rule engine. **No LLM reaches this package.**

Importing this module registers every rule. The imports are explicit and
marked ``noqa: F401`` because they exist for their side effect — a rule
that silently failed to load would be a detection gap, and an import you
can read beats a directory scan you have to trust.

To add a rule: create ``rNNN_<name>.py``, decorate the class with
``@register_rule``, and add one line below. The engine, the ``GET /rules``
catalogue, the OpenAPI schema and the frontend reference screen all pick
it up with no further changes.
"""

# ── Rule registration (import order is irrelevant; the registry sorts) ──
from src.screening.rules import (
    r001_ctr_threshold,  # noqa: F401
    r002_structuring,  # noqa: F401
    r003_high_risk_jurisdiction,  # noqa: F401
    r004_rapid_movement,  # noqa: F401
    r005_velocity_spike,  # noqa: F401
    r006_round_amounts,  # noqa: F401
    r007_income_mismatch,  # noqa: F401
    r008_pep_exposure,  # noqa: F401
    r009_watchlist_match,  # noqa: F401
    r010_funnel_account,  # noqa: F401
    r011_circular_funds,  # noqa: F401
)
from src.screening.rules.base import Rule, RuleContext
from src.screening.rules.engine import RuleEngine
from src.screening.rules.registry import (
    all_rules,
    get_rule,
    register_rule,
    rule_catalogue,
    rule_ids,
)

__all__ = [
    "Rule",
    "RuleContext",
    "RuleEngine",
    "all_rules",
    "get_rule",
    "register_rule",
    "rule_catalogue",
    "rule_ids",
]
