"""Counterparty-network detection: the graph one screening run can see.

Exports the frozen snapshot the rules read. Everything that touches a
database for this feature lives in the screening service, which builds the
snapshot once per run and hands it to the engine — the same arrangement the
watchlist surface uses, and for the same reason: a rule must not be able to
reach a session, a query or a clock.
"""

from src.network.graph import Edge, NetworkSnapshot

__all__ = ["Edge", "NetworkSnapshot"]
