"""OpenAI implementation of `LLMClient`, using the Responses API with Structured Outputs."""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from .base import (
    LLMResponseError,
    LLMUnavailable,
    StructuredRequest,
    StructuredResponse,
    Usage,
    parse_structured_output,
)


class OpenAIClient:
    provider = "openai"

    def __init__(
        self,
        api_key: str | None,
        model: str | None,
        *,
        timeout: float = 60.0,
        max_retries: int = 2,
        sdk_client: Any | None = None,
    ):
        """`sdk_client` lets tests inject a stub instead of `openai.OpenAI`."""
        if not model:
            raise LLMUnavailable("OPENAI_MODEL 未設定")
        self.model = model
        if sdk_client is not None:
            self._sdk = sdk_client
            return
        if not api_key:
            raise LLMUnavailable("OPENAI_API_KEY 未設定")
        import openai  # imported lazily so the app starts without the SDK configured

        self._sdk = openai.OpenAI(api_key=api_key, timeout=timeout, max_retries=max_retries)

    def _payload(self, request: StructuredRequest) -> dict[str, Any]:
        content: list[dict[str, Any]] = [{"type": "input_text", "text": request.user_text}]
        content += [
            {"type": "input_image", "image_url": image.data_url(), "detail": "high"} for image in request.images
        ]
        payload: dict[str, Any] = {
            "model": self.model,
            "instructions": request.instructions,
            "input": [{"role": "user", "content": content}],
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": request.schema_name,
                    "schema": request.schema,
                    "strict": True,
                }
            },
            # Uploaded bills may contain personal data: do not keep them on the provider side.
            "store": False,
        }
        if request.max_output_tokens:
            payload["max_output_tokens"] = request.max_output_tokens
        return payload

    def generate_structured(self, request: StructuredRequest) -> StructuredResponse:
        started = time.perf_counter()
        with translate_openai_errors():
            response = self._sdk.responses.create(**self._payload(request))
        latency_ms = int((time.perf_counter() - started) * 1000)

        if getattr(response, "status", "completed") == "incomplete":
            details = getattr(response, "incomplete_details", None)
            reason = getattr(details, "reason", None) or "unknown"
            raise LLMResponseError(f"模型輸出不完整（{reason}）", getattr(response, "output_text", None))
        refusal = _find_refusal(response)
        if refusal is not None:
            raise LLMResponseError(f"模型拒絕回答：{refusal}", refusal)

        raw_text = response.output_text or ""
        usage = getattr(response, "usage", None)
        return StructuredResponse(
            data=parse_structured_output(raw_text, request.schema),
            raw_text=raw_text,
            provider=self.provider,
            model=getattr(response, "model", None) or self.model,
            prompt_version=request.prompt_version,
            fingerprint=request.fingerprint(self.model),
            usage=Usage(
                input_tokens=getattr(usage, "input_tokens", 0) or 0,
                output_tokens=getattr(usage, "output_tokens", 0) or 0,
            ),
            latency_ms=latency_ms,
        )


@contextmanager
def translate_openai_errors() -> Iterator[None]:
    """Maps SDK exceptions to the app's LLMError types (shared by every OpenAI call)."""
    import openai

    try:
        yield
    except (openai.AuthenticationError, openai.PermissionDeniedError) as exc:
        raise LLMUnavailable(f"OpenAI 拒絕存取：{exc.__class__.__name__}") from exc
    except (openai.APIConnectionError, openai.RateLimitError, openai.InternalServerError) as exc:
        raise LLMUnavailable(f"OpenAI 暫時無法使用：{exc.__class__.__name__}") from exc
    except openai.OpenAIError as exc:
        raise LLMResponseError(f"OpenAI 請求失敗：{exc.__class__.__name__}") from exc


def _find_refusal(response: Any) -> str | None:
    for item in getattr(response, "output", None) or []:
        if getattr(item, "type", None) != "message":
            continue
        for part in getattr(item, "content", None) or []:
            if getattr(part, "type", None) == "refusal":
                return getattr(part, "refusal", "") or ""
    return None
