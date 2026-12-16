"""LLM adapter tests, driven by a mock HTTP transport.

No network, no API key, no model. ``httpx.MockTransport`` lets the real
request builders and response parsers run against canned replies, so what
is tested is the actual adapter code rather than a stub of it.

This is a dividend of speaking the providers' HTTP APIs directly instead
of through four vendor SDKs: there is one transport to mock, not four
libraries to monkey-patch.
"""

from __future__ import annotations

import httpx
import pytest

from src.exceptions import ConfigurationError, LLMUnavailableError
from src.llm import CompletionRequest, build_provider, extract_json_object
from src.llm.providers import (
    AnthropicProvider,
    GeminiProvider,
    OllamaProvider,
    OpenAIProvider,
)


def transport(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler), timeout=5.0)


def ollama_reply(content: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={"message": {"content": content}, "prompt_eval_count": 120, "eval_count": 80},
    )


class TestOllamaAdapter:
    async def test_parses_a_completion(self, settings):
        client = transport(lambda request: ollama_reply("Structuring is deliberate splitting."))
        provider = OllamaProvider(settings, client)
        response = await provider.complete(CompletionRequest(prompt="explain"))
        assert response.text == "Structuring is deliberate splitting."
        assert response.provider == "ollama"
        assert response.prompt_tokens == 120
        assert response.model_id.startswith("ollama:")
        await client.aclose()

    async def test_requests_a_non_streaming_response(self, settings):
        """A single document is simpler to guardrail than a token stream."""
        captured: dict = {}

        def handler(request: httpx.Request) -> httpx.Response:
            import json

            captured.update(json.loads(request.content))
            return ollama_reply("ok")

        client = transport(handler)
        await OllamaProvider(settings, client).complete(CompletionRequest(prompt="x"))
        assert captured["stream"] is False
        assert captured["model"] == settings.ollama_model
        await client.aclose()

    async def test_system_prompt_is_sent_as_a_system_message(self, settings):
        captured: dict = {}

        def handler(request: httpx.Request) -> httpx.Response:
            import json

            captured.update(json.loads(request.content))
            return ollama_reply("ok")

        client = transport(handler)
        await OllamaProvider(settings, client).complete(
            CompletionRequest(prompt="draft", system="You are an analyst.")
        )
        assert captured["messages"][0] == {"role": "system", "content": "You are an analyst."}
        await client.aclose()

    async def test_health_requires_the_model_to_be_installed(self, settings):
        """Reachable is not enough: a missing model fails every narrative."""
        reachable_without_model = transport(
            lambda request: httpx.Response(200, json={"models": [{"name": "other-model:7b"}]})
        )
        assert await OllamaProvider(settings, reachable_without_model).health() is False
        await reachable_without_model.aclose()

        with_model = transport(
            lambda request: httpx.Response(200, json={"models": [{"name": settings.ollama_model}]})
        )
        assert await OllamaProvider(settings, with_model).health() is True
        await with_model.aclose()

    async def test_health_is_false_when_unreachable(self, settings):
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("refused", request=request)

        client = transport(handler)
        assert await OllamaProvider(settings, client).health() is False
        await client.aclose()


