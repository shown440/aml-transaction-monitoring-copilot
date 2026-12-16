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
from src.screening.constants import Channel, TxnType
from src.screening.rules import RuleEngine
from src.screening.schemas import CustomerIn, TransactionIn

#: Fixed screening reference time for every test.
AS_OF = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)

ACCOUNT = "ACC-000001"
CUSTOMER = "CUST000001"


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
        round_amount_min=Decimal("100000.00"),
        round_amount_multiple=Decimal("100000.00"),
        round_amount_min_count=4,
        income_mismatch_multiplier=10,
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
    ) -> TransactionIn:
        return TransactionIn(
            txn_id=txn_id or f"T{amount}-{hours_ago}-{txn_type.value}",
            account_no=account_no,
            customer_id=CUSTOMER,
            occurred_at=AS_OF - timedelta(hours=hours_ago),
            amount=amount,
            txn_type=txn_type,
            counterparty_country=country,
            branch_code=branch,
            channel=channel,
        )

    return _make


@pytest.fixture
def screen(engine: RuleEngine):
    """Screen one account and return the alert, or ``None``."""

    def _screen(transactions, income: str = "0.00"):
        return engine.screen_account(
            account_no=ACCOUNT,
            customer_id=CUSTOMER,
            transactions=transactions,
            declared_monthly_income=Decimal(income),
            as_of=AS_OF,
        )

    return _screen


@pytest.fixture
def customer():
    def _make(income: str = "25000.00", **overrides) -> CustomerIn:
        return CustomerIn(
            customer_id=CUSTOMER,
            full_name="Test Customer",
            account_opened_at=AS_OF - timedelta(days=365),
            occupation="Small Trader",
            declared_monthly_income=income,
            **overrides,
        )

    return _make
