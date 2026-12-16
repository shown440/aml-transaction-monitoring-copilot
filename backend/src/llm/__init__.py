"""Shared LLM layer. One interface, four interchangeable backends.

Consumers import from here and never from a provider module, so nothing
above this package can accidentally depend on a vendor detail.
"""

from src.llm.client import (
    CompletionRequest,
    CompletionResponse,
    LLMProvider,
    extract_json_object,
)
from src.llm.dependencies import build_http_client, build_provider
from src.llm.providers import PROVIDER_REGISTRY

__all__ = [
    "PROVIDER_REGISTRY",
    "CompletionRequest",
    "CompletionResponse",
    "LLMProvider",
    "build_http_client",
    "build_provider",
    "extract_json_object",
]