class TestCloudAdapters:
    async def test_gemini_parses_its_response_shape(self, settings):
        configured = settings.model_copy(update={"gemini_api_key": "test-key"})
        client = transport(
            lambda request: httpx.Response(
                200,
                json={
                    "candidates": [{"content": {"parts": [{"text": "Narrative text."}]}}],
                    "usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 30},
                },
            )
        )
        response = await GeminiProvider(configured, client).complete(CompletionRequest(prompt="x"))
        assert response.text == "Narrative text."
        assert response.completion_tokens == 30
        await client.aclose()

    async def test_gemini_sends_the_key_in_a_header_not_the_query(self, settings):
        """A query string reaches access logs and proxy caches."""
        configured = settings.model_copy(update={"gemini_api_key": "secret-key"})
        captured: dict = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["url"] = str(request.url)
            captured["header"] = request.headers.get("x-goog-api-key")
            return httpx.Response(
                200, json={"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}
            )

        client = transport(handler)
        await GeminiProvider(configured, client).complete(CompletionRequest(prompt="x"))
        assert captured["header"] == "secret-key"
        assert "secret-key" not in captured["url"]
        await client.aclose()

    async def test_openai_parses_its_response_shape(self, settings):
        configured = settings.model_copy(update={"openai_api_key": "test-key"})
        client = transport(
            lambda request: httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": "Draft."}}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 5},
                },
            )
        )
        response = await OpenAIProvider(configured, client).complete(CompletionRequest(prompt="x"))
        assert response.text == "Draft."
        await client.aclose()

    async def test_anthropic_parses_its_response_shape(self, settings):
        configured = settings.model_copy(update={"anthropic_api_key": "test-key"})
        client = transport(
            lambda request: httpx.Response(
                200,
                json={
                    "content": [{"type": "text", "text": "Draft."}],
                    "usage": {"input_tokens": 10, "output_tokens": 5},
                },
            )
        )
        response = await AnthropicProvider(configured, client).complete(
            CompletionRequest(prompt="x")
        )
        assert response.text == "Draft."
        await client.aclose()

    @pytest.mark.parametrize(
        ("adapter", "key_field"),
        [
            (GeminiProvider, "gemini_api_key"),
            (OpenAIProvider, "openai_api_key"),
            (AnthropicProvider, "anthropic_api_key"),
        ],
    )
    async def test_missing_api_key_fails_fast(self, settings, adapter, key_field):
        """At construction, not on the first narrative hours later."""
        client = transport(lambda request: httpx.Response(200, json={}))
        with pytest.raises(ConfigurationError, match=key_field.upper()):
            adapter(settings.model_copy(update={key_field: ""}), client)
        await client.aclose()


class TestRetryAndFailure:
    async def test_retries_a_retryable_status_then_succeeds(self, settings):
        attempts = {"count": 0}

        def handler(request: httpx.Request) -> httpx.Response:
            attempts["count"] += 1
            if attempts["count"] < 3:
                return httpx.Response(503, json={"error": "overloaded"})
            return ollama_reply("recovered")

        client = transport(handler)
        provider = OllamaProvider(settings.model_copy(update={"llm_max_retries": 3}), client)
        response = await provider.complete(CompletionRequest(prompt="x"))
        assert response.text == "recovered"
        assert attempts["count"] == 3
        await client.aclose()

    async def test_raises_after_exhausting_retries(self, settings):
        client = transport(lambda request: httpx.Response(503, json={}))
        provider = OllamaProvider(settings.model_copy(update={"llm_max_retries": 1}), client)
        with pytest.raises(LLMUnavailableError):
            await provider.complete(CompletionRequest(prompt="x"))
        await client.aclose()

    async def test_does_not_retry_a_client_error(self, settings):
        """A 400 will not fix itself; retrying only wastes latency."""
        attempts = {"count": 0}

        def handler(request: httpx.Request) -> httpx.Response:
            attempts["count"] += 1
            return httpx.Response(400, json={"error": "bad request"})

        client = transport(handler)
        provider = OllamaProvider(settings.model_copy(update={"llm_max_retries": 3}), client)
        with pytest.raises(LLMUnavailableError):
            await provider.complete(CompletionRequest(prompt="x"))
        assert attempts["count"] == 1
        await client.aclose()

    async def test_empty_completion_is_an_error(self, settings):
        """An empty draft is a failure, not a narrative."""
        client = transport(lambda request: ollama_reply("   "))
        provider = OllamaProvider(settings.model_copy(update={"llm_max_retries": 0}), client)
        with pytest.raises(LLMUnavailableError):
            await provider.complete(CompletionRequest(prompt="x"))
        await client.aclose()

    async def test_connection_error_becomes_llm_unavailable(self, settings):
        """Translated, so callers handle one exception type and degrade."""

        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("refused", request=request)

        client = transport(handler)
        provider = OllamaProvider(settings.model_copy(update={"llm_max_retries": 0}), client)
        with pytest.raises(LLMUnavailableError):
            await provider.complete(CompletionRequest(prompt="x"))
        await client.aclose()


