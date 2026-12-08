"""Locate a font that can draw Traditional Chinese.

Rendered images depend on the font, the ground truth does not. Set SYNTH_BILL_FONT
(and optionally SYNTH_BILL_HAND_FONT) to pin a font file for reproducible images.
On Ubuntu: `sudo apt-get install fonts-noto-cjk`.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from PIL import ImageFont

BODY_CANDIDATES = [
    "C:/Windows/Fonts/msjh.ttc",
    "C:/Windows/Fonts/NotoSansTC-VF.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/google-noto-cjk/NotoSansCJK-Regular.ttc",
    "/System/Library/Fonts/PingFang.ttc",
]

# A brush/serif style face makes the handwritten note look different from the print.
HAND_CANDIDATES = [
    "C:/Windows/Fonts/kaiu.ttf",
    "/usr/share/fonts/truetype/arphic/ukai.ttc",
    "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
    "/System/Library/Fonts/Supplemental/Songti.ttc",
]


def _first_existing(env: str, candidates: list[str]) -> Path | None:
    explicit = os.getenv(env)
    if explicit:
        path = Path(explicit)
        if not path.is_file():
            raise FileNotFoundError(f"{env} points to a missing file: {explicit}")
        return path
    return next((Path(c) for c in candidates if Path(c).is_file()), None)


def body_font_path() -> Path | None:
    return _first_existing("SYNTH_BILL_FONT", BODY_CANDIDATES)


def hand_font_path() -> Path | None:
    return _first_existing("SYNTH_BILL_HAND_FONT", HAND_CANDIDATES) or body_font_path()


@lru_cache(maxsize=64)
def load(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)
