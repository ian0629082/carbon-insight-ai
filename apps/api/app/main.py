from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import CORS_ORIGINS
from app.db import SessionLocal
from app.routers import calculations, classification, deidentify, extractions, qa, records
from app.security import require_api_key
from app.services.extractions import fail_interrupted_jobs, purge_expired_documents

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # Background extraction jobs live in this process; any left over were cut off by a restart.
    with SessionLocal() as db:
        interrupted = fail_interrupted_jobs(db)
        # Uploads also purge, but a quiet demo may see none for days; reads check expiry too.
        purged = purge_expired_documents(db)
        db.commit()
    if interrupted:
        logger.warning("marked %d interrupted extraction jobs as failed", interrupted)
    if purged:
        logger.info("purged %d expired source documents", purged)
    yield


app = FastAPI(
    title="Carbon Insight API",
    version="2.0.0-dev",
    description="碳排活動資料驗證與 Scope 1／Scope 2 計算 API。計算結果僅供展示與初步分析。",
    lifespan=lifespan,
)
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])
# /health and /docs stay open; every data endpoint needs the API key when one is configured.
protected = [Depends(require_api_key)]
app.include_router(calculations.router, dependencies=protected)
app.include_router(records.router, dependencies=protected)
app.include_router(deidentify.router, dependencies=protected)
app.include_router(extractions.router, dependencies=protected)
app.include_router(classification.router, dependencies=protected)
app.include_router(qa.router, dependencies=protected)


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok"}
