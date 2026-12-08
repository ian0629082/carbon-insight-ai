from __future__ import annotations

from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, UploadFile
from sqlalchemy.orm import Session

from app.db import get_db
from app.repositories import load_factors, load_rules
from app.routers.uploads import read_csv_upload
from app.schemas import CalculationResponse, EmissionFactor
from app.services.calculation import summarize, to_records, validate

router = APIRouter(prefix="/api/v1", tags=["calculations"])
DB = Annotated[Session, Depends(get_db)]


@router.post("/calculations", response_model=CalculationResponse)
async def preview_calculation(file: UploadFile, db: DB) -> CalculationResponse:
    """Validate an activity-data CSV and calculate emissions **without saving anything**.

    Use `POST /api/v1/imports` to store the valid rows.
    """
    records = await read_csv_upload(file)
    rules, factors = load_rules(db), load_factors(db)
    validated = validate(records, rules)
    summary = summarize(validated.valid, rules, factors)
    return CalculationResponse(
        quality=validated.quality,
        issues=to_records(validated.issues),
        file_error=validated.file_error,
        **asdict(summary),
    )


@router.get("/emission-factors", response_model=list[EmissionFactor])
def list_emission_factors(db: DB) -> list[EmissionFactor]:
    return [EmissionFactor(**row) for row in load_factors(db).to_dict(orient="records")]
