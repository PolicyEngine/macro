"""The option figures on the validation pages match the model's own results."""

import json
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = json.loads((ROOT / "papers/boe-svar/figures/flat_and_anchored.json").read_text())
SPECS = RESULTS["specs"]


def block(page: str, start: str, end: str) -> str:
    text = (ROOT / page).read_text()
    return text[text.index(start):].split(end, 1)[0]


def test_boe_bars_and_counts():
    html = block("svar/validation/index.html", 'id="flat-path"', "</section>")
    values = re.findall(r'opt-val num">([0-9.]+)<', html)
    means = [SPECS[n]["vs_drift"]["mean_rmse_ratio"] for n in ("published", "flat", "anchor", "both")]
    assert values == [f"{m:.2f}" for m in means]
    # The reference line sits at 80% of the track, so 1.00 is 80%.
    assert re.findall(r'opt-fill [\w-]+" style="width:([0-9.]+)%', html) == [f"{80 * m:.1f}" for m in means]
    both, published = SPECS["both"]["vs_drift"], SPECS["published"]["vs_drift"]
    assert (f"{both['rmse_below_of_64']} of 64 average errors beat the benchmark, "
            f"up from {published['rmse_below_of_64']}") in html
    assert both["significantly_below_of_64"] == 0 and "none significantly" in html
    assert f"{RESULTS['origins']} forecast dates" in html


def test_boe_gain_without_sterling_and_oil():
    html = block("svar/validation/index.html", 'id="flat-path"', "</section>")

    def mean(name):
        cells = [math.log(v) for k, row in SPECS[name]["vs_drift"]["rmse_ratio"].items()
                 if k not in ("eri", "oil_price") for v in row]
        return math.exp(sum(cells) / len(cells))

    published, both = mean("published"), mean("both")
    assert f"Without them the error goes from {published:.2f} to {both:.2f}" in html
    assert f"or {100 * (1 - both / published):.0f}% without sterling and oil" in html


def test_boe_changes_by_variable():
    html = block("svar/validation/index.html", 'id="flat-path"', "</section>")
    ratios = SPECS["both"]["vs_published"]
    falls = [100 * (1 - v) for v in ratios["rmse_ratio"]["bank_rate"]]
    assert f"Bank Rate errors fall by {min(falls):.0f}&ndash;{max(falls):.0f}%" in html
    assert round(100 * (1 - ratios["rmse_ratio"]["cpisa"][7])) == 1
    assert all(1 < v < 1.03 for v in ratios["crps_ratio"]["cpisa"][:4])


def test_the_page_says_the_rule_failed_and_where():
    html = block("svar/validation/index.html", 'id="flat-path"', "</section>")
    worst = RESULTS["rule"]["all_origins"]
    assert not RESULTS["rule"]["met"] and worst["worst_cell"] == "crps_cpisa_h2"
    assert f"UK CPI two quarters ahead got {100 * (worst['worst_ratio'] - 1):.1f}% worse" in html


def test_each_option_says_whether_it_is_on():
    html = block("svar/validation/index.html", 'id="flat-path"', "</section>")
    assert "off by default" in html and "not in the hosted tool" in html
    html = block("obr/validation/index.html", 'id="small-model"', "</details>")
    assert "on by default" in html and ">in the hosted tool" in html
