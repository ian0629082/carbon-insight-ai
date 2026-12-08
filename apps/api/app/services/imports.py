"""Persist validated activity records, one import batch per uploaded file."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ActivityRecord, Company, Department, ImportBatch, Site
from app.services.calculation import ValidatedRecords


@dataclass
class ImportOutcome:
    batch: ImportBatch
    duplicates: list[str]


def _get_or_create(db: Session, cache: dict, model, **keys):
    cache_key = (model.__name__, *keys.values())
    if cache_key not in cache:
        obj = db.scalar(select(model).filter_by(**keys))
        if obj is None:
            obj = model(**keys)
            db.add(obj)
            db.flush()  # assign primary key
        cache[cache_key] = obj
    return cache[cache_key]


def import_records(db: Session, validated: ValidatedRecords, filename: str, *, commit: bool = True) -> ImportOutcome:
    """Insert valid rows. A record_id that already exists for the same company is skipped
    and reported (never overwritten), matching v1 behaviour.

    Duplicates are detected with a query up front instead of catching IntegrityError per
    row: in PostgreSQL a failed INSERT aborts the whole transaction.

    With commit=False the rows are only flushed, so a caller can finish its own changes
    in the same transaction (used when confirming a bill extraction).
    """
    valid = validated.valid
    cache: dict = {}
    pending: list[tuple[Company, pd.Series]] = []
    duplicates: list[str] = []
    seen: set[tuple[int, str]] = set()

    for _, row in valid.iterrows():
        company = _get_or_create(db, cache, Company, name=str(row["company"]).strip())
        record_id = str(row["record_id"]).strip()
        exists = db.scalar(
            select(ActivityRecord.id).where(
                ActivityRecord.company_id == company.id, ActivityRecord.record_id == record_id
            )
        )
        if exists or (company.id, record_id) in seen:
            duplicates.append(record_id)
            continue
        seen.add((company.id, record_id))
        pending.append((company, row))

    batch = ImportBatch(
        filename=filename,
        source_rows=len(validated.clean),
        imported_rows=len(pending),
        invalid_rows=len(validated.clean) - len(valid),
        duplicate_rows=len(duplicates),
    )
    db.add(batch)
    db.flush()

    for company, row in pending:
        site = _get_or_create(db, cache, Site, company_id=company.id, name=str(row["site"]).strip())
        department = _get_or_create(db, cache, Department, company_id=company.id, name=str(row["department"]).strip())
        db.add(
            ActivityRecord(
                record_id=str(row["record_id"]).strip(),
                activity_date=pd.Timestamp(row["date"]).date(),
                company_id=company.id,
                site_id=site.id,
                department_id=department.id,
                activity_type=str(row["activity_type"]),
                quantity=float(row["quantity"]),
                unit=str(row["unit"]),
                import_batch_id=batch.id,
            )
        )

    if commit:
        db.commit()
    else:
        db.flush()
    return ImportOutcome(batch, duplicates)
