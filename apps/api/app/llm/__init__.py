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
from .embeddings import (
    CachedEmbeddingClient,
    EmbeddingClient,
    EmbeddingResponse,
    FakeEmbeddingClient,
    OpenAIEmbeddingClient,
)
from .fake import FakeLLMClient
from .openai_client import OpenAIClient
from .replay import ReplayClient

__all__ = [
    "CachedEmbeddingClient",
    "EmbeddingClient",
    "EmbeddingResponse",
    "FakeEmbeddingClient",
    "FakeLLMClient",
    "ImageInput",
    "LLMClient",
    "LLMError",
    "LLMResponseError",
    "LLMUnavailable",
    "OpenAIClient",
    "OpenAIEmbeddingClient",
    "ReplayClient",
    "StructuredRequest",
    "StructuredResponse",
    "Usage",
    "create_embedding_client",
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


def create_embedding_client(provider: str | None = None) -> EmbeddingClient:
    """Builds the embedding client for LLM_PROVIDER. Raises LLMUnavailable when it is not configured."""
    provider = (provider or config.LLM_PROVIDER).lower()
    if provider == "openai":
        return OpenAIEmbeddingClient(
            config.OPENAI_API_KEY,
            config.OPENAI_EMBEDDING_MODEL,
            config.EMBEDDING_DIMENSIONS,
            timeout=config.LLM_TIMEOUT_SECONDS,
        )
    if provider == "fake":
        return FakeEmbeddingClient(config.EMBEDDING_DIMENSIONS)
    raise LLMUnavailable(f"不支援的 LLM_PROVIDER：{provider}")
