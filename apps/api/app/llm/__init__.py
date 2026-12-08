"""LLM access for the app. Import from here, not from the provider modules."""

from __future__ import annotations

from app import config

from .base import (
    ImageInput,
    LLMClient,
    LLMError,
    LLMResponseError,
    LLMUnavailable,
    StructuredRequest,
    StructuredResponse,
    Usage,
)
from .fake import FakeLLMClient
from .openai_client import OpenAIClient
from .replay import ReplayClient

__all__ = [
    "FakeLLMClient",
    "ImageInput",
    "LLMClient",
    "LLMError",
    "LLMResponseError",
    "LLMUnavailable",
    "OpenAIClient",
    "ReplayClient",
    "StructuredRequest",
    "StructuredResponse",
    "Usage",
    "create_llm_client",
]


def create_llm_client(provider: str | None = None) -> LLMClient:
    """Builds the client selected by LLM_PROVIDER. Raises LLMUnavailable when it is not configured."""
    provider = (provider or config.LLM_PROVIDER).lower()
    if provider == "openai":
        return OpenAIClient(config.OPENAI_API_KEY, config.OPENAI_MODEL, timeout=config.LLM_TIMEOUT_SECONDS)
    if provider == "fake":
        return FakeLLMClient()
    raise LLMUnavailable(f"不支援的 LLM_PROVIDER：{provider}")
