"""Load activity rules and emission factors from data/*.csv into the database.

Usage:  python -m app.seed
Idempotent: rows are upserted by their natural key, so it can be re-run after editing the CSVs.
"""

from __future__ import annotations

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import DATA_DIR
from app.core.calculator import validate_emission_factors
from app.db import SessionLocal
from app.models import ActivityRule, EmissionFactor


def seed_reference_data(db: Session) -> dict[str, int]:
    rules = pd.read_csv(DATA_DIR / "activity_rules.csv")
    for row in rules.to_dict(orient="records"):
        db.merge(ActivityRule(**row))

    factors, issues = validate_emission_factors(pd.read_csv(DATA_DIR / "emission_factors.csv"))
    if not issues.empty:
        raise ValueError(f"emission_factors.csv 有 {len(issues)} 個錯誤：\n{issues.to_string(index=False)}")

    for row in factors.to_dict(orient="records"):
        existing = db.scalar(select(EmissionFactor).where(EmissionFactor.factor_code == row["factor_id"]))
        factor = existing or EmissionFactor(factor_code=row["factor_id"])
        factor.activity_type = row["activity_type"]
        factor.unit = row["unit"]
        factor.factor_value = float(row["factor_value"])
        factor.factor_unit = row["factor_unit"]
        factor.valid_year = int(row["valid_year"])
        factor.source = row["source"]
        factor.version = str(row["version"])
        db.add(factor)

    db.commit()
    return {"activity_rules": len(rules), "emission_factors": len(factors)}


if __name__ == "__main__":
    with SessionLocal() as session:
        print(seed_reference_data(session))
