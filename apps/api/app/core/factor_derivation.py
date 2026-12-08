"""Derive per-unit emission factors from the official inputs in data/factor_inputs.json.

Fuels follow the inventory guideline's formula (113 年版 p. 2-6):
    emissions = activity × lower heating value × unit conversion × emission factor × GWP
so the factor per litre or m3 is  LHV (kcal/unit) × TJ/kcal × Σ (kg/TJ of each gas × its GWP).
Purchased electricity uses the published kgCO2e/kWh as is.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

GASES = ("CO2", "CH4", "N2O")
DECIMALS = 4  # kgCO2e per unit; enough to keep annual totals exact to the kilogram

CSV_COLUMNS = ["factor_id", "activity_type", "unit", "factor_value", "factor_unit", "valid_year", "source", "version"]


@dataclass(frozen=True)
class DerivedFactor:
    factor_id: str
    activity_type: str
    unit: str
    factor_value: float
    factor_unit: str
    valid_year: int
    source: str
    version: str

    def as_row(self) -> dict:
        return {column: getattr(self, column) for column in CSV_COLUMNS}


def load_inputs(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def fuel_factor(fuel: dict, tj_per_kcal: float, gwp: dict) -> float:
    """kgCO2e per unit of fuel, unrounded."""
    tj_per_unit = fuel["lower_heating_value"] * tj_per_kcal
    return tj_per_unit * sum(fuel["kg_per_tj"][gas] * gwp[gas] for gas in GASES)


def _number(value: float) -> str:
    return f"{value:,}".rstrip("0").rstrip(".") if isinstance(value, float) else f"{value:,}"


def derive(inputs: dict) -> list[DerivedFactor]:
    sources, gwp, tj_per_kcal = inputs["sources"], inputs["gwp"], inputs["tj_per_kcal"]
    factors: list[DerivedFactor] = []

    for item in inputs["electricity"]:
        factors.append(
            DerivedFactor(
                factor_id=item["factor_id"],
                activity_type=item["activity_type"],
                unit=item["unit"],
                factor_value=item["factor_value"],
                factor_unit=f"kgCO2e/{item['unit']}",
                valid_year=item["valid_year"],
                source=f"{sources['moeaea_electricity_114']['title']}：{item['note']}",
                version="114年度",
            )
        )

    for fuel in inputs["fuels"]:
        kg = fuel["kg_per_tj"]
        parts = [
            f"{sources['moenv_factors']['title']}{fuel['table']}：CO2 {_number(kg['CO2'])}、"
            f"CH4 {_number(kg['CH4'])}、N2O {_number(kg['N2O'])} kg/TJ",
            f"× {fuel['heat_value_note']} {_number(fuel['lower_heating_value'])} {fuel['heat_value_unit']}",
            f"× 4.1868×10^-9 TJ/kcal × GWP（CH4 {gwp['CH4']}、N2O {gwp['N2O']}）",
        ]
        if fuel.get("kg_per_tj_note"):
            parts.append(f"。{fuel['kg_per_tj_note']}")
        factors.append(
            DerivedFactor(
                factor_id=fuel["factor_id"],
                activity_type=fuel["activity_type"],
                unit=fuel["unit"],
                factor_value=round(fuel_factor(fuel, tj_per_kcal, gwp), DECIMALS),
                factor_unit=f"kgCO2e/{fuel['unit']}",
                valid_year=fuel["valid_year"],
                source=" ".join(parts[:3]) + "".join(parts[3:]),
                version="113公告+114熱值",
            )
        )

    return sorted(factors, key=lambda f: f.factor_id)
