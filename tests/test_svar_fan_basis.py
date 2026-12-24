"""The frozen-origin SVAR fan is drawn on the basis of the outturns beside it (#208)."""

import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "validation" / "figures"), str(ROOT)]
import make_charts  # noqa: E402


def test_fan_paths_are_simple_yearly_rates_like_the_outturns():
    figures = ROOT / "papers" / "boe-svar" / "figures"
    # The committed paths are log differences: the figure script uses forecast.yoy.
    assert "forecast.yoy(" in (figures / "make_figures.py").read_text()
    table = json.loads((figures / "figure_numbers.json").read_text())["forecast_table"]
    quarters, series, _ = make_charts.load_svar_fan()
    for var in ("gdp", "cpi"):
        for i, key in enumerate(("median", "lo68", "hi68")):
            for quarter, drawn in zip(quarters, series[var][key], strict=True):
                simple = 100 * (math.exp(table[quarter][var][i] / 100) - 1)
                assert math.isclose(drawn, simple, abs_tol=1e-9)


def test_the_page_quotes_the_rmse_on_that_basis():
    _, series, outturns = make_charts.load_svar_fan()
    page = (ROOT / "svar" / "validation" / "index.html").read_text()
    rmse = {
        var: math.sqrt(sum((m - o) ** 2 for m, o in zip(series[var]["median"], actual)) / len(actual))
        for var, actual in outturns.items()
    }
    quoted = f"RMSE {rmse['gdp']:.2f}pp GDP, {rmse['cpi']:.2f}pp CPI"
    assert len(re.findall(re.escape(quoted), page)) == 2
