"""Provider-agnostic LLM interface.

The application layer never learns which model is behind this. Switching
from a local Ollama instance to a cloud API is one environment variable
and no code change — which is what lets a reviewer run the whole project
at zero cost while the same code stays deployable.

Why raw HTTP instead of four vendor SDKs
----------------------------------------
Every provider here speaks JSON over HTTPS, and each SDK would add a
transitive dependency tree, its own retry semantics, its own exception
hierarchy and — for three of the four — a synchronous client that would
block the event loop in an async service.

One ``httpx.AsyncClient`` gives uniform timeouts, uniform retries, genuine
concurrency, and a test suite that can mock a transport instead of
monkey-patching four libraries. The cost is writing four small request
builders, which is the cheaper half of the trade.

What this layer deliberately cannot do
--------------------------------------
There is no ``classify()``, no ``score()``, no ``is_suspicious()``. The
interface offers text and JSON completion, nothing more. A decision
pathway cannot accidentally grow here, because the shape to hang one on
does not exist.
"""

from __future__ import annotations

import asyncio
import json
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Final

import httpx

from src.common.logging import get_logger
from src.config import Settings
from src.exceptions import LLMUnavailableError

log = get_logger(__name__)

#: Retried status codes: rate limiting and transient upstream failures.
_RETRYABLE_STATUS: Final[frozenset[int]] = frozenset({408, 409, 429, 500, 502, 503, 504})
_FENCE_PATTERN: Final[re.Pattern[str]] = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)


class _TerminalProviderError(LLMUnavailableError):
    """A failure no retry can fix: bad request, bad credential, no model.

    Private to this module. It exists so the retry loop can distinguish
    "try again" from "stop now" while callers still see one exception type
    and degrade to a template narrative either way.
    """


@dataclass(frozen=True, slots=True)
class CompletionRequest:
    """One completion request, provider-independent."""

    prompt: str
    system: str = ""
    #: Low by default. Compliance drafting wants consistency, not flair.
    temperature: float = 0.2
    max_tokens: int = 1500


@dataclass(frozen=True, slots=True)
class CompletionResponse:
    text: str
    model: str
    provider: str
    #: ``None`` when the provider does not report usage (Ollama does not).
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    latency_ms: float = 0.0

    @property
    def model_id(self) -> str:
        """Stable identity recorded on every narrative, for traceability.

        A filing drafted by ``llama3.1:8b`` and one drafted by
        ``gpt-4o-mini`` are different artefacts; an auditor asking "what
        wrote this" gets an answer.
        """
        return f"{self.provider}:{self.model}"


