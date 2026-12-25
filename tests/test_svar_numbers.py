"""The BoE SVAR figures typed into the pages are the ones in the model's results.

``tools/svar_numbers.py`` works each figure out from the copies in
``evaluation/sources/boe-svar/`` and writes it into the sentences that quote it.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "evaluation" / "sources"


def _tool():
    spec = importlib.util.spec_from_file_location("svar_numbers", ROOT / "tools" / "svar_numbers.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("svar_numbers", module)
    spec.loader.exec_module(module)
    return module


TOOL = _tool()


def test_every_quoted_figure_is_current():
    texts, missing = TOOL.rendered()
    assert not missing, "sentences not found:\n  " + "\n  ".join(missing)
    stale = [rel for rel, text in texts.items() if text != (ROOT / rel).read_text()]
    assert not stale, f"run python3 tools/svar_numbers.py: {stale}"


def test_the_numbers_still_support_the_words_around_them():
    assert TOOL.judgements() == []


def test_the_copies_are_from_the_same_commit_as_the_evaluation_file():
    manifest = json.loads((SOURCES / "MANIFEST.json").read_text())["sources"]
    assert (SOURCES / "boe-svar" / "COMMIT").read_text().strip() == manifest["boe-svar"]["commit"]


def test_a_wrong_figure_is_replaced_and_a_lost_sentence_is_reported():
    values = {"share": "52.2"}
    assert TOOL._fill("about 49.9% of variance", "about {share}% of", values) == ("about 52.2% of variance", 1)
    assert TOOL._fill("nearly half of variance", "about {share}% of", values)[1] == 0
