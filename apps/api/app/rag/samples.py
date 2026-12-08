"""Example questions with answers recorded in advance, for the public demo.

The Q&A page offers a few example questions. Their answers were produced by the real
pipeline (`python -m scripts.record_qa_samples`) and stored in
data/samples/qa/answers.json, so a visitor clicking one gets the full answer, citations
included, without an API key and without using the daily limit.

A recording is only served while it still describes what the live system would do: the
knowledge-base version (which files, chunked and embedded how) and the prompt version
must both match. Otherwise the question goes through the normal path, like any other.
Passage ids (`chunk_id`) in a recording belong to the database it was recorded on; the
page only uses them as list keys.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from app import config


@dataclass(frozen=True)
class RecordedAnswer:
    question: str
    key: str  # question_key(question)
    result: dict[str, Any]  # the response body, as services.qa.result_to_json built it
    provider: str
    model: str
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: int | None

    @property
    def status(self) -> str:
        return self.result["status"]


@dataclass(frozen=True)
class Recordings:
    knowledge_version: str
    prompt_version: str
    recorded_at: str
    answers: tuple[RecordedAnswer, ...]

    def usable(self, knowledge_version: str, prompt_version: str) -> bool:
        return (self.knowledge_version, self.prompt_version) == (knowledge_version, prompt_version)


def recordings_path() -> Path:
    return config.DATA_DIR / "samples" / "qa" / "answers.json"


@cache
def _load(path: Path) -> Recordings | None:
    if not path.exists():
        return None
    from app.services.qa import question_key  # avoid an import cycle: services.qa uses this module

    data = json.loads(path.read_text(encoding="utf-8"))
    return Recordings(
        knowledge_version=data["knowledge_version"],
        prompt_version=data["prompt_version"],
        recorded_at=data["recorded_at"],
        answers=tuple(
            RecordedAnswer(
                question=a["question"],
                key=question_key(a["question"]),
                result=a["result"],
                provider=a["provider"],
                model=a["model"],
                input_tokens=a.get("input_tokens"),
                output_tokens=a.get("output_tokens"),
                latency_ms=a.get("latency_ms"),
            )
            for a in data["answers"]
        ),
    )


def load_recordings() -> Recordings | None:
    return _load(recordings_path())


def usable_recordings(knowledge_version: str, prompt_version: str) -> tuple[RecordedAnswer, ...]:
    """The recorded answers the live system can serve; none if they are out of date."""
    recordings = load_recordings()
    if recordings is None or not recordings.usable(knowledge_version, prompt_version):
        return ()
    return recordings.answers


def recorded_answer(key: str, knowledge_version: str, prompt_version: str) -> RecordedAnswer | None:
    return next((a for a in usable_recordings(knowledge_version, prompt_version) if a.key == key), None)
