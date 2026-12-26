"""The OBR paper's headline figures follow from committed files.

The current (October 2026) figures come from the two series the paper plots and
the copy of the model's evaluation file. The November 2025 study and the July
2026 price shock have their own preserved series.
"""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAPER = ROOT / "papers" / "obr-macro"
FIGURES = PAPER / "figures"


def _tex(name: str) -> str:
    return re.sub(r"\s+", " ", (PAPER / name).read_text())


def _rows(name: str) -> list[dict[str, str]]:
    with (FIGURES / name).open() as f:
        return list(csv.DictReader(f))


def _mape(rows: list[dict[str, str]], code: str) -> float:
    gaps = [abs(float(r[f"{code}_model"]) / float(r[f"{code}_efo"]) - 1) for r in rows]
    return 100 * sum(gaps) / len(gaps)


def _evaluation() -> dict[str, float]:
    checks = json.loads((ROOT / "evaluation/sources/obr-macro.json").read_text())["checks"]
    return {c["id"]: c["value"] for c in checks}


def test_anchored_and_free_running_gaps():
    anchored, free = _rows("fig_anchored_data.csv"), _rows("fig_free_running_data.csv")
    gdp, cons = _mape(anchored, "GDPM"), _mape(anchored, "CONS")
    raw_gdp, raw_cons, income = (_mape(free, c) for c in ("GDPM", "CONS", "HHDI"))
    values = _evaluation()
    # The plotted series are the pinned model's.
    assert abs(gdp - values["anchored_baseline_gap_gdp"]) < 1e-3
    assert abs(raw_gdp - values["free_running_gap_gdp"]) < 1e-3
    assert abs(raw_cons - values["free_running_gap_consumption"]) < 1e-3

    main, section = _tex("main.tex"), _tex("sections/calibration.tex")
    assert f"GDP MAPE is {gdp:.2f} per cent and consumption {cons:.2f} per cent" in main
    assert f"{raw_gdp:.2f} per cent for GDP and {raw_cons:.2f} per cent for consumption" in main
    assert f"GDP MAPE is {gdp:.2f} per cent and consumption {cons:.2f} per cent" in section
    assert rf"Real GDP & MAPE & {raw_gdp:.2f}\%" in section
    assert rf"Consumption & MAPE & {raw_cons:.2f}\%" in section
    assert rf"Household income & MAPE & {income:.2f}\%" in section
    conclusion = _tex("sections/conclusion.tex")
    assert f"reproduces it to {gdp:.2f} per cent" in conclusion
    assert f"{raw_gdp:.2f} per cent on GDP and {raw_cons:.2f} per cent on consumption" in conclusion
    assert rf"GDP / consumption & {raw_gdp:.2f}\% / {raw_cons:.2f}\%" in _tex("sections/comparison.tex")


def test_the_november_2025_study():
    rows = _rows("fig_comparison_data.csv")
    mape = sum(abs(float(r["pct_dev"])) for r in rows) / len(rows)
    assert f"GDP MAPE of {mape:.2f} per cent" in _tex("main.tex")
    assert f"to {mape:.2f} per cent on GDP" in _tex("sections/conclusion.tex")
    assert rf"MAPE vs EFO & {mape:.2f}\%" in _tex("sections/calibration.tex")


def test_the_worked_reform():
    rows = _rows("fig_reform_data.csv")
    first, last = float(rows[0]["pct_gdp"]), float(rows[-1]["pct_gdp"])
    main = _tex("main.tex")
    assert f"$-${-first:.2f} per cent on impact to $-${-last:.2f} per cent by end-2027" in main
    assert f"$-${-first:.3f} per cent on impact in 2026Q1" in _tex("sections/results.tex")
    costing = json.loads((ROOT / "papers/pe-microsim/figures/basic_rate_costing.json").read_text())
    annual = costing["runs"][0]["annual_costings_bn"]
    recorded = rf"\pounds {annual['2026']:.2f} billion and \pounds {annual['2030']:.2f} billion"
    assert recorded in _tex("sections/results.tex")


def test_the_price_shock_panel():
    rows = [r for r in _rows("experiments_quarterly.csv") if r["reform"].startswith("VAT")]
    text = _tex("sections/experiments.tex")
    for year in ("2025", "2026", "2027"):
        part = [r for r in rows if r["period"].startswith(year)]
        share = sum(float(r["pct_gdp"]) for r in part) / len(part)
        level = sum(float(r["delta_gdp_m"]) for r in part) / len(part) / 1000
        assert rf"\quad {year} & ${share:.2f}$ & ${level:.3f}$" in text


def test_one_income_tax_ratio():
    """The paper gave the same ratio as 0.34 in one section and 0.37 in another."""
    comparison, experiments = _tex("sections/comparison.tex"), _tex("sections/experiments.tex")
    # The paper's runs hold imports. They respond by default since 26 December
    # 2026, so the comparable value is the "imports held" variant.
    rows = json.loads((ROOT / "evaluation/sources/obr-macro/evaluation_variants.json").read_text())["rows"]
    row = next(r for r in rows if r["id"] == "income_tax_multiplier_y1")
    first_year = next(v["value"] for v in row["variants"] if v["switches"] == ["import_response"])
    assert f"averages {first_year:.2f} over the first year" in comparison
    assert "0.37 in the twelfth" in comparison and "0.37 in the twelfth" in experiments
    assert "passes 0.3 in the eighth quarter" in comparison
    assert "passes 0.3 in the eighth quarter" in experiments
    assert not re.search(r"0\.34\b", comparison + experiments)
