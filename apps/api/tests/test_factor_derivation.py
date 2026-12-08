"""Emission factors are derived from the official inputs, and the CSV stays in step with them."""

import pandas as pd
import pytest

from app.config import DATA_DIR
from app.core.factor_derivation import derive, fuel_factor, load_inputs
from scripts.build_emission_factors import INPUTS, OUTPUT, render

ODS = DATA_DIR / "knowledge" / "files" / "moenv-factors-113.ods"


def test_csv_is_generated_from_the_inputs():
    assert OUTPUT.read_text(encoding="utf-8") == render(), "run: python -m scripts.build_emission_factors"


def test_fuel_factors_follow_the_guideline_formula():
    # LHV (kcal/L) × 4.1868e-9 TJ/kcal × (CO2 + CH4 × 28 + N2O × 265) kg/TJ, worked by hand.
    # Combustion methane is non-fossil (GWP 28): MOENV FAQ, 排放量計算 Q10.
    expected = {
        "汽油": 7586 * 4.1868e-9 * (69300 + 25 * 28 + 8 * 265),
        "柴油": 8636 * 4.1868e-9 * (74100 + 3.9 * 28 + 3.9 * 265),
        "天然氣": 8067 * 4.1868e-9 * (56100 + 1 * 28 + 0.1 * 265),
    }
    factors = {f.activity_type: f for f in derive(load_inputs(INPUTS))}
    for activity, value in expected.items():
        assert factors[activity].factor_value == pytest.approx(value, abs=5e-5)
    assert factors["外購電力"].factor_value == 0.466
    # CO2 alone is the bulk of each fuel factor: a sanity check on the unit conversion.
    assert factors["汽油"].factor_value == pytest.approx(2.29, abs=0.01)


def test_every_factor_names_its_sources():
    for factor in derive(load_inputs(INPUTS)):
        assert "示範" not in factor.source
        assert len(factor.source) <= 500  # EmissionFactor.source column
    gasoline = next(f for f in derive(load_inputs(INPUTS)) if f.activity_type == "汽油")
    assert "7,586 kcal/L" in gasoline.source and "69,300" in gasoline.source and "氧化觸媒" in gasoline.source


def test_rounding_keeps_kilogram_precision():
    inputs = load_inputs(INPUTS)
    diesel = next(f for f in inputs["fuels"] if f["activity_type"] == "柴油")
    exact = fuel_factor(diesel, inputs["tj_per_kcal"], inputs["gwp"])
    stored = next(f for f in derive(inputs) if f.activity_type == "柴油").factor_value
    assert abs(exact - stored) * 100_000 < 10  # under 10 kg over 100,000 L


def _row(sheet: pd.DataFrame, label: str) -> list:
    for row in sheet.itertuples(index=False):
        if any(isinstance(cell, str) and cell.strip() == label for cell in row):
            return [cell for cell in row if isinstance(cell, int | float) and not pd.isna(cell)]
    raise AssertionError(f"{label} not found")


@pytest.mark.skipif(not ODS.exists(), reason="official ODS not downloaded (python -m scripts.download_knowledge)")
def test_inputs_match_the_published_ods():
    sheets = list(pd.read_excel(ODS, engine="odf", sheet_name=None, header=None).values())
    stationary, mobile, gwp_table = sheets[1], sheets[2], sheets[-1]
    fuels = {f["activity_type"]: f["kg_per_tj"] for f in load_inputs(INPUTS)["fuels"]}

    co2_ch4_n2o = _row(stationary, "Natural Gas")[:3]
    assert co2_ch4_n2o == [fuels["天然氣"]["CO2"], fuels["天然氣"]["CH4"], fuels["天然氣"]["N2O"]]
    assert _row(mobile, "Motor Gasoline")[0] == fuels["汽油"]["CO2"]
    assert _row(mobile, "Gas/ Diesel")[0] == fuels["柴油"]["CO2"]
    assert _row(mobile, "Motor Gasoline - Oxidation Catalyst")[:2] == [fuels["汽油"]["CH4"], fuels["汽油"]["N2O"]]
    assert _row(mobile, "Gas / Diesel Oil")[:2] == [fuels["柴油"]["CH4"], fuels["柴油"]["N2O"]]

    gwp = load_inputs(INPUTS)["gwp"]
    published = {(row[1], int(row[2])) for row in gwp_table.itertuples(index=False) if row[1] in ("CH4", "N2O")}
    assert ("CH4", gwp["CH4"]) in published and ("N2O", gwp["N2O"]) in published
