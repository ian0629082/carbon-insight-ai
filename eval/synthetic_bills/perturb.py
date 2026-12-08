"""Image degradations that mimic photos and scans of paper bills.

Applied in a fixed order (handwriting → rotation → blur); JPEG artifacts are added
when the file is saved. Every applied step is appended to `bill.meta.perturbations`
so evaluation can report accuracy per degradation type.
"""

from __future__ import annotations

import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from . import fonts
from .schema import Bill

PEN = [(28, 52, 150), (20, 20, 20), (170, 30, 30)]

# Annotations people actually scribble on bills. None of them restates or corrects
# the quantity, so the ground truth stays unambiguous.
NOTES = ["已核對", "已付款 {d}", "請款 #{n}", "財務部 OK", "送簽 {d}", "抄表確認", "附件{k}"]


def _note(rng: random.Random) -> str:
    template = rng.choice(NOTES)
    return template.format(d=f"{rng.randint(1, 12)}/{rng.randint(1, 28)}", n=rng.randint(100, 999), k=rng.randint(1, 3))


def add_handwriting(image: Image.Image, bill: Bill, rng: random.Random, hand_font: Path) -> Image.Image:
    text = _note(rng)
    size = rng.randint(34, 52)
    font = fonts.load(str(hand_font), size)
    color = rng.choice(PEN)
    layer = Image.new("RGBA", (size * (len(text) + 2), size * 2), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    x = size // 2
    for ch in text:  # per-character jitter so it does not look typeset
        draw.text((x, size // 2 + rng.randint(-5, 5)), ch, font=font, fill=color, stroke_width=1, stroke_fill=color)
        x += int(font.getlength(ch) * rng.uniform(0.9, 1.15))
    layer = layer.rotate(rng.uniform(-18, 18), expand=True, resample=Image.BICUBIC)
    w, h = image.size
    # The bottom margin above the footer is blank on every layout, so the note never covers a field.
    top = h - layer.height - 60
    spots = [
        (rng.randint(30, max(30, w // 2 - layer.width)), top),
        (max(30, w - layer.width - rng.randint(30, 120)), top),
    ]
    out = image.copy()
    out.paste(layer, rng.choice(spots), layer)
    bill.meta.handwritten_note = text
    bill.meta.perturbations.append("handwriting")
    return out


def rotate(image: Image.Image, bill: Bill, rng: random.Random) -> Image.Image:
    angle = rng.choice([-1, 1]) * rng.uniform(2.0, 9.0)
    bill.meta.perturbations.append("rotation")
    return image.rotate(angle, expand=True, fillcolor=(rng.randint(150, 200),) * 3, resample=Image.BICUBIC)


def blur(image: Image.Image, bill: Bill, rng: random.Random) -> Image.Image:
    bill.meta.perturbations.append("blur")
    return image.filter(ImageFilter.GaussianBlur(radius=rng.uniform(0.9, 1.8)))


def apply(image: Image.Image, bill: Bill, rng: random.Random, hand_font: Path, level: float) -> Image.Image:
    """`level` is the probability of each degradation (0 = clean, 1 = everything)."""
    if rng.random() < level:
        image = add_handwriting(image, bill, rng, hand_font)
    if rng.random() < level:
        image = rotate(image, bill, rng)
    if rng.random() < level:
        image = blur(image, bill, rng)
    return image
