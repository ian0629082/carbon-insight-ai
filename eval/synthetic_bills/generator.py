"""Generates a synthetic bill set: documents plus a ground-truth JSONL file.

Content and perturbation choices come only from the seed, so the ground truth is
identical on every machine; the pixels depend on the installed font.
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass
from pathlib import Path

from . import fonts, perturb, render
from .sampler import LAYOUTS, sample_bill
from .schema import Bill

GENERATOR_VERSION = "1"
BILL_TYPES = ("electricity", "gas", "fuel")
FORMATS = ("png", "jpg", "pdf")


@dataclass
class Options:
    count: int = 50
    seed: int = 42
    level: float = 0.35  # chance of each image degradation
    dpi: int = 150


def plan(count: int, seed: int) -> list[Bill]:
    """Sample every bill's content. Types and layouts rotate so the set stays balanced."""
    bills = []
    for i in range(count):
        bill_type = BILL_TYPES[i % len(BILL_TYPES)]
        layouts = LAYOUTS[bill_type]
        layout = layouts[(i // len(BILL_TYPES)) % len(layouts)]
        rng = random.Random(f"content-{seed}-{i}")
        bills.append(sample_bill(rng, f"bill-{i + 1:03d}", bill_type, layout))
    return bills


def _save(image, path: Path, fmt: str, rng: random.Random, dpi: int, bill: Bill) -> None:
    image = image.convert("RGB")
    if fmt == "jpg":
        quality = rng.randint(30, 85)
        if quality < 60:
            bill.meta.perturbations.append("jpeg_artifacts")
        image.save(path, "JPEG", quality=quality)
    elif fmt == "pdf":
        image.save(path, "PDF", resolution=dpi)
    else:
        image.save(path, "PNG", optimize=True)


def generate(out_dir: Path, options: Options) -> list[Bill]:
    body = fonts.body_font_path()
    hand = fonts.hand_font_path()
    if body is None or hand is None:
        raise RuntimeError("找不到可顯示繁體中文的字型，請設定 SYNTH_BILL_FONT（Ubuntu 可安裝 fonts-noto-cjk）")

    out_dir.mkdir(parents=True, exist_ok=True)
    # Remove documents from an earlier run: a bill may change format between runs.
    for fmt in FORMATS:
        for old in out_dir.glob(f"bill-[0-9]*.{fmt}"):
            old.unlink()
    bills = plan(options.count, options.seed)
    for i, bill in enumerate(bills):
        rng = random.Random(f"image-{options.seed}-{i}")
        image = render.render(bill, body)
        image = perturb.apply(image, bill, rng, hand, options.level)
        fmt = rng.choice(FORMATS)
        bill.file = f"{bill.bill_id}.{fmt}"
        _save(image, out_dir / bill.file, fmt, rng, options.dpi, bill)

    with (out_dir / "ground_truth.jsonl").open("w", encoding="utf-8") as fh:
        for bill in bills:
            fh.write(json.dumps(bill.to_json(), ensure_ascii=False) + "\n")
    manifest = {
        "generator_version": GENERATOR_VERSION,
        "seed": options.seed,
        "count": options.count,
        "level": options.level,
        "body_font": body.name,
        "hand_font": hand.name,
        "synthetic": True,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return bills
