"""Turns an uploaded bill (PDF or photo) into page images for a vision model.

The file type is detected from its bytes, not the file name. Images are re-encoded
only when needed (too large, EXIF-rotated, or an unsupported format), which keeps
the fingerprint of an unchanged image stable and avoids needless quality loss.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError

from app.llm import ImageInput

MAX_PAGES = 3  # bills are short; a longer PDF is probably not a bill
MAX_SIDE = 2000  # px; larger images cost more tokens without reading better
PDF_RENDER_DPI = 150
EXIF_ORIENTATION = 0x0112

_MAGIC = [
    (b"%PDF-", "application/pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
]


class DocumentError(ValueError):
    """The upload cannot be turned into page images (unsupported, corrupt or too long)."""


@dataclass(frozen=True)
class PreparedDocument:
    media_type: str  # detected type of the original upload
    pages: tuple[ImageInput, ...]


def detect_media_type(data: bytes) -> str:
    for magic, media_type in _MAGIC:
        if data.startswith(magic):
            return media_type
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    raise DocumentError("不支援的檔案格式，請上傳 PDF、PNG、JPEG 或 WebP")


def _encode_png(image: Image.Image) -> ImageInput:
    buffer = io.BytesIO()
    image.save(buffer, "PNG", optimize=True)
    return ImageInput(buffer.getvalue(), "image/png")


def _fit(image: Image.Image) -> Image.Image:
    if max(image.size) <= MAX_SIDE:
        return image
    image = image.copy()
    image.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
    return image


def _prepare_image(data: bytes, media_type: str) -> ImageInput:
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
    except (UnidentifiedImageError, OSError) as exc:
        raise DocumentError("圖片檔案損毀或無法讀取") from exc
    rotated = image.getexif().get(EXIF_ORIENTATION, 1) != 1
    if not rotated and max(image.size) <= MAX_SIDE:
        return ImageInput(data, media_type)
    image = ImageOps.exif_transpose(image)
    if image.mode not in ("RGB", "L"):
        image = image.convert("RGB")
    return _encode_png(_fit(image))


def _prepare_pdf(data: bytes) -> tuple[ImageInput, ...]:
    import pypdfium2 as pdfium

    try:
        pdf = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as exc:
        raise DocumentError("PDF 檔案損毀或已加密") from exc
    try:
        if len(pdf) == 0:
            raise DocumentError("PDF 沒有任何頁面")
        if len(pdf) > MAX_PAGES:
            raise DocumentError(f"PDF 超過 {MAX_PAGES} 頁，請只上傳帳單本身")
        pages = []
        for page in pdf:
            bitmap = page.render(scale=PDF_RENDER_DPI / 72)
            pages.append(_encode_png(_fit(bitmap.to_pil().convert("RGB"))))
        return tuple(pages)
    finally:
        pdf.close()


def prepare_document(data: bytes) -> PreparedDocument:
    if not data:
        raise DocumentError("檔案是空的")
    media_type = detect_media_type(data)
    if media_type == "application/pdf":
        return PreparedDocument(media_type, _prepare_pdf(data))
    return PreparedDocument(media_type, (_prepare_image(data, media_type),))
