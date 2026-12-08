from __future__ import annotations

import io
from dataclasses import asdict

import pandas as pd
from fastapi import APIRouter, HTTPException, UploadFile

from app.config import MAX_UPLOAD_BYTES
from app.schemas import CalculationResponse, EmissionFactor
from app.services.calculation import load_reference_data, run_calculation

router = APIRouter(prefix="/api/v1", tags=["calculations"])


@router.post("/calculations", response_model=CalculationResponse)
async def create_calculation(file: UploadFile) -> CalculationResponse:
    """Validate an activity-data CSV and calculate Scope 1 / Scope 2 emissions.

    Stateless: the uploaded file is processed in memory and not stored.
    """
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=f"檔案超過 {MAX_UPLOAD_BYTES // 1024} KB 上限")
    try:
        records = pd.read_csv(io.BytesIO(content), encoding="utf-8-sig")
    except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=422, detail=f"無法解析 CSV：{type(exc).__name__}") from exc
    return CalculationResponse(**asdict(run_calculation(records)))


@router.get("/emission-factors", response_model=list[EmissionFactor])
def list_emission_factors() -> list[EmissionFactor]:
    _, factors, _ = load_reference_data()
    return [EmissionFactor(**row) for row in factors.to_dict(orient="records")]
