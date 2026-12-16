"""Provider construction and lifecycle.

One ``httpx.AsyncClient`` is shared for the process. That is not a
micro-optimisation: a fresh client per request would mean a new TCP
connection and TLS handshake every time, adding more latency to a cloud
provider call than the HTTP request itself.
"""

from __future__ import annotations

import httpx

from src.common.logging import get_logger
from src.config import Settings
from src.exceptions import ConfigurationError
from src.llm.client import LLMProvider
from src.llm.providers import PROVIDER_REGISTRY

log = get_logger(__name__)


def build_http_client(settings: Settings) -> httpx.AsyncClient:
    """Shared async HTTP client with pooling and an explicit timeout.

    ``timeout`` is set deliberately rather than left to the default.
    A local 8B model on CPU can take 60 s or more per narrative, and an
    unbounded wait would pin a worker indefinitely on a hung request.
    """
    return httpx.AsyncClient(
        timeout=httpx.Timeout(
            timeout=float(settings.llm_timeout_seconds),
            connect=10.0,
        ),
        limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        headers={"User-Agent": f"aml-copilot/{settings.app_name.replace(' ', '-')}"},
    )


def build_provider(
    settings: Settings,
    client: httpx.AsyncClient,
    *,
    provider_name: str | None = None,
) -> LLMProvider:
    """Instantiate the configured provider.

    :raises ConfigurationError: on an unknown name or a missing API key.
        Raised at startup, where it is a clear boot failure, rather than
        on the first narrative request hours later.
    """
    name = (provider_name or settings.llm_provider).lower()
    adapter = PROVIDER_REGISTRY.get(name)
    if adapter is None:
        raise ConfigurationError(
            f"Unknown LLM_PROVIDER '{name}'. Available: {', '.join(sorted(PROVIDER_REGISTRY))}"
        )
    provider = adapter(settings, client)
    log.info("llm provider ready", provider=provider.name, model=provider.model)
    return provider
