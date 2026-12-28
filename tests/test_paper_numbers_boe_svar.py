"""Tie the BoE SVAR paper's numbers to the files of the run it reports.

Offline, standard library only. The paper is checked against its own frozen
files (``papers/boe-svar/frozen/`` and ``figures/``), which record the model
commit they were run at. The site's figures follow the pin instead
(``tests/test_svar_numbers.py``). When the two commits differ, the paper's page
and every link to the paper from ``/svar`` must say so.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import svar_numbers  # noqa: E402
from model_hero import model_pins  # noqa: E402

PAPER = ROOT / "papers" / "boe-svar"
FIGURES = PAPER / "figures"
FROZEN = PAPER / "frozen"
RUN = json.loads((FROZEN / "RUN.json").read_text(encoding="utf-8"))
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
            (FROZEN / "evaluation.json").read_text(encoding="utf-8")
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


def test_the_corrected_prior_figures_match_the_check():
    """The frozen run's CPI score depended on a prior error (boe-var-model #57)."""
    check = load("edge_prior_check.json")["results"]
    old, new = (check["july_2026"][k] for k in ("old", "corrected"))
    late_old, late = (check["december_2026"][k] for k in ("old", "corrected"))
    cpi = new["cpi"]
    for text in (ABSTRACT, RESULTS, (PAPER / "sections/limitations.tex").read_text()):
        assert f"{cpi['rmse']:.2f}" in text
    assert (
        f"{cpi['rmse']:.2f} percentage points ({cpi['rmse_lowest']:.2f}--"
        f"{cpi['rmse_highest']:.2f} across seeds), against {old['cpi']['rmse']:.2f}"
    ) in RESULTS
    assert f"or {cpi['rmse']:.2f} for CPI inflation with the corrected prior" in COMPARISON
    last = f"CPI median for 2026Q1 is {cpi['medians'][-1]:.1f} per cent"
    assert last in COMPARISON
    assert f"({new['gdp']['rmse']:.2f} against {old['gdp']['rmse']:.2f})" in RESULTS
    assert (
        f"from {late_old['cpi']['rmse']:.2f} to {late['cpi']['rmse']:.2f}" in RESULTS
    )
    page = (PAPER.parents[1] / "svar/validation/index.html").read_text()
    assert f"{new['gdp']['rmse']:.2f}pp GDP, {cpi['rmse']:.2f}pp CPI" in page
    assert f"from {old['cpi']['rmse']:.2f}pp to {cpi['rmse']:.2f}pp" in page
    assert f"CPI error is {late['cpi']['rmse']:.2f}pp" in page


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


def test_the_frozen_files_are_the_ones_of_the_recorded_run():
    assert re.fullmatch(r"[0-9a-f]{40}", RUN["commit"])
    recorded = dict(RUN["copied_from_results_at_that_commit"])
    recorded |= {name: entry["sha256"] for name, entry in RUN["run_for_the_paper"].items()}
    for name, digest in recorded.items():
        assert hashlib.sha256((PAPER / name).read_bytes()).hexdigest() == digest, name
    held = {f"frozen/{p.name}" for p in FROZEN.iterdir()} - {"frozen/RUN.json"}
    assert held <= set(recorded), "a frozen file has no recorded hash"
    assert f"revision \\texttt{{{RUN['commit'][:7]}}}" in ABSTRACT


def test_draws_bands_and_domestic_shares_match_the_frozen_summary():
    run = svar_numbers.summary(FROZEN)
    implementation = tex("sections/implementation.tex")
    assert f"of which \\textbf{{{run['accepted']}}} survive" in implementation
    assert f"(a {run['rate']} per cent acceptance rate)" in implementation
    assert f"effective sample size is \\textbf{{{run['ess']}}}" in implementation
    for text in (COMPARISON, VALIDATION):
        assert f"{run['accepted']} accepted, importance-weighted" in text
    (_, gdp_lo, gdp_hi), (_, cpi_lo, cpi_hi) = run["gdp_global"], run["cpi_global"]
    assert f"run from {gdp_lo} to {gdp_hi} and from {cpi_lo} to {cpi_hi} per cent" in ABSTRACT
    for text in (COMPARISON, VALIDATION):
        assert f"$[{gdp_lo}, {gdp_hi}]$ for GDP and $[{cpi_lo}, {cpi_hi}]$ for CPI" in text
    gdp, (cpi, lo, hi) = run["gdp_domestic"][0], run["cpi_domestic"]
    assert f"it is {gdp} per cent for UK GDP but {cpi} per cent for UK CPI" in VALIDATION
    assert f"$[{lo}, {hi}]$" in VALIDATION and f"$[{lo}, {hi}]$" in COMPARISON
    assert f"{gdp}\\% / {cpi}\\% & ${float(gdp) - 40:+.1f}$ / ${float(cpi) - 40:+.1f}$" in COMPARISON
    assert f"domestic shocks explain {cpi} per cent of UK CPI variance" in ABSTRACT
    assert f"UK CPI variance is {cpi} per cent" in LIMITATIONS
    identified = [100 - float(run[f"{v}_unidentified"][0]) for v in ("gdp", "cpi")]
    assert f"{identified[0]:.0f}\\% / {identified[1]:.0f}\\%" in COMPARISON
    policy = run["gdp"]["UK mon. pol."]
    assert f"UK monetary policy {policy} per cent of UK GDP variance" in ABSTRACT
    assert f"UK monetary policy explains {policy} per cent of UK GDP" in VALIDATION
    assert f"({policy} per cent of GDP variance" in LIMITATIONS
    assert f"UK supply ({run['cpi']['UK supply']}\\% vs {run['cpi']['UK mon. pol.']}\\%)" in COMPARISON


