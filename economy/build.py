#!/usr/bin/env python3
"""Regenerate the UK and US Economy pages from committed vintages."""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PAGE = ROOT / "economy" / "index.html"
US_PAGE = ROOT / "economy" / "us" / "index.html"


def _topics_module():
    """The topic generator, imported for its series-to-topic table.

    /economy is a hub: it indexes the series and points at the topic page that
    reads each one. The mapping is the topic table itself rather than a second
    copy here, so a series can never be advertised on the hub as belonging to a
    topic that has stopped carrying it — ``topic_link`` raises instead.
    """
    spec = importlib.util.spec_from_file_location(
        "economy_topics", Path(__file__).resolve().parent / "topics.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_TOPICS = _topics_module()
TOPIC_PAGES = _TOPICS.TOPICS
# Keyed by series rather than by slug, because the same slug now exists in two
# countries: /economy/topics/growth and /economy/us/topics/growth are different
# pages reading different series. Series names carry their country prefix, so
# the mapping stays unambiguous and each hub links into its own scope.
SERIES_TOPIC = {
    name: (_TOPICS.topic_url(topic), topic["title"])
    for topic in TOPIC_PAGES
    for name in topic["series"]
}

# The series the US topic pages read, and the two US rate series.
FRED_SERIES = (
    "us_real_gdp",
    "us_cpi",
    "us_unemployment_rate",
    "us_payroll_employment",
)
US_MARKET_SERIES = ("us_federal_funds_rate", "us_treasury_10y")

# Catalogue titles are not reader-facing labels. One table, shared with the
# topic generator, so a series is called the same thing on the hub that indexes
# it and on the topic page that reads it.
PUBLIC_LABELS = _TOPICS.PUBLIC_LABELS


def load(name: str) -> dict:
    series = json.loads((ROOT / "data" / "latest" / f"{name}.json").read_text())
    # ONS stores observations behind a JSON `/data` endpoint, but that is a
    # bad destination for a reader clicking "View source". Keep the API URL
    # in the committed vintage and expose the matching human-readable page.
    if "ons.gov.uk/" in series["url"] and series["url"].endswith("/data"):
        series["url"] = series["url"][: -len("/data")]
    return series


def fmt(value: float, digits: int = 1) -> str:
    return f"{value:,.{digits}f}"


def latest(series: dict) -> dict:
    return series["observations"][-1]


def public_label(series: dict) -> str:
    return PUBLIC_LABELS.get(series["cdid"], series["title"])


def quarter_of(period: str) -> str:
    """Map a monthly period like 2026-06 to its quarter (2026Q2)."""
    if "Q" in period:
        return period
    year, month = period.split("-")
    return f"{year}Q{(int(month) + 2) // 3}"


def longbase_baseline() -> list[dict]:
    """FRB/US October 2026 LONGBASE conditioning baseline, near-term y/y path."""
    path = ROOT / "papers" / "frb-us" / "figures" / "longbase_baseline_yoy.csv"
    lines = [
        line for line in path.read_text().splitlines()
        if line and not line.startswith("#")
    ]
    header = lines[0].split(",")
    return [
        {key: value if key == "quarter" else float(value)
         for key, value in zip(header, line.split(","))}
        for line in lines[1:]
    ]


def baseline_next_open(rows: list[dict], last_observed: str) -> dict:
    """First baseline quarter with no published outturn yet."""
    last_quarter = quarter_of(last_observed)
    for row in rows:
        if row["quarter"] > last_quarter:
            return row
    return rows[-1]


def tracker_note(country: str) -> str:
    """Where the hub's headline charts went: a link to the economy tracker."""
    label = _TOPICS.COUNTRIES[country]["label"]
    return (
        f'    <p class="fc-note-row">{_TOPICS.site_nav.icon("activity", 16)}<span>'
        "Prices, jobs, pay, growth and public finances, with their history: "
        f'<a href="{_TOPICS.tracker_url(country)}">{label} economy tracker →</a></span></p>'
    )


def us_release_dates_absent(names: tuple[str, ...]) -> None:
    """/economy/us says FRED announces no release dates. Check, do not assume.

    The US hub carries no ``Released`` column and no release calendar, and
    tells the reader why. Both absences are claims about the data, so they are
    re-derived here: if a US snapshot ever arrives with either field populated,
    the build fails instead of the page quietly under-reporting what is known.
    """
    announced = sorted(
        name
        for name in names
        if load(name).get("release_updated") or load(name).get("next_release")
    )
    if announced:
        raise RuntimeError(
            f"{', '.join(announced)} now carries a release date, but "
            "/economy/us tells readers FRED supplies none — give the US hub "
            "its Released column and its release calendar back"
        )


def replace(html: str, name: str, value: str) -> str:
    start, end = f"<!-- {name}:begin -->", f"<!-- {name}:end -->"
    updated, count = re.subn(
        re.escape(start) + ".*?" + re.escape(end),
        lambda _: f"{start}\n{value}\n{end}",
        html,
        flags=re.S,
    )
    if count != 1:
        raise RuntimeError(f"expected one {name} block, found {count}")
    return updated


def render_uk() -> str:
    """The UK hub. ``economy-topics`` belongs to economy/topics.py, not here.

    No separate series index or release calendar: the data store (#data,
    spliced in by data/build_page.py) is their one home (DESIGN.md §7.0).
    The hub is the topic directory, the link to the economy tracker, and the
    store.
    """
    html = PAGE.read_text()
    html = replace(html, "economy-tracker", tracker_note("uk"))
    return html


def render_us() -> str:
    """The US hub, the same shape as the UK one: directory, tracker link, sources.

    No stat cards and no indicator table: every reading they carried is on the
    topic page that owns the series, and the hub's job is the provenance
    behind them.
    """
    us_release_dates_absent(FRED_SERIES + US_MARKET_SERIES)
    html = US_PAGE.read_text()
    html = replace(html, "us-economy-tracker", tracker_note("us"))
    return html


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    rendered_uk = render_uk()
    rendered_us = render_us()
    if args.check:
        stale = []
        for path, rendered in (
            (PAGE, rendered_uk),
            (US_PAGE, rendered_us),
        ):
            if rendered != path.read_text():
                stale.append(str(path.relative_to(ROOT)))
        if stale:
            print(f"{', '.join(stale)} stale; run python3 economy/build.py")
            return 1
        print("UK and US Economy pages match committed data")
        return 0
    PAGE.write_text(rendered_uk)
    US_PAGE.write_text(rendered_us)
    print("updated UK and US Economy pages")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
