"""Chunk, embed and store the knowledge-base PDFs listed in data/knowledge/sources.json.

    python -m scripts.ingest_knowledge                    # every searchable document
    python -m scripts.ingest_knowledge --only ghg-protocol-corporate-2004
    python -m scripts.ingest_knowledge --preview out/     # chunk only: no embeddings, no database
    python -m scripts.ingest_knowledge --force            # redo documents that are unchanged

Get the files first with `python -m scripts.download_knowledge`. Runs against
DATABASE_URL (local Docker by default; point it at Neon to load production). Vectors are
cached in data/knowledge/.cache/, so re-running after a chunking change only pays for
passages whose text changed.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from app.config import DATA_DIR
from app.db import SessionLocal
from app.llm import CachedEmbeddingClient, LLMError, create_embedding_client
from app.rag.ingest import IngestError, build_chunks, ingest_source, load_sources

KNOWLEDGE_DIR = DATA_DIR / "knowledge"
CACHE_PATH = KNOWLEDGE_DIR / ".cache" / "embeddings.sqlite3"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", action="append", help="source id to ingest (repeatable)")
    parser.add_argument("--preview", type=Path, help="write chunks as JSONL to this directory and stop")
    parser.add_argument("--force", action="store_true", help="re-ingest documents that look unchanged")
    parser.add_argument("--provider", help="embedding provider (default: LLM_PROVIDER)")
    args = parser.parse_args()

    sources = [s for s in load_sources(KNOWLEDGE_DIR / "sources.json") if s.indexed]
    if args.only:
        unknown = set(args.only) - {s.id for s in sources}
        if unknown:
            parser.error(f"not a searchable source: {', '.join(sorted(unknown))}")
        sources = [s for s in sources if s.id in args.only]

    if args.preview:
        args.preview.mkdir(parents=True, exist_ok=True)
        for source in sources:
            pages, chunks = build_chunks(source, KNOWLEDGE_DIR / "files" / source.filename)
            target = args.preview / f"{source.id}.jsonl"
            with target.open("w", encoding="utf-8") as handle:
                for chunk in chunks:
                    handle.write(json.dumps(asdict(chunk), ensure_ascii=False) + "\n")
            print(f"{source.id}: {pages} pages -> {len(chunks)} chunks ({target})")
        return 0

    try:
        embedder = CachedEmbeddingClient(create_embedding_client(args.provider), CACHE_PATH)
    except LLMError as exc:
        print(f"cannot embed: {exc}", file=sys.stderr)
        return 1

    failures = 0
    total_tokens = 0
    try:
        with SessionLocal() as session:
            for source in sources:
                path = KNOWLEDGE_DIR / "files" / source.filename
                if not path.exists():
                    print(f"{source.id}: missing {path}; run python -m scripts.download_knowledge", file=sys.stderr)
                    failures += 1
                    continue
                try:
                    result = ingest_source(session, source, path, embedder, force=args.force)
                except (IngestError, LLMError) as exc:
                    session.rollback()
                    print(f"{source.id}: FAILED {exc}", file=sys.stderr)
                    failures += 1
                    continue
                total_tokens += result.input_tokens
                print(
                    f"{source.id}: {result.status}, {result.pages} pages, {result.chunks} chunks"
                    + (
                        f", {result.embedded} embedded, {result.cached} from cache"
                        if result.status == "ingested"
                        else ""
                    )
                )
    finally:
        embedder.close()
    print(f"embedding model {embedder.model}, {total_tokens:,} input tokens billed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
