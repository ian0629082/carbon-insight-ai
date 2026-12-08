from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# apps/api/app/config.py -> repository root is three levels up.
REPO_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = Path(os.getenv("CARBON_DATA_DIR", REPO_ROOT / "data"))


def _sqlalchemy_url(url: str) -> str:
    """Hosted Postgres (Neon, Render, Heroku…) hands out postgres:// or postgresql:// URLs;
    SQLAlchemy needs the driver named, so point those at psycopg 3."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url.removeprefix(prefix)
    return url


# SQLAlchemy URL. Production/dev use PostgreSQL; tests may point this at SQLite.
DATABASE_URL = _sqlalchemy_url(
    os.getenv("DATABASE_URL", "postgresql+psycopg://carbon:carbon@localhost:5432/carbon_insight")
)

# Shared secret between the web server and the API. When set, every /api/v1 request
# must send it in the X-API-Key header. The browser never calls the API directly
# (Next.js Server Components / Server Actions do), so the key never reaches users.
API_KEY = os.getenv("API_KEY") or None

# Upload guard for the public demo: CSV files larger than this are rejected.
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", 2 * 1024 * 1024))

# Comma-separated list of frontend origins allowed to call the API.
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",") if o.strip()]

# LLM (phase 2: bill extraction). "openai" calls the API; "fake" needs no key and is
# meant for local development without a key. OPENAI_MODEL has no default on purpose:
# model ids change, and the chosen one is recorded with every extraction.
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "openai").strip().lower()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY") or None
OPENAI_MODEL = os.getenv("OPENAI_MODEL") or None
LLM_TIMEOUT_SECONDS = float(os.getenv("LLM_TIMEOUT_SECONDS", 60))

# Bill uploads for extraction: size cap, and how long the original file is kept.
MAX_DOCUMENT_BYTES = int(os.getenv("MAX_DOCUMENT_BYTES", 5 * 1024 * 1024))
DOCUMENT_RETENTION_DAYS = int(os.getenv("DOCUMENT_RETENTION_DAYS", 7))

# Cost guard for the public demo: model calls allowed per day (Taiwan time) across all
# visitors. Sample bills and re-uploaded files are answered from recordings and do not
# count. 0 disables uploads that need the model.
DAILY_EXTRACTION_LIMIT = int(os.getenv("DAILY_EXTRACTION_LIMIT", 20))

# Embeddings (phase 3: RAG). Unlike OPENAI_MODEL this has a default: the vector length
# below is part of the database schema, so changing the model means a migration and a
# re-ingest anyway. The provider follows LLM_PROVIDER ("fake" gives offline vectors).
OPENAI_EMBEDDING_MODEL = os.getenv("OPENAI_EMBEDDING_MODEL") or "text-embedding-3-small"
EMBEDDING_DIMENSIONS = 1536

# Cost guard for the Q&A page: questions answered by the model per day (Taiwan time),
# across all visitors. A question asked before (same knowledge base and prompt) is
# answered from the log and does not count. 0 = answers from the log only.
DAILY_QA_LIMIT = int(os.getenv("DAILY_QA_LIMIT", 30))
