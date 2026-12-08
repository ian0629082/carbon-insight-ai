from __future__ import annotations

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import CORS_ORIGINS
from app.routers import calculations, deidentify, records
from app.security import require_api_key

app = FastAPI(
    title="Carbon Insight API",
    version="2.0.0-dev",
    description="碳排活動資料驗證與 Scope 1／Scope 2 計算 API。計算結果僅供展示與初步分析。",
)
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])
# /health and /docs stay open; every data endpoint needs the API key when one is configured.
protected = [Depends(require_api_key)]
app.include_router(calculations.router, dependencies=protected)
app.include_router(records.router, dependencies=protected)
app.include_router(deidentify.router, dependencies=protected)


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok"}
