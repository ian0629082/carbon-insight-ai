"""Provider-neutral interface for LLM calls.

The rest of the app depends only on `LLMClient`, never on a vendor SDK, so that
- tests and CI run against `FakeLLMClient` without network access or cost;
- the model or provider can change without touching the extraction pipeline;
- every call returns the metadata needed for an audit trail (model, prompt version,
  raw output, token usage) and a fingerprint usable as a cache key.
"""

from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

IMAGE_MEDIA_TYPES = frozenset({"image/png", "image/jpeg", "image/webp", "image/gif"})


class LLMError(Exception):
    """Base class for every failure surfaced by an LLM client."""


class LLMUnavailable(LLMError):
    """The client is not configured (e.g. no API key) or the provider cannot be reached."""


class LLMResponseError(LLMError):
    """The model answered, but not with usable structured data (refusal, truncation, bad JSON)."""

    def __init__(self, message: str, raw_text: str | None = None):
        super().__init__(message)
        self.raw_text = raw_text


@dataclass(frozen=True)
class ImageInput:
    data: bytes
    media_type: str

    def __post_init__(self) -> None:
        if self.media_type not in IMAGE_MEDIA_TYPES:
            raise ValueError(f"unsupported image type: {self.media_type}")

    def data_url(self) -> str:
        return f"data:{self.media_type};base64,{base64.b64encode(self.data).decode('ascii')}"


@dataclass(frozen=True)
class StructuredRequest:
    """One call that must return JSON matching `schema`.

    `schema` should follow the strict subset of JSON Schema that providers enforce:
    every property listed in `required` and `additionalProperties: false` on objects
    (use a nullable type for optional values).
    """

    task: str  # e.g. "bill_extraction"; used in logs and cache keys
    prompt_version: str  # bump whenever instructions or schema change
    instructions: str
    user_text: str
    schema_name: str
    schema: dict[str, Any]
    images: tuple[ImageInput, ...] = ()
    max_output_tokens: int | None = None

    def fingerprint(self, model: str) -> str:
        """Stable hash of everything that can change the answer; identical requests share it."""
        digest = hashlib.sha256()
        header = {
            "model": model,
            "task": self.task,
            "prompt_version": self.prompt_version,
            "instructions": self.instructions,
            "user_text": self.user_text,
            "schema_name": self.schema_name,
            "schema": self.schema,
        }
        digest.update(json.dumps(header, sort_keys=True, ensure_ascii=False).encode("utf-8"))
        for image in self.images:
            digest.update(image.media_type.encode("ascii"))
            digest.update(hashlib.sha256(image.data).digest())
        return digest.hexdigest()


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True)
class StructuredResponse:
    data: dict[str, Any]
    raw_text: str  # exactly what the model returned, kept for the audit trail
    provider: str
    model: str  # model id reported by the provider (may be more specific than requested)
    prompt_version: str
    fingerprint: str
    usage: Usage = field(default_factory=Usage)
    latency_ms: int = 0


@runtime_checkable
class LLMClient(Protocol):
    provider: str
    model: str

    def generate_structured(self, request: StructuredRequest) -> StructuredResponse: ...


def parse_structured_output(raw_text: str, schema: dict[str, Any]) -> dict[str, Any]:
    """Parses model output and checks the top-level shape.

    Providers with strict mode already enforce the full schema; this is a cheap guard
    that also covers providers or fakes without it.
    """
    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise LLMResponseError(f"model output is not valid JSON: {exc.msg}", raw_text) from exc
    if not isinstance(data, dict):
        raise LLMResponseError("model output must be a JSON object", raw_text)
    missing = [key for key in schema.get("required", []) if key not in data]
    if missing:
        raise LLMResponseError(f"model output is missing required keys: {', '.join(missing)}", raw_text)
    return data
