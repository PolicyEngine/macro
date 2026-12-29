"""The newest unemployment round: made from the GDP round it names, and labelled."""

import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

import make_open_fans  # noqa: E402

PATH = make_open_fans._latest_round()
ROUND = json.loads(PATH.read_text())


def test_the_gdp_round_is_the_one_it_was_made_from():
    source = HERE.parent / ROUND["information_set"]["gdp_input"].removeprefix("archived round ")
    assert hashlib.sha256(source.read_bytes()).hexdigest() == ROUND["information_set"]["gdp_input_sha256"]
    gdp = json.loads(source.read_text())
    assert gdp["information_set"]["data_edge"] == ROUND["information_set"]["data_edge"]
    assert list(ROUND["forecast"]) == sorted(gdp["forecast"])[:4]


def test_bands_are_ordered_and_widen():
    widths = []
    for row in ROUND["forecast"].values():
        r = row["unemployment"]
        assert r["lo90"] < r["lo68"] < r["median"] < r["hi68"] < r["hi90"]
        widths.append(r["hi68"] - r["lo68"])
    assert widths == sorted(widths)
    # One quarter ahead the equation's own residual (0.17pp) dominates. Bands
    # with GDP uncertainty alone were about 0.05pp wide.
    assert widths[0] > 0.3


def test_the_chart_says_what_the_bands_carry():
    html = make_open_fans.render()
    assert ROUND["bands"] == "joint"
    assert "GDP and equation uncertainty and still run narrow" in html
    assert "band (GDP uncertainty only)" not in html
    # The July misses are still explained by this, so its coverage stays here.
    old = (make_open_fans.held(level, "gdp_only") for level in (68, 90))
    assert "Bands like July's, with GDP uncertainty only, held {} and {}.".format(*old) in html
