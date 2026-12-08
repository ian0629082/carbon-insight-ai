"""Download the RAG knowledge-base documents listed in data/knowledge/sources.json.

The original files are not committed (one is copyrighted, and all of them can be
fetched again), so this script is how a fresh checkout gets them:

    python -m scripts.download_knowledge            # download missing files, check hashes
    python -m scripts.download_knowledge --pin      # record current hashes in sources.json

A hash mismatch means the publisher replaced the file; re-run the ingest and the
RAG evaluation before pinning the new hash.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request

from app.config import DATA_DIR

KNOWLEDGE_DIR = DATA_DIR / "knowledge"
MANIFEST = KNOWLEDGE_DIR / "sources.json"
FILES_DIR = KNOWLEDGE_DIR / "files"


def sha256_of(path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def download(url: str, target) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": "carbon-insight-knowledge-downloader"})
    partial = target.with_suffix(target.suffix + ".part")
    with urllib.request.urlopen(request, timeout=60) as response, partial.open("wb") as handle:
        while block := response.read(1 << 20):
            handle.write(block)
    partial.replace(target)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pin", action="store_true", help="write the current file hashes into sources.json")
    args = parser.parse_args()

    sources = json.loads(MANIFEST.read_text(encoding="utf-8"))
    FILES_DIR.mkdir(parents=True, exist_ok=True)
    problems = 0

    for source in sources:
        target = FILES_DIR / source["filename"]
        if not target.exists():
            print(f"downloading {source['id']} ...")
            download(source["url"], target)
        actual = sha256_of(target)
        expected = source.get("sha256")
        if args.pin:
            source["sha256"] = actual
            status = "pinned"
        elif expected is None:
            status = "not pinned (run with --pin)"
        elif expected == actual:
            status = "ok"
        else:
            status = f"HASH MISMATCH (expected {expected[:12]}...)"
            problems += 1
        print(f"  {source['filename']}: {target.stat().st_size:,} bytes, sha256 {actual[:12]}... {status}")

    if args.pin:
        MANIFEST.write_text(json.dumps(sources, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {MANIFEST}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