def test_impulse_responses_match_the_frozen_run():
    irf = json.loads((FROZEN / "irf_reference.json").read_text(encoding="utf-8"))["irf"]
    oil = irf["world_supply"]["oil_price"]["median"][0]
    for text in (ABSTRACT, VALIDATION, COMPARISON):
        assert f"{oil:+.2f}" in text
    assert f"${irf['world_supply']['uk_gdp']['median'][20]:.2f}$" in COMPARISON
    assert f"UK CPI is {-irf['uk_monpol']['cpisa']['median'][20]:.2f} per cent lower here" in COMPARISON
    paper = (FROZEN / "irf_vs_paper.md").read_text(encoding="utf-8")
    in68, in90 = re.search(r"68% set at (\d+)% of points and inside the 90% set at (\d+)%", paper).groups()
    sign = re.search(r"the same sign at (\d+)%", paper).group(1)
    assert f"68 per cent band at {in68} per cent of points" in COMPARISON
    assert f"90 per cent band at {in90} per cent" in COMPARISON
    assert f"share a sign at {sign} per cent" in COMPARISON
    ratio = re.search(r"divided by the paper's has a median of ([\d.]+)\.", paper).group(1)
    assert f"this replication to the paper is {ratio}." in COMPARISON


def test_seed_averages_match_the_frozen_runs():
    seeds = json.loads((FROZEN / "global_share_seeds.json").read_text(encoding="utf-8"))
    shares = seeds["runs"]["pull_request"]["shares"]
    gdp, cpi = (100 * shares[v]["mean"]["average"] for v in ("uk_gdp", "uk_cpi"))
    assert f"it gives {gdp:.1f} per cent for UK GDP and {cpi:.1f} per cent for UK CPI" in VALIDATION
    assert f"it gives {100 * shares['uk_cpi']['medians']['average']:.1f} per cent and is outside" in VALIDATION
    many = {row["name"]: row["new"] for row in json.loads(
        (FROZEN / "data_vintage_comparison.json").read_text(encoding="utf-8"))["rows"]}
    assert f"{many['UK GDP: global']:.1f} per cent for GDP and {many['UK CPI: global']:.1f} for CPI" in COMPARISON


NOTE = "Written before the data moved to 2026Q3 on 28 December 2026"


def unmarked_links(html: str) -> list[str]:
    """Paragraphs, list items and cells that link the paper without the note.

    The files under ``figures/`` are data with their own dates, not the paper.
    """
    blocks = re.findall(r"<(?:p|li|td)\b(?:(?!</(?:p|li|td)>).)*?href=\"/papers/boe-svar(?!/figures/)[/\"]"
                        r".*?</(?:p|li|td)>", html, re.S)
    blocks += [row for row in re.findall(r'<a class="pp-row".*?</a>', html, re.S) if 'href="/papers/boe-svar"' in row]
    return [block for block in blocks if NOTE.lower() not in block.lower()]


@pytest.mark.skipif(model_pins()["svar"][1] == RUN["commit"], reason="the paper and the site use one commit")
def test_a_paper_older_than_the_pin_says_so_wherever_it_is_linked():
    page = (PAPER / "index.html").read_text(encoding="utf-8")
    assert NOTE in page and "<strong>" + NOTE in page
    assert RUN["commit"][:7] in page
    for rel in ("svar/index", "svar/methodology/index", "svar/validation/index", "svar/code/index", "models/index"):
        path = ROOT / f"{rel}.html"
        assert not unmarked_links(path.read_text(encoding="utf-8")), path


def test_the_link_check_finds_a_link_without_the_note():
    assert unmarked_links('<p>See the <a href="/papers/boe-svar">paper</a>.</p>')
    assert unmarked_links('<a class="pp-row" href="/papers/boe-svar"><span>BoE SVAR</span></a><p>x</p>')
    assert not unmarked_links(f'<p>See the <a href="/papers/boe-svar">paper</a>. {NOTE}.</p>')
