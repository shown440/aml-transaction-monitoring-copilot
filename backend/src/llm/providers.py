"""The four provider adapters.

Each one is a request builder and a response parser. Ollama is the default
because it is free, local and private — the last of those matters most: a
narrative prompt contains transaction evidence, and on real data sending
that to a third-party API is a data-residency decision, not a technical
one. Running the model on the bank's own hardware removes the question.

The cloud adapters exist to prove the abstraction holds and to make a
free-tier cloud deployment possible, where a 4.7 GB local model will not
fit in a 512 MB container.
"""

from __future__ import annotations

from typing import Any, Final

import httpx

from src.config import Settings
from src.exceptions import ConfigurationError
from src.llm.client import CompletionRequest, LLMProvider

_ANTHROPIC_VERSION: Final[str] = "2023-06-01"


class OllamaProvider(LLMProvider):
    """Local inference. $0, private, offline-capable. The default."""

    name = "ollama"

    @property
    def model(self) -> str:
        return self.settings.ollama_model

    @property
    def _base(self) -> str:
        return str(self.settings.ollama_host).rstrip("/")

    def build_request(self, request: CompletionRequest) -> httpx.Request:
        messages: list[dict[str, str]] = []
        if request.system:
            messages.append({"role": "system", "content": request.system})
        messages.append({"role": "user", "content": request.prompt})

        # Sampling options belong to the request; accelerator options
        # belong to the deployment and come from configuration. They are
        # merged here rather than at startup because Ollama accepts them
        # per call: changing CPU/GPU placement needs an edited .env and a
        # restarted API, not a reloaded model server.
        #
        # Ordering matters. Caller-supplied sampling is written last so a
        # future accelerator key can never silently shadow temperature or
        # num_predict, which would change *output* rather than placement.
        options: dict[str, Any] = dict(self.settings.llm_runtime_options)
        options["temperature"] = request.temperature
        options["num_predict"] = request.max_tokens

        return self._client.build_request(
            "POST",
            f"{self._base}/api/chat",
            json={
                "model": self.model,
                "messages": messages,
                # Ollama streams by default; a single document is simpler
                # to validate and guardrail than an incremental stream.
                "stream": False,
                "options": options,
            },
        )

    def parse_response(self, payload: dict[str, Any]) -> tuple[str, int | None, int | None]:
        text = payload.get("message", {}).get("content", "")
        return text, payload.get("prompt_eval_count"), payload.get("eval_count")

    async def health(self) -> bool:
        try:
            response = await self._client.get(f"{self._base}/api/tags", timeout=5.0)
            if response.status_code != httpx.codes.OK:
                return False
            # Reachable is not enough — the configured model must be pulled.
            installed = {m.get("name", "") for m in response.json().get("models", [])}
            return any(name.startswith(self.model.split(":")[0]) for name in installed)
        except (httpx.HTTPError, ValueError):
            return False


class GeminiProvider(LLMProvider):
    """Google AI Studio. Generous free tier — the cloud-deploy default."""

    name = "gemini"
    _BASE = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(self, settings: Settings, client: httpx.AsyncClient) -> None:
        if not settings.gemini_api_key:
            raise ConfigurationError("LLM_PROVIDER=gemini requires GEMINI_API_KEY")
        super().__init__(settings, client)

    @property
    def model(self) -> str:
        return self.settings.gemini_model

    def build_request(self, request: CompletionRequest) -> httpx.Request:
        body: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": request.prompt}]}],
            "generationConfig": {
                "temperature": request.temperature,
                "maxOutputTokens": request.max_tokens,
            },
        }
        if request.system:
            body["systemInstruction"] = {"parts": [{"text": request.system}]}
        return self._client.build_request(
            "POST",
            f"{self._BASE}/models/{self.model}:generateContent",
            json=body,
            # Key in a header, not the query string: query strings are the
            # part of a URL that reaches access logs and proxy caches.
            headers={"x-goog-api-key": self.settings.gemini_api_key},
        )

    def parse_response(self, payload: dict[str, Any]) -> tuple[str, int | None, int | None]:
        candidates = payload.get("candidates") or []
        parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
        text = "".join(part.get("text", "") for part in parts)
        usage = payload.get("usageMetadata", {})
        return text, usage.get("promptTokenCount"), usage.get("candidatesTokenCount")

    async def health(self) -> bool:
        try:
            response = await self._client.get(
                f"{self._BASE}/models/{self.model}",
                headers={"x-goog-api-key": self.settings.gemini_api_key},
                timeout=5.0,
            )
            return response.status_code == httpx.codes.OK
        except httpx.HTTPError:
            return False


