"""Built-in sample bills with model answers recorded in advance.

Visitors of the public demo can try the whole extraction and review flow on these
without an API key and without spending anything. The files are synthetic bills from
eval/synthetic_bills; `samples.json` holds each file's sha256 and the answer the model
gave in the evaluation run. Uploading one of these files by hand is recognised by its
hash and also answered from the recording.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from app import config
from app.llm.replay import ReplayClient


@dataclass(frozen=True)
class Sample:
    key: str
    title: str
    description: str
    file: str
    sha256: str
    response: dict[str, Any]  # provider, model, prompt_version, raw_text, input/output tokens
    directory: Path

    @property
    def media_type(self) -> str:
        return {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg"}[Path(self.file).suffix]

    def read(self) -> bytes:
        return (self.directory / self.file).read_bytes()

    def client(self) -> ReplayClient:
        r = self.response
        return ReplayClient(r["raw_text"], provider=r["provider"], model=r["model"], prompt_version=r["prompt_version"])


def samples_dir() -> Path:
    return config.DATA_DIR / "samples" / "bills"


@cache
def _load(directory: Path) -> tuple[Sample, ...]:
    index = directory / "samples.json"
    if not index.exists():
        return ()
    entries = json.loads(index.read_text(encoding="utf-8"))
    return tuple(
        Sample(
            key=e["key"],
            title=e["title"],
            description=e["description"],
            file=e["file"],
            sha256=e["sha256"],
            response=e["response"],
            directory=directory,
        )
        for e in entries
    )


def load_samples() -> tuple[Sample, ...]:
    return _load(samples_dir())


def sample_by_key(key: str) -> Sample | None:
    return next((s for s in load_samples() if s.key == key), None)


def sample_by_sha256(sha256: str) -> Sample | None:
    return next((s for s in load_samples() if s.sha256 == sha256), None)
