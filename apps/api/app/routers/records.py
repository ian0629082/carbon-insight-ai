from __future__ import annotations

from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import ActivityRecord, Company, ImportBatch, Site
from app.repositories import load_factors, load_records, load_rules
from app.routers.uploads import read_csv_upload
from app.schemas import (
    CompanyEmissionsResponse,
    CompanyOut,
    DashboardFilters,
    ImportBatchOut,
    ImportResponse,
    SiteOut,
)
from app.services.calculation import summarize, to_records, trends, validate
from app.services.imports import import_records

router = APIRouter(prefix="/api/v1", tags=["records"])
DB = Annotated[Session, Depends(get_db)]


@router.post("/imports", response_model=ImportResponse, status_code=201)
async def create_import(file: UploadFile, db: DB) -> ImportResponse:
    """Validate a CSV and store its valid rows as one import batch.

    Rows with validation errors are not stored. Rows whose `record_id` already exists
    for the same company are skipped and listed in `duplicates`.
    """
    records = await read_csv_upload(file)
    validated = validate(records, load_rules(db))
    common = {"quality": validated.quality, "issues": to_records(validated.issues), "file_error": validated.file_error}
    if validated.file_error:
        return ImportResponse(batch=None, duplicates=[], **common)
    outcome = import_records(db, validated, file.filename or "upload.csv")
    return ImportResponse(batch=ImportBatchOut.model_validate(outcome.batch), duplicates=outcome.duplicates, **common)


@router.get("/imports", response_model=list[ImportBatchOut])
def list_imports(db: DB) -> list[ImportBatch]:
    return list(db.scalars(select(ImportBatch).order_by(ImportBatch.created_at.desc(), ImportBatch.id.desc())))


def _company_rows(db: Session, company_id: int | None = None) -> list[CompanyOut]:
    stmt = (
        select(Company.id, Company.name, func.count(ActivityRecord.id))
        .outerjoin(ActivityRecord, ActivityRecord.company_id == Company.id)
        .group_by(Company.id, Company.name)
        .order_by(Company.name)
    )
    if company_id is not None:
        stmt = stmt.where(Company.id == company_id)
    return [CompanyOut(id=i, name=n, record_count=c) for i, n, c in db.execute(stmt)]


@router.get("/companies", response_model=list[CompanyOut])
def list_companies(db: DB) -> list[CompanyOut]:
    return _company_rows(db)


@router.get("/companies/{company_id}/emissions", response_model=CompanyEmissionsResponse)
def company_emissions(
    company_id: int,
    db: DB,
    year: Annotated[int | None, Query(description="只看這一年的活動資料")] = None,
    site_id: Annotated[int | None, Query(description="只看這個據點的活動資料")] = None,
) -> CompanyEmissionsResponse:
    """Emissions dashboard data for one company, calculated from stored records.

    `year` and `site_id` narrow the summary, chart, anomalies and records. The yearly
    comparison ignores `year` (comparing one year with itself says nothing) but
    respects `site_id`. `filters` lists the years and sites available to choose from.
    """
    rows = _company_rows(db, company_id)
    if not rows:
        raise HTTPException(status_code=404, detail="找不到公司")
    rules, factors = load_rules(db), load_factors(db)
    records = load_records(db, company_id)

    years = sorted(records["date"].dt.year.unique().tolist()) if not records.empty else []
    sites = db.execute(select(Site.id, Site.name).where(Site.company_id == company_id).order_by(Site.name)).all()
    if site_id is not None and site_id not in {s.id for s in sites}:
        raise HTTPException(status_code=404, detail="找不到這個據點")

    by_site = records[records["site_id"] == site_id] if site_id is not None else records
    selected = by_site[by_site["date"].dt.year == year] if year is not None else by_site

    summary = summarize(selected, rules, factors)
    _, anomalies = trends(selected, rules, factors)
    yearly, _ = trends(by_site, rules, factors)
    filters = DashboardFilters(
        years=[int(y) for y in years],
        sites=[SiteOut(id=s.id, name=s.name) for s in sites],
        year=year,
        site_id=site_id,
    )
    return CompanyEmissionsResponse(
        company=rows[0], filters=filters, yearly=yearly, anomalies=anomalies, **asdict(summary)
    )
