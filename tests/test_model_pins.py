"""The model commit a page shows is the commit this repository installs.

The class of regression this prevents
-------------------------------------
``integration/pyproject.toml`` pins four model repositories by commit. The
model pages quote figures "at a96b476" and link source files at that commit.
A re-pin edits one line of the pyproject and, until now, nothing connected it
to the forty-odd links and the hero strips that name the old commit: the pages
would go on citing artifacts from a commit the hosted tools no longer run.

Three checks, all structural:

* the hero strip on every model page is what ``tools/model_hero.py`` would
  stamp today, which includes the pin chip read from the pyproject;
* each pinned model's four tabs carry that chip;
* every link from the site into a pinned repository *at a commit* names the
  pinned commit, apart from the few listed below that cite an older commit on
  purpose.

Links to ``blob/main`` are not checked here. Some are deliberate (a section
that exists only on ``main``), and telling those from an oversight needs a
person; the pin chip gives the reader the pinned commit either way.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

# (page, 7-character commit) pairs that link a commit other than the pin deliberately.
# Each needs the reason: this list is where a stale link would hide.
HISTORICAL_PINS = {
    # "the figures before that are at c827ab8": the pre-refresh run, named as such.
    ("svar/validation/index.html", "c827ab8"),
    # "the figures before that are at bd77c88": the run before the importance
    # weights were corrected, named as such.
    ("svar/validation/index.html", "bd77c88"),
    # The figures on data through 2026Q2, named as such.
    ("svar/validation/index.html", "af2e5f7"),
    # The paper page names the run its PDF was built from, and says it is older
    # than the site (tests/test_paper_numbers_boe_svar.py checks that note).
    ("papers/boe-svar/index.html", "af2e5f7"),
    # The figures on the old prior, named as such.
    ("svar/validation/index.html", "f7c4339"),
    # Newer than the pins, on purpose: write-ups of tests that exist only at these
    # commits. Neither changes the model code the hosted tools run.
    ("forecasts/index.html", "04b46a3"),
    ("frb-us/validation/index.html", "96365f7"),
}


def _model_hero():
    spec = importlib.util.spec_from_file_location("model_hero", ROOT / "tools" / "model_hero.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("model_hero", module)
    spec.loader.exec_module(module)
    return module


HERO = _model_hero()
PINS = HERO.model_pins()
COMMIT_LINK = re.compile(
    r"github\.com/(PolicyEngine/[\w.-]+)/(?:blob|tree|commit|raw)/([0-9a-f]{7,40})(?=[/\"#?])"
)


def test_every_pinned_model_declares_a_full_commit():
    """Forty hex characters: a branch or a tag would move under the pages."""
    assert set(PINS) == set(HERO.PIN_REPOS)
    for key, (repo, commit) in PINS.items():
        assert re.fullmatch(r"[0-9a-f]{40}", commit), f"{key}: {repo} is pinned to {commit!r}"


@pytest.mark.parametrize("rel", sorted(HERO.PAGES))
def test_model_hero_is_current(rel):
    """``python3 tools/model_hero.py`` would change nothing on this page."""
    source = (ROOT / rel).read_text()
    assert HERO.stamp(rel, source) == source, (
        f"{rel}: the model hero strip is stale. Run `python3 tools/model_hero.py` "
        "(after a re-pin in integration/pyproject.toml this is expected)."
    )


@pytest.mark.parametrize("key", sorted(HERO.PIN_REPOS))
def test_model_tabs_show_the_pinned_commit(key):
    repo, commit = PINS[key]
    href = f'href="https://github.com/{repo}/tree/{commit}"'
    for sub in ("", "methodology/", "validation/", "code/"):
        rel = f"{key}/{sub}index.html"
        source = (ROOT / rel).read_text()
        assert 'class="mh-chip mh-pin"' in source and href in source, (
            f"{rel}: no pin chip linking {repo} at {commit[:7]}"
        )


def test_commit_links_into_pinned_repositories_name_the_pin(pages):
    """A source link at a commit other than the pin cites a superseded artifact."""
    pinned = {repo: commit for repo, commit in PINS.values()}
    stale = []
    for page in pages:
        for match in COMMIT_LINK.finditer(page.source):
            repo, commit = match.groups()
            if repo not in pinned or pinned[repo].startswith(commit):
                continue
            if (page.rel, commit[:7]) in HISTORICAL_PINS:
                continue
            line = page.source.count("\n", 0, match.start()) + 1
            stale.append(f"{page.rel}:{line}: {repo} at {commit[:7]}, pinned at {pinned[repo][:7]}")
    assert not stale, (
        "links cite a commit other than the one integration/pyproject.toml pins "
        "(move them, or list the pair in HISTORICAL_PINS with the reason):\n  "
        + "\n  ".join(stale)
    )


def test_no_link_into_a_pinned_repository_follows_main(pages):
    """``blob/main`` moves under the page: the file it cites can change or go."""
    repos = "|".join(re.escape(repo) for repo, _ in PINS.values())
    moving = re.compile(rf"github\.com/(?:{repos})/(?:blob|tree|raw)/main\b")
    found = [f"{page.rel}: {m.group(0)}" for page in pages for m in moving.finditer(page.source)]
    assert not found, "link the pinned commit instead:\n  " + "\n  ".join(found)


@pytest.mark.parametrize("key", ["pe", "olg"])
def test_non_commit_versions_on_model_tabs(key):
    version, = re.findall(r'policyengine\[models\]==([\d.]+)"', HERO.PYPROJECT.read_text())
    label = f"policyengine {version}" if key == "pe" else "Local install, no repository pin"
    for rel, model in HERO.PAGES.items():
        if model == key and HERO.is_model_tab(rel):
            hero = HERO.HERO_RE.search((ROOT / rel).read_text()).group()
            assert label in hero


def test_svar_caption_formats_the_iso_forecast_date():
    import json

    from assets.make_current_outlooks import boe_chart

    source = ROOT / "papers/boe-svar/figures/current_forecast.json"
    data = json.loads(source.read_text())
    assert data["generated"] == "2026-12-28"
    rendered = boe_chart()
    assert "/forecasts/rounds/2026-12-28/boe-svar.json" in rendered
    assert "Forecast made 28 Dec 2026 from data through 2026Q3." in rendered
