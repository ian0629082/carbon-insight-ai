"""Write the API's OpenAPI schema to apps/api/openapi.json.

The frontend generates its TypeScript types from this file (npm run gen:api),
so the API contract is checked at compile time on both sides.
"""

import json
from pathlib import Path

from app.main import app

target = Path(__file__).resolve().parents[1] / "openapi.json"
target.write_text(json.dumps(app.openapi(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(f"wrote {target}")
