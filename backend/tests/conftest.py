"""Shared fixtures.

The whole unit suite runs with **no database, no Redis and no LLM**. That
is not a shortcut — it is a property of keeping the rule engine pure. The
engine is a function of (transactions, profile, settings, ``as_of``), so
testing it needs nothing but those four things, and CI needs no services.

``as_of`` is a fixed constant rather than ``utc_now()``. A test that
screens against "now" is a test that can start failing at midnight, or on
a DST boundary, or when a 48-hour window happens to straddle a month end.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from src.config import Settings
from src.network.graph import NetworkSnapshot
from src.screening.baseline import BaselineSnapshot
from src.screening.constants import Channel, TxnType
from src.screening.rules import RuleEngine
from src.screening.schemas import CustomerIn, TransactionIn
from src.watchlist.matching import WatchlistSnapshot

#: Fixed screening reference time for every test.
AS_OF = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)

ACCOUNT = "ACC-000001"
CUSTOMER = "CUST000001"


#: Every parameter the ``velocity_spike`` template declares.
#:
#: A template's parameter document has to be complete — that is what stops
#: a rule version going live with a threshold nobody set — so a test that
#: cares about one figure still has to supply the rest. Stated once here
#: rather than in each suite, so adding a parameter to the template is one
#: edit rather than a hunt through the admin tests.
VELOCITY_DEFAULTS: dict[str, object] = {
    "velocity_max_txn_per_day": 15,
    "velocity_baseline_window_days": 90,
    "velocity_baseline_min_days": 14,
    "velocity_baseline_multiplier": 4.0,
    "velocity_score": 20,
}


@pytest.fixture(scope="session")
def settings() -> Settings:
    """Settings with the documented defaults, independent of any ``.env``.

    Constructed explicitly rather than through ``get_settings()``: a
    developer's local ``.env`` must not be able to change what the
    boundary tests assert. A test that passes on one machine and fails on
    another is worse than no test.
    """
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="test",
        jwt_secret_key="test-secret-key-at-least-32-characters-long",
        llm_enabled=False,
        ctr_threshold=Decimal("1000000.00"),
        structuring_window_hours=48,
        structuring_min_count=3,
        structuring_band_pct=0.20,
        high_risk_countries="IR,KP,MM,AF,SY",
        rapid_movement_min_credit=Decimal("500000.00"),
        rapid_movement_outflow_ratio=0.85,
        rapid_movement_window_hours=24,
        velocity_max_txn_per_day=15,
        # The behavioural half of R005. Stated here so a test asserting
        # the absolute boundary is not quietly screened against a
        # baseline learned from a developer's .env.
        velocity_baseline_enabled=True,
        velocity_baseline_window_days=90,
        velocity_baseline_min_days=14,
        velocity_baseline_multiplier=4.0,
        round_amount_min=Decimal("100000.00"),
        round_amount_multiple=Decimal("100000.00"),
        round_amount_min_count=4,
        income_mismatch_multiplier=10,
        pep_activity_floor=Decimal("1000000.00"),
        pep_window_hours=720,
        # Network detection. Stated here for the same reason as every
        # other threshold: the boundary tests must assert against the
        # documented defaults, not against whatever a developer's .env
        # happens to say.
        network_window_hours=72,
        network_min_fan_in=5,
        network_max_fan_out=2,
        network_min_flow=Decimal("500000.00"),
        network_outflow_ratio=0.80,
        network_cycle_max_hops=3,
        network_cycle_window_hours=168,
        network_cycle_min_amount=Decimal("100000.00"),
        network_cycle_tolerance=0.10,
    )


@pytest.fixture
def engine(settings: Settings) -> RuleEngine:
    return RuleEngine(settings)


@pytest.fixture
def txn():
    """Transaction factory.

    Every parameter has a default so a test varies only the one thing it
    is about — a boundary test for the CTR threshold should not be
    cluttered by channel and branch code.
    """

    def _make(
        amount: str | Decimal,
        txn_type: TxnType = TxnType.CASH_DEPOSIT,
        *,
        hours_ago: float = 0,
        country: str = "BD",
        branch: str = "0001",
        channel: Channel = Channel.BRANCH,
        txn_id: str | None = None,
        account_no: str = ACCOUNT,
        counterparty: str | None = None,
        counterparty_account: str | None = None,
    ) -> TransactionIn:
        return TransactionIn(
            txn_id=txn_id or f"T{amount}-{hours_ago}-{txn_type.value}",
            account_no=account_no,
            customer_id=CUSTOMER,
            occurred_at=AS_OF - timedelta(hours=hours_ago),
            amount=amount,
            txn_type=txn_type,
            counterparty_country=country,
            counterparty_name=counterparty,
            counterparty_account_no=counterparty_account,
            branch_code=branch,
            channel=channel,
        )

    return _make


@pytest.fixture
def screen(engine: RuleEngine):
    """Screen one account and return the alert, or ``None``."""

    def _screen(
        transactions,
        income: str = "0.00",
        profile: CustomerIn | None = None,
        watchlist: WatchlistSnapshot | None = None,
        network: NetworkSnapshot | None = None,
        baseline: BaselineSnapshot | None = None,
    ):
        return engine.screen_account(
            account_no=ACCOUNT,
            customer_id=CUSTOMER,
            transactions=transactions,
            # An explicit income still wins when a profile is passed, so a
            # test can vary one without restating the other.
            declared_monthly_income=Decimal(income),
            as_of=AS_OF,
            profile=profile,
            # Absent by default: a rule that needs a list must stay silent
            # without one, and every other rule's test would otherwise be
            # screening names for no reason.
            watchlist=watchlist,
            # Likewise the graph. A single account's transactions cannot
            # describe a ring, so a test about a network rule builds the
            # snapshot itself and passes it here.
            network=network,
            # Absent by default, which R005 reads as "apply the absolute
            # limit alone" — the behaviour every boundary test below was
            # written against. A test about the learned baseline builds
            # the snapshot itself and passes it here.
            baseline=baseline,
        )

    return _screen


@pytest.fixture
def customer():
    def _make(income: str = "25000.00", **overrides) -> CustomerIn:
        return CustomerIn(
            customer_id=CUSTOMER,
            full_name=overrides.pop("full_name", "Test Customer"),
            account_opened_at=AS_OF - timedelta(days=365),
            occupation="Small Trader",
            declared_monthly_income=income,
            **overrides,
        )

    return _make
