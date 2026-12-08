"""Text embeddings for retrieval (phase 3).

Kept apart from `LLMClient` on purpose: embeddings use their own model, return vectors
instead of JSON, and are called in bulk at ingest time. The rest of the app depends only
on `EmbeddingClient`, so
- tests and CI use `FakeEmbeddingClient` (no network, no cost, deterministic);
- `CachedEmbeddingClient` makes a re-ingest or an evaluation re-run free for texts
  that were embedded before.
"""

from __future__ import annotations

import hashlib
import math
import sqlite3
import struct
import threading
import time
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from .base import LLMResponseError, LLMUnavailable

# OpenAI accepts up to 2048 inputs per request; smaller batches keep each request well
# under the per-request token limit for chunks of a few hundred characters.
DEFAULT_BATCH_SIZE = 100


@dataclass(frozen=True)
class EmbeddingResponse:
    vectors: list[list[float]]  # one per input text, in input order
    provider: str
    model: str
    input_tokens: int = 0
    latency_ms: int = 0
    cached: int = 0  # how many vectors came from the cache instead of the provider


@runtime_checkable
class EmbeddingClient(Protocol):
    provider: str
    model: str
    dimensions: int

    def embed(self, texts: Sequence[str]) -> EmbeddingResponse: ...


def _check_texts(texts: Sequence[str]) -> None:
    if isinstance(texts, str):
        raise TypeError("embed() takes a sequence of texts, not a single string")
    for i, text in enumerate(texts):
        if not text or not text.strip():
            raise ValueError(f"text {i} is empty; empty strings cannot be embedded")


def _check_vectors(vectors: list[list[float]], expected_count: int, dimensions: int) -> None:
    if len(vectors) != expected_count:
        raise LLMResponseError(f"收到 {len(vectors)} 個向量，預期 {expected_count} 個")
    for vector in vectors:
        if len(vector) != dimensions:
            raise LLMResponseError(f"向量長度為 {len(vector)}，預期 {dimensions}")


class OpenAIEmbeddingClient:
    provider = "openai"

    def __init__(
        self,
        api_key: str | None,
        model: str,
        dimensions: int,
        *,
        timeout: float = 60.0,
        max_retries: int = 2,
        batch_size: int = DEFAULT_BATCH_SIZE,
        sdk_client: Any | None = None,
    ):
        """`sdk_client` lets tests inject a stub instead of `openai.OpenAI`."""
        self.model = model
        self.dimensions = dimensions
        self.batch_size = batch_size
        if sdk_client is not None:
            self._sdk = sdk_client
            return
        if not api_key:
            raise LLMUnavailable("OPENAI_API_KEY 未設定")
        import openai

        self._sdk = openai.OpenAI(api_key=api_key, timeout=timeout, max_retries=max_retries)

    def embed(self, texts: Sequence[str]) -> EmbeddingResponse:
        from .openai_client import translate_openai_errors

        _check_texts(texts)
        started = time.perf_counter()
        vectors: list[list[float]] = []
        tokens = 0
        model = self.model
        for start in range(0, len(texts), self.batch_size):
            batch = list(texts[start : start + self.batch_size])
            with translate_openai_errors():
                response = self._sdk.embeddings.create(
                    model=self.model, input=batch, dimensions=self.dimensions, encoding_format="float"
                )
            # The API documents `index`; sort by it rather than trusting the list order.
            items = sorted(response.data, key=lambda item: item.index)
            vectors += [list(item.embedding) for item in items]
            usage = getattr(response, "usage", None)
            tokens += getattr(usage, "prompt_tokens", 0) or 0
            model = getattr(response, "model", None) or model
        _check_vectors(vectors, len(texts), self.dimensions)
        return EmbeddingResponse(
            vectors=vectors,
            provider=self.provider,
            model=model,
            input_tokens=tokens,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )


