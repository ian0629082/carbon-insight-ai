"""Bill extraction (phase 2): uploaded PDF/photo -> activity data with confidence."""

from .documents import DocumentError, PreparedDocument, prepare_document
from .pipeline import (
    REVIEW_THRESHOLD,
    ExtractionResult,
    FieldResult,
    build_request,
    extract_bill,
    interpret,
)
from .prompt import OUTPUT_SCHEMA, PROMPT_VERSION
from .reconcile import CrossCheck, LineItem

__all__ = [
    "OUTPUT_SCHEMA",
    "PROMPT_VERSION",
    "REVIEW_THRESHOLD",
    "CrossCheck",
    "DocumentError",
    "ExtractionResult",
    "FieldResult",
    "LineItem",
    "PreparedDocument",
    "build_request",
    "extract_bill",
    "interpret",
    "prepare_document",
]
