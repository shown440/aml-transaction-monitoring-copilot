"""Screening endpoints: the rule engine, exposed.

``/screen/rules-only`` exists as a separate route on purpose. It is the
path a bank runs at volume — deterministic, no model, no network, no
persistence — and separating it makes the architectural claim testable by
anyone with curl. The entire CI suite exercises this route, with no LLM
and no database.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Request, Response

from src.auth.dependencies import RequireAnalyst
from src.common.dependencies import IdempotencyDep, IdempotencyKeyDep, SettingsDep, rate_limit
from src.common.hashing import sha256_hex
from src.common.schemas.base import Schema
from src.constants import MAX_BATCH_TRANSACTIONS
from src.exceptions import IdempotencyConflictError, ValidationError
from src.screening.dependencies import ScreeningDep
from src.screening.generator import SyntheticDataGenerator
from src.screening.rules import rule_catalogue
from src.screening.schemas import AlertOut, CustomerIn, ScreeningResult, TransactionIn

router = APIRouter(tags=["screening"])


class ScreenRequest(Schema):
    transactions: list[TransactionIn]
    customers: list[CustomerIn] = []
    narrate: bool = True
    persist: bool = True
    #: Screening reference time. Supply the original value to reproduce a
    #: historical verdict exactly; omit it for "now".
    as_of: datetime | None = None


class DemoRequest(Schema):
    customers: int = 200
    suspicious_accounts: int = 25
    narrate: bool = False
    persist: bool = False


# ── Rule catalogue ────────────────────────────────────────────────────


@router.get(
    "/rules",
    summary="Self-describing rule catalogue with live thresholds",
)
async def list_rules(settings: SettingsDep) -> dict[str, Any]:
    """Every rule, its severity, score, and the threshold in force.

    Generated from the registered rule objects and the live settings, so
    what is documented here is by construction what the engine enforces. A
    hand-maintained catalogue drifts the first time a limit changes — and
    a published threshold that does not match the enforced one is exactly
    the discrepancy an examiner looks for.
    """
    catalogue = rule_catalogue(settings)
    return {
        "jurisdiction": settings.jurisdiction,
        "regulator": settings.regulator_name,
        "currency": settings.currency_code,
        "risk_bands": {
            "medium_from": settings.risk_band_medium,
            "high_from": settings.risk_band_high,
            "critical_from": settings.risk_band_critical,
            "score_cap": settings.risk_score_cap,
        },
        "narrate_from_level": settings.narrate_min_risk_level.value,
        "rule_count": len(catalogue),
        "rules": [rule.model_dump(mode="json") for rule in catalogue],
    }


# ── Deterministic path ────────────────────────────────────────────────


@router.post(
    "/screen/rules-only",
    response_model=list[AlertOut],
    summary="Rule engine only — deterministic, no LLM, no network, no writes",
)
async def screen_rules_only(
    payload: Annotated[ScreenRequest, Body()],
    screening: ScreeningDep,
    user: RequireAnalyst,
) -> list[AlertOut]:
    """Screen a batch and return alerts. Nothing is stored.

    Same input, same output, every time — including the ``evidence_hash``
    on each alert. This is the route to point an interviewer at.
    """
    _require_transactions(payload.transactions)
    return await screening.screen_in_memory(
        payload.transactions, customers=payload.customers, as_of=payload.as_of
    )


# ── Full pipeline ─────────────────────────────────────────────────────


@router.post(
    "/screen",
    response_model=ScreeningResult,
    summary="Full pipeline: ingest, rules, persist, narrate the serious alerts",
    dependencies=[Depends(rate_limit("screen", "rate_limit_screen_per_minute"))],
)
async def screen(
    payload: Annotated[ScreenRequest, Body()],
    request: Request,
    response: Response,
    screening: ScreeningDep,
    idempotency: IdempotencyDep,
    idem_key: IdempotencyKeyDep,
    user: RequireAnalyst,
) -> ScreeningResult:
    """Screen, store the findings, and draft narratives for HIGH+ alerts.

    Send an ``Idempotency-Key`` header on any retryable client. Without
    one, a client that times out mid-run and retries creates a second
    screening run and double-counts the ingest — which corrupts every
    detection metric derived from it.
    """
    _require_transactions(payload.transactions)

    fingerprint = sha256_hex(payload.model_dump(mode="json"))
    if idem_key:
        matches, stored = await idempotency.lookup(
            scope="screen", idem_key=idem_key, payload_fingerprint=fingerprint
        )
        if not matches:
            # Same key, different payload: the caller asked for something
            # else, so replaying the first response would be wrong.
            raise IdempotencyConflictError()
        if stored is not None:
            response.headers["Idempotency-Replayed"] = "true"
            return ScreeningResult.model_validate(stored)

    result = await screening.run(
        payload.transactions,
        customers=payload.customers,
        as_of=payload.as_of,
        narrate=payload.narrate,
        persist=payload.persist,
        actor_id=user.id,
    )

    if idem_key:
        await idempotency.remember(
            scope="screen",
            idem_key=idem_key,
            payload_fingerprint=fingerprint,
            response=result.model_dump(mode="json"),
        )
    return result


# ── Replay verification ───────────────────────────────────────────────


@router.post(
    "/screening/verify/{alert_id}",
    summary="Re-run a stored alert and confirm the verdict reproduces",
)
async def verify_alert(
    alert_id: str,
    screening: ScreeningDep,
    user: RequireAnalyst,
) -> dict[str, Any]:
    """Replay an alert from its stored inputs and compare evidence hashes.

    The determinism claim, made mechanically checkable rather than
    asserted. A divergence is informative too: it means the transactions,
    the thresholds or the engine changed, and the run's
    ``settings_fingerprint`` says which.
    """
    return await screening.verify_alert(alert_id)


# ── Synthetic demo ────────────────────────────────────────────────────


@router.post(
    "/demo",
    summary="Generate a labelled synthetic portfolio and measure the engine",
)
async def run_demo(
    payload: Annotated[DemoRequest, Body()],
    screening: ScreeningDep,
    settings: SettingsDep,
    user: RequireAnalyst,
) -> dict[str, Any]:
    """Screen a generated portfolio and report precision, recall and F1.

    Measurable only because the generator records what it injected. The
    portfolio also contains boundary-adjacent *benign* accounts, so the
    precision figure reflects the engine's selectivity rather than the
    generator's politeness.
    """
    if payload.customers > 5_000:
        raise ValidationError(
            "Demo is capped at 5,000 customers; use POST /screen for larger batches.",
            details={"requested": payload.customers, "max": 5_000},
        )

    portfolio = SyntheticDataGenerator(settings).build(
        customers=payload.customers, suspicious_accounts=payload.suspicious_accounts
    )
    result = await screening.run(
        portfolio.transactions,
        customers=portfolio.customers,
        as_of=portfolio.as_of,
        narrate=payload.narrate,
        persist=payload.persist,
        actor_id=user.id,
        is_synthetic=True,
        ground_truth=portfolio.ground_truth,
    )
    return {
        "disclaimer": (
            "All data in this run is synthetic, generated with a fixed seed and a "
            "fixed time anchor. No real customer or transaction data is involved."
        ),
        "generator": {
            "seed": portfolio.seed,
            "as_of": portfolio.as_of.isoformat(),
            "customers": len(portfolio.customers),
            "transactions": len(portfolio.transactions),
            "planted_typologies": len(portfolio.ground_truth),
            "near_miss_accounts": len(portfolio.near_miss_accounts),
        },
        "metrics": result.metrics.model_dump(mode="json") if result.metrics else None,
        "result": result.model_dump(mode="json"),
    }


def _require_transactions(transactions: list[TransactionIn]) -> None:
    """Guard the batch size.

    An unbounded batch is a memory-exhaustion vector: the engine holds the
    whole portfolio to group it by account. Telling the caller to paginate
    is better than being killed by the OOM reaper mid-run.
    """
    if not transactions:
        raise ValidationError("No transactions supplied.")
    if len(transactions) > MAX_BATCH_TRANSACTIONS:
        raise ValidationError(
            f"Batch exceeds the {MAX_BATCH_TRANSACTIONS:,} transaction limit. "
            "Split the submission.",
            details={"submitted": len(transactions), "max": MAX_BATCH_TRANSACTIONS},
        )
