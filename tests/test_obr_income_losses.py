"""The income tax table on /obr/validation is the model's own result file."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = json.loads((ROOT / "evaluation/sources/obr-macro/income_losses.json").read_text())


def _row(label: str) -> list[str]:
    page = (ROOT / "obr/validation/index.html").read_text()
    table = page[page.index("GDP lost per pound of income tax raised"):].split("</table>", 1)[0]
    row = next(line for line in table.splitlines() if f">{label}<" in line)
    return re.findall(r'class="num">([0-9.]+)<', row)


def test_both_model_rows_match_the_runs():
    for label, run in (("Default", "rise_default"),
                       ("Opt-in response to income losses", "rise_with")):
        assert _row(label) == [f"{v:.2f}" for v in RUNS["runs"][run]["gdp_per_pound"]]


def test_the_quoted_estimates_are_the_files_range():
    values = [e["coefficient"] for e in RUNS["reestimate"]]
    page = (ROOT / "obr/validation/index.html").read_text()
    assert f"comes out at {min(values):.2f} to {max(values):.2f}, against the OBR&rsquo;s 0.10" in page
