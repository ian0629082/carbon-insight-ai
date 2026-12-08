"""Write data/emission_factors.csv from the official inputs in data/factor_inputs.json.

    python -m scripts.build_emission_factors          # rewrite the CSV
    python -m scripts.build_emission_factors --check  # exit 1 if the CSV is out of date

Then `python -m app.seed` loads the new values into the database.
"""

from __future__ import annotations

import argparse
import io
import sys

import pandas as pd

from app.config import DATA_DIR
from app.core.factor_derivation import CSV_COLUMNS, derive, load_inputs

INPUTS = DATA_DIR / "factor_inputs.json"
OUTPUT = DATA_DIR / "emission_factors.csv"


def render() -> str:
    rows = [factor.as_row() for factor in derive(load_inputs(INPUTS))]
    buffer = io.StringIO()
    pd.DataFrame(rows, columns=CSV_COLUMNS).to_csv(buffer, index=False, lineterminator="\n")
    return buffer.getvalue()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="only report whether the CSV is up to date")
    args = parser.parse_args()

    content = render()
    current = OUTPUT.read_text(encoding="utf-8") if OUTPUT.exists() else ""
    if args.check:
        if current != content:
            print(
                f"{OUTPUT.name} 與 {INPUTS.name} 不一致，請執行 python -m scripts.build_emission_factors",
                file=sys.stderr,
            )
            return 1
        print(f"{OUTPUT.name} 已是最新")
        return 0

    OUTPUT.write_text(content, encoding="utf-8", newline="\n")
    for f in derive(load_inputs(INPUTS)):
        print(f"{f.factor_id} {f.activity_type} {f.factor_value} {f.factor_unit}（{f.valid_year}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
