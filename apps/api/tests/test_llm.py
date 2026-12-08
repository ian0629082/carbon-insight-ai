"""LLMClient abstraction: no test here touches the network."""

import base64
import json
from types import SimpleNamespace

import httpx
import openai
import pytest

from app import config
from app.llm import (
    FakeLLMClient,
    ImageInput,
    LLMClient,
    LLMResponseError,
    LLMUnavailable,
    OpenAIClient,
    StructuredRequest,
    create_llm_client,
)

SCHEMA = {
    "type": "object",
    "properties": {"quantity": {"type": "number"}, "unit": {"type": ["string", "null"]}},
    "required": ["quantity", "unit"],
    "additionalProperties": False,
}
PNG = ImageInput(b"\x89PNG fake bytes", "image/png")


def make_request(**overrides) -> StructuredRequest:
    values = dict(
        task="bill_extraction",
        prompt_version="v1",
        instructions="Extract the activity data.",
        user_text="Read this bill.",
        schema_name="bill",
        schema=SCHEMA,
        images=(PNG,),
    )
    values.update(overrides)
    return StructuredRequest(**values)


class StubResponses:
    def __init__(self, result):
        self.result = result
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def stub_response(text="", *, status="completed", output=None, reason=None):
    return SimpleNamespace(
        status=status,
        incomplete_details=SimpleNamespace(reason=reason) if reason else None,
        output=output or [],
        output_text=text,
        model="gpt-test-2026-01-01",
        usage=SimpleNamespace(input_tokens=1200, output_tokens=80),
    )


def openai_client(result) -> tuple[OpenAIClient, StubResponses]:
    responses = StubResponses(result)
    return OpenAIClient(None, "gpt-test", sdk_client=SimpleNamespace(responses=responses)), responses


# --- request / fingerprint ---------------------------------------------------------------


def test_fingerprint_is_stable_and_covers_inputs():
    base = make_request().fingerprint("m")
    assert base == make_request().fingerprint("m")
    assert base != make_request().fingerprint("other-model")
    assert base != make_request(prompt_version="v2").fingerprint("m")
    assert base != make_request(images=(ImageInput(b"other", "image/png"),)).fingerprint("m")
    assert base != make_request(images=()).fingerprint("m")


def test_image_input_rejects_unknown_types_and_builds_data_url():
    with pytest.raises(ValueError):
        ImageInput(b"x", "application/pdf")
    url = PNG.data_url()
    assert url.startswith("data:image/png;base64,")
    assert base64.b64decode(url.split(",", 1)[1]) == PNG.data


# --- fake client ------------------------------------------------------------------------


def test_fake_client_returns_answer_and_records_requests():
    client = FakeLLMClient({"quantity": 12.5, "unit": "kWh"})
    assert isinstance(client, LLMClient)
    result = client.generate_structured(make_request())
    assert result.data == {"quantity": 12.5, "unit": "kWh"}
    assert json.loads(result.raw_text) == result.data
    assert result.provider == "fake" and result.prompt_version == "v1"
    assert result.fingerprint == make_request().fingerprint("fake-model")
    assert client.requests == [make_request()]


def test_fake_client_can_answer_per_request_and_raise():
    client = FakeLLMClient(lambda req: {"quantity": len(req.images), "unit": None})
    assert client.generate_structured(make_request(images=(PNG, PNG))).data["quantity"] == 2
    failing = FakeLLMClient(LLMUnavailable("down"))
    with pytest.raises(LLMUnavailable):
        failing.generate_structured(make_request())


@pytest.mark.parametrize(
    ("answer", "message"),
    [("not json", "not valid JSON"), ("[1, 2]", "JSON object"), ({"quantity": 1}, "missing required keys: unit")],
)
def test_malformed_output_is_rejected_with_raw_text(answer, message):
    with pytest.raises(LLMResponseError, match=message) as info:
        FakeLLMClient(answer).generate_structured(make_request())
    assert info.value.raw_text is not None


# --- OpenAI client ------------------------------------------------------------------------


def test_openai_client_sends_strict_schema_and_image():
    client, responses = openai_client(stub_response('{"quantity": 3, "unit": "L"}'))
    result = client.generate_structured(make_request(max_output_tokens=500))

    payload = responses.calls[0]
    assert payload["model"] == "gpt-test"
    assert payload["instructions"] == "Extract the activity data."
    assert payload["store"] is False
    assert payload["max_output_tokens"] == 500
    assert payload["text"]["format"] == {"type": "json_schema", "name": "bill", "schema": SCHEMA, "strict": True}
    content = payload["input"][0]["content"]
    assert content[0] == {"type": "input_text", "text": "Read this bill."}
    assert content[1]["type"] == "input_image" and content[1]["image_url"] == PNG.data_url()

    assert result.data == {"quantity": 3, "unit": "L"}
    assert result.model == "gpt-test-2026-01-01"
    assert (result.usage.input_tokens, result.usage.output_tokens) == (1200, 80)
    assert result.fingerprint == make_request(max_output_tokens=500).fingerprint("gpt-test")
    assert result.latency_ms >= 0


def test_openai_client_reports_refusal_and_truncation():
    refusal = SimpleNamespace(type="message", content=[SimpleNamespace(type="refusal", refusal="cannot help")])
    client, _ = openai_client(stub_response(output=[refusal]))
    with pytest.raises(LLMResponseError, match="cannot help"):
        client.generate_structured(make_request())

    client, _ = openai_client(stub_response('{"quantity": ', status="incomplete", reason="max_output_tokens"))
    with pytest.raises(LLMResponseError, match="max_output_tokens"):
        client.generate_structured(make_request())


def _status_error(cls, code):
    request = httpx.Request("POST", "https://api.openai.com/v1/responses")
    return cls("error", response=httpx.Response(code, request=request), body=None)


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (_status_error(openai.AuthenticationError, 401), LLMUnavailable),
        (_status_error(openai.RateLimitError, 429), LLMUnavailable),
        (openai.APIConnectionError(request=httpx.Request("POST", "https://api.openai.com")), LLMUnavailable),
        (_status_error(openai.BadRequestError, 400), LLMResponseError),
    ],
)
def test_openai_errors_map_to_llm_errors(error, expected):
    client, _ = openai_client(error)
    with pytest.raises(expected):
        client.generate_structured(make_request())


# --- factory --------------------------------------------------------------------------------


def test_factory_requires_key_and_model_for_openai(monkeypatch):
    monkeypatch.setattr(config, "OPENAI_API_KEY", None)
    monkeypatch.setattr(config, "OPENAI_MODEL", "gpt-test")
    with pytest.raises(LLMUnavailable, match="OPENAI_API_KEY"):
        create_llm_client("openai")
    monkeypatch.setattr(config, "OPENAI_API_KEY", "sk-test-not-real")
    monkeypatch.setattr(config, "OPENAI_MODEL", None)
    with pytest.raises(LLMUnavailable, match="OPENAI_MODEL"):
        create_llm_client("openai")


def test_factory_builds_configured_client(monkeypatch):
    monkeypatch.setattr(config, "OPENAI_API_KEY", "sk-test-not-real")
    monkeypatch.setattr(config, "OPENAI_MODEL", "gpt-test")
    assert isinstance(create_llm_client("openai"), OpenAIClient)
    assert isinstance(create_llm_client("fake"), FakeLLMClient)
    with pytest.raises(LLMUnavailable, match="不支援"):
        create_llm_client("other")
