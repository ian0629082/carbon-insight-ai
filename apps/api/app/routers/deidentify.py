from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Form, UploadFile
from sqlalchemy.orm import Session

from app.core.calculator import calculate_emissions, validate_emission_factors
from app.core.deidentification import classify_columns, deidentify_records, scan_text_risks
from app.db import get_db
from app.repositories import load_factors, load_rules
from app.routers.uploads import read_csv_upload
from app.schemas import DeidentifyResponse
from app.services.calculation import to_records, validate

router = APIRouter(prefix="/api/v1", tags=["de-identification"])
DB = Annotated[Session, Depends(get_db)]


def _total(records, rules, factors) -> float | None:
    usable, _ = validate_emission_factors(factors)
    results, unmatched = calculate_emissions(records, usable, rules)
    if not unmatched.empty:
        return None
    return float(results["emissions_tco2e"].sum())


@router.post("/deidentify", response_model=DeidentifyResponse)
async def deidentify(
    file: UploadFile,
    db: DB,
    retained_free_text: Annotated[list[str] | None, Form()] = None,
) -> DeidentifyResponse:
    """Return a de-identified copy of an activity CSV. Nothing is stored.

    Free-text columns are removed unless listed in `retained_free_text`. The response
    lists the detected free-text columns and email/phone-like values found in them,
    so the client can ask the user before re-submitting with columns retained.
    """
    records = await read_csv_upload(file)
    retained = [c for c in (retained_free_text or []) if c]
    classified = classify_columns(records)
    output, report = deidentify_records(records, retained_free_text=retained)

    # Same check as v1: de-identification must not change the emissions total.
    rules, factors = load_rules(db), load_factors(db)
    validated = validate(records, rules)
    original_total = deidentified_total = None
    if not validated.file_error and not validated.valid.empty:
        original_total = _total(validated.valid, rules, factors)
        valid_output = output.loc[validated.valid.index]
        deidentified_total = _total(valid_output, rules, factors)

    return DeidentifyResponse(
        csv=output.to_csv(index=False),
        preview=to_records(output.head(20)),
        removed_columns=report["removed_columns"],
        transformed_columns=report["transformed_columns"],
        detected_pii=classified["pii"],
        detected_bill=classified["bill"],
        detected_free_text=classified["free_text"],
        retained_free_text=report["user_retained_free_text"],
        free_text_risks=scan_text_risks(records, classified["free_text"]),
        original_total_tco2e=original_total,
        deidentified_total_tco2e=deidentified_total,
        validation_issue_count=len(validated.issues),
    )