class TestJsonExtraction:
    @pytest.mark.parametrize(
        "raw",
        [
            '{"typology": "structuring"}',
            '```json\n{"typology": "structuring"}\n```',
            '```\n{"typology": "structuring"}\n```',
            'Here is the JSON:\n{"typology": "structuring"}',
            '{"typology": "structuring"}\n\nLet me know if you need more.',
        ],
    )
    def test_recovers_json_from_common_model_habits(self, raw):
        """Models wrap JSON in fences and add preamble even when told not to.

        Repairing that locally costs microseconds; a retry costs a full
        inference, so extraction is tolerant by design.
        """
        assert extract_json_object(raw)["typology"] == "structuring"

    def test_raises_when_there_is_no_object(self):
        with pytest.raises(LLMUnavailableError, match="did not return a JSON object"):
            extract_json_object("I cannot help with that request.")

    def test_a_bare_array_is_not_accepted(self):
        """The contract is an object; an array means the model ignored it."""
        with pytest.raises(LLMUnavailableError):
            extract_json_object('["structuring"]')

    async def test_complete_json_forces_zero_temperature(self, settings):
        """Structured extraction must not vary between runs."""
        captured: dict = {}

        def handler(request: httpx.Request) -> httpx.Response:
            import json

            captured.update(json.loads(request.content))
            return ollama_reply('{"typology": "structuring", "confidence": 0.9}')

        client = transport(handler)
        data = await OllamaProvider(settings, client).complete_json(
            CompletionRequest(prompt="classify", temperature=0.9)
        )
        assert data["typology"] == "structuring"
        assert captured["options"]["temperature"] == 0.0
        await client.aclose()


class TestFactory:
    def test_unknown_provider_is_rejected(self, settings):
        client = httpx.AsyncClient()
        with pytest.raises(ConfigurationError, match="Unknown LLM_PROVIDER"):
            build_provider(settings, client, provider_name="llama-cpp")

    def test_builds_the_configured_provider(self, settings):
        client = httpx.AsyncClient()
        provider = build_provider(settings, client, provider_name="ollama")
        assert isinstance(provider, OllamaProvider)


