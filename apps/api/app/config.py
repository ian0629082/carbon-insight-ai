from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# apps/api/app/config.py -> repository root is three levels up.
REPO_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = Path(os.getenv("CARBON_DATA_DIR", REPO_ROOT / "data"))

# SQLAlchemy URL. Production/dev use PostgreSQL; tests may point this at SQLite.
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+psycopg://carbon:carbon@localhost:5432/carbon_insight")

# Upload guard for the public demo: CSV files larger than this are rejected.
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", 2 * 1024 * 1024))

# Comma-separated list of frontend origins allowed to call the API.
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",") if o.strip()]