class LLMProvider(ABC):
    """One model backend.

    Subclasses build a request and parse a response. Timeouts, retries,
    backoff, error translation and JSON extraction are handled here, once,
    so no provider can get them subtly different.
    """

    name: str

    def __init__(self, settings: Settings, client: httpx.AsyncClient) -> None:
        self.settings = settings
        self._client = client

    # ── Provider-specific ────────────────────────────────────────────

    @property
    @abstractmethod
    def model(self) -> str:
        """Model identifier currently configured for this provider."""

    @abstractmethod
    def build_request(self, request: CompletionRequest) -> httpx.Request:
        """Translate a completion request into an HTTP request."""

    @abstractmethod
    def parse_response(self, payload: dict[str, Any]) -> tuple[str, int | None, int | None]:
        """Extract ``(text, prompt_tokens, completion_tokens)``."""

    @abstractmethod
    async def health(self) -> bool:
        """Cheap reachability probe. Never raises."""

    # ── Shared behaviour ─────────────────────────────────────────────

    async def complete(self, request: CompletionRequest) -> CompletionResponse:
        """Send a completion, with bounded retries and exponential backoff.

        :raises LLMUnavailableError: once retries are exhausted. Callers
            treat this as a degradation, not a failure — the alert already
            exists and a template narrative is written instead.
        """
        attempts = self.settings.llm_max_retries + 1
        last_error: Exception | None = None

        for attempt in range(1, attempts + 1):
            started = asyncio.get_running_loop().time()
            try:
                response = await self._client.send(self.build_request(request))

                if response.status_code in _RETRYABLE_STATUS:
                    raise httpx.HTTPStatusError(
                        f"retryable status {response.status_code}",
                        request=response.request,
                        response=response,
                    )

                # A non-retryable client error — a malformed request, a bad
                # credential, a missing model — will not fix itself. Retrying
                # it only adds latency, and on a metered provider it
                # multiplies the cost of a request that can never succeed.
                if 400 <= response.status_code < 500:
                    raise _TerminalProviderError(
                        f"{self.name} rejected the request with "
                        f"HTTP {response.status_code}: {response.text[:200]}"
                    )

                response.raise_for_status()
                text, prompt_tokens, completion_tokens = self.parse_response(response.json())
                if not text.strip():
                    raise LLMUnavailableError(f"{self.name} returned an empty completion")

                latency_ms = (asyncio.get_running_loop().time() - started) * 1000
                log.debug(
                    "llm completion",
                    provider=self.name,
                    model=self.model,
                    attempt=attempt,
                    latency_ms=round(latency_ms, 1),
                )
                return CompletionResponse(
                    text=text.strip(),
                    model=self.model,
                    provider=self.name,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    latency_ms=latency_ms,
                )
            except _TerminalProviderError:
                # Re-raised untouched: no amount of retrying changes a 4xx.
                raise
            except (httpx.HTTPError, LLMUnavailableError, KeyError, ValueError) as exc:
                last_error = exc
                if attempt >= attempts:
                    break
                # 0.5s, 1s, 2s … bounded by llm_max_retries.
                backoff = 0.5 * (2 ** (attempt - 1))
                log.warning(
                    "llm attempt failed, retrying",
                    provider=self.name,
                    attempt=attempt,
                    backoff_s=backoff,
                    error=str(exc)[:200],
                )
                await asyncio.sleep(backoff)

        raise LLMUnavailableError(
            f"{self.name} failed after {attempts} attempt(s): {last_error}"
        ) from last_error

    async def complete_json(self, request: CompletionRequest) -> dict[str, Any]:
        """Completion parsed as a JSON object.

        Models wrap JSON in markdown fences and add conversational
        preamble even when told not to. Repairing that locally costs
        microseconds; a retry costs a full inference, so the extraction is
        tolerant by design rather than strict-and-retrying.
        """
        guarded = CompletionRequest(
            prompt=(
                f"{request.prompt}\n\n"
                "Respond with ONLY a valid JSON object. No markdown fences, "
                "no commentary before or after the object."
            ),
            system=request.system,
            # Zero: structured extraction should not vary between runs.
            temperature=0.0,
            max_tokens=request.max_tokens,
        )
        response = await self.complete(guarded)
        return extract_json_object(response.text, provider=self.name)

    async def __aenter__(self) -> LLMProvider:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self._client.aclose()


def extract_json_object(raw: str, *, provider: str = "llm") -> dict[str, Any]:
    """Pull a JSON object out of a model's reply.

    Three passes, cheapest first: parse as-is, strip markdown fences, then
    slice between the outermost braces.

    :raises LLMUnavailableError: when no pass yields an object. Treated as
        provider unavailability because the practical consequence is the
        same — no usable narrative, so fall back to the template.
    """
    candidates: list[str] = [raw.strip()]

    if match := _FENCE_PATTERN.search(raw):
        candidates.append(match.group(1).strip())

    start, end = raw.find("{"), raw.rfind("}")
    if start != -1 and end > start:
        candidates.append(raw[start : end + 1])

    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed

    raise LLMUnavailableError(
        f"{provider} did not return a JSON object (first 300 chars: {raw[:300]!r})"
    )
