"""The dotted CPI line: made from the round it is drawn beside, and labelled."""

import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

import score  # noqa: E402


def test_file_belongs_to_the_shown_round():
    for path in (HERE / "anchored").glob("*.json"):
        doc = json.loads(path.read_text())
        rnd = HERE / "rounds" / path.stem / "boe-svar.json"
        assert doc["round_id"] == path.stem
        assert doc["round_sha256"] == hashlib.sha256(rnd.read_bytes()).hexdigest()
        assert doc["median"].keys() == json.loads(rnd.read_text())["forecast"].keys()


def test_line_is_labelled_as_an_assumption_or_absent():
    html = score.render_vs_official_variable("cpi")
    if score.anchored_cpi():
        assert "(assumption)" in html and "is not our forecast" in html
    else:
        assert "2% anchor" not in html
    assert "2% anchor" not in score.render_vs_official_variable("gdp")


def test_a_round_without_its_own_file_gets_no_line(monkeypatch):
    monkeypatch.setattr(score, "SVAR_ROUND", HERE / "rounds" / "2026-07-29" / "boe-svar.json")
    assert score.anchored_cpi() == {}
