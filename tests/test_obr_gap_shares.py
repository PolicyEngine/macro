"""The gap shares on /obr/validation follow from the model's committed results.

"Why three of five benchmarked checks fail" says how much of the gap between the
model's first-year spending multiplier and the OBR's figure closes when imports
respond, and how much closes on the listing's own equations. The sentence is
typed. These tests work the numbers out from the copies of the model's result
files in ``evaluation/sources/obr-macro/`` and the registry's benchmark.
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "evaluation" / "sources"
CHECK = "gov_consumption_multiplier_y1"


def _benchmark() -> float:
    checks = json.loads((ROOT / "evaluation" / "registry.json").read_text())["checks"]
    return next(c["benchmark"]["value"] for c in checks if c["id"] == CHECK)


def _shares() -> dict[str, float]:
    benchmark = _benchmark()
    rows = json.loads((SOURCES / "obr-macro" / "evaluation_variants.json").read_text())["rows"]
    row = next(r for r in rows if r["id"] == CHECK)
    assert row["benchmark"]["value"] == benchmark
    values = {tuple(v["switches"]): v["value"] for v in row["variants"]}
    # Imports respond by default since 26 December 2026, so the switched run is
    # the one with imports held; the shares still start from that one.
    default, imports = values[("import_response",)], values[()]

    run = json.loads((SOURCES / "obr-macro" / "demand_overlays.json").read_text())["shocks"]["cgg_1pct_gdp"]
    shock = sum(run["shock_m"][:4])

    def first_year(name: str) -> float:
        return sum(run[name]["delta_gdp_m"][:4]) / shock

    # Goods imports held, so only the listing's services equation responds.
    own = first_year("default") - first_year("import_response_goods_elasticity_0")
    # The two files are separate runs of the same experiment.
    assert abs(first_year("default") - default) < 5e-4
    assert abs(first_year("import_response") - imports) < 5e-4
    return {
        "default": default,
        "imports": imports,
        "imports_share": 100 * (default - imports) / (default - benchmark),
        "own_share": 100 * own / (first_year("default") - benchmark),
    }


def _sentence() -> str:
    page = (ROOT / "obr" / "validation" / "index.html").read_text()
    item = re.search(r"<li><strong>Spending, first year\.</strong>.*?</li>", page, re.S)
    assert item, "the spending item of why-checks-fail is gone"
    return html.unescape(re.sub(r"<[^>]+>", "", item.group(0)))


def test_the_copies_are_from_the_same_commit_as_the_evaluation_file():
    manifest = json.loads((SOURCES / "MANIFEST.json").read_text())["sources"]
    assert (SOURCES / "obr-macro" / "COMMIT").read_text().strip() == manifest["obr-macro"]["commit"]


def test_the_sentence_quotes_the_computed_shares():
    s, text = _shares(), _sentence()
    assert f"from {s['default']:.2f} to {s['imports']:.2f}" in text
    assert f"about a fifth ({s['imports_share']:.0f}%) of the gap to {_benchmark():.2f}" in text
    assert abs(s["imports_share"] - 20) < 2.5, "no longer about a fifth"
    assert f"Only {s['own_share']:.0f}% of the gap closes on the listing" in text
