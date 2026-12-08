"""Deterministic stand-in for tests, CI and offline development.

Give it a fixed dict, or a function that builds the answer from the request (for
example by looking up a synthetic bill's ground truth). Every request is recorded,
so tests can assert on what the pipeline sent.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from .base import LLMError, StructuredRequest, StructuredResponse, Usage, parse_structured_output

Responder = Callable[[StructuredRequest], dict[str, Any] | str | Exception]


class FakeLLMClient:
    provider = "fake"

    def __init__(self, responder: Responder | dict[str, Any] | None = None, model: str = "fake-model"):
        self.model = model
        self._responder = responder
        self.requests: list[StructuredRequest] = []

    def generate_structured(self, request: StructuredRequest) -> StructuredResponse:
        self.requests.append(request)
        if self._responder is None:
            raise LLMError("FakeLLMClient 沒有設定回應內容")
        answer = self._responder(request) if callable(self._responder) else self._responder
        if isinstance(answer, Exception):
            raise answer
        # A string is passed through untouched, so tests can feed malformed output.
        raw_text = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
        return StructuredResponse(
            data=parse_structured_output(raw_text, request.schema),
            raw_text=raw_text,
            provider=self.provider,
            model=self.model,
            prompt_version=request.prompt_version,
            fingerprint=request.fingerprint(self.model),
            usage=Usage(input_tokens=0, output_tokens=0),
        )
