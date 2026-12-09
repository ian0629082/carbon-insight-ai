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
    # utf-8-sig: UTF-8, with or without the BOM Excel adds for "CSV UTF-8". cp950: what
    # Excel on Traditional Chinese Windows writes for plain "CSV" (Big5 plus extensions).
    for encoding in ("utf-8-sig", "cp950"):
        try:
            return pd.read_csv(io.BytesIO(content), encoding=encoding)
        except UnicodeDecodeError:
            continue
        except (pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
            raise HTTPException(status_code=422, detail=f"無法解析 CSV：{type(exc).__name__}") from exc
    raise HTTPException(status_code=422, detail="無法辨識檔案的文字編碼，請另存為「CSV UTF-8」後再上傳")
