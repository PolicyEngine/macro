"""The December 2026 look: loaded everywhere, and its squares match the registry."""

import re
from pathlib import Path

import site_nav
from evaluation import build

ROOT = Path(__file__).resolve().parent.parent
DATA = build.load()


def _counts(html: str) -> dict:
    return {kind: len(re.findall(rf'class="sq sq-{kind}"', html)) for kind in ("pass", "fail", "none")}


def test_theme_is_the_last_stylesheet_on_every_page():
    for path in site_nav.pages():
        sheets = re.findall(r'<link rel="stylesheet" href="([^"]+)"', Path(path).read_text().split("</head>")[0])
        assert sheets and sheets[-1].startswith("/theme.css?v="), path
        assert sum("theme.css" in s for s in sheets) == 1, path


def test_home_board_lists_seven_models_with_their_own_checks():
    home = (ROOT / "index.html").read_text()
    rows = dict(re.findall(r'<li class="bd-row" data-model="([^"]+)">(.*?)</li>', home))
    assert len(rows) == 7
    for model in DATA["models"]:
        assert _counts(rows[model["id"]]) == build.tally(model)
        assert build.tally_words(model) in rows[model["id"]]
    assert all(re.search(r'class="bd-limit">[^<]+<', row) for row in rows.values())


def test_evaluation_folds_state_their_result_while_closed():
    page = (ROOT / "evaluation/index.html").read_text()
    summaries = re.findall(r'<details class="ev-fold"[^>]*><summary>(.*?)</summary>', page)
    totals = {"pass": 0, "fail": 0, "none": 0}
    for summary in summaries:
        n = _counts(summary)
        assert f'{n["pass"]} pass, {n["fail"]} fail' in summary
        totals = {k: totals[k] + n[k] for k in n}
    assert totals == {k: sum(build.tally(m)[k] for m in DATA["models"]) for k in totals}
