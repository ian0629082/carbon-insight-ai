"""CLI: python -m eval.synthetic_bills --count 50 --seed 42 --out eval/synthetic_bills/output"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

from .generator import Options, generate

DEFAULT_OUT = Path(__file__).resolve().parent / "output"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="產生合成帳單（電費、天然氣、油單）與 ground truth")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--level", type=float, default=0.35, help="每種影像干擾出現的機率（0–1）")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--overwrite", action="store_true", help="輸出資料夾已有資料時覆寫")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to cp950

    if (args.out / "ground_truth.jsonl").exists() and not args.overwrite:
        parser.error(f"{args.out} 已有產生結果；加上 --overwrite 覆寫")
    if not 0 <= args.level <= 1:
        parser.error("--level 必須介於 0 和 1 之間")

    bills = generate(args.out, Options(count=args.count, seed=args.seed, level=args.level))
    kinds = Counter(f"{b.meta.bill_type}/{b.meta.layout}" for b in bills)
    noise = Counter(p for b in bills for p in b.meta.perturbations)
    image_noise = {"handwriting", "rotation", "blur", "jpeg_artifacts"}
    clean = sum(1 for b in bills if not image_noise & set(b.meta.perturbations))
    print(f"已產生 {len(bills)} 張帳單 → {args.out}")
    print("  類型：" + "、".join(f"{k} {v}" for k, v in sorted(kinds.items())))
    print("  干擾：" + "、".join(f"{k} {v}" for k, v in sorted(noise.items())) + f"；影像無干擾 {clean}")


if __name__ == "__main__":
    main()
