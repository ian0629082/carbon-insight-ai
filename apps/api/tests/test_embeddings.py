"""Embedding clients: no test here touches the network."""

import math
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import httpx
import openai
import pytest

from app import config
from app.llm import (
    CachedEmbeddingClient,
    EmbeddingClient,
    FakeEmbeddingClient,
    LLMResponseError,
    LLMUnavailable,
    OpenAIEmbeddingClient,
    create_embedding_client,
)

DIMS = 8


def cosine(a, b):
    return sum(x * y for x, y in zip(a, b, strict=True))


class StubEmbeddings:
    """Stands in for `openai.OpenAI().embeddings`; returns vectors in reverse order to
    check that the client sorts them by `index`."""

    def __init__(self, dims=DIMS, error=None, drop_last=False):
        self.dims = dims
        self.error = error
        self.drop_last = drop_last
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        texts = kwargs["input"]
        data = [SimpleNamespace(index=i, embedding=[float(len(t))] * self.dims) for i, t in enumerate(texts)]
        if self.drop_last:
            data = data[:-1]
        return SimpleNamespace(
            data=list(reversed(data)),
            model="text-embedding-3-small-stub",
            usage=SimpleNamespace(prompt_tokens=len(texts) * 3),
        )


def openai_client(stub, **kwargs):
    return OpenAIEmbeddingClient(
        None, "text-embedding-3-small", DIMS, sdk_client=SimpleNamespace(embeddings=stub), **kwargs
    )


# --- FakeEmbeddingClient -------------------------------------------------------------


def test_fake_vectors_are_deterministic_and_normalised():
    client = FakeEmbeddingClient(64)
    first = client.embed(["柴油 固定燃燒"]).vectors[0]
    assert first == FakeEmbeddingClient(64).embed(["柴油 固定燃燒"]).vectors[0]
    assert len(first) == 64
    assert math.isclose(math.sqrt(sum(v * v for v in first)), 1.0)


def test_fake_vectors_rank_shared_wording_higher():
    client = FakeEmbeddingClient(config.EMBEDDING_DIMENSIONS)
    query, close, far = client.embed(["發電機使用柴油", "固定式發電機的柴油用量", "外購電力的排放係數"]).vectors
    assert cosine(query, close) > cosine(query, far)


def test_clients_satisfy_the_protocol():
    assert isinstance(FakeEmbeddingClient(DIMS), EmbeddingClient)
    assert isinstance(openai_client(StubEmbeddings()), EmbeddingClient)
    assert isinstance(CachedEmbeddingClient(FakeEmbeddingClient(DIMS)), EmbeddingClient)


@pytest.mark.parametrize("texts, error", [(["ok", " "], ValueError), (["ok", ""], ValueError), ("一段文字", TypeError)])
def test_empty_or_unbatched_input_is_rejected(texts, error):
    with pytest.raises(error):
        FakeEmbeddingClient(DIMS).embed(texts)


# --- OpenAIEmbeddingClient -----------------------------------------------------------


def test_openai_batches_requests_and_keeps_input_order():
    stub = StubEmbeddings()
    response = openai_client(stub, batch_size=2).embed(["a", "bb", "ccc", "dddd", "eeeee"])

    assert len(stub.calls) == 3
    assert [call["input"] for call in stub.calls] == [["a", "bb"], ["ccc", "dddd"], ["eeeee"]]
    assert stub.calls[0]["model"] == "text-embedding-3-small"
    assert stub.calls[0]["dimensions"] == DIMS
    assert stub.calls[0]["encoding_format"] == "float"
    # The stub encodes each text's length, so order mistakes would show here.
    assert [v[0] for v in response.vectors] == [1.0, 2.0, 3.0, 4.0, 5.0]
    assert response.input_tokens == 15
    assert response.model == "text-embedding-3-small-stub"
    assert response.provider == "openai"


def test_openai_rejects_vectors_of_the_wrong_length():
    with pytest.raises(LLMResponseError, match="向量長度"):
        openai_client(StubEmbeddings(dims=DIMS + 1)).embed(["a"])


