"""Transaction boundaries of the request-scoped session.

The case that matters here is cancellation. ``asyncio.CancelledError``
derives from ``BaseException``, not ``Exception``, so a handler that
catches ``Exception`` lets a cancelled request fall through *both* the
commit and the rollback path. The transaction then stays open on the
server, holding every lock it took, until the backend ends.

That is not hypothetical: one such backend, left behind by a request that
was interrupted while a rule migration was being developed, blocked
``alembic downgrade`` indefinitely — the DDL sat waiting for an
``ACCESS EXCLUSIVE`` lock behind a transaction nobody was using any more.
The tests below pin both halves of the fix.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from src.config import Settings
from src.database import build_engine, connect_args_for, session_scope


class FakeSession:
    """Records which transaction boundary the scope reached.

    A stand-in rather than a real session: the question is purely which
    branch runs, and answering it against PostgreSQL would need a database
    in a suite that deliberately has none.
    """

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def commit(self) -> None:
        self.calls.append("commit")

    async def rollback(self) -> None:
        self.calls.append("rollback")

    async def close(self) -> None:
        self.calls.append("close")


def factory_for(session: FakeSession) -> Any:
    return lambda: session


class TestSessionScope:
    async def test_success_commits_then_closes(self):
        """Driven step by step rather than with ``async for``.

        A single-yield async generator cannot express "the body finished
        normally" through ``async for``: breaking out of the loop closes
        the generator and takes the cancellation path instead.
        """
        session = FakeSession()
        agen = session_scope(factory_for(session))
        await agen.__anext__()
        with pytest.raises(StopAsyncIteration):
            await agen.__anext__()
        assert session.calls == ["commit", "close"]

    async def test_domain_error_rolls_back(self):
        session = FakeSession()
        agen = session_scope(factory_for(session))
        await agen.__anext__()
        with pytest.raises(ValueError):
            await agen.athrow(ValueError("rejected transition"))
        assert session.calls == ["rollback", "close"]

    async def test_cancellation_rolls_back_rather_than_leaking(self):
        """The defect this module exists for.

        Before the fix the recorded calls were ``["close"]`` alone: no
        commit, no rollback, and a transaction left open on the server.
        """
        session = FakeSession()
        agen = session_scope(factory_for(session))
        await agen.__anext__()
        with pytest.raises(asyncio.CancelledError):
            await agen.athrow(asyncio.CancelledError())
        assert session.calls == ["rollback", "close"]

    async def test_keyboard_interrupt_also_rolls_back(self):
        """Any ``BaseException``, not only cancellation.

        A worker stopped with SIGINT mid-job has exactly the same problem,
        and the arq worker shares this scope with the API.
        """
        session = FakeSession()
        agen = session_scope(factory_for(session))
        await agen.__anext__()
        with pytest.raises(KeyboardInterrupt):
            await agen.athrow(KeyboardInterrupt())
        assert session.calls == ["rollback", "close"]

    async def test_a_failing_rollback_still_closes_the_session(self):
        """A connection already dead must not turn into a second error.

        If the rollback raises — the socket is gone, say — the original
        cancellation is what the caller needs to see, not a secondary
        failure from the cleanup.
        """

        class BrokenSession(FakeSession):
            async def rollback(self) -> None:
                self.calls.append("rollback-failed")
                raise RuntimeError("connection is already gone")

        session = BrokenSession()
        agen = session_scope(factory_for(session))
        await agen.__anext__()
        with pytest.raises(asyncio.CancelledError):
            await agen.athrow(asyncio.CancelledError())
        assert session.calls == ["rollback-failed", "close"]


class TestServerSideBackstop:
    """The limit that does not depend on any code being reached.

    Application-side rollback covers the paths the application controls. A
    process killed with SIGKILL controls nothing, so PostgreSQL is told to
    end an idle transaction itself.
    """

    def test_connection_carries_the_idle_transaction_timeout(self, settings: Settings):
        args = connect_args_for(settings)
        assert args["server_settings"]["idle_in_transaction_session_timeout"] == str(
            settings.db_idle_in_transaction_timeout_ms
        )

    def test_the_worker_gets_the_same_guard_rails(self, settings: Settings):
        """The worker shares the scope, so it shares the leak.

        It is also the process more likely to be stopped mid-job.
        """
        args = connect_args_for(settings, for_worker=True)
        assert args["server_settings"]["idle_in_transaction_session_timeout"] == str(
            settings.db_idle_in_transaction_timeout_ms
        )
        assert args["server_settings"]["application_name"] == "aml-copilot-worker"

    def test_the_engine_builds_with_these_arguments(self, settings: Settings):
        """Guards against the helper drifting away from its only caller."""
        assert build_engine(settings) is not None

    def test_timeout_setting_has_a_sane_floor(self):
        """A timeout under a second would abort ordinary requests."""
        with pytest.raises(ValueError):
            Settings(
                _env_file=None,  # type: ignore[call-arg]
                app_env="test",
                jwt_secret_key="test-secret-key-at-least-32-characters-long",
                db_idle_in_transaction_timeout_ms=500,
            )
