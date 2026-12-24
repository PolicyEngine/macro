"""Tie the BoE SVAR paper's headline numbers to committed files.

Offline, standard library only. The production run's variance shares and
bands are checked against the copies this repository holds
(``evaluation/sources/boe-svar.json`` and ``comparison_numbers.json``). The
68 per cent bands, the domestic shares, the accepted draws and the effective
sample size are only in the model repository's ``results/summary.md``, which
CI does not have, so they are not checked here.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PAPER = ROOT / "papers" / "boe-svar"
FIGURES = PAPER / "figures"
QUARTERS = ["2024Q3", "2024Q4", "2025Q1", "2025Q2", "2025Q3", "2025Q4", "2026Q1"]


def tex(name: str) -> str:
    return " ".join((PAPER / name).read_text(encoding="utf-8").split())


def load(name: str) -> dict:
    return json.loads((FIGURES / name).read_text(encoding="utf-8"))


ABSTRACT = tex("main.tex")
VALIDATION = tex("sections/validation.tex")
COMPARISON = tex("sections/comparison.tex")
RESULTS = tex("sections/results.tex")
LIMITATIONS = tex("sections/limitations.tex")


def simple(log_difference: float) -> float:
    return 100 * (math.exp(log_difference / 100) - 1)


def table_rows() -> dict[str, list[float]]:
    """Median, band and outturn cells of the quarter-by-quarter table."""
    rows = {}
    for quarter in QUARTERS:
        line = re.search(quarter + r" & (.*?) \\\\", RESULTS).group(1)
        rows[quarter] = [float(x) for x in re.findall(r"-?\d+\.\d", line)]
    return rows


def test_global_shares_match_the_production_run():
    shares = load("comparison_numbers.json")["production_artifact"]
    checks = {
        c["id"]: c["value"]
        for c in json.loads(
            (ROOT / "evaluation/sources/boe-svar.json").read_text(encoding="utf-8")
        )["checks"]
    }
    gdp, cpi = shares["gdp"], shares["cpi"]
    assert checks["fevd_global_share_uk_gdp"] == pytest.approx(gdp / 100)
    assert checks["fevd_global_share_uk_cpi"] == pytest.approx(cpi / 100)
    assert f"explain {gdp} per cent of UK GDP forecast-error variance" in ABSTRACT
    assert f"and {cpi} per cent of UK CPI against roughly 50" in ABSTRACT
    for section in (tex("sections/source.tex"), RESULTS, LIMITATIONS, COMPARISON):
        assert str(gdp) in section and str(cpi) in section


def test_pull_request_check_matches_the_comparison_file():
    numbers = load("comparison_numbers.json")
    check, production = numbers["pull_request_check"], numbers["production_artifact"]
    gdp, cpi = check["gdp_global_share_pct"], check["cpi_global_share_pct"]
    accepted = f"{check['accepted']:,}".replace(",", "{,}")
    draws = f"{check['n_draws']:,}".replace(",", "{,}")
    assert f"{draws} draws, {accepted} accepted) gives {gdp:.1f} and {cpi:.1f}" in VALIDATION
    assert f"{gdp:.1f}\\% & {production['gdp']}" in COMPARISON
    assert f"{cpi:.1f}\\% & {production['cpi']}" in COMPARISON
    assert f"$+{check['oil_impact_world_supply']:.2f}$" in COMPARISON


def test_frozen_forecast_table_matches_the_figure_run():
    table = load("figure_numbers.json")["forecast_table"]
    rows = table_rows()
    for quarter in QUARTERS:
        gdp, cpi = table[quarter]["gdp"][:3], table[quarter]["cpi"][:3]
        printed = rows[quarter]
        assert printed[:3] == pytest.approx([round(x, 1) for x in gdp])
        assert printed[4:7] == pytest.approx([round(x, 1) for x in cpi])


def test_frozen_forecast_ranges_and_errors():
    table = load("figure_numbers.json")["forecast_table"]
    rows = table_rows()
    rmse = {}
    for name, column in (("gdp", 3), ("cpi", 7)):
        medians = [table[q][name][0] for q in QUARTERS]
        assert f"medians of {min(medians):.1f}--{max(medians):.1f} per cent" in ABSTRACT
        errors = [simple(m) - rows[q][column] for m, q in zip(medians, QUARTERS)]
        rmse[name] = math.sqrt(sum(e * e for e in errors) / len(errors))
    sentence = (
        f"{rmse['gdp']:.2f} percentage points for GDP growth and "
        f"{rmse['cpi']:.2f} for CPI inflation"
    )
    assert sentence in ABSTRACT
    assert sentence in RESULTS
    assert sentence in COMPARISON


def test_no_skill_claim_matches_the_rolling_evaluation():
    rolling = load("rolling_evaluation.json")
    q = {
        block: rolling["multiplicity"][block]["drift"]
        for block in ("headline", "production_spec")
    }
    assert all(entry["n_q_below_0.10"] == 0 for entry in q.values())
    published = f"{q['production_spec']['min_q']:.2f}"
    assert f"minimum $q = {published}$ for the published specification" in ABSTRACT
    assert f"\\textbf{{{q['headline']['min_q']:.2f}}} in the headline block" in VALIDATION
    assert f"\\textbf{{{published}}} under the published" in VALIDATION
    assert f"across {rolling['origins']} rolling origins" in ABSTRACT
    assert f"The {rolling['origins']}-origin rolling evaluation" in LIMITATIONS
    ratios = [
        value
        for h in rolling["production_spec"]["horizons"]
        for value in h["relative_rmse_vs_drift_by_variable"].values()
    ]
    below = sum(r < 1 for r in ratios)
    assert f"{below} of the {len(ratios)} ratios" in VALIDATION


def test_band_coverage_matches_the_coverage_evaluation():
    coverage = load("coverage_evaluation.json")

    def mean(block: dict, level: str) -> float:
        cells = [v for h in block["coverage"][level].values() for v in h.values()]
        return 100 * sum(cells) / len(cells)

    assert f"contains the outturn {mean(coverage, '68'):.1f} per cent" in VALIDATION
    assert f"90 per cent band {mean(coverage, '90'):.1f} per cent" in VALIDATION
    published = coverage["production_spec"]
    assert (
        f"is {mean(published, '68'):.1f} and {mean(published, '90'):.1f} per cent"
        in VALIDATION
    )
    assert f"re-estimated at {coverage['origins']} historical" in VALIDATION
