"""Read helpers that turn database rows into the DataFrames the v1 core functions expect."""

from __future__ import annotations

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ActivityRecord, ActivityRule, Company, Department, EmissionFactor, Site

RULE_COLUMNS = ["activity_type", "scope", "category", "default_unit"]
FACTOR_COLUMNS = [
    "factor_id",
    "activity_type",
    "unit",
    "factor_value",
    "factor_unit",
    "valid_year",
    "source",
    "version",
]
RECORD_COLUMNS = [
    "record_id",
    "date",
    "company",
    "site",
    "department",
    "activity_type",
    "quantity",
    "unit",
    "import_batch_id",
    "site_id",
]


def load_rules(db: Session) -> pd.DataFrame:
    rows = db.scalars(select(ActivityRule)).all()
    return pd.DataFrame([{c: getattr(r, c) for c in RULE_COLUMNS} for r in rows], columns=RULE_COLUMNS)


def load_factors(db: Session) -> pd.DataFrame:
    rows = db.scalars(select(EmissionFactor).order_by(EmissionFactor.valid_year, EmissionFactor.activity_type)).all()
    # The core calculator still calls the business key `factor_id`.
    data = [{"factor_id": f.factor_code, **{c: getattr(f, c) for c in FACTOR_COLUMNS[1:]}} for f in rows]
    return pd.DataFrame(data, columns=FACTOR_COLUMNS)


def load_records(db: Session, company_id: int) -> pd.DataFrame:
    stmt = (
        select(
            ActivityRecord.record_id,
            ActivityRecord.activity_date,
            Company.name,
            Site.name,
            Department.name,
            ActivityRecord.activity_type,
            ActivityRecord.quantity,
            ActivityRecord.unit,
            ActivityRecord.import_batch_id,
            ActivityRecord.site_id,
        )
        .join(Company, Company.id == ActivityRecord.company_id)
        .join(Site, Site.id == ActivityRecord.site_id)
        .join(Department, Department.id == ActivityRecord.department_id)
        .where(ActivityRecord.company_id == company_id)
        .order_by(ActivityRecord.activity_date, ActivityRecord.record_id)
    )
    records = pd.DataFrame(db.execute(stmt).all(), columns=RECORD_COLUMNS)
    if not records.empty:
        records["date"] = pd.to_datetime(records["date"])
    return records
