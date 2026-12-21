"""The scrape endpoint, driven through the application.

Needs no database: the gauge read is allowed to fail — a scrape that
blocks on a slow database takes the alerting down exactly when something
is already wrong — so these tests exercise the endpoint with the engine
unreachable, which is also the degraded case worth asserting.

The three questions here are the ones a misconfiguration answers wrongly
and silently: is the payload the format a scraper can parse, does a token
actually gate it, and does a request that matched no route produce one
series rather than thousands.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from src.config import Settings
from src.main import create_app
from src.observability.constants import (
    HTTP_REQUESTS_TOTAL,
    LAST_SCREENING_RUN,
    UNMATCHED_ROUTE,
)


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def test_the_payload_is_the_text_exposition_format(client: TestClient) -> None:
    response = client.get("/metrics")

    assert response.status_code == 200
    # The content type is part of the contract: a scraper decides how to
    # parse by this header, and a JSON response would be rejected whole.
    assert response.headers["content-type"].startswith("text/plain")
    assert "# TYPE" in response.text
    assert "# HELP" in response.text


def test_the_build_identity_is_published(client: TestClient) -> None:
    body = client.get("/metrics").text
    assert 'aml_build_info{environment="test"' in body
    # Present even with the database unreachable: it is set at startup
    # from the process itself, so "which build is this" stays answerable
    # when nothing else does.
    assert LAST_SCREENING_RUN in body


def test_requests_are_counted_by_route_template(client: TestClient) -> None:
    client.get("/health/live")  # excluded, see below
    client.get("/api/v1/rules")

    body = client.get("/metrics").text
    assert f'{HTTP_REQUESTS_TOTAL}{{method="GET",route="/api/v1/rules"' in body
    # The probes and the scrape endpoint are excluded. Counting a scrape
    # makes the graph of request volume a graph of its own monitoring.
    assert 'route="/health/live"' not in body
    assert 'route="/metrics"' not in body


def test_an_unmatched_path_collapses_into_one_series(client: TestClient) -> None:
    for path in ("/wp-login.php", "/.env", "/admin/config.php"):
        client.get(path)

    body = client.get("/metrics").text
    # A scanner probing a thousand paths must not create a thousand time
    # series. One label value covers all of them.
    assert f'route="{UNMATCHED_ROUTE}"' in body
    assert "wp-login" not in body


class TestTheToken:
    def test_a_configured_token_is_required(self, settings: Settings) -> None:
        guarded = settings.model_copy(update={"metrics_token": "scrape-me-please"})
        with TestClient(create_app(guarded)) as client:
            assert client.get("/metrics").status_code == 401
            assert (
                client.get("/metrics", headers={"Authorization": "Basic nope"}).status_code == 401
            )
            assert (
                client.get("/metrics", headers={"Authorization": "Bearer wrong-token"}).status_code
                == 401
            )
            allowed = client.get("/metrics", headers={"Authorization": "Bearer scrape-me-please"})
            assert allowed.status_code == 200

    def test_the_endpoint_looks_absent_when_disabled(self, settings: Settings) -> None:
        off = settings.model_copy(update={"metrics_enabled": False})
        with TestClient(create_app(off)) as client:
            # 404 rather than 403: a misconfigured scraper then reports
            # "no such endpoint" instead of a credential problem, which
            # sends somebody looking for the wrong fix.
            assert client.get("/metrics").status_code == 404


def test_the_payload_carries_no_customer_identifiers(client: TestClient) -> None:
    """A scrape is counts, ages and fingerprints — never who or how much.

    Asserted because the endpoint may be reachable without a token on a
    private network, and a metric label is the easiest place for an
    identifier to end up by accident.
    """
    client.get("/api/v1/rules")
    body = client.get("/metrics").text

    for forbidden in ("account_no", "customer_id", "alert_id=", "email", "amount"):
        assert forbidden not in body
