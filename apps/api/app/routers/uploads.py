"""Shared CSV upload parsing for routers."""

from __future__ import annotations

import io

import pandas as pd
from fastapi import HTTPException, UploadFile

from app.config import MAX_UPLOAD_BYTES


async def read_csv_upload(file: UploadFile) -> pd.DataFrame:
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=f"檔案超過 {MAX_UPLOAD_BYTES // 1024} KB 上限")
    try:
        # utf-8-sig: accept the BOM that Excel adds when saving CSV.
        return pd.read_csv(io.BytesIO(content), encoding="utf-8-sig")
    except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=422, detail=f"無法解析 CSV：{type(exc).__name__}") from exc
