from __future__ import annotations

import os
from pathlib import Path

# apps/api/app/config.py -> repository root is three levels up.
REPO_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = Path(os.getenv("CARBON_DATA_DIR", REPO_ROOT / "data"))

# Upload guard for the public demo: CSV files larger than this are rejected.
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", 2 * 1024 * 1024))

# Comma-separated list of frontend origins allowed to call the API.
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",") if o.strip()]
