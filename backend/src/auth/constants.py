"""Authentication and authorisation vocabulary.

Role names and their ranking. Separation of duties is expressed here
as data so the policy can be read without reading logic."""

from __future__ import annotations

from enum import StrEnum, unique


@unique
class UserRole(StrEnum):
    """Separation of duties, from least to most privileged.

    The split is not decorative: an AML function that lets the same person
    raise, clear and file an alert has no control at all. ``SUPERVISOR``
    approves what ``ANALYST`` drafts; ``COMPLIANCE_OFFICER`` is the only
    role that can transmit a filing to the regulator.
    """

    ANALYST = "analyst"
    SUPERVISOR = "supervisor"
    COMPLIANCE_OFFICER = "compliance_officer"
    ADMIN = "admin"

    @property
    def rank(self) -> int:
        return _ROLE_RANK[self]

    def at_least(self, floor: UserRole) -> bool:
        return self.rank >= floor.rank


_ROLE_RANK: dict[UserRole, int] = {
    UserRole.ANALYST: 0,
    UserRole.SUPERVISOR: 1,
    UserRole.COMPLIANCE_OFFICER: 2,
    UserRole.ADMIN: 3,
}
