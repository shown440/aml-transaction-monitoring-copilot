"""API tests covering the LLM-free, database-free paths.

These run in CI with no model, no API key, no network and no PostgreSQL.
That is a property of the architecture, not a shortcut: the rule engine is
pure, so the route that exposes it needs nothing but the process.

Authentication is satisfied by overriding the ``current_user`` dependency.
Authorisation itself is tested separately — the point here is the engine's
HTTP contract, not the token mechanics, which have their own tests.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from fastapi import Response
from fastapi.testclient import TestClient

from src.auth.constants import UserRole
from src.auth.dependencies import current_user
from src.config import Settings
from src.main import create_app
from src.screening.rules.registry import rule_ids

AS_OF = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)


class _StubUser:
    """Minimal stand-in for the ORM ``User``.

    Avoids needing a database to exercise an endpoint whose logic never
    touches one.
    """

    id = "00000000-0000-0000-0000-000000000001"
    email = "analyst@example.com"
    full_name = "Test Analyst"
    role = UserRole.ANALYST
    is_active = True
    is_locked = False
    created_at = AS_OF
    last_login_at = AS_OF
    password_changed_at = None
    #: The stub must carry this: every role dependency is built on
    #: ``active_user``, which refuses a caller still holding a credential
    #: somebody else issued. A stub missing the attribute fails with an
    #: AttributeError rather than a clear authorisation error.
    must_change_password = False


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    app = create_app(settings)
    app.dependency_overrides[current_user] = lambda: _StubUser()
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def anonymous_client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def txn(amount: str, txn_type: str = "cash_deposit", **overrides) -> dict:
    payload = {
        "txn_id": overrides.pop("txn_id", f"T-{amount}"),
        "account_no": "ACC-000001",
        "customer_id": "CUST000001",
        "occurred_at": "2026-05-30T10:00:00Z",
        "amount": amount,
        "txn_type": txn_type,
        "counterparty_country": "BD",
    }
    payload.update(overrides)
    return payload


# ══════════════════════════════════════════════════════════════════════
#  Health and metadata
# ══════════════════════════════════════════════════════════════════════


class TestHealth:
    def test_liveness_never_touches_a_dependency(self, anonymous_client):
        """A database blip must not get the container restarted."""
        response = anonymous_client.get("/health/live")
        assert response.status_code == 200
        assert response.json()["status"] == "alive"

    def test_health_reports_the_active_thresholds(self, anonymous_client):
        """A reviewer should see how the engine is configured without code."""
        body = anonymous_client.get("/health").json()
        assert body["status"] == "ok"
        assert body["rules"]["count"] == len(rule_ids())
        assert body["thresholds"]["ctr_threshold"] == "1000000.00"

    def test_health_never_leaks_a_credential(self, anonymous_client):
        """Only whether a key is present, never the key."""
        body = anonymous_client.get("/health").json()
        assert "credential_present" in body["llm"]
        assert isinstance(body["llm"]["credential_present"], bool)
        assert "api_key" not in str(body).lower()

    def test_meta_serves_branding_from_configuration(self, anonymous_client):
        """The UI renders these; it hardcodes no institution name."""
        body = anonymous_client.get("/meta").json()
        assert body["branding"]["regulator_name"] == "BFIU"
        assert body["locale"]["currency_code"] == "BDT"


# ══════════════════════════════════════════════════════════════════════
#  Rule catalogue
# ══════════════════════════════════════════════════════════════════════


class TestRuleCatalogue:
    def test_documents_every_rule(self, anonymous_client):
        body = anonymous_client.get("/api/v1/rules").json()
        # Read from the registry: a hard-coded list makes adding a rule
        # fail here for the wrong reason — the defect would be a rule the
        # catalogue omits, not a number nobody updated.
        assert body["rule_count"] == len(rule_ids())
        ids = {rule["rule_id"] for rule in body["rules"]}
        assert ids == set(rule_ids())

    def test_published_threshold_matches_the_enforced_one(self, anonymous_client, settings):
        """Generated from the live settings, so it cannot drift.

        A published threshold that differs from the enforced one is exactly
        the discrepancy an examiner looks for.
        """
        body = anonymous_client.get("/api/v1/rules").json()
        r001 = next(r for r in body["rules"] if r["rule_id"] == "R001")
        assert r001["parameters"]["ctr_threshold"] == format(settings.ctr_threshold, "f")

    def test_every_rule_cites_a_regulation(self, anonymous_client):
        body = anonymous_client.get("/api/v1/rules").json()
        assert all(rule["regulation_ref"] for rule in body["rules"])


# ══════════════════════════════════════════════════════════════════════
#  Deterministic screening path
# ══════════════════════════════════════════════════════════════════════


class TestRulesOnlyScreening:
    def test_screens_a_threshold_breach(self, client):
        """The path CI exercises — pure Python, no model, no database."""
        response = client.post(
            "/api/v1/screen/rules-only",
            json={"transactions": [txn("2500000.00")], "customers": []},
        )
        assert response.status_code == 200
        alerts = response.json()
        assert len(alerts) == 1
        assert "R001" in [hit["rule_id"] for hit in alerts[0]["rule_hits"]]
        assert alerts[0]["requires_ctr"] is True

    def test_returns_an_evidence_hash(self, client):
        response = client.post(
            "/api/v1/screen/rules-only",
            json={"transactions": [txn("2500000.00")], "customers": []},
        )
        alert = response.json()[0]
        assert len(alert["evidence_hash"]) == 64

    def test_identical_requests_return_identical_hashes(self, client):
        """The determinism claim, over HTTP."""
        body = {
            "transactions": [txn("2500000.00")],
            "customers": [],
            "as_of": AS_OF.isoformat(),
        }
        first = client.post("/api/v1/screen/rules-only", json=body).json()
        second = client.post("/api/v1/screen/rules-only", json=body).json()
        assert first[0]["evidence_hash"] == second[0]["evidence_hash"]
        assert first[0]["alert_id"] == second[0]["alert_id"]

    def test_clean_account_returns_no_alerts(self, client):
        response = client.post(
            "/api/v1/screen/rules-only",
            json={"transactions": [txn("5000.00")], "customers": []},
        )
        assert response.status_code == 200
        assert response.json() == []

    def test_empty_batch_is_rejected(self, client):
        response = client.post(
            "/api/v1/screen/rules-only", json={"transactions": [], "customers": []}
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"

    def test_amounts_serialise_as_exact_decimal_strings(self, client):
        """Never a JSON number: ``JSON.parse`` would make it a float again."""
        response = client.post(
            "/api/v1/screen/rules-only",
            json={"transactions": [txn("2500000.55")], "customers": []},
        )
        evidence = response.json()[0]["rule_hits"][0]["evidence"]
        assert evidence["amount"] == "2500000.55"
        assert isinstance(evidence["amount"], str)
        # Integer paisa accompanies it, for exact arithmetic in the browser.
        assert evidence["amount_minor"] == 250_000_055


# ══════════════════════════════════════════════════════════════════════
#  Network detection over HTTP
# ══════════════════════════════════════════════════════════════════════


def transfer(
    txn_id: str,
    account_no: str,
    counterparty_account: str,
    txn_type: str,
    amount: str,
    occurred_at: str,
) -> dict:
    """One directed transfer, as a client would post it.

    The account numbers used by these tests are deliberately unlike the
    seeded portfolio's (``ACC-000123``). The service builds its graph from
    the stored window as well as the batch, so a test account sharing a
    number with a real one would be screened against somebody else's
    edges — and would pass or fail depending on what had been seeded.
    """
    return {
        "txn_id": txn_id,
        "account_no": account_no,
        "customer_id": "CUST-NETTEST",
        "occurred_at": occurred_at,
        "amount": amount,
        "txn_type": txn_type,
        "counterparty_country": "BD",
        "counterparty_account_no": counterparty_account,
    }


class TestNetworkScreening:
    """R010 and R011 through the API, including what they refuse to claim."""

    def test_a_funnel_is_reported_with_both_counterparty_sets(self, client):
        transactions = [
            transfer(
                f"NET-IN-{index}",
                "ACC-NETTEST-FUNNEL",
                f"ACC-NETTEST-PAYER{index}",
                "transfer_in",
                "150000.00",
                f"2026-05-31T0{index}:00:00Z",
            )
            for index in range(6)
        ]
        transactions.append(
            transfer(
                "NET-OUT-1",
                "ACC-NETTEST-FUNNEL",
                "ACC-NETTEST-DEST0",
                "transfer_out",
                "860000.00",
                "2026-05-31T09:00:00Z",
            )
        )

        response = client.post(
            "/api/v1/screen/rules-only",
            json={
                "transactions": transactions,
                "customers": [],
                "as_of": AS_OF.isoformat(),
            },
        )
        assert response.status_code == 200
        alerts = response.json()
        hits = [
            hit
            for alert in alerts
            if alert["account_no"] == "ACC-NETTEST-FUNNEL"
            for hit in alert["rule_hits"]
            if hit["rule_id"] == "R010"
        ]
        assert len(hits) == 1
        evidence = hits[0]["evidence"]
        assert evidence["distinct_payers"] == 6
        assert evidence["distinct_destinations"] == 1
        assert evidence["inbound_total"] == "900000.00"
        # The *limit* travels with the finding; the size of the graph
        # behind it travels on the run, because it grows as transactions
        # arrive and hashed evidence must not.
        assert "absent rather than ruled out" in evidence["graph_scope"]

    def test_a_cycle_is_reported_with_its_route(self, client):
        legs = [
            ("CYC-1", "ACC-NETTEST-A", "ACC-NETTEST-B", "900000.00", "2026-05-29T09:00:00Z"),
            ("CYC-2", "ACC-NETTEST-B", "ACC-NETTEST-C", "880000.00", "2026-05-30T09:00:00Z"),
            ("CYC-3", "ACC-NETTEST-C", "ACC-NETTEST-A", "870000.00", "2026-05-31T09:00:00Z"),
        ]
        transactions = [
            transfer(txn_id, source, target, "transfer_out", amount, when)
            for txn_id, source, target, amount, when in legs
        ]

        response = client.post(
            "/api/v1/screen/rules-only",
            json={
                "transactions": transactions,
                "customers": [],
                "as_of": AS_OF.isoformat(),
            },
        )
        assert response.status_code == 200
        hits = [
            hit
            for alert in response.json()
            if alert["account_no"] == "ACC-NETTEST-A"
            for hit in alert["rule_hits"]
            if hit["rule_id"] == "R011"
        ]
        assert len(hits) == 1
        evidence = hits[0]["evidence"]
        assert evidence["path"] == [
            "ACC-NETTEST-A",
            "ACC-NETTEST-B",
            "ACC-NETTEST-C",
            "ACC-NETTEST-A",
        ]
        # Each leg carries its own transaction id, so an analyst can open
        # the movement rather than take the diagram on trust.
        assert [leg["txn_id"] for leg in evidence["legs"]] == ["CYC-1", "CYC-2", "CYC-3"]
        assert evidence["search_truncated"] is False

    def test_a_transfer_with_no_counterparty_account_raises_no_network_hit(self, client):
        """And the omission is counted rather than passed over in silence."""
        transactions = [
            {
                "txn_id": f"NET-NOCP-{index}",
                "account_no": "ACC-NETTEST-NOCP",
                "customer_id": "CUST-NETTEST",
                "occurred_at": f"2026-05-31T0{index}:00:00Z",
                "amount": "300000.00",
                "txn_type": "transfer_in",
                "counterparty_country": "BD",
            }
            for index in range(6)
        ]

        response = client.post(
            "/api/v1/screen/rules-only",
            json={
                "transactions": transactions,
                "customers": [],
                "as_of": AS_OF.isoformat(),
            },
        )
        assert response.status_code == 200
        hits = [
            hit
            for alert in response.json()
            for hit in alert["rule_hits"]
            if hit["rule_id"] in {"R010", "R011"}
        ]
        assert hits == []

    def test_a_directionless_transfer_forms_no_edge(self, client):
        """``transfer`` states no direction, so no arrow can be drawn."""
        transactions = [
            transfer(
                f"NET-DIRLESS-{index}",
                "ACC-NETTEST-DIRLESS",
                f"ACC-NETTEST-OTHER{index}",
                "transfer",
                # Untidy on purpose: a round 300,000 six times over is a
                # round-amount pattern, and R006 would fire for a reason
                # that has nothing to do with the graph.
                f"3001{index}7.00",
                f"2026-05-31T0{index}:00:00Z",
            )
            for index in range(6)
        ]

        response = client.post(
            "/api/v1/screen/rules-only",
            json={
                "transactions": transactions,
                "customers": [],
                "as_of": AS_OF.isoformat(),
            },
        )
        assert response.status_code == 200
        assert response.json() == []


# ══════════════════════════════════════════════════════════════════════
#  Schema validation at the boundary
# ══════════════════════════════════════════════════════════════════════


class TestValidation:
    def test_negative_amount_never_reaches_the_engine(self, client):
        response = client.post(
            "/api/v1/screen/rules-only",
            json={"transactions": [txn("-500.00")], "customers": []},
        )
        assert response.status_code == 422

    def test_float_amount_is_rejected(self, client):
        """A JSON number has already lost precision."""
        payload = txn("1")
        payload["amount"] = 2500000.55
        response = client.post(
            "/api/v1/screen/rules-only", json={"transactions": [payload], "customers": []}
        )
        assert response.status_code == 422

    def test_unknown_transaction_type_is_rejected(self, client):
        response = client.post(
            "/api/v1/screen/rules-only",
            json={"transactions": [txn("1000.00", "crypto_swap")], "customers": []},
        )
        assert response.status_code == 422

    def test_malformed_country_code_is_rejected(self, client):
        response = client.post(
            "/api/v1/screen/rules-only",
            json={
                "transactions": [txn("1000.00", counterparty_country="BANGLADESH")],
                "customers": [],
            },
        )
        assert response.status_code == 422

    def test_unknown_field_is_rejected(self, client):
        """``extra="forbid"``: a typo in a field name is a silent data loss."""
        payload = txn("1000.00")
        payload["ammount"] = "999999999.00"
        response = client.post(
            "/api/v1/screen/rules-only", json={"transactions": [payload], "customers": []}
        )
        assert response.status_code == 422

    def test_validation_errors_name_the_field(self, client):
        """So the frontend can map an error onto a form input."""
        response = client.post(
            "/api/v1/screen/rules-only",
            json={"transactions": [txn("-1.00")], "customers": []},
        )
        body = response.json()
        assert body["error"]["code"] == "schema_validation_error"
        assert body["error"]["details"]["fields"]


# ══════════════════════════════════════════════════════════════════════
#  Security posture
# ══════════════════════════════════════════════════════════════════════


class TestSecurity:
    def test_unauthenticated_write_is_rejected(self, anonymous_client):
        response = anonymous_client.post(
            "/api/v1/screen/rules-only", json={"transactions": [], "customers": []}
        )
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "token_missing"

    def test_malformed_bearer_token_is_rejected(self, anonymous_client):
        response = anonymous_client.post(
            "/api/v1/screen/rules-only",
            json={"transactions": [], "customers": []},
            headers={"Authorization": "Bearer not-a-jwt"},
        )
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "token_invalid"

    def test_audit_trail_requires_supervisor_or_above(self, client):
        """An analyst must not be able to study a colleague's activity."""
        response = client.get("/api/v1/audit")
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "authorization_failed"

    def test_authorisation_error_states_the_required_role(self, client):
        body = client.get("/api/v1/audit").json()
        assert body["error"]["details"]["required"] == "supervisor"
        assert body["error"]["details"]["actual"] == "analyst"

    def test_security_headers_are_present(self, anonymous_client):
        headers = anonymous_client.get("/health").headers
        assert headers["X-Content-Type-Options"] == "nosniff"
        assert headers["X-Frame-Options"] == "DENY"
        assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]

    def test_every_response_carries_a_request_id(self, anonymous_client):
        """The handle for correlating an error report with the logs."""
        assert anonymous_client.get("/health").headers["X-Request-ID"]

    def test_an_upstream_request_id_is_adopted(self, anonymous_client):
        """So a trace spans services rather than restarting here."""
        response = anonymous_client.get("/health", headers={"X-Request-ID": "upstream-trace-123"})
        assert response.headers["X-Request-ID"] == "upstream-trace-123"


