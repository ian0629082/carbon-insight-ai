"""Answers with a model output recorded earlier, instead of calling the model.

Used for the built-in sample bills (answers recorded once, shipped with the app) and
for a file uploaded again (the earlier answer to the identical request). The recorded
text still goes through the same parsing, rule checks and reconciliation as a live
answer, so a change to the checks applies to replayed results too.
"""

from __future__ import annotations

from .base import LLMUnavailable, StructuredRequest, StructuredResponse, Usage, parse_structured_output


class ReplayClient:
    def __init__(self, raw_text: str, *, provider: str, model: str, prompt_version: str):
        self.raw_text = raw_text
        self.provider = provider
        self.model = model
        self.prompt_version = prompt_version

    def generate_structured(self, request: StructuredRequest) -> StructuredResponse:
        # An answer to an older prompt or schema may not fit the current one.
        if request.prompt_version != self.prompt_version:
            raise LLMUnavailable(
                f"預先記錄的結果來自 prompt {self.prompt_version}，目前是 {request.prompt_version}，需要重新抽取"
            )
        return StructuredResponse(
            data=parse_structured_output(self.raw_text, request.schema),
            raw_text=self.raw_text,
            provider=self.provider,
            model=self.model,
            prompt_version=self.prompt_version,
            fingerprint=request.fingerprint(self.model),
            usage=Usage(),  # nothing was spent on this request
            latency_ms=0,
        )