class OpenAIProvider(LLMProvider):
    """OpenAI chat completions."""

    name = "openai"
    _BASE = "https://api.openai.com/v1"

    def __init__(self, settings: Settings, client: httpx.AsyncClient) -> None:
        if not settings.openai_api_key:
            raise ConfigurationError("LLM_PROVIDER=openai requires OPENAI_API_KEY")
        super().__init__(settings, client)

    @property
    def model(self) -> str:
        return self.settings.openai_model

    def build_request(self, request: CompletionRequest) -> httpx.Request:
        messages: list[dict[str, str]] = []
        if request.system:
            messages.append({"role": "system", "content": request.system})
        messages.append({"role": "user", "content": request.prompt})
        return self._client.build_request(
            "POST",
            f"{self._BASE}/chat/completions",
            json={
                "model": self.model,
                "messages": messages,
                "temperature": request.temperature,
                "max_tokens": request.max_tokens,
            },
            headers={"Authorization": f"Bearer {self.settings.openai_api_key}"},
        )

    def parse_response(self, payload: dict[str, Any]) -> tuple[str, int | None, int | None]:
        choices = payload.get("choices") or []
        text = choices[0].get("message", {}).get("content") or "" if choices else ""
        usage = payload.get("usage", {})
        return text, usage.get("prompt_tokens"), usage.get("completion_tokens")

    async def health(self) -> bool:
        try:
            response = await self._client.get(
                f"{self._BASE}/models",
                headers={"Authorization": f"Bearer {self.settings.openai_api_key}"},
                timeout=5.0,
            )
            return response.status_code == httpx.codes.OK
        except httpx.HTTPError:
            return False


class AnthropicProvider(LLMProvider):
    """Anthropic messages API."""

    name = "anthropic"
    _BASE = "https://api.anthropic.com/v1"

    def __init__(self, settings: Settings, client: httpx.AsyncClient) -> None:
        if not settings.anthropic_api_key:
            raise ConfigurationError("LLM_PROVIDER=anthropic requires ANTHROPIC_API_KEY")
        super().__init__(settings, client)

    @property
    def model(self) -> str:
        return self.settings.anthropic_model

    def _headers(self) -> dict[str, str]:
        return {
            "x-api-key": self.settings.anthropic_api_key,
            "anthropic-version": _ANTHROPIC_VERSION,
        }

    def build_request(self, request: CompletionRequest) -> httpx.Request:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "user", "content": request.prompt}],
            "temperature": request.temperature,
            # Required by this API rather than optional, unlike the others.
            "max_tokens": request.max_tokens,
        }
        if request.system:
            body["system"] = request.system
        return self._client.build_request(
            "POST", f"{self._BASE}/messages", json=body, headers=self._headers()
        )

    def parse_response(self, payload: dict[str, Any]) -> tuple[str, int | None, int | None]:
        blocks = payload.get("content") or []
        text = "".join(block.get("text", "") for block in blocks if block.get("type") == "text")
        usage = payload.get("usage", {})
        return text, usage.get("input_tokens"), usage.get("output_tokens")

    async def health(self) -> bool:
        try:
            # No cheap GET probe exists, so a 1-token generation is the
            # smallest honest reachability check.
            response = await self._client.post(
                f"{self._BASE}/messages",
                json={
                    "model": self.model,
                    "max_tokens": 1,
                    "messages": [{"role": "user", "content": "ping"}],
                },
                headers=self._headers(),
                timeout=10.0,
            )
            return response.status_code == httpx.codes.OK
        except httpx.HTTPError:
            return False


#: Provider name → adapter. The only place the mapping exists.
PROVIDER_REGISTRY: Final[dict[str, type[LLMProvider]]] = {
    OllamaProvider.name: OllamaProvider,
    GeminiProvider.name: GeminiProvider,
    OpenAIProvider.name: OpenAIProvider,
    AnthropicProvider.name: AnthropicProvider,
}
