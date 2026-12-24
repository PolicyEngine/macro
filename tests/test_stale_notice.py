"""The notice that the data store is behind an announced release (data/stale.py).

The visible-or-hidden choice is made twice: here from committed dates, and in
economy/stale.js from the reader's day. These tests cover the first and the
wording, which must be true on any day.
"""

from __future__ import annotations

import importlib.util
import re
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("data_stale", ROOT / "data" / "stale.py")
stale = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stale)

LABELS = {"A": "Series A", "B": "Series B"}


def snapshot(cdid="A", next_release="20 January 2027", vintage="2026-12-16"):
    return {"cdid": cdid, "title": cdid, "source": "ONS", "next_release": next_release, "vintage": vintage}


@pytest.mark.parametrize("last_fetch, hidden", [
    (date(2026, 12, 24), True),   # the store has not reached the date
    (date(2027, 1, 20), True),    # fetched on the day: the release may come later that day
    (date(2027, 1, 21), False),   # fetched after it, and still no newer snapshot
])
def test_shown_in_the_page_only_once_the_store_is_past_the_date(last_fetch, hidden):
    out = stale.notices([snapshot()], LABELS, last_fetch)
    assert (" hidden>" in out) is hidden
    assert 'data-due="2027-01-20"' in out


def test_the_words_are_the_same_in_both_states():
    before, after = (stale.notices([snapshot()], LABELS, day) for day in (date(2026, 12, 24), date(2027, 2, 1)))
    assert before.replace(" hidden", "") == after
    assert "announced a release for 20 January 2027: Series A" in after
    assert "latest snapshot here is from 16 December 2026" in after


@pytest.mark.parametrize("item", [
    snapshot(next_release=None), snapshot(next_release="to be confirmed"),
    snapshot(vintage="2027-01-20"), snapshot(vintage="2027-01-21"),
])
def test_no_date_or_a_snapshot_from_the_date_gives_no_notice(item):
    assert stale.notices([item], LABELS, date(2027, 2, 1)) == ""


def test_series_with_the_same_dates_share_one_notice():
    out = stale.notices([snapshot("A", "20  January 2027"), snapshot("B")], LABELS, date(2026, 12, 24))
    assert out.count("<aside") == 1 and "Series A and Series B" in out


def test_every_announced_series_is_covered_on_the_data_page():
    page = (ROOT / "economy" / "index.html").read_text()
    names = [path.stem for path in (ROOT / "data" / "latest").glob("*.json")]
    series, _ = stale.load(tuple(names))
    for item in series:
        due = stale.announced(item.get("next_release"))
        if due and date.fromisoformat(item["vintage"]) < due:
            assert f'data-due="{due.isoformat()}"' in page, item["series"]


def test_the_script_only_reveals():
    """It may show a hidden notice; it must not hide one the build made visible."""
    script = (ROOT / "economy" / "stale.js").read_text()
    assert re.findall(r"\.hidden = (\w+)", script) == ["false"]