def test_openai_rejects_a_missing_vector():
    with pytest.raises(LLMResponseError, match="預期 2 個"):
        openai_client(StubEmbeddings(drop_last=True)).embed(["a", "b"])


def _status_error(cls, code):
    request = httpx.Request("POST", "https://api.openai.com/v1/embeddings")
    return cls("error", response=httpx.Response(code, request=request), body=None)


@pytest.mark.parametrize(
    "error, expected",
    [
        (_status_error(openai.AuthenticationError, 401), LLMUnavailable),
        (_status_error(openai.RateLimitError, 429), LLMUnavailable),
        (_status_error(openai.BadRequestError, 400), LLMResponseError),
    ],
)
def test_openai_errors_are_translated(error, expected):
    with pytest.raises(expected):
        openai_client(StubEmbeddings(error=error)).embed(["a"])


def test_openai_without_key_is_unavailable():
    with pytest.raises(LLMUnavailable):
        OpenAIEmbeddingClient(None, "text-embedding-3-small", DIMS)


# --- CachedEmbeddingClient -----------------------------------------------------------


def test_cache_skips_texts_seen_before():
    inner = FakeEmbeddingClient(DIMS)
    client = CachedEmbeddingClient(inner)
    first = client.embed(["甲", "乙"])
    second = client.embed(["乙", "丙"])

    assert inner.calls == [["甲", "乙"], ["丙"]]
    assert first.cached == 0
    assert second.cached == 1
    assert second.vectors[0] == first.vectors[1]


def test_cache_sends_repeated_texts_once():
    inner = FakeEmbeddingClient(DIMS)
    response = CachedEmbeddingClient(inner).embed(["甲", "甲", "乙"])
    assert inner.calls == [["甲", "乙"]]
    assert response.vectors[0] == response.vectors[1]


def test_memory_cache_evicts_least_recently_used():
    inner = FakeEmbeddingClient(DIMS)
    client = CachedEmbeddingClient(inner, max_entries=2)
    client.embed(["甲"])
    client.embed(["乙"])
    client.embed(["甲"])  # touch: 乙 is now the oldest
    client.embed(["丙"])  # evicts 乙
    client.embed(["甲", "乙"])
    assert inner.calls[-1] == ["乙"]


def test_file_cache_survives_a_new_client(tmp_path):
    path = tmp_path / "cache" / "embeddings.sqlite3"
    first_inner = FakeEmbeddingClient(DIMS)
    first = CachedEmbeddingClient(first_inner, path)
    vector = first.embed(["盤查作業指引"]).vectors[0]
    first.close()

    second_inner = FakeEmbeddingClient(DIMS)
    second = CachedEmbeddingClient(second_inner, path)
    response = second.embed(["盤查作業指引"])
    second.close()

    assert second_inner.calls == []
    assert response.cached == 1
    assert response.vectors[0] == pytest.approx(vector, abs=1e-6)  # stored as float32


def test_file_cache_can_be_shared_between_threads(tmp_path):
    client = CachedEmbeddingClient(FakeEmbeddingClient(DIMS), tmp_path / "embeddings.sqlite3")
    texts = [f"段落 {i % 10}" for i in range(40)]  # repeats, so threads read what others wrote
    with ThreadPoolExecutor(max_workers=4) as pool:
        vectors = list(pool.map(lambda text: client.embed([text]).vectors[0], texts))
    client.close()
    assert all(len(v) == DIMS for v in vectors)
    assert vectors[0] == pytest.approx(vectors[10], abs=1e-6)


def test_cache_keys_depend_on_the_model():
    a = CachedEmbeddingClient(FakeEmbeddingClient(DIMS, model="model-a"))
    b = CachedEmbeddingClient(FakeEmbeddingClient(DIMS, model="model-b"))
    assert a.key("同一段文字") != b.key("同一段文字")


# --- factory -------------------------------------------------------------------------


def test_factory_builds_the_fake_client():
    client = create_embedding_client("fake")
    assert isinstance(client, FakeEmbeddingClient)
    assert client.dimensions == config.EMBEDDING_DIMENSIONS


def test_factory_rejects_unknown_provider():
    with pytest.raises(LLMUnavailable):
        create_embedding_client("unknown")