class FakeEmbeddingClient:
    """Deterministic offline vectors that still behave a little like real embeddings.

    Each text is split into character bigrams (works for Chinese and English alike),
    every bigram is hashed to a position and sign, and the result is normalised. Texts
    that share wording therefore get a high cosine similarity, so retrieval tests can
    check ranking without a model. It does not understand synonyms; real retrieval
    quality is measured in the RAG evaluation, not with this client.
    """

    provider = "fake"

    def __init__(self, dimensions: int, model: str = "fake-bigram-embedding"):
        self.model = model
        self.dimensions = dimensions
        self.calls: list[list[str]] = []

    def vector(self, text: str) -> list[float]:
        normalized = "".join(text.lower().split())
        grams = [normalized[i : i + 2] for i in range(max(len(normalized) - 1, 1))]
        values = [0.0] * self.dimensions
        for gram in grams:
            digest = hashlib.sha256(gram.encode("utf-8")).digest()
            position = int.from_bytes(digest[:4], "big") % self.dimensions
            values[position] += 1.0 if digest[4] & 1 else -1.0
        norm = math.sqrt(sum(v * v for v in values)) or 1.0
        return [v / norm for v in values]

    def embed(self, texts: Sequence[str]) -> EmbeddingResponse:
        _check_texts(texts)
        self.calls.append(list(texts))
        return EmbeddingResponse(
            vectors=[self.vector(text) for text in texts], provider=self.provider, model=self.model
        )


class CachedEmbeddingClient:
    """Wraps another client and remembers vectors by (model, dimensions, text).

    With `path`, the cache is a SQLite file and survives between runs (ingest and
    evaluation scripts). Without it, an in-memory LRU of `max_entries` vectors is used,
    which suits the API: repeated demo questions skip the provider call.

    Safe to share between threads (API request workers, parallel evaluation): cache
    reads and writes take a lock; the provider call itself runs outside it.
    """

    def __init__(self, inner: EmbeddingClient, path: Path | None = None, *, max_entries: int = 1000):
        self.inner = inner
        self.provider = inner.provider
        self.model = inner.model
        self.dimensions = inner.dimensions
        self.max_entries = max_entries
        self._memory: OrderedDict[str, list[float]] = OrderedDict()
        self._db: sqlite3.Connection | None = None
        self._lock = threading.Lock()
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            self._db = sqlite3.connect(path, check_same_thread=False)
            self._db.execute("CREATE TABLE IF NOT EXISTS embeddings (key TEXT PRIMARY KEY, vector BLOB NOT NULL)")

    def key(self, text: str) -> str:
        raw = f"{self.provider}\n{self.model}\n{self.dimensions}\n{text}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _get(self, key: str) -> list[float] | None:
        with self._lock:
            return self._get_locked(key)

    def _get_locked(self, key: str) -> list[float] | None:
        if self._db is None:
            vector = self._memory.get(key)
            if vector is not None:
                self._memory.move_to_end(key)
            return vector
        row = self._db.execute("SELECT vector FROM embeddings WHERE key = ?", (key,)).fetchone()
        if row is None:
            return None
        blob = row[0]
        return list(struct.unpack(f"<{len(blob) // 4}f", blob))

    def _put(self, items: dict[str, list[float]]) -> None:
        with self._lock:
            self._put_locked(items)

    def _put_locked(self, items: dict[str, list[float]]) -> None:
        if self._db is None:
            for key, vector in items.items():
                self._memory[key] = vector
                self._memory.move_to_end(key)
            while len(self._memory) > self.max_entries:
                self._memory.popitem(last=False)
            return
        # float32 halves the file size; pgvector stores float32 too, so nothing is lost.
        rows = [(key, struct.pack(f"<{len(v)}f", *v)) for key, v in items.items()]
        with self._db:
            self._db.executemany("INSERT OR REPLACE INTO embeddings (key, vector) VALUES (?, ?)", rows)

    def embed(self, texts: Sequence[str]) -> EmbeddingResponse:
        _check_texts(texts)
        keys = [self.key(text) for text in texts]
        found = {key: vector for key in dict.fromkeys(keys) if (vector := self._get(key)) is not None}
        # Each distinct missing text is sent once, even if it appears several times.
        missing = {key: text for key, text in zip(keys, texts, strict=True) if key not in found}
        response = None
        if missing:
            response = self.inner.embed(list(missing.values()))
            fresh = dict(zip(missing.keys(), response.vectors, strict=True))
            self._put(fresh)
            found.update(fresh)
        return EmbeddingResponse(
            vectors=[found[key] for key in keys],
            provider=self.provider,
            model=response.model if response else self.model,
            input_tokens=response.input_tokens if response else 0,
            latency_ms=response.latency_ms if response else 0,
            cached=sum(key not in missing for key in keys),
        )

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None
