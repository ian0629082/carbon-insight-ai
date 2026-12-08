"""Record answers to the Q&A page's example questions in data/samples/qa/answers.json.

    python -m scripts.record_qa_samples                     # re-record every question in the file
    python -m scripts.record_qa_samples --question "…"      # add or re-record one question (repeatable)

Runs the real pipeline against DATABASE_URL (the knowledge base must be ingested) and the
model in apps/api/.env. Re-record after a prompt or knowledge-base change: recordings for
another version are not served, and the test suite fails on a prompt mismatch.
Read every answer before committing: the file is what demo visitors see. With
--question, the other recordings are kept only if they match the current versions.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime

from app.config import DATA_DIR
from app.db import SessionLocal
from app.llm import CachedEmbeddingClient, LLMError, create_embedding_client, create_llm_client
from app.rag.qa import PROMPT_VERSION, answer_question
from app.rag.retrieval import knowledge_documents, knowledge_version
from app.rag.samples import recordings_path
from app.services.qa import result_to_json

EMBEDDING_CACHE = DATA_DIR / "knowledge" / ".cache" / "embeddings.sqlite3"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--question", action="append", default=[], help="question to add (repeatable)")
    args = parser.parse_args()

    path = recordings_path()
    recorded = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"answers": []}
    existing = [a["question"] for a in recorded["answers"]]
    questions = existing + [q for q in args.question if q not in existing]
    to_record = set(args.question) or set(questions)
    if not questions:
        parser.error("no questions: pass --question")

    try:
        llm = create_llm_client()
        embedder = CachedEmbeddingClient(create_embedding_client(), EMBEDDING_CACHE)
    except LLMError as exc:
        print(f"cannot record: {exc}", file=sys.stderr)
        return 1

    answers = []
    with SessionLocal() as session:
        documents = knowledge_documents(session)
        if not documents:
            print("knowledge base is empty: run python -m scripts.ingest_knowledge first", file=sys.stderr)
            return 1
        kb_version = knowledge_version(documents)
        current = (recorded.get("knowledge_version"), recorded.get("prompt_version")) == (kb_version, PROMPT_VERSION)
        if not current and to_record != set(questions):
            print("the file was recorded for another version: re-record everything (no --question)", file=sys.stderr)
            return 1
        kept = {a["question"]: a for a in recorded["answers"]}
        for question in questions:
            if question not in to_record:
                answers.append(kept[question])
                continue
            result = answer_question(session, question, llm, embedder)
            answers.append(
                {
                    "question": question,
                    "provider": llm.provider,
                    "model": result.calls[-1].model if result.calls else llm.model,
                    "input_tokens": result.input_tokens,
                    "output_tokens": result.output_tokens,
                    "latency_ms": result.latency_ms,
                    "result": result_to_json(result),
                }
            )
            print(f"{result.status:9s} {len(result.citations)} citations  {question}")

    path.parent.mkdir(parents=True, exist_ok=True)
    recordings = {
        "knowledge_version": kb_version,
        "prompt_version": PROMPT_VERSION,
        "recorded_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "answers": answers,
    }
    path.write_text(json.dumps(recordings, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(answers)} answers to {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