# ══════════════════════════════════════════════════════════════════════
#  Error envelope
# ══════════════════════════════════════════════════════════════════════


class TestErrorEnvelope:
    def test_every_error_uses_the_same_shape(self, anonymous_client):
        for response in (
            anonymous_client.get("/api/v1/alerts"),
            anonymous_client.post("/api/v1/screen", json={"transactions": []}),
        ):
            body = response.json()
            assert "error" in body
            assert "code" in body["error"]
            assert "message" in body["error"]
            assert "request_id" in body["error"]

    def test_errors_do_not_leak_internals(self, anonymous_client):
        """No file path, query or configuration value in a client response."""
        body = str(anonymous_client.get("/api/v1/alerts").json())
        for leak in ("Traceback", "/Users/", "site-packages", "password"):
            assert leak not in body


class TestFrameworkPlumbing:
    """Invariants about how routes are wired, not about what they compute.

    These exist because of a real defect: the shared rate-limit dependency
    annotated its response parameter ``Any`` instead of ``Response``.
    FastAPI decides what a parameter *is* from its annotation, so ``Any``
    made it an ordinary data field — every guarded route demanded a
    request field named "response" and answered 422 before any handler
    ran. Drafting a narrative and running a screen, the two headline
    features, were both dead.

    No functional test caught it: the guard's own logic was correct, and
    the two routes it guards need PostgreSQL, Redis and a model server, so
    neither had an API-level test. The failure lived entirely in the
    framework contract, which is what these assert against.
    """

    #: Parameter names FastAPI injects from the framework rather than the
    #: request. If one of these shows up as a *client-supplied* field, its
    #: annotation is wrong.
    FRAMEWORK_INJECTED = frozenset({"response", "request", "background_tasks", "websocket"})

    def test_no_route_asks_the_client_for_a_framework_object(self, client):
        """The generalised form of the bug, covering routes added later.

        Checks the generated OpenAPI schema rather than calling each route,
        so it needs no database and cannot be skipped by a missing
        service — and it fails for *any* route with this mistake, not just
        the two that had it.
        """
        schema = client.get("/openapi.json").json()

        offenders: list[str] = []
        for path, operations in schema["paths"].items():
            for method, operation in operations.items():
                for parameter in operation.get("parameters", []):
                    if parameter["name"] in self.FRAMEWORK_INJECTED:
                        offenders.append(
                            f"{method.upper()} {path} → query/path param '{parameter['name']}'"
                        )
                body = operation.get("requestBody", {})
                for content in body.get("content", {}).values():
                    ref = content.get("schema", {}).get("$ref", "")
                    name = ref.rsplit("/", 1)[-1]
                    model = schema.get("components", {}).get("schemas", {}).get(name, {})
                    for field in model.get("properties", {}):
                        if field in self.FRAMEWORK_INJECTED:
                            offenders.append(f"{method.upper()} {path} → body field '{field}'")

        assert not offenders, (
            "These routes ask the client for an object FastAPI should inject. "
            "Annotate the parameter with its real type (e.g. `Response`, not "
            "`Any`):\n  " + "\n  ".join(offenders)
        )

    def test_rate_limited_routes_are_callable(self, client):
        """The rate-limited routes must not 422 on a well-formed request.

        Narrowed to the specific regression: a 404 (no such alert) or a
        500 (no database in this harness) both prove the request was
        *accepted* and dispatched. A 422 naming "response" is the bug.
        """
        response = client.post("/api/v1/alerts/ALT0000000000/narrative?force=false")

        assert response.status_code != 422, (
            f"Rate-limited route rejected a valid request at validation time: {response.json()}"
        )

    def test_the_guard_declares_the_response_object_correctly(self):
        """Pins the annotation itself, so the cause is named if this breaks.

        The schema test above says *that* something is wrong; this says
        *where*, which is the difference between a five-minute fix and an
        afternoon.
        """
        import typing

        from src.common.dependencies import rate_limit

        guard = rate_limit("test-bucket", "rate_limit_narrate_per_minute")
        # ``get_type_hints`` and not ``inspect.signature``: the module uses
        # ``from __future__ import annotations``, so the raw annotation is
        # the *string* "Response". Comparing that to the class would pass
        # for any type whose name happens to match, which is exactly the
        # kind of false negative this test exists to avoid. Resolving the
        # hint is also what FastAPI itself does.
        annotation = typing.get_type_hints(guard)["response"]

        assert annotation is Response, (
            f"rate_limit guard annotates response as {annotation!r}. FastAPI "
            "only injects the outgoing response for the `Response` "
            "annotation; anything else becomes a required client field."
        )
