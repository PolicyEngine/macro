"""The FRB/US paper's own numbers must match the files committed beside it.

The paper is on the April 2026 LONGBASE with shocks from 2026Q1. So are
figures/results.json and figures/pyfrbus_comparison.csv. The tracking and
pyfrbus gaps (5.6e-17, 6.0e-9, 1.4e-8) have no source file in this
repository, so they are only checked for agreement between passages.
"""
import csv
import json
import re
from pathlib import Path

import pytest

PAPER = Path(__file__).resolve().parents[1] / "papers" / "frb-us"
RES = json.loads((PAPER / "figures" / "results.json").read_text())
QUARTERS = RES["quarters"]


def tex(name):
    path = PAPER / "main.tex" if name == "main" else PAPER / "sections" / f"{name}.tex"
    return path.read_text()


def year(run, n):
    path = RES[run]["xgdp_pct"][4 * (n - 1):4 * n]
    assert len(path) == 4
    return f"{sum(path) / 4:.2f}"


Y = {(run, n): year(run, n) for run in ("gov_taylor", "gov_fixed", "taxcut") for n in (1, 2)}

TABLES = {
    "tab:irf": [("mp100", k) for k in ("rff_pp", "xgdp_pct", "lur_pp", "picxfe_pp")],
    "tab:fiscal": [None] + [("gov_taylor", k) for k in ("xgdp_pct", "lur_pp", "rff_pp")],
    "tab:rulecompare": [(run, k) for run in ("gov_taylor", "gov_fixed")
                        for k in ("xgdp_pct", "rff_pp", "picxfe_pp")],
    "tab:taxcut": [("taxcut", k) for k in
                   ("drev_pctgdp", "xgdp_pct", "lur_pp", "rff_pp", "picxfe_pp")],
}


@pytest.mark.parametrize("label,rows", [("tab:irf", 20), ("tab:fiscal", 5),
                                        ("tab:rulecompare", 6), ("tab:taxcut", 7)])
def test_quarterly_tables_match_results(label, rows):
    body = tex("results").split(rf"\label{{{label}}}")[1].split(r"\end{tabular}")[0]
    found = re.findall(r"^(20\d\dQ\d) &(.*)\\\\", body, re.M)
    assert len(found) == rows
    for quarter, cells in found:
        cells = [re.search(r"-?\d+\.\d+", c).group() for c in cells.split("&")]
        assert len(cells) == len(TABLES[label])
        for cell, source in zip(cells, TABLES[label]):
            if source is None:
                continue
            value = RES[source[0]][source[1]][QUARTERS.index(quarter)]
            digits = len(cell.split(".")[1])
            assert float(cell) == float(f"{value:.{digits}f}"), (label, quarter, source)


def test_multipliers_in_abstract_intro_and_tables():
    g1, g2 = Y["gov_taylor", 1], Y["gov_taylor", 2]
    p1, p2 = Y["gov_fixed", 1], Y["gov_fixed", 2]
    t1, t2 = Y["taxcut", 1], Y["taxcut", 2]
    main, intro, results, comparison = map(tex, ("main", "intro", "results", "comparison"))
    assert f"{g1} in the first year and {g2} in the second" in main
    assert f"against {p1} and {p2} when the funds rate is pegged" in main
    assert f"only {float(t1):.1f}--{float(t2):.1f}," in main
    assert f"multipliers of {g1} in the first year and {g2} in the second" in intro
    assert f"raises them to {p1} and {p2}" in intro
    assert f"only {t1} in the first year and {t2} in the second" in intro
    for row in (f"Purchases, inertial Taylor rule & ${g1}$ & ${g2}$",
                f"Purchases, funds rate pegged & ${p1}$ & ${p2}$",
                f"Personal tax cut, Taylor rule & ${t1}$ & ${t2}$"):
        assert row in results
    for row in (f"yr~1, Taylor rule & ${g1}$", f"yr~2, Taylor rule & ${g2}$",
                f"yr~1, funds rate pegged & ${p1}$", f"yr~2, funds rate pegged & ${p2}$",
                f"Multiplier, yr~1 & ${t1}$", f"Multiplier, yr~2 & ${t2}$"):
        assert row in comparison


def test_funds_rate_shock_headlines():
    run = RES["mp100"]
    gdp, gap = min(run["xgdp_pct"]), min(run["xgap2_pp"])
    jobs, core = max(run["lur_pp"]), min(run["picxfe_pp"])
    assert QUARTERS[run["xgdp_pct"].index(gdp)] == "2027Q4"
    assert (f"lowers real GDP by {-gdp:.2f} per cent at its trough seven quarters out, raises "
            f"the unemployment rate by up to {jobs:.2f} percentage point, and lowers core PCE "
            f"inflation by up to {-core:.3f}") in tex("intro")
    comparison = tex("comparison")
    for text in (f"Real GDP, trough & ${gdp:.2f}", f"Output gap, trough & ${gap:.2f}$pp",
                 f"Unemployment, peak & $+{jobs:.2f}$pp",
                 f"Core PCE inflation, trough & ${core:.3f}$pp"):
        assert text in comparison


def test_cost_push_paragraph():
    core = RES["costpush"]["picxfe_pp"]
    assert QUARTERS[core.index(max(core))] == "2026Q4"
    assert (f"to $+{core[5]:.1f}$, within two quarters of the shock being switched off "
            f"and to $+{core[7]:.1f}$ by 2027Q4") in tex("results")


def test_pyfrbus_overlay_is_the_same_run_and_gap():
    rows = list(csv.DictReader((PAPER / "figures" / "pyfrbus_comparison.csv").open()))
    assert [r[""] for r in rows] == QUARTERS[:20]
    keys = ("xgdp_pct", "rff_pp", "lur_pp", "picxfe_pp")
    gap = max(abs(float(r["ours_" + k]) - float(r["vendor_" + k])) for r in rows for k in keys)
    assert f"{gap:.0e}" == "6e-13" and r"$6\times10^{-13}$ on the series shown" in tex("comparison")
    for k in keys:
        assert [float(r["ours_" + k]) for r in rows] == RES["mp100"][k][:20]


def test_solver_gaps_are_stated_the_same_everywhere():
    for name in ("main", "intro", "validation", "comparison", "appendix"):
        assert r"6.0\times10^{-9}" in tex(name), name
        assert r"5.6\times10^{-17}" in tex(name), name
    for name in ("main", "intro", "validation"):
        assert r"1.4\times10^{-8}" in tex(name), name
