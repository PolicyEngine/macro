"""The files a chart links are the files its numbers come from."""

from __future__ import annotations

import csv
import html
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "validation" / "figures"), str(ROOT)]
import make_charts  # noqa: E402

BUILDERS = {chart_id: build for chart_id, build, _ in make_charts.BUILDERS}

# Charts whose printed numbers are worked out from the linked file, not stored
# in it. The test that every file read is linked still covers them.
WORKED_OUT = {
    "obr-anchored": "largest percentage gap between two columns of levels",
    "obr-outturn": "the ONS bars are quarterly growth from the vintage's levels",
    "svar-winrate": "counts of error ratios below one",
}


@pytest.mark.parametrize("chart_id", BUILDERS)
def test_every_file_a_chart_reads_is_linked_under_it(chart_id, monkeypatch):
    read = set()
    for name in ("open", "read_text"):
        def spy(self, *args, _real=getattr(Path, name), **kwargs):
            read.add(self.resolve())
            return _real(self, *args, **kwargs)
        monkeypatch.setattr(Path, name, spy)
    BUILDERS[chart_id]()
    monkeypatch.undo()
    used = {str(p.relative_to(ROOT)) for p in read if p.is_relative_to(ROOT)}
    assert used, "the chart reads no file, so its numbers have no source"
    linked = set(make_charts.source_of(chart_id)[0])
    assert used <= linked, f"{chart_id} reads {sorted(used - linked)} without linking it"


def _numbers(path: Path) -> list[float]:
    """Every number in a data file, wherever it sits."""
    out: list[float] = []

    def walk(node):
        if isinstance(node, dict):
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
        elif isinstance(node, (int, float)) and not isinstance(node, bool):
            out.append(float(node))

    if path.suffix == ".json":
        walk(json.loads(path.read_text()))
    elif path.suffix == ".csv":
        for row in csv.reader(path.open()):
            for cell in row:
                try:
                    out.append(float(cell))
                except ValueError:
                    pass
    return out


def _printed(block: str) -> list[str]:
    """The numbers a chart prints on its marks: value labels, and percentages in
    brackets after a category. Axis ticks are not data."""
    found = []
    for css, text in re.findall(r'<span class="vc-t ([^"]*)"[^>]*>(.*?)</span>', block, re.S):
        text = html.unescape(re.sub("<[^>]+>", "", text)).replace("−", "-")
        if "vc-val" in css.split():
            found += re.findall(r"-?\d+(?:\.\d+)?(?:e-?\d+)?", text)
        elif "vc-lab" in css.split():
            found += re.findall(r"\((-?\d+(?:\.\d+)?)%\)", text)
    return found


def missing_values(chart_id: str, linked: tuple[str, ...]) -> list[str]:
    """Printed numbers that no linked JSON or CSV file holds at the printed precision."""
    stored = [n for path in linked for n in _numbers(ROOT / path)]
    lacks = []
    for text in _printed(make_charts.as_block(BUILDERS[chart_id]())):
        mantissa, _, exponent = text.partition("e")
        places = len(mantissa.partition(".")[2])
        half = 0.5 * 10 ** (int(exponent or 0) - places) * (1 + 1e-9)
        # A share is stored as 0.376, or as a ratio to 1 (0.965), and printed in per cent.
        if not any(abs(v - float(text)) <= half for n in stored for v in (n, 100 * n, 100 * (n - 1))):
            lacks.append(text)
    return lacks


@pytest.mark.parametrize("chart_id", [c for c in BUILDERS if c not in WORKED_OUT])
def test_linked_data_files_hold_the_printed_values(chart_id):
    lacks = missing_values(chart_id, make_charts.source_of(chart_id)[0])
    assert not lacks, f"{chart_id}: no linked file holds {lacks}"


def test_the_value_check_catches_a_link_to_the_wrong_file():
    """The BoE SVAR paper's frozen run does not hold the basic-rate costings."""
    wrong = ("papers/boe-svar/figures/figure_numbers.json",)
    assert missing_values("pe-costing", wrong) == ["6.55", "6.90", "7.01", "8.20"]


def test_the_fan_chart_links_the_file_with_its_outturns():
    _, _, outturns = make_charts.load_svar_fan()
    linked = [ROOT / p for p in make_charts.source_of("svar-fan")[0]]
    code = "\n".join(p.read_text() for p in linked if p.suffix == ".py")
    for var, values in outturns.items():
        listed = re.search(rf"outturn_{var}\s*=\s*\[([^\]]+)\]", code)
        assert listed and [float(v) for v in listed.group(1).split(",")] == values
