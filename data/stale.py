"""The "newer official data may exist" notice on the UK data and topic pages.

It compares each series' announced release date with what the store holds. The
wording states two recorded facts, the announced date and the date of the
stored snapshot, so the text is true whenever and wherever the page is read.
Only whether it is shown depends on the day:

* The store has fetched something since the announced date and still has no
  newer snapshot of the series. The notice is in the page for everyone.
* The date had not passed when the store last fetched. The notice is in the
  page but hidden, and ``economy/stale.js`` shows it from the day after the
  date. This covers a fetch that has stopped, which no rebuild would notice.

Only the ONS announces a next release date in the store. The Bank of England
and FRED series have none, so they never produce a notice. Stdlib only.
"""

from __future__ import annotations

import html
import json
from datetime import date, datetime
from pathlib import Path

STORE = Path(__file__).resolve().parent
SCRIPT = '<script src="/economy/stale.js?v=1" defer></script>'


def announced(text: str | None) -> date | None:
    """An ONS date such as "19 January 2027"; None if there is no such date."""
    try:
        return datetime.strptime(" ".join((text or "").split()), "%d %B %Y").date()
    except ValueError:
        return None


def long_date(day: date) -> str:
    return f"{day.day} {day:%B %Y}"


def listed(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def load(names: tuple[str, ...]) -> tuple[list[dict], date]:
    """The latest snapshot of each series, and the store's newest snapshot date."""
    index = json.loads((STORE / "MANIFEST.json").read_text())["series"]
    last_fetch = max(date.fromisoformat(entry["latest_vintage"]) for entry in index.values())
    return [json.loads((STORE / "latest" / f"{name}.json").read_text()) for name in names], last_fetch


def notices(series: list[dict], labels: dict[str, str], last_fetch: date) -> str:
    """One notice for each announced date and snapshot date, soonest first."""
    groups: dict[tuple, list[str]] = {}
    for item in series:
        due, held = announced(item.get("next_release")), date.fromisoformat(item["vintage"])
        if due and held < due:  # a snapshot from the day itself is that release
            key = (due, held, item["source"])
            groups.setdefault(key, []).append(labels.get(item["cdid"], item["title"]))
    out = []
    for (due, held, source), names in sorted(groups.items()):
        hidden = "" if due < last_fetch else " hidden"
        out.append(
            f'<aside class="stale-note" data-due="{due.isoformat()}"{hidden}>'
            f"<p><strong>Newer official data may exist.</strong> The {html.escape(source)} announced a release for "
            f"{long_date(due)}: {html.escape(listed(names))}. The latest snapshot here is from {long_date(held)}.</p></aside>"
        )
    return "\n".join(out)


def block(names: tuple[str, ...], labels: dict[str, str]) -> str:
    """The notices for some series with their script, or an empty string."""
    series, last_fetch = load(names)
    markup = notices(series, labels, last_fetch)
    return f'<div class="stale-notes">\n{markup}\n</div>\n{SCRIPT}' if markup else ""
