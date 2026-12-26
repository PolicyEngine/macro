"""The option figures on the validation pages match the model's own results."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = json.loads((ROOT / "papers/boe-svar/figures/flat_path_evaluation.json").read_text())["candidates"]
PUBLISHED, OPTION = RESULTS["unconditional"], RESULTS["flat_eri_oil"]


def block(page: str, start: str, end: str) -> str:
    text = (ROOT / page).read_text()
    return text[text.index(start):].split(end, 1)[0]


def test_boe_bars_and_counts():
    html = block("svar/validation/index.html", 'id="flat-path"', "</section>")
    values = re.findall(r'opt-val num">([0-9.]+)<', html)
    keys = ("mean_relative_rmse_vs_drift", "mean_first_half", "mean_second_half")
    assert values == [f"{r[k]:.2f}" for k in keys for r in (PUBLISHED, OPTION)]
    assert (f"{OPTION['below_drift_of_64']} of 64 forecasts beat the benchmark, "
            f"up from {PUBLISHED['below_drift_of_64']}") in html
    assert OPTION["significantly_below_drift_of_64"] == 0 and "none significantly" in html


def test_boe_changes_by_variable():
    html = block("svar/validation/index.html", 'id="flat-path"', "</section>")
    ratios = OPTION["relative_rmse_vs_unconditional"]

    def cut(name):
        falls = [100 * (1 - v) for v in ratios[name]]
        return f"{min(falls):.0f}&ndash;{max(falls):.0f}%"

    assert f"Bank Rate errors fall by {cut('bank_rate')}" in html
    assert f"sterling by {cut('eri')} and oil by {cut('oil_price')}" in html
    assert all(abs(v - 1) < 0.01 for v in ratios["uk_gdp"])
    assert all(1 <= v <= 1.0101 for v in ratios["cpisa"])


def test_both_options_say_they_are_off_and_not_hosted():
    for page, anchor, end in (
        ("svar/validation/index.html", 'id="flat-path"', "</section>"),
        ("obr/validation/index.html", 'id="small-model"', "</details>"),
    ):
        html = block(page, anchor, end)
        assert "off by default" in html and "not in the hosted tool" in html
