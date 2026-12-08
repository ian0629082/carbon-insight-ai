from __future__ import annotations

import secrets
from typing import Annotated

from fastapi import Header, HTTPException

from app import config


def require_api_key(x_api_key: Annotated[str | None, Header()] = None) -> None:
    """Reject requests without the shared API key. Disabled when API_KEY is unset (local dev, tests)."""
    if config.API_KEY is None:
        return
    if x_api_key is None or not secrets.compare_digest(x_api_key, config.API_KEY):
        raise HTTPException(status_code=401, detail="缺少或錯誤的 API 金鑰")