class TestAcceleratorConfiguration:
    """CPU vs GPU placement, as selected from ``.env``.

    These assert on the JSON that leaves the process, not on the settings
    object, because the settings being right is worthless if the options
    never reach the request body — which is exactly the bug class this
    guards against.

    What these cannot test: whether the host honours the request. That is
    a property of the hardware and the server build, verified at runtime
    by ``make llm-info``, and no unit test can stand in for it.
    """

    @staticmethod
    def _sent_options(settings) -> dict:
        import json

        client = transport(lambda request: ollama_reply("x"))
        provider = OllamaProvider(settings, client)
        built = provider.build_request(CompletionRequest(prompt="draft"))
        return json.loads(built.content)["options"]

    def test_auto_sends_no_placement_hint(self, settings):
        """``auto`` must stay out of the way of the server's own detection.

        Sending ``num_gpu`` here would override hardware detection that is
        better informed than this configuration — so the key is absent,
        not zero and not 999.
        """
        scoped = settings.model_copy(update={"llm_accelerator": "auto", "llm_gpu_layers": None})
        options = self._sent_options(scoped)
        assert "num_gpu" not in options

    def test_cpu_forces_zero_offload(self, settings):
        scoped = settings.model_copy(update={"llm_accelerator": "cpu", "llm_gpu_layers": None})
        assert self._sent_options(scoped)["num_gpu"] == 0

    def test_gpu_requests_every_layer(self, settings):
        scoped = settings.model_copy(update={"llm_accelerator": "gpu", "llm_gpu_layers": None})
        assert self._sent_options(scoped)["num_gpu"] == 999

    def test_explicit_layer_count_overrides_the_mode(self, settings):
        """A partial offload is a real answer that ``gpu``/``cpu`` cannot express.

        On a GPU too small for the whole model, "20 layers" is the correct
        configuration, so the specific instruction has to win over the
        coarse one rather than being silently discarded.
        """
        scoped = settings.model_copy(update={"llm_accelerator": "cpu", "llm_gpu_layers": 20})
        assert self._sent_options(scoped)["num_gpu"] == 20

    def test_zero_layers_is_honoured_not_treated_as_unset(self, settings):
        """``0`` is a decision ("CPU only"), not a missing value.

        The usual falsy-check bug would drop it and silently fall back to
        GPU placement, so this pins the distinction.
        """
        scoped = settings.model_copy(update={"llm_accelerator": "gpu", "llm_gpu_layers": 0})
        options = self._sent_options(scoped)
        assert options["num_gpu"] == 0

    def test_sampling_options_survive_the_merge(self, settings):
        """Placement keys must never shadow what the caller asked for.

        Temperature and token budget change the *output*; accelerator keys
        change only *where it runs*. A merge that let one overwrite the
        other would turn a performance setting into a behaviour change.
        """
        scoped = settings.model_copy(
            update={"llm_accelerator": "gpu", "llm_num_ctx": 8192, "llm_cpu_threads": 8}
        )
        options = self._sent_options(scoped)
        assert options["num_ctx"] == 8192
        assert options["num_thread"] == 8
        assert "temperature" in options
        assert "num_predict" in options

    def test_unset_knobs_are_omitted_entirely(self, settings):
        """Absent means "runtime default" — not a guessed value."""
        scoped = settings.model_copy(
            update={
                "llm_accelerator": "auto",
                "llm_gpu_layers": None,
                "llm_cpu_threads": None,
                "llm_num_ctx": None,
                "llm_main_gpu": 0,
                "llm_low_vram": False,
                "llm_flash_attention": False,
            }
        )
        options = self._sent_options(scoped)
        for key in ("num_gpu", "num_thread", "num_ctx", "main_gpu", "low_vram", "flash_attention"):
            assert key not in options

    @pytest.mark.parametrize("blank", ["", "   "])
    def test_blank_env_value_means_runtime_default(self, blank):
        """Clearing a knob in ``.env`` must not break startup.

        ``LLM_GPU_LAYERS=`` arrives as an empty string. Rejecting it would
        mean an operator emptying a value to restore the default instead
        takes the API down on its next boot.
        """
        from src.config import Settings

        scoped = Settings(
            _env_file=None,
            jwt_secret_key="k" * 32,
            llm_gpu_layers=blank,
            llm_cpu_threads=blank,
            llm_num_ctx=blank,
        )
        assert scoped.llm_gpu_layers is None
        assert scoped.llm_cpu_threads is None
        assert scoped.llm_num_ctx is None
        assert scoped.llm_runtime_options == {}

    def test_main_gpu_is_only_sent_when_non_default(self, settings):
        """Device index matters on a multi-GPU host and nowhere else."""
        single = settings.model_copy(update={"llm_main_gpu": 0})
        assert "main_gpu" not in self._sent_options(single)
        multi = settings.model_copy(update={"llm_main_gpu": 1})
        assert self._sent_options(multi)["main_gpu"] == 1

    def test_summary_describes_a_request_not_a_fact(self, settings):
        """The wording is load-bearing: the server decides, not this config."""
        auto = settings.model_copy(update={"llm_accelerator": "auto", "llm_gpu_layers": None})
        assert "detects" in auto.llm_accelerator_summary
        explicit = settings.model_copy(update={"llm_gpu_layers": 20})
        assert "requested" in explicit.llm_accelerator_summary

    def test_accelerator_rejects_an_unknown_mode(self):
        """A typo must fail at boot, not quietly run on the wrong device."""
        from pydantic import ValidationError

        from src.config import Settings

        with pytest.raises(ValidationError):
            Settings(_env_file=None, jwt_secret_key="k" * 32, llm_accelerator="metal")

    def test_cloud_providers_ignore_accelerator_settings(self, settings):
        """Placement is meaningless for a hosted API and must not leak into it.

        Sending ``num_gpu`` to Anthropic or OpenAI would at best be
        ignored and at worst rejected, so this pins that the options stay
        local to the local provider.
        """
        import json

        scoped = settings.model_copy(
            update={
                "llm_accelerator": "cpu",
                "anthropic_api_key": "sk-test",
                "openai_api_key": "sk-test",
            }
        )
        client = transport(lambda request: httpx.Response(200, json={}))
        for provider_cls in (AnthropicProvider, OpenAIProvider):
            built = provider_cls(scoped, client).build_request(CompletionRequest(prompt="draft"))
            body = json.dumps(json.loads(built.content))
            assert "num_gpu" not in body
