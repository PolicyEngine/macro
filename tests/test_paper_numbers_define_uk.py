"""Headline numbers of the DEFINE-UK paper must match the committed outputs."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAPER = ROOT / "papers/define-uk"
CHECKS = {c["id"]: c for c in json.loads(
    (ROOT / "evaluation/sources/define-uk.json").read_text())["checks"]}
MAIN = (PAPER / "main.tex").read_text()
ABSTRACT = MAIN[MAIN.index(r"\begin{abstract}"):MAIN.index(r"\end{abstract}")]
SECTIONS = {p.stem: p.read_text() for p in (PAPER / "sections").glob("*.tex")}


def _note(check, pattern):
    """A figure the evaluation file gives only in a note."""
    return float(re.search(pattern, CHECKS[check]["note"]).group(1))


def test_the_clean_room_gaps_are_the_committed_ones():
    fitted, printed = "cleanroom_gdp_gap_fitted", "cleanroom_gdp_gap_unfitted"
    real = r"Real GDP: (0\.\d+)"
    shares = [CHECKS[fitted]["value"], _note(fitted, real), CHECKS["cleanroom_emissions_gap"]["value"],
              CHECKS[printed]["value"], _note(printed, real)]
    nominal, real_gdp, emissions, nominal_p, real_p = (100 * s for s in shares)
    for name, text in {"abstract": ABSTRACT, "conclusion": SECTIONS["limitations"],
                       "reimplementation": SECTIONS["reimplementation"]}.items():
        for want in (f"{nominal:.3f} per cent", f"{real_gdp:.3f} per cent",
                     f"{emissions:.2f} per cent", f"({nominal_p:.3f}, {real_p:.3f} and "):
            assert want in text, (name, want)


def test_growth_and_emissions_are_the_committed_ones():
    growth = CHECKS["baseline_gdp_growth_2025"]["value"]
    assert f"{growth:.2f} per cent" in ABSTRACT
    assert f"{growth:.2f} per cent" in SECTIONS["limitations"]
    for horizon in ("near", "mid", "far"):
        check = CHECKS[f"baseline_emissions_{horizon}"]
        run, table = check["value"], check["benchmark"]["value"]
        assert f"{run:.0f} vs {table:.0f}" in ABSTRACT, horizon
        assert f"{table:.2f}" in SECTIONS["appendix"], horizon


def test_the_multiplier_and_its_profile_are_the_committed_ones():
    questions = json.loads((ROOT / "models/compare/results.json").read_text())["questions"]
    (cell,) = [c for q in questions if q["id"] == "spending"
               for c in q["cells"] if c["model"] == "define"]
    text = cell["multiplier"]
    headline = re.match(r"(\d\.\d\d) nominal", text).group(1)
    first, to_2031, to_2034 = re.search(
        r"(\d\.\d\d) after one year, (\d\.\d\d) to 2031, (\d\.\d\d) to 2034", text).groups()
    full, secondary = re.search(r"(\d\.\d\d) nominal, and (\d\.\d\d) per", text).groups()
    assert rf"\textbf{{{headline}}}" in ABSTRACT
    assert f"{first} after one year" in ABSTRACT
    for name in ("limitations", "calibration"):
        assert headline in SECTIONS[name] and f"{first} after one year" in SECTIONS[name]
        assert secondary in SECTIONS[name]
    assert (f"{first} after one year, {to_2031} to 2031, {to_2034} to 2034 and {headline} to 2040"
            in SECTIONS["calibration"])
    assert full in SECTIONS["calibration"]
