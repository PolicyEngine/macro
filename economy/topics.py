#!/usr/bin/env python3
"""Regenerate the Forecasts section: fifteen pages, one shared bar.

Economy and Forecasts used to be two tabs over one body of work. They are one
section now, and this module renders the parts of it that are derived rather
than written:

    /forecasts, /forecasts/us      the platform band — what a reader can
                                   produce here, pe-microsim first — and the
                                   section bar
    /economy, /economy/us          the topic directory and the section bar
    eleven topic pages             whole, under /economy/topics and
                                   /economy/us/topics

No URL moved in the merge. The eleven topic pages and the two data hubs keep
their /economy prefix because roughly two hundred generated release notes, the
homepage and the models hub link into it in prose; what changed is which tab
they belong to, which ``site_nav.section`` decides, not the URL.

The rest of this site is organised by model — a reader has to know what a
structural VAR is before they can find the inflation forecast. These pages are
the other axis: one page per question, each carrying the same four layers.

    1. Where it stands       values exactly as the committed vintage stores them
    2. What the models see   the model, named and linked, with its stated limits
    3. Run it yourself       a verified pe-macro command and MCP tool name
    4. The data behind it    source, CDID, coverage, snapshots, vintage file

Nothing here is hand-typed. Every number comes from ``data/latest`` or an
archived forecast round, every limitation is quoted out of the capability
registry, every CLI invocation is checked against ``cli.py`` and every MCP tool
name against the golden tool surface. ``--check`` re-renders and compares, so a
refreshed vintage or a renamed tool fails CI instead of quietly rotting on a
public page.

The two countries fill those layers to different depths, and the generator is
built so the difference cannot be papered over. boe-svar is the only member
whose ``question_types`` include "forecast" and it is UK-only, so no US page
may show a forecast with a range; ``no_us_forecaster`` re-derives that from the
registry on every render and raises if it stops being true. The same applies to
the topics that do not exist: ``us_public_finance_gap`` raises if a US fiscal
series ever appears in the store while /economy/us still tells readers there is
none.

Stdlib only, and nothing reads the clock or the network: the same inputs always
produce the same bytes.
"""

from __future__ import annotations

import argparse
import html
import importlib.util
import json
import math
import re
import shlex
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOPICS_DIR = ROOT / "economy" / "topics"
ECONOMY_PAGE = ROOT / "economy" / "index.html"
US_TOPICS_DIR = ROOT / "economy" / "us" / "topics"
US_PAGE = ROOT / "economy" / "us" / "index.html"
FORECASTS_PAGE = ROOT / "forecasts" / "index.html"
# The UK routes table lives on /models#joins (ui-home gave it a home there
# in #204); /forecasts keeps the callout and links to it, so it appears once.
MODELS_COMBINE_PAGE = ROOT / "models" / "index.html"
US_FORECASTS_PAGE = ROOT / "forecasts" / "us" / "index.html"
SITEMAP = ROOT / "sitemap.xml"
SITE = "https://policyengine-macro.vercel.app"

# The two country scopes this generator renders. Everything below is written
# once and parameterised by this table rather than forked per country: a
# second copy of the renderer is how /economy and /economy/us drifted into two
# different shapes in the first place — one with six topic pages and a topic
# strip, the other with four in-page anchors that looked like tabs.
#
# Economy and Forecasts are one section now, so each country has two hub pages
# with different jobs and one bar across both:
#
#   ``hub``   /forecasts     what the platform produces, and the scored record
#   ``data``  /economy       the series, the long view, and the provenance
#
# ``topics_base`` is deliberately separate from ``hub``: the eleven topic pages
# keep their /economy/topics/... URLs because ~200 generated release notes, the
# homepage and the models hub link into that prefix in prose. The section a
# page belongs to is decided by site_nav.section(), not by its URL.
COUNTRIES = {
    "uk": {
        "label": "UK",
        "hub": "/forecasts",
        "hub_page": FORECASTS_PAGE,
        "hub_nav_marker": "forecasts-section-nav",
        "platform_marker": "forecasts-platform",
        "routes_page": MODELS_COMBINE_PAGE,
        "routes_marker": "models-routes",
        "data": "/economy",
        "data_page": ECONOMY_PAGE,
        "topics_base": "/economy",
        "dir": TOPICS_DIR,
        "nav_marker": "economy-topic-nav",
        "directory_marker": "economy-topics",
    },
    "us": {
        "label": "US",
        "hub": "/forecasts/us",
        "hub_page": US_FORECASTS_PAGE,
        "hub_nav_marker": "us-forecasts-section-nav",
        "platform_marker": "us-forecasts-platform",
        "data": "/economy/us",
        "data_page": US_PAGE,
        "topics_base": "/economy/us",
        "dir": US_TOPICS_DIR,
        "nav_marker": "us-economy-topic-nav",
        "directory_marker": "us-economy-topics",
    },
}


def topic_url(topic: dict) -> str:
    """Site path for one topic page, derived from its country."""
    return f"{COUNTRIES[topic['country']]['topics_base']}/topics/{topic['slug']}"

sys.path.insert(0, str(ROOT))
import site_nav  # noqa: E402  (canonical header/crumbs/footer renderer)
import chartkit  # noqa: E402  (charts; attach_table folds a data table into a chart footer)


def _module(name: str, path: Path):
    """Import a stdlib-only source file without importing its package.

    ``policyengine_macro/__init__`` pulls in the whole integration layer (and
    click, pandas, the model packages); ``capabilities.py`` and the golden tool
    surface are plain data modules that import nothing but the stdlib, so they
    can be read directly and this generator stays runnable with a bare
    interpreter.
    """
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CAPABILITIES = _module(
    "topics_capabilities",
    ROOT / "integration" / "src" / "policyengine_macro" / "capabilities.py",
)
TOOL_SURFACE = _module(
    "topics_tool_surface", ROOT / "integration" / "tests" / "tool_surface.py"
)
STALE = _module("data_stale", ROOT / "data" / "stale.py")
MODELS = CAPABILITIES.MODELS
GOLDEN_TOOLS = TOOL_SURFACE.GOLDEN_TOOLS
CLI_SOURCE = (
    ROOT / "integration" / "src" / "policyengine_macro" / "cli.py"
).read_text()

# Shared with economy/build.py and data/build_page.py: ONS catalogue titles are
# not reader-facing labels.
PUBLIC_LABELS = {
    "ABMI": "Real gross domestic product",
    "D7G7": "CPI inflation",
    "MGSX": "Unemployment rate",
    "DKO8": "Core CPI inflation",
    "KAB9": "Average weekly earnings",
    "AP2Y": "UK vacancies",
    "ECY2": "Monthly gross value added index",
    "J5II": "Public-sector net borrowing",
    "HF6X": "Public-sector net debt",
    "NPEL": "Real business investment",
    # FRED titles all begin "US ..." because they are read on a site covering
    # two countries; on a page whose scope is already the US that prefix is
    # noise, and "10-year US Treasury constant maturity rate" is the
    # publisher's catalogue name rather than the one a reader would say.
    "GDPC1": "Real gross domestic product",
    "CPIAUCSL": "Consumer price index, all urban consumers",
    "UNRATE": "Unemployment rate",
    "PAYEMS": "Nonfarm payroll employment",
    "FEDFUNDS": "Effective federal funds rate",
    "DGS10": "10-year Treasury yield",
}

FORECAST_FILE = ROOT / "papers" / "boe-svar" / "figures" / "current_forecast.json"
# The archived round keeps the filename it was generated under; the satellite's
# display name is "svar-unemployment satellite".
# The newest one, chosen as forecasts/make_open_fans.py chooses it, so the jobs
# page and the /forecasts fan cannot show different rounds. (It was a typed
# path to 2026-07-28, which is still the newest today.)
UNEMPLOYMENT_ROUND = sorted(
    path
    for path in (ROOT / "forecasts" / "rounds").glob("*/okun-unemployment.json")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", path.parent.name)
)[-1]


# --------------------------------------------------------------- data access

def esc(value) -> str:
    return html.escape(str(value), quote=True)


def load(name: str) -> dict:
    series = json.loads((ROOT / "data" / "latest" / f"{name}.json").read_text())
    # ONS observations live behind a JSON `/data` endpoint, which is a bad
    # destination for a reader clicking through to the official series.
    if "ons.gov.uk/" in series["url"] and series["url"].endswith("/data"):
        series["url"] = series["url"][: -len("/data")]
    return series


def manifest() -> dict:
    return json.loads((ROOT / "data" / "MANIFEST.json").read_text())["series"]


def source_dirs() -> dict[str, str]:
    """Map each series to the ``vintages/<source>/`` directory holding it."""
    found: dict[str, str] = {}
    for directory in sorted((ROOT / "data" / "vintages").iterdir()):
        if not directory.is_dir():
            continue
        for series in sorted(directory.iterdir()):
            if series.is_dir():
                found[series.name] = directory.name
    return found


def label(series: dict) -> str:
    return PUBLIC_LABELS.get(series["cdid"], series["title"])


def latest(series: dict) -> dict:
    return series["observations"][-1]


def stored(value: float) -> str:
    """The number as the snapshot holds it: grouped, never rounded.

    Same convention as the store catalogue on /economy#data — a stored 5.0 is
    printed 5.0, not 5, because the trailing zero is the publisher's precision.
    """
    return f"{value:,}"


def display(series: dict, value: float) -> str:
    """The reading a person would say out loud.

    stored() is right for the method note and for anything asserting fidelity
    to the snapshot, but it is wrong for the number a reader meets first: the
    restructure made the public-finances headline read "-15,989.0" where the
    page it replaced said "£16.0bn borrowed", and dropped "£77.1bn" and
    "£749/week" from the site entirely. Scale and unit here; exact stored
    value stays one line below and in the method note.
    """
    units = series["units"].lower()
    if "£m" in units or "\u00a3m" in units:
        billions = abs(value) / 1000
        borrowed = " borrowed" if value < 0 and "borrowing" in series["title"].lower() else ""
        return f"\u00a3{billions:,.1f}bn{borrowed}"
    if "per week" in units:
        return f"\u00a3{value:,.0f}/week"
    # FRED levels. GDPC1 is billions of chained dollars at an annual rate and
    # PAYEMS is thousands of persons; printed raw they read as "24,270.599"
    # and "158,858k", which is the stored number rather than the reading.
    if "billions of chained" in units:
        return f"${value / 1000:,.1f}tn"
    if "thousands of persons" in units:
        return f"{value / 1000:,.1f}m"
    if "thousand" in units:
        return f"{value:,.0f}k"
    if "percent" in units or units.startswith("%"):
        # Keep the publisher's precision: a stored 5.0 is 5.0%, not 5%. The
        # trailing zero is information about how the figure was published.
        return f"{stored(value)}%"
    return stored(value)


def listed(items: list[str]) -> str:
    """Join a registry list the way a sentence needs it."""
    if len(items) < 2:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


def suffix(series: dict) -> str:
    return "%" if series["units"].lower().startswith("percent") else ""


def year_earlier(series: dict, period: str) -> dict | None:
    """The observation one calendar year before ``period``, or None.

    By period, never by position. The two are not the same thing: us_cpi and
    us_unemployment_rate are both missing 2025-10, so ``observations[-13]``
    on the CPI index is 2025-05 and a "year-on-year" rate taken from it reads
    3.7% where the true 2026-06 figure is 3.5%. The economy hub already
    matches on period; a topic page that did not would publish a different
    number for the same series on the same site.
    """
    if not re.fullmatch(r"\d{4}Q[1-4]|\d{4}-\d{2}", period):
        return None
    wanted = f"{int(period[:4]) - 1}{period[4:]}"
    return next(
        (row for row in series["observations"] if row["period"] == wanted), None
    )


def previous_period(period: str) -> str:
    """The month or quarter before ``period`` (2026-01 -> 2025-12)."""
    year = int(period[:4])
    if "Q" in period:
        quarter = int(period[-1])
        return f"{year - 1}Q4" if quarter == 1 else f"{year}Q{quarter - 1}"
    month = int(period[5:])
    return f"{year - 1}-12" if month == 1 else f"{year}-{month - 1:02d}"


def latest_year_on_year(series: dict) -> tuple[dict, dict, list[dict]]:
    """(now, before, unmatched) for the newest year-on-year comparison the
    store can actually make.

    ``now`` is the most recent observation with a counterpart a year earlier,
    ``before`` is that counterpart, and ``unmatched`` lists any observations
    newer than ``now`` that have none. It is usually empty. It is not for
    us_cpi from 2026-10: FRED publishes no CPIAUCSL value for 2025-10 (the
    row is blank in fredgraph.csv), so the October 2026 index has nothing to
    be compared with and no rate is derived for it — the pages say so rather
    than compare it with another month or interpolate one.
    """
    unmatched: list[dict] = []
    for row in reversed(series["observations"]):
        before = year_earlier(series, row["period"])
        if before is not None:
            return row, before, unmatched[::-1]
        unmatched.append(row)
    raise RuntimeError(
        f"{series['series']}: no observation in the store has a counterpart a "
        "year earlier, so no year-on-year rate can be derived"
    )


def no_year_earlier(series: dict, unmatched: list[dict]) -> str:
    """Why the newest stored months carry no year-on-year rate ('' if none)."""
    if not unmatched:
        return ""
    periods = [row["period"] for row in unmatched]
    missing = [f"{int(p[:4]) - 1}{p[4:]}" for p in periods]
    many = len(periods) > 1
    return (
        f" The newest stored {'months' if many else 'month'}, "
        f"{esc(', '.join(periods))}, {'have' if many else 'has'} no "
        "year-on-year rate here: the store holds no "
        f"{esc(', '.join(missing))} {'observations' if many else 'observation'} "
        f"to compare {'them' if many else 'it'} with, and none is interpolated."
    )


def yoy(series: dict, periods: int) -> list[dict]:
    """Year-on-year percent change computed from the stored levels.

    ``periods`` is 4 for a quarterly series and 12 for a monthly one — it
    names the frequency, not an offset to index by. A period whose counterpart
    a year earlier is absent from the store is skipped rather than silently
    compared against whatever observation happens to sit that many rows back.
    """
    assert periods in (4, 12), "yoy() compares a period with the same period a year earlier"
    out = []
    for row in series["observations"]:
        before = year_earlier(series, row["period"])
        if before is None:
            continue
        out.append(
            {
                "period": row["period"],
                "value": 100 * (row["value"] / before["value"] - 1),
            }
        )
    return out


def quarter_of(period: str) -> str:
    """Map a monthly or daily period onto the quarter that contains it."""
    if "Q" in period:
        return period
    year, month = period.split("-")[:2]
    return f"{year}Q{(int(month) + 2) // 3}"


def next_open(forecast: dict, variable: str, last_observed: str) -> tuple[str, dict]:
    """First forecast period the official data has not yet printed.

    Showing a "forecast" for a quarter the ONS has already published would be
    stale the moment the release lands.
    """
    for period, values in forecast.items():
        if period > last_observed and variable in values:
            return period, values[variable]
    period = list(forecast)[-1]
    return period, forecast[period][variable]


def path_chart(chart_id: str, variable: str, name: str, unit: str,
               open_rows: list[tuple[str, dict]], generated: str,
               history: list[dict] | None = None, vintage: str = "",
               history_note: str = "", model: str = "BoE SVAR",
               source: str = "", zero: bool = True, band_note: str = "re-calibrated") -> str:
    """Fan chart of the archived boe-svar path, joined to the outturns before it.

    ``history`` is the last few published quarters from the committed ONS
    snapshot (``vintage``), drawn as a solid line that the median picks up
    from, so the fan reads as a continuation of the data the way BoE and OBR
    fans do. The two are labelled with their own dates: the snapshot the
    outturns were read from, and the round the fan was archived in. Marks only
    in the SVG, words in HTML (chartkit). The quarter-by-quarter table sits in
    an expander under it, so the numbers are stated once in view and once as
    the chart's data table, never twice on screen.

    ``model`` names the forecaster in the title, legend and description;
    ``source`` replaces the default current_forecast.json foot (HTML, without
    the ONS part, which is added from ``history_note``); ``zero=False`` lets
    the axis start near the data, for a level such as the unemployment rate
    where an axis from 0 would flatten the fan into a line. ``band_note`` says
    whether the bands are the model's own ("raw") or re-calibrated.
    """
    import chartkit  # repo root, on sys.path above

    hist = list(history or [])
    vals = [r[variable] for _, r in open_rows]
    labels = [h["period"] for h in hist] + [p for p, _ in open_rows]
    n = len(labels)
    width, height = 760, 300
    left, right, top, bottom = 56, 16, 34, 40
    plot_w, plot_h = width - left - right, height - top - bottom
    lo = min(([0.0] if zero else []) + [v["lo90"] for v in vals] + [h["value"] for h in hist])
    hi = max([v["hi90"] for v in vals] + [h["value"] for h in hist])
    pad = (hi - lo) * 0.08 or 1.0
    lo, hi = lo - pad, hi + pad
    k = len(hist)

    def x(i: int) -> float:
        return left + plot_w * i / max(1, n - 1)

    def y(v: float) -> float:
        return top + plot_h * (1 - (v - lo) / (hi - lo))

    def band(a: str, b: str) -> str:
        up = " ".join(f"{x(k + i):.1f},{y(v[b]):.1f}" for i, v in enumerate(vals))
        dn = " ".join(f"{x(k + i):.1f},{y(v[a]):.1f}" for i, v in reversed(list(enumerate(vals))))
        return up + " " + dn

    grid = []
    span = hi - lo
    step = next((s for s in (0.1, 0.2, 0.25, 0.5, 1.0, 2.0) if span / s <= 8), 5.0)
    g = math.floor(lo / step) * step
    decimals = 0 if step >= 1 else 2 if step == 0.25 else 1
    while g <= hi:
        if g >= lo:
            cls = "vc-zero" if abs(g) < 1e-9 else "vc-grid"
            grid.append(f'<line class="{cls}" x1="{left}" y1="{y(g):.1f}" '
                        f'x2="{width - right}" y2="{y(g):.1f}"/>')
            text = f"{g:.{decimals}f}" if decimals else f"{round(g):g}"
            grid.append(chartkit.ytick(left, y(g), text.replace("-", "\u2212")))
        g = round(g + step, 6)
    last = n - 1
    ticks = [chartkit.xtick(x(i), top + plot_h, esc(labels[i]), i, last, minor=minor)
             for i, minor in chartkit.tick_plan(n)]
    # The median starts at the last outturn, so the fan visibly continues the data.
    joined = ([(x(k - 1), y(hist[-1]["value"]))] if hist else []) + [
        (x(k + i), y(v["median"])) for i, v in enumerate(vals)]
    median = " ".join(f"{a:.1f},{b:.1f}" for a, b in joined)
    first, end = open_rows[0], open_rows[-1]
    marks = []
    if hist:
        outturn = " ".join(f"{x(i):.1f},{y(h['value']):.1f}" for i, h in enumerate(hist))
        edge = x(k - 1)
        marks = [
            f'<line class="vc-edge" x1="{edge:.1f}" y1="{top}" x2="{edge:.1f}" y2="{top + plot_h}"/>',
            f'<polyline class="vc-out-line" points="{outturn}"/>',
            f'<circle class="vc-out-dot" cx="{edge:.1f}" cy="{y(hist[-1]["value"]):.1f}" r="3"/>',
        ]
    hist_desc = (
        f"ONS outturns from the {esc(vintage)} snapshot run {esc(hist[0]['period'])} to "
        f"{esc(hist[-1]['period'])} ({hist[-1]['value']:.1f}% at the end); "
        if hist else ""
    )
    svg = "\n".join([
        f'<svg class="vchart" data-chart="{chart_id}" viewBox="{left - 4} {top - 4} '
        f'{plot_w + 8} {plot_h + 8}" role="img" aria-labelledby="{chart_id}-t {chart_id}-d">',
        f'<title id="{chart_id}-t">{esc(name)}: ONS outturns, then the {esc(model)} forecast, median with 68% and 90% bands</title>',
        f'<desc id="{chart_id}-d">{hist_desc}fan chart of {esc(name)}, {esc(unit)}, from the {esc(model)} '
        f"round generated {esc(generated)}: median {vals[0]['median']:.2f}% in {esc(first[0])} "
        f"and {vals[-1]['median']:.2f}% in {esc(end[0])}; the quarter-by-quarter values are "
        "in the table under the chart.</desc>",
        *grid,
        f'<polygon class="vc-band90" points="{band("lo90", "hi90")}"/>',
        f'<polygon class="vc-band68" points="{band("lo68", "hi68")}"/>',
        *marks,
        f'<polyline class="vc-s1" points="{median}"/>',
        *ticks,
        "</svg>",
    ])
    legend = []
    if hist:
        legend.append(("ln-out", f"ONS outturn, snapshot {esc(vintage)}"))
    legend += [("ln-s1", f"{esc(model)} median, round {esc(generated)}"),
               ("sw-band68", f"68% band ({band_note})"), ("sw-band90", f"90% band ({band_note})")]
    source = source or (f"BoE SVAR round generated {esc(generated)}, "
                        '<a class="mono" href="https://github.com/PolicyEngine/macro/blob/main/'
                        'papers/boe-svar/figures/current_forecast.json">current_forecast.json</a>')
    if hist:
        source = f"ONS, {history_note} snapshot {esc(vintage)}; " + source
    short = (("ONS · " if hist else "") + f"{esc(model)} round, {chartkit.short_date(generated)}")
    # Interactive version: the same bands, median and outturns, read from the
    # same rows; hover shows every series at a quarter.
    jump = [(hist[-1]["period"], hist[-1]["value"], hist[-1]["value"])] if hist else []
    traces = [
        # The bands open from the last outturn, where the median starts.
        *chartkit.plot_band(jump + [(p, v["lo90"], v["hi90"]) for (p, _), v in zip(open_rows, vals)],
                            "90% band", "var(--band-90)"),
        *chartkit.plot_band(jump + [(p, v["lo68"], v["hi68"]) for (p, _), v in zip(open_rows, vals)],
                            "68% band", "var(--band-68)"),
    ]
    if hist:
        out = chartkit.plot_line([(h["period"], h["value"]) for h in hist], "ONS outturn",
                                 "var(--series-outturn)", width=2, digits=2)
        out["mode"] = "lines+markers"
        out["marker"]["size"] = 5
        traces.append(out)
    med = chartkit.plot_line(
        ([(hist[-1]["period"], hist[-1]["value"])] if hist else [])
        + [(p, v["median"]) for (p, _), v in zip(open_rows, vals)],
        f"{model} median", "var(--series-ours)", digits=2)
    traces.append(med)
    if hist:   # the jump-off outturn, emphasised and labelled
        # The label sits on the side the outturn line does not arrive from:
        # above a line that rises into the point, below one that falls into it.
        falling = len(hist) > 1 and hist[-2]["value"] > hist[-1]["value"]
        traces.append(chartkit.plot_last(hist[-1]["period"], hist[-1]["value"], "var(--series-outturn)", digits=1,
                                         position="bottom left" if falling else "top left"))
    for t in traces:   # unified hover: the quarter heads the box, one line per series
        if t.get("name") and "band" not in t["name"]:
            t["hovertemplate"] = f"{t['name']}: %{{y:.2f}}%<extra></extra>"
    spec = chartkit.plot_spec(traces, unit="%", height=300, zero=zero and lo < 0 < hi,
                              target=2.0 if variable == "cpi" else None, target_label="2% target",
                              edge=hist[-1]["period"] if hist else None, y_range=(lo, hi),
                              x_span=(labels[0], labels[-1]), hovermode="x unified")
    return chartkit.attach_plot(
        chartkit.figure(svg, legend=legend, unit=f"{name}, {unit}", source=source,
                        source_short=short, y_gutter=True), spec)


def pct(value: float, digits: int = 2) -> str:
    """A percentage with a real minus sign (U+2212), DESIGN.md §2.3."""
    return f"{value:.{digits}f}%".replace("-", "\u2212")


def pct_range(lo: float, hi: float, digits: int = 2) -> str:
    """A band as "lo% to hi%": an en dash beside a negative bound reads as a
    second minus ("-0.09%–2.50%")."""
    return f"{pct(lo, digits)} to {pct(hi, digits)}"


def load_forecast() -> dict:
    """The current BoE SVAR forecast, its bands re-calibrated as on /forecasts."""
    data = json.loads(FORECAST_FILE.read_text())
    calibration = json.loads((ROOT / "forecasts" / "band_calibration.json").read_text())
    return {**data, "forecast": chartkit.widened_forecast(
        calibration, data["forecast"], data["source_round"], data["data_edge"])}


def band_text(values: dict) -> str:
    return pct_range(values["lo68"], values["hi68"], 1)


# --------------------------------------------------- verified run-it-yourself

def shared_option_blocks() -> dict[str, set[str]]:
    """Long options contributed by a shared decorator such as
    ``@_pe_common_options``.

    Without this the parser sees only the options written inline under
    ``@main.command``, so ``pe-macro household-impact`` looks as though it
    declares nothing but ``--reform`` — and ``command()`` would reject the
    ``--country`` and ``--people`` the command in fact requires. Every
    household example on this site went unverified for exactly that reason.
    """
    blocks: dict[str, set[str]] = {}
    for name, body in re.findall(
        r"^def (_[a-z0-9_]*options)\(fn\):\n(.*?)(?=\n@|\ndef |\Z)",
        CLI_SOURCE,
        flags=re.M | re.S,
    ):
        options: set[str] = set()
        for declared in re.findall(r'click\.option\(\s*"(--[^"]+)"', body):
            options.update(declared.split("/"))
        blocks[name] = options
    return blocks


def cli_commands() -> dict[str, set[str]]:
    """``pe-macro`` command names mapped to their declared long options.

    Parsed out of ``cli.py`` rather than imported, because importing the CLI
    would drag in click and the model packages. A command or flag this
    generator prints but the CLI does not declare is a hard failure.
    """
    shared = shared_option_blocks()
    commands: dict[str, set[str]] = {}
    blocks = re.split(r"^@main\.command", CLI_SOURCE, flags=re.M)[1:]
    for block in blocks:
        explicit = re.match(r'\("([a-z0-9-]+)"\)', block)
        if explicit:
            name = explicit.group(1)
        else:
            function = re.search(r"^def ([a-z0-9_]+)\(", block, flags=re.M)
            if function is None:
                continue
            name = function.group(1).replace("_", "-")
        options: set[str] = set()
        head = block.split("\ndef ", 1)[0]
        for declared in re.findall(r'click\.option\(\s*"(--[^"]+)"', head):
            options.update(declared.split("/"))
        for decorator, declared in shared.items():
            if f"@{decorator}" in head:
                options.update(declared)
        commands[name] = options
    return commands


CLI_COMMANDS = cli_commands()


def command(line: str, comment: str = "") -> str:
    """Render one verified ``pe-macro`` invocation as a code line."""
    tokens = shlex.split(line)
    if tokens[0] != "pe-macro":
        raise RuntimeError(f"not a pe-macro invocation: {line}")
    name = tokens[1]
    if name not in CLI_COMMANDS:
        raise RuntimeError(
            f"{line!r}: cli.py declares no `pe-macro {name}` command "
            f"(have: {', '.join(sorted(CLI_COMMANDS))})"
        )
    for token in tokens[2:]:
        if token.startswith("--") and token not in CLI_COMMANDS[name]:
            raise RuntimeError(
                f"{line!r}: `pe-macro {name}` declares no {token} option "
                f"(have: {', '.join(sorted(CLI_COMMANDS[name])) or 'none'})"
            )
    rendered = esc(line)
    if comment and len(line) + len(comment) > 110:
        # A long command with a long comment ran off the block (about 120
        # characters fit at desktop width): the comment goes on its own line.
        rendered = f'<span class="cm"># {esc(comment)}</span>\n{rendered}'
    elif comment:
        rendered += f'   <span class="cm"># {esc(comment)}</span>'
    return rendered


def tool(name: str) -> str:
    """A hosted MCP tool name, checked against the published tool surface."""
    if name not in GOLDEN_TOOLS:
        raise RuntimeError(
            f"{name!r} is not in the golden MCP tool surface "
            f"(integration/tests/tool_surface.py)"
        )
    return f'<span class="mono">{esc(name)}</span>'


def codeblock(*lines: str) -> str:
    body = "\n".join(lines)
    return f'      <div class="codeblock"><pre tabindex="0" aria-label="Command"><code>{body}</code></pre></div>'


def satellite_has_no_surface() -> bool:
    """True when no CLI command or MCP tool exposes the Okun satellite."""
    pattern = re.compile(r"okun|unemploy", re.I)
    return not any(pattern.search(name) for name in CLI_COMMANDS) and not any(
        pattern.search(name) for name in GOLDEN_TOOLS
    )


# --------------------------------------------------------------- page pieces

TILE_LABELS = {
    "Monthly gross value added index": "Monthly GVA index",
    # Tile labels are five words at most (DESIGN.md §4.2); the full published
    # title stays in the data table and the "How these are measured" note.
    "UK nominal par yield, 5 year": "Gilt yield, 5 year",
    "UK nominal par yield, 10 year": "Gilt yield, 10 year",
    "UK nominal par yield, 20 year": "Gilt yield, 20 year",
    "Real gross domestic product, year on year": "Real GDP, year on year",
    "Consumer price index, all urban consumers, year on year": "CPI, year on year",
    "Consumer price index, all urban consumers": "CPI index, urban consumers",
    "Nonfarm payroll employment, year on year": "Payrolls, year on year",
}


def period_label(period: str) -> str:
    """A stored period as readers see it, in the data store's one format
    (data/build_page.py): 'Sep 2026', '13 Nov 2026', '2026Q3'."""
    months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    parts = period.split("-")
    if len(parts) == 3 and all(part.isdigit() for part in parts):
        return f"{int(parts[2])} {months[int(parts[1]) - 1]} {parts[0]}"
    if len(parts) == 2 and all(part.isdigit() for part in parts):
        return f"{months[int(parts[1]) - 1]} {parts[0]}"
    return period


def _card(heading: str, value: str, note: str, series: dict, period: str,
          change: str = "") -> str:
    """A stat tile (DESIGN.md §4.2): value, label, change chip and period.

    Vintage, units and the source code sit in a small info popover, so the
    tile face carries the reading and nothing else.
    """
    heading = TILE_LABELS.get(heading, heading)
    # Display only: long published decimals (gilt yields) shown to 2 dp.
    value = re.sub(r"(\d+\.\d{3,})%", lambda m: f"{float(m.group(1)):.2f}%", value)
    chip = ""
    if change:
        parts = change.split(" ")
        head = " ".join(parts[:2]) if len(parts) > 1 and parts[1] == "y/y" else parts[0]
        number = re.sub(r"[^0-9.]", "", head.split(" ")[0])
        flat = head == "unchanged" or (bool(number) and float(number) == 0)
        arrow = "" if flat else ("\u25b2" if head.startswith("+") else ("\u25bc" if head.startswith("\u2212") else ""))
        if flat:
            head = "no change"
        chip = f'<span class="stat-chg" title="{esc(change)}">{arrow} {esc(head)}</span>'
    return f"""      <div class="stat tp-stat">
        <span class="stat-label"><span class="stat-ic" aria-hidden="true">{site_nav.icon("activity", 14)}</span>{heading}<details class="stat-meta"><summary aria-label="About this reading">{site_nav.icon("info", 14)}</summary><span class="stat-meta-pop">{esc(period_label(period))} · vintage {esc(series["vintage"])}<br>{note}<br><a href="{esc(series["url"])}">{esc(series["source"])} · {esc(series["cdid"])}</a></span></details></span>
        <span class="stat-value">{value}</span>
        <span class="stat-sub">{esc(period_label(period))}{" &middot; " + chip if chip else ""}</span>
      </div>"""


def stat_card(series: dict, kind: str | None = None, change: str = "") -> str:
    """One reading, as the snapshot stores it — or explicitly derived from it.

    The ONS publishes CPI and the unemployment rate as rates, so a UK card can
    print the stored value and be done. FRED stores GDPC1 as a level in
    billions of chained dollars and CPIAUCSL as an index, so the reading a US
    page needs is not in the file at all: it is computed here, the card says
    it was, and both endpoints it was computed from are printed beside it.
    """
    now = latest(series)
    if kind is None:
        return _card(
            esc(label(series)),
            esc(display(series, now["value"])),
            esc(series["units"]),
            series,
            now["period"],
            change,
        )
    now, before, unmatched = latest_year_on_year(series)
    rate = 100 * (now["value"] / before["value"] - 1)
    return _card(
        esc(f"{label(series)}, year on year"),
        f"{rate:+.1f}%".replace("-", "\u2212"),
        f'derived here, not stored: {esc(stored(now["value"]))} in '
        f'{esc(now["period"])} against {esc(stored(before["value"]))} in '
        f'{esc(before["period"])} &middot; {esc(series["units"])}'
        + (f".{no_year_earlier(series, unmatched)}" if unmatched else ""),
        series,
        now["period"],
        change,
    )


# How each series' movement is read. /economy used to carry these period
# comparisons in an indicator table beside the same values the topic pages
# show; the comparison belongs with the series, on the page that reads it.
# (kind, periods back, decimals, how to name the comparison window)
MOVEMENT: dict[str, tuple[str, int, int, str]] = {
    "uk_gdp_cvm": ("yoy_pp", 1, 1, "the prior quarter"),
    "uk_monthly_gva": ("pct", 1, 1, "the prior month"),
    "uk_business_investment": ("pct", 1, 1, "the prior quarter"),
    "uk_cpi_yoy": ("pp", 1, 1, "the prior quarter"),
    "uk_core_cpi_yoy": ("pp", 1, 1, "the prior month"),
    "uk_unemployment_rate": ("pp", 1, 1, "the prior quarter"),
    "uk_average_weekly_earnings": ("pct", 12, 1, "a year earlier"),
    "uk_vacancies": ("thousands", 12, 1, "a year earlier"),
    "uk_public_sector_net_borrowing": ("borrowed", 12, 1, "a year earlier"),
    "uk_public_sector_net_debt_gdp": ("pp", 1, 1, "the prior month"),
    "uk_bank_rate": ("pp", 5, 3, "five observations earlier"),
    "uk_gilt_5y": ("pp", 5, 3, "five observations earlier"),
    "uk_gilt_10y": ("pp", 5, 3, "five observations earlier"),
    "uk_gilt_20y": ("pp", 5, 3, "five observations earlier"),
    # FRED. GDPC1 and CPIAUCSL are levels, so the comparison that means
    # anything is a move in the derived year-on-year rate, not in the level.
    "us_real_gdp": ("yoy_pp", 1, 1, "the prior quarter"),
    "us_cpi": ("yoy12_pp", 1, 1, "the prior month"),
    "us_unemployment_rate": ("pp", 1, 1, "the prior month"),
    "us_payroll_employment": ("pct", 12, 1, "a year earlier"),
    "us_federal_funds_rate": ("pp", 5, 3, "five months earlier"),
    "us_treasury_10y": ("pp", 5, 3, "five observations earlier"),
}


def movement(name: str) -> str:
    """One period comparison, computed from the stored observations.

    The comparison each series supports is not the same: a published rate moves
    in percentage points, a level in percent, and J5II is a negative balance so
    the like-for-like comparison is between amounts borrowed, not between balances.

    A window of "a year earlier" is resolved by period, not by counting rows
    back, so a series with a hole in it — us_cpi is missing 2025-10 — compares
    against the month it names rather than the month that happens to sit there.
    """
    kind, periods, digits, window = MOVEMENT[name]
    against = None
    series = load(name)
    observations = series["observations"]
    now = observations[-1]
    if window == "a year earlier":
        before = year_earlier(series, now["period"])
        if before is None:
            raise RuntimeError(
                f"{name}: MOVEMENT compares against a year earlier, but the "
                f"store has no counterpart for {now['period']}"
            )
    else:
        before = observations[-1 - periods]
    if kind in ("yoy_pp", "yoy12_pp"):
        rates = yoy(series, 4 if kind == "yoy_pp" else 12)
        gap = rates[-1]["value"] - rates[-1 - periods]["value"]
        change = f"{gap:+.{digits}f}pp on the year-on-year rate"
        before = rates[-1 - periods]
        # yoy() skips a period with no counterpart a year earlier, so the
        # rate one row back is not always the prior period: us_cpi has no
        # rate for 2026-10, so from 2026-11 the row before is 2026-09. Name
        # the comparison that was made instead of calling it "the prior month".
        expected = previous_period(rates[-1]["period"])
        if periods == 1 and before["period"] != expected:
            against = (
                f"{esc(period_label(before['period']))}, the latest earlier rate "
                f"({esc(period_label(expected))} has none)"
            )
    elif kind == "pp":
        gap = now["value"] - before["value"]
        change = "unchanged" if round(gap, digits) == 0 else f"{gap:+.{digits}f}pp"
    elif kind == "pct":
        change = f"{100 * (now['value'] / before['value'] - 1):+.{digits}f}%"
    elif kind == "thousands":
        change = f"{now['value'] - before['value']:+,.{digits}f} thousand"
    else:  # "borrowed"
        gap = (-now["value"] + before["value"]) / 1000
        sign = "+" if gap >= 0 else "\u2212"
        change = f"{sign}£{abs(gap):,.{digits}f}bn on the amount borrowed"
    if change.startswith("-"):
        change = "\u2212" + change[1:]
    if against is None:
        against = f"{window} ({esc(period_label(before['period']))})"
    return f"{esc(label(series))} {change} against {against}"


def _change_of(name: str) -> str:
    """The signed change movement() computes, without the series label."""
    if name not in MOVEMENT:
        return ""
    text = movement(name)
    lab = esc(label(load(name))) + " "
    rest = text[len(lab):] if text.startswith(lab) else ""
    head, _, tail = rest.partition(" ")
    if "year-on-year rate" in tail:
        head += " y/y"
    elif tail.startswith("thousand"):
        head += "k"
        tail = tail[len("thousand"):].lstrip()
    return f"{head} {tail}".strip()


def movement_note(names: tuple[str, ...]) -> str:
    joined = "; ".join(movement(name) for name in names)
    return (
        f'    <p class="economy-method">Change: {joined}.</p>'
    )


def stands(cards: tuple[tuple[str, str | None], ...], note: str,
           names: tuple[str, ...]) -> str:
    """The card grid, the method note, and the period comparisons.

    ``cards`` is (series, derivation) pairs — a series can appear twice, as a
    derived rate and as the level it was derived from. ``names`` is the
    distinct series the topic reads, which is what the movement note and the
    provenance table are keyed on.
    """
    # A series shown twice (a derived rate and the level it came from) moves
    # in its rate, so the change chip sits on the rate tile: on the level
    # tile it read as a change in the level, and for us_cpi it described a
    # different month from the one the level tile is dated. A level compared
    # with a year earlier (payrolls) keeps its chip on the level tile.
    derived = {name for name, kind in cards if kind is not None}

    def chip(name: str, kind: str | None) -> str:
        rate_move = MOVEMENT.get(name, ("",))[0] in ("yoy_pp", "yoy12_pp")
        if name in derived and (kind is None) == rate_move:
            return ""   # the move is in the rate: not on the level tile, and vice versa
        return _change_of(name)

    rendered = "\n".join(stat_card(load(name), kind, chip(name, kind)) for name, kind in cards)
    measured = (
        '    <details class="about tg-info"><summary>How these are measured</summary>'
        f'<p class="economy-method">{note}</p></details>'
        if note else ""
    )
    return f"""    <div class="stat-row">
{rendered}
    </div>
{measured}
{movement_note(names)}"""


def data_rows(names: tuple[str, ...]) -> str:
    index = manifest()
    dirs = source_dirs()
    rows = []
    for name in names:
        series = load(name)
        entry = index[name]
        first, last = entry["coverage"]
        vintage = series["vintage"]
        file_url = f"/data/vintages/{dirs[name]}/{name}/{vintage}.json"
        announced = site_nav.short_date(" ".join((series.get("next_release") or "").split()))
        rows.append(
            "          <tr>"
            f'<th scope="row">{esc(label(series))}</th>'
            f'<td><a href="{esc(series["url"])}">{esc(series["source"])} · {esc(series["cdid"])}</a></td>'
            f"<td>{esc(first)} – {esc(last)}</td>"
            f"<td>{len(entry['vintages'])}</td>"
            f'<td><a class="mono" href="{esc(file_url)}">{esc(vintage)}.json</a></td>'
            f"<td>{esc(announced) if announced else 'not announced'}</td>"
            "</tr>"
        )
    return "\n".join(rows)


def data_layer(names: tuple[str, ...], closing: str) -> str:
    return f"""    <div class="prose">
      <div class="table-scroll">
        <table data-stack="no">
          <caption>Each value is read from the vintage file linked here.</caption>
          <thead><tr><th scope="col">Series</th><th scope="col">Publisher</th><th scope="col">Coverage</th><th scope="col">Snapshots</th><th scope="col">This vintage</th><th scope="col">Next release</th></tr></thead>
          <tbody>
{data_rows(names)}
          </tbody>
        </table>
      </div>
      <p class="chooser-note">{closing}</p>
      <p class="chooser-note">Snapshots are append-only, so every number here is reproducible. <a href="/economy#data">Data store →</a></p>
    </div>"""


def verdict_line(evidence: str) -> str:
    """The verdict part of a registry evidence string, without its figures.

    The figures behind a validation verdict live on the model's Validation
    tab (DESIGN.md §7.0); a topic page states the verdict in words and links
    there. Keeps the first clause that carries no digit ("No demonstrated
    skill against a random walk WITH DRIFT …", "the anchored fit is by
    construction"), so no failure statement is dropped, only its numbers.
    """
    clauses = [c.strip() for c in re.split(r"(?<=[.;])\s+", evidence) if c.strip()]
    for clause in clauses:
        if not re.search(r"\d", clause):
            clause = clause.rstrip(";").rstrip(".") + "."
            return clause[0].upper() + clause[1:]
    return "The figures are on the validation page."


def limits_list(items: list[str]) -> str:
    entries = "\n".join(f"        <li>{item}</li>" for item in items)
    return f"      <ul>\n{entries}\n      </ul>"


def site_name(model_id: str) -> str:
    """The name the website uses for a model.

    The registry keys models by their MCP/CLI contract id (og-uk), which is
    not always what the site calls them (psl-og). Rendering the key leaked
    two names onto public pages that appear nowhere else on the site.
    """
    return MODELS[model_id].get("site_id", model_id)


def cannot(model_id: str) -> str:
    return listed([esc(item) for item in MODELS[model_id]["cannot_answer"]])


TERM_LABELS = {"uk": "UK", "us": "US", "gdp": "GDP", "cpi": "CPI"}

SHORT_NAMES = {
    "pe-microsim": "PolicyEngine microsimulation", "obr-macro": "OBR emulator",
    "boe-svar": "BoE SVAR", "frb-us": "FRB/US", "us-hank": "US HANK",
    "og-uk": "OG-UK", "psl-og": "OG-UK",
}


def term_label(item: str) -> str:
    """A registry value as readers see it: no underscores, no raw codes."""
    return TERM_LABELS.get(item.lower(), item.replace("_", " "))


def level_label(item: str) -> str:
    """A validation level as a heading word: not_assessed -> Not assessed."""
    text = term_label(item)
    return text[:1].upper() + text[1:]


def registry_terms(items: list[str]) -> str:
    """Registry field values, rendered as plain words through one label map."""
    return ", ".join(esc(term_label(item)) for item in items)


BAND_ICONS = {"stands": "chart", "model": "layers", "run": "code", "data": "database"}


def band(ident: str, number: str, kicker: str, heading: str, body: str,
         alt: bool = False) -> str:
    """A section: the short ``kicker`` is the title, ``heading`` the grey line.

    No eyebrows and no ordinals (DESIGN.md §4.1); the icon is chosen by the
    section's meaning, from BAND_ICONS.
    """
    classes = "band band-alt" if alt else "band"
    del number
    title = kicker[0].upper() + kicker[1:]
    line = heading.rstrip(".") + "."
    icon = BAND_ICONS.get(ident, "list")
    return f"""  <section id="{ident}" class="{classes}">
    <div class="band-head" data-icon="{icon}">
      <h2>{title}</h2>
      <p class="section-intro">{line}</p>
    </div>
{body}
  </section>"""


# --------------------------------------------------------------- 01 growth

def growth_facts() -> dict:
    gdp = load("uk_gdp_cvm")
    growth = yoy(gdp, 4)
    now = growth[-1]
    forecast = load_forecast()
    period, values = next_open(forecast["forecast"], "gdp", now["period"])
    return {
        "gdp": gdp, "now": now, "forecast": forecast,
        "period": period, "values": values,
    }


def growth_hook() -> str:
    facts = growth_facts()
    return (
        f"Real GDP is {facts['now']['value']:.1f}% up on the year in "
        f"{facts['now']['period']}; boe-svar's first open quarter, "
        f"{facts['period']}, is {facts['values']['median']:.1f}%."
    )


def growth_note() -> str:
    gdp = load("uk_gdp_cvm")
    now = gdp["observations"][-1]
    year_ago = gdp["observations"][-5]
    change = 100 * (now["value"] / year_ago["value"] - 1)
    return (
        "Levels exactly as the snapshot stores them — chained volume measures "
        "in £m and an index, not growth rates. The year-on-year figure quoted "
        "on this page is derived from these same stored levels rather than "
        f"typed in: {stored(now['value'])} in {esc(now['period'])} against "
        f"{stored(year_ago['value'])} in {esc(year_ago['period'])} is "
        f"{change:.1f}%."
    )


def growth_model() -> str:
    facts = growth_facts()
    model = MODELS["boe-svar"]
    quality = model["quality"]["predictive_validation"]
    forecast = facts["forecast"]
    rows = []
    open_rows = [(p, v) for p, v in forecast["forecast"].items() if p >= facts["period"]]
    for period, values in open_rows[:5]:
        rows.append(
            "          <tr>"
            f'<th scope="row">{esc(period)}</th>'
            f"<td>{pct(values['gdp']['median'])}</td>"
            f"<td>{pct_range(values['gdp']['lo68'], values['gdp']['hi68'])}</td>"
            f"<td>{pct_range(values['gdp']['lo90'], values['gdp']['hi90'])}</td>"
            "</tr>"
        )
    return f"""    <div class="prose">
      <p class="model-chips"><a class="mchip" href="/svar">{site_nav.icon("activity", 14)}BoE SVAR</a><span class="mchip-t">forecasts UK GDP · round {esc(forecast["generated"])} · data to {esc(forecast["data_edge"])}</span></p>
      <figure class="vchart-figure">
{chartkit.attach_table(path_chart("topic-gdp-path", "gdp", "UK real GDP", "% change on a year earlier", open_rows[:5], forecast["generated"], history=yoy(facts["gdp"], 4)[-8:], vintage=facts["gdp"]["vintage"], history_note="ABMI, growth derived from the stored level,"), f"""      <div class="table-scroll">
        <table data-stack="no">
          <caption>BoE SVAR year-on-year real GDP growth: median and predictive ranges, from the archived round. Bands are re-calibrated to measured coverage, as on the <a href="/forecasts#open">track record</a>.</caption>
          <thead><tr><th scope="col">Quarter</th><th scope="col">Median</th><th scope="col">68%</th><th scope="col">90%</th></tr></thead>
          <tbody>
{chr(10).join(rows)}
          </tbody>
        </table>
      </div>
""")}
      </figure>
      <p class="callout"><span><strong>Predictive validation: {esc(level_label(quality["level"]))}.</strong>
        {esc(verdict_line(quality["evidence"]))}
        <a href="/svar/validation">Validation →</a></span>
      </p>
      <details class="about tg-limits">
        <summary>Its limits</summary>
{limits_list([
        f"Status: {esc(model['status'])}.",
        f"It cannot answer {(cannot('boe-svar'))}.",
        f"Uncertainty is {esc(model['uncertainty'])}, which under-cover in back-testing (<a href=\"/svar/validation#rolling\">coverage study</a>).",
        f"Estimated on {esc(model['estimation_sample'])} but conditioned on {esc(model['data_edge'])} data, so the estimation sample stops well short of the quarters being forecast.",
    ])}
      </details>
      <p class="link-row">{site_nav.icon("archive", 16)}<a href="/forecasts#scored">Every round is archived before its outturn and scored: see the scoreboard</a></p>
    </div>"""


def growth_run() -> str:
    return f"""    <div class="prose">
      <p>
        The forecast above is one command. It re-estimates and re-identifies the
        model: {esc(MODELS["boe-svar"]["runtime"])}.
      </p>
{codeblock(
        command("pe-macro forecast --horizons 8", "GDP and CPI, medians with 68% and 90% bands"),
        command("pe-macro summary", "headline replication results, instant, from committed files"),
    )}
      <p>
        Over MCP the same forecast is the {tool("forecast_uk")} tool, the
        identified shocks behind it are {tool("latest_shocks")}, and
        {tool("get_model_status")} returns the limitations quoted above as
        structured data rather than prose. <a href="/connect">Connect a client →</a>
      </p>
    </div>"""


# --------------------------------------------------------------- 02 inflation

def inflation_facts() -> dict:
    cpi = load("uk_cpi_yoy")
    core = load("uk_core_cpi_yoy")
    forecast = load_forecast()
    now = latest(cpi)
    period, values = next_open(forecast["forecast"], "cpi", now["period"])
    above = next(
        (
            quarter
            for quarter, entry in forecast["forecast"].items()
            if quarter > now["period"] and entry["cpi"]["median"] >= 3.0
        ),
        None,
    )
    return {
        "cpi": cpi, "core": core, "now": now, "forecast": forecast,
        "period": period, "values": values, "above": above,
    }


def inflation_hook() -> str:
    facts = inflation_facts()
    core_now = latest(facts["core"])
    tail = (
        f"the model's median does not reach 3% again until {facts['above']}"
        if facts["above"]
        else "the model's median stays below 3% across the archived horizon"
    )
    return (
        f"CPI is {stored(facts['now']['value'])}% in {facts['now']['period']} and "
        f"core {stored(core_now['value'])}% in {core_now['period']}; {tail}."
    )


def inflation_model() -> str:
    facts = inflation_facts()
    model = MODELS["boe-svar"]
    quality = model["quality"]["predictive_validation"]
    rows = []
    open_rows = [
        (p, v) for p, v in facts["forecast"]["forecast"].items() if p >= facts["period"]
    ]
    for period, values in open_rows[:5]:
        rows.append(
            "          <tr>"
            f'<th scope="row">{esc(period)}</th>'
            f"<td>{pct(values['cpi']['median'])}</td>"
            f"<td>{pct_range(values['cpi']['lo68'], values['cpi']['hi68'])}</td>"
            f"<td>{pct_range(values['cpi']['lo90'], values['cpi']['hi90'])}</td>"
            "</tr>"
        )
    later = [(q, v["cpi"]["median"]) for q, v in facts["forecast"]["forecast"].items()
             if q > facts["now"]["period"]]
    if later:
        peak_q, peak_v = max(later, key=lambda r: r[1])
        tail = [v for q, v in later if q > peak_q][-4:]
        settle = f", then settles near {sum(tail) / len(tail):.1f}%" if tail else ""
        # The plateau is the model, not a call: boe-var-model README at 767580e
        # ("no inflation anchor"); /svar/validation#no-anchor carries the detail.
        anchor = (': the model has a unit root and no inflation anchor, so it extends '
                  'recent inflation rather than returning to 2% '
                  '(<a href="/svar/validation#no-anchor">limits</a>)' if tail else "")
        reaches = f"Median peaks at {peak_v:.1f}% in {esc(peak_q)}{settle}{anchor}."
    else:
        reaches = ""
    return f"""    <div class="prose">
      <p class="model-chips"><a class="mchip" href="/svar">{site_nav.icon("activity", 14)}BoE SVAR</a><span class="mchip-t">forecasts UK CPI · round {esc(facts["forecast"]["generated"])} · path from {esc(facts["period"])}</span></p>
      <p class="model-note">{reaches}</p>
      <figure class="vchart-figure">
{chartkit.attach_table(path_chart("topic-cpi-path", "cpi", "UK CPI", "% change on a year earlier", open_rows[:5], facts["forecast"]["generated"], history=facts["cpi"]["observations"][-8:], vintage=facts["cpi"]["vintage"], history_note="D7G7,"), f"""      <div class="table-scroll">
        <table data-stack="no">
          <caption>BoE SVAR year-on-year CPI inflation: median and predictive ranges, from the archived round. Bands are re-calibrated to measured coverage, as on the <a href="/forecasts#open">track record</a>.</caption>
          <thead><tr><th scope="col">Quarter</th><th scope="col">Median</th><th scope="col">68%</th><th scope="col">90%</th></tr></thead>
          <tbody>
{chr(10).join(rows)}
          </tbody>
        </table>
      </div>
""")}
      </figure>
      <p class="callout"><span><strong>Predictive validation: {esc(level_label(quality["level"]))}.</strong>
        {esc(verdict_line(quality["evidence"]))}
        <a href="/svar/validation">Validation →</a></span>
      </p>
      <details class="about tg-limits">
        <summary>Its limits</summary>
{limits_list([
        f"Status: {esc(model['status'])}.",
        f"It cannot answer {(cannot('boe-svar'))}.",
        "It forecasts headline CPI only. Core CPI is shown above as an outturn; no model in this suite forecasts it.",
        f"Uncertainty is {esc(model['uncertainty'])}; the sample ends {esc(model['estimation_sample'].split('-')[-1])} while the conditioning data run to {esc(model['data_edge'])}.",
    ])}
      </details>
    </div>"""


def inflation_run() -> str:
    return f"""    <div class="prose">
      <p>
        The CPI path above comes from the same command as the growth forecast.
        A second command carries it into household incomes: it scales the
        statutorily CPI-uprated benefit parameters by the model-versus-reference
        gap and runs that through the microsimulation: an experimental
        illustration, not a scored reform.
      </p>
{codeblock(
        command("pe-macro forecast --horizons 8", "GDP and CPI, medians with 68% and 90% bands"),
        command("pe-macro svar-inflation-incidence --year 2027 --reference obr", "who bears the CPI gap, by decile"),
    )}
      <p>
        Over MCP: {tool("forecast_uk")} for the path and
        {tool("svar_inflation_incidence")} for the uprating incidence. The
        incidence run excludes the triple lock and frozen thresholds, and says
        so in its own caveats. <a href="/connect">Connect a client →</a>
      </p>
    </div>"""


# --------------------------------------------------------------- 03 jobs

def jobs_facts() -> dict:
    unemployment = load("uk_unemployment_rate")
    round_file = json.loads(UNEMPLOYMENT_ROUND.read_text())
    now = latest(unemployment)
    period, values = next_open(round_file["forecast"], "unemployment", now["period"])
    return {
        "unemployment": unemployment, "now": now, "round": round_file,
        "period": period, "values": values,
    }


def jobs_chart(facts: dict) -> str:
    """The satellite's archived fan after the last two years of ONS outturns.

    Same builder and conventions as the growth and inflation fans; the axis
    starts near the data (a rate, not a growth), the forecaster and the foot
    name the satellite's own round file, and the open quarters are the ones
    after the latest stored outturn, as on the other topic pages.
    """
    round_file = facts["round"]
    last = facts["now"]["period"]
    rows = [(p, v["unemployment"]) for p, v in round_file["forecast"].items() if p > last]
    rows = [(p, {"unemployment": v}) for p, v in rows]
    rid = esc(round_file["round_id"])
    carries = ("GDP and equation uncertainty and still run narrow" if round_file.get("bands") == "joint"
               else "GDP-forecast uncertainty only and are too narrow")
    source = (f'BoE SVAR unemployment satellite round {rid}, '
              f'<a class="mono" href="/forecasts/rounds/{rid}/okun-unemployment.json">'
              f"okun-unemployment.json</a>; bands carry {carries} "
              '(<a href="/svar/validation#rolling">measured coverage</a>)')
    return path_chart(
        "topic-unemployment-path", "unemployment", "UK unemployment rate", "%",
        rows, round_file["round_id"],
        history=facts["unemployment"]["observations"][-8:],
        vintage=facts["unemployment"]["vintage"], history_note="MGSX,",
        model="BoE SVAR unemployment satellite", source=source, zero=False, band_note="raw")


def jobs_table(facts: dict) -> str:
    """The quarters drawn in jobs_chart, as the chart's data table."""
    last = facts["now"]["period"]
    rows = []
    for period, values in facts["round"]["forecast"].items():
        if period <= last:
            continue
        v = values["unemployment"]
        rows.append(
            "          <tr>"
            f'<th scope="row">{esc(period)}</th>'
            f"<td>{pct(v['median'])}</td>"
            f"<td>{pct_range(v['lo68'], v['hi68'])}</td>"
            f"<td>{pct_range(v['lo90'], v['hi90'])}</td>"
            "</tr>"
        )
    return f"""      <details class="about tg-table">
        <summary>Quarter by quarter</summary>
      <div class="table-scroll">
        <table data-stack="no">
          <caption>BoE SVAR unemployment satellite, UK unemployment rate: median and raw model bands, from the archived round.</caption>
          <thead><tr><th scope="col">Quarter</th><th scope="col">Median</th><th scope="col">68%</th><th scope="col">90%</th></tr></thead>
          <tbody>
{chr(10).join(rows)}
          </tbody>
        </table>
      </div>
      </details>"""


def jobs_hook() -> str:
    facts = jobs_facts()
    vacancies = load("uk_vacancies")
    quarters = len(facts["round"]["forecast"])
    return (
        f"Unemployment is {stored(facts['now']['value'])}% in "
        f"{facts['now']['period']} and vacancies "
        f"{stored(latest(vacancies)['value'])} thousand in "
        f"{latest(vacancies)['period']}; the satellite forecast runs "
        f"{quarters} quarters and then stops."
    )


def jobs_model() -> str:
    facts = jobs_facts()
    round_file = facts["round"]
    model = round_file["model"]
    information = round_file["information_set"]
    registry = (
        "The satellite has no entry in the capability registry and no CLI "
        "command or MCP tool of its own, so the limits above are the archived "
        'round file\'s, verbatim (<a href="/forecasts#rounds">archived rounds</a>).'
        if satellite_has_no_surface()
        else "The satellite is exposed in the run surface below."
    )
    # The one visible verdict line (DESIGN.md §1.2), as on the growth and
    # inflation pages. It restates two of the round file's own caveats, so it
    # is printed only while the round still states them.
    stated = " ".join(round_file["caveats"])
    if "GDP, residual and coefficient uncertainty" not in stated or "Four quarters only" not in stated:
        raise RuntimeError(
            f"{UNEMPLOYMENT_ROUND.name}: the round no longer states the two "
            "caveats the jobs page's verdict line summarises; rewrite the line"
        )
    verdict = ("They now include the equation's own uncertainty but still run narrow from two quarters "
               "ahead. The forecast stops at four quarters and does not beat no-change significantly.")
    caveats = limits_list([esc(caveat) for caveat in round_file["caveats"]] + [
        registry,
        "Vacancies and average weekly earnings have no model view: they are "
        "outturns, shown because they move before the unemployment rate does.",
    ])
    return f"""    <div class="prose">
      <p class="model-chips"><a class="mchip" href="/svar">{site_nav.icon("activity", 14)}BoE SVAR satellite</a><span class="mchip-t">maps the GDP forecast onto UK unemployment</span></p>
      <details class="about tg-layers"><summary>How the satellite works</summary>
      <p>
        The labour market is covered by a satellite, not a model of its own: the
        BoE SVAR unemployment satellite maps the <a href="/svar">BoE SVAR</a> GDP
        forecast onto the ONS unemployment rate through a fitted Okun relation.
        Round {esc(round_file["round_id"])} reads GDP from
        {esc(information["gdp_input"])} and unemployment from
        {esc(information["unemployment_input"])}, and puts
        {esc(facts["period"])} at {facts["values"]["median"]:.1f}%, 68%
        {band_text(facts["values"])}.
      </p>
      </details>
      <figure class="vchart-figure">
{chartkit.attach_table(jobs_chart(facts), jobs_table(facts))}
      </figure>
      <p class="callout"><span><strong>Bands too narrow.</strong>
        {verdict}
        <a href="/svar/validation#rolling">Measured coverage →</a></span>
      </p>
      <details class="about tg-limits">
        <summary>Its limits</summary>
{caveats}
      </details>
      <details class="about">
        <summary>The mapping, as the round file states it</summary>
      <p>
        The round file's own description of the mapping, verbatim:
        {esc(model["description"])}
      </p>
      </details>
    </div>"""


def jobs_run() -> str:
    return f"""    <div class="prose">
      <p>
        The satellite is an equation applied to the GDP forecast, so
        the runnable half is the forecast itself; the mapping's coefficients are
        in the archived round file, not behind a command.
      </p>
{codeblock(
        command("pe-macro forecast --horizons 4", "the GDP path the satellite maps"),
        command("pe-macro model-status boe-svar", "supported uses, access, and stated limitations"),
    )}
      <p>
        Over MCP: {tool("forecast_uk")} for the GDP path and
        {tool("get_model_status")} for the limitations as structured data. The
        archived round itself is a committed JSON file under
        <span class="mono">forecasts/rounds/</span>, readable with no client at
        all. <a href="/connect">Connect a client →</a>
      </p>
    </div>"""


# --------------------------------------------------------------- 04 rates

def rates_hook() -> str:
    bank = load("uk_bank_rate")
    ten = load("uk_gilt_10y")
    return (
        f"Bank Rate is {stored(latest(bank)['value'])}% and the 10-year gilt "
        f"{stored(latest(ten)['value'])}% — and no model on this site forecasts "
        "either."
    )


def rates_model() -> str:
    svar = MODELS["boe-svar"]
    microsim = MODELS["pe-microsim"]
    og = MODELS["og-uk"]
    frbus = MODELS["frb-us"]
    return f"""    <div class="prose">
      <p class="model-chips"><span class="mchip mchip-none">{site_nav.icon("x-circle", 14)}No forecast</span><span class="mchip-t">No model in this suite forecasts Bank Rate or gilt yields.</span></p>
      <details class="about tg-layers"><summary>What each model covers instead</summary>
{limits_list([
        f"<a href=\"/svar\">BoE SVAR</a> outputs {registry_terms(svar['outputs'])}: no interest-rate path is among them.",
        f"<a href=\"/pe\">PolicyEngine microsimulation</a> lists {esc(microsim['cannot_answer'][2])} in its own cannot-answer field.",
        f"<a href=\"/olg\">{SHORT_NAMES['og-uk']}</a> does report an interest rate, but only as part of a {esc(og['horizon'].split(';')[0])}, and it cannot answer a {esc(og['cannot_answer'][0])}. A long-run comparative static is not a market view.",
        f"<a href=\"/frb-us\">FRB/US</a> produces a {esc(frbus['outputs'][-1])}, for the {esc(', '.join(frbus['geography']).upper())} only.",
    ])}
      </details>
      <p class="link-row">{site_nav.icon("models", 16)}<a href="/models">Outturns only. See what the models cover</a></p>
    </div>"""


def rates_run() -> str:
    bank = load("uk_bank_rate")
    dirs = source_dirs()
    path = f"vintages/{dirs['uk_bank_rate']}/uk_bank_rate/{bank['vintage']}.json"
    return f"""    <div class="prose">
      <p>
        With no model to run, what is runnable is the data itself and the claim
        above. The vintage store is static files over HTTPS — no key, no
        account, stdlib only:
      </p>
{codeblock(
        esc("import json, urllib.request"),
        "",
        esc(f'BASE = "{SITE}/data"'),
        esc(f'with urllib.request.urlopen(f"{{BASE}}/{path}") as response:'),
        esc("    bank_rate = json.load(response)"),
        esc('print(bank_rate["vintage"], bank_rate["observations"][-1])')
        + f'   <span class="cm"># {esc(bank["vintage"])} '
        + f'{esc(repr(latest(bank)))}</span>',
    )}
      <p>And the refusal is checkable rather than asserted:</p>
{codeblock(
        command("pe-macro model-status", "every model, its country, status and access"),
        command("pe-macro model-status boe-svar --json", "outputs and cannot_answer, verbatim"),
    )}
      <p>
        Over MCP the same registry is {tool("list_model_capabilities")} and
        {tool("get_model_status")}; {tool("recommend_model")} returns an
        explicit warning rather than a guess when no model supports a request.
        <a href="/connect">Connect a client →</a>
      </p>
    </div>"""


# ------------------------------------------------------- 05 public finances

def public_finances_hook() -> str:
    borrowing = load("uk_public_sector_net_borrowing")
    debt = load("uk_public_sector_net_debt_gdp")
    now = latest(borrowing)
    return (
        f"Net borrowing is stored as {stored(now['value'])} (£m, a negative "
        f"balance) for {now['period']} and debt is {stored(latest(debt)['value'])}% "
        "of GDP; the OBR emulator runs scenarios, not a forecast."
    )


def public_finances_note() -> str:
    borrowing = load("uk_public_sector_net_borrowing")
    now = latest(borrowing)
    return (
        "The ONS records J5II as a negative financial balance, and that is the "
        f"number shown above: a stored value of {stored(now['value'])} "
        f"({esc(borrowing['units'])}) means £{-now['value'] / 1000:,.1f}bn was "
        f"borrowed in {esc(now['period'])}. The sign is the publisher's "
        "convention, kept rather than silently flipped."
    )


def public_finances_model() -> str:
    model = MODELS["obr-macro"]
    predictive = model["quality"]["predictive_validation"]
    counterfactual = model["quality"]["policy_counterfactual_validity"]
    return f"""    <div class="prose">
{icon_items([
        ("landmark", '<strong><a href="/obr">OBR emulator</a>: shock questions, not forecasts.</strong>'),
        ("list", f"Outputs: {registry_terms(model['outputs'])}; not debt."),
        ("x-circle", "No reform incidence. Receipts do not respond to the economy, so no borrowing figure is a full costing."),
        ("clock", f"Baseline: {esc(model['data_vintage'].removesuffix(' baseline'))}; scenarios are deviations from it."),
    ])}
      <p class="callout"><span><strong>Predictive validation: {esc(level_label(predictive["level"]))}.</strong>
        <strong>Policy counterfactuals: {esc(level_label(counterfactual["level"]))}.</strong>
        <a href="/obr/validation">Validation →</a></span>
      </p>
      <p class="link-row">{site_nav.icon("scale", 16)}<a href="/economy/topics/reform">Costing lives on tax and benefit reform</a></p>
    </div>"""


def public_finances_run() -> str:
    return f"""    <div class="prose">
      <p>
        A raw shock in model units, and the list of variables that can be
        shocked. £1,250m per quarter is a £5bn-a-year increase in real
        government consumption, held for four quarters:
      </p>
{codeblock(
        command("pe-macro variables", "shockable OBR variables and their units"),
        command("pe-macro obr-shock --var CGG --shock 1250 --periods 4", "£5bn/year of government consumption"),
    )}
      <p>
        Over MCP: {tool("list_reform_variables")} and {tool("obr_shock")}. The
        result carries the per-quarter GDP, consumption and investment
        deviations, and the change in borrowing with
        <a href="/obr/validation#borrowing">a label saying what it is worth</a>.
        <a href="/connect">Connect a client →</a>
      </p>
    </div>"""


# --------------------------------------------------------------- 06 reform

def reform_hook() -> str:
    microsim = MODELS["pe-microsim"]
    return (
        f"pe-microsim scores a reform over a {microsim['horizon']}; "
        f"{listed(microsim['cannot_answer'])} need a macro bridge."
    )


def route_card(icon: str, title: str, model: str, line: str, status: str,
               chips: list[tuple[str, str]]) -> str:
    """One scoring route: icon, name, model, one line, status, three chips.

    Chip text is short; the registry's full wording is the tooltip.
    """
    chip_html = "".join(f'<span class="rt-chip" title="{esc(full)}">{esc(short)}</span>'
                        for short, full in chips)
    return (f'        <article class="rt-card">'
            f'<p class="rt-head">{site_nav.icon(icon, 18)}<strong>{esc(title)}</strong></p>'
            f'<p class="rt-model">{model}</p><p class="rt-line">{esc(line)}</p>'
            f'<p class="rt-status{"" if status.startswith("Exact") else " rt-status-neutral"}">{esc(status)}</p>'
            f'<p class="rt-chips">{chip_html}</p></article>')


def route_grid(cards: list[str]) -> str:
    return '    <div class="rt-grid">\n' + "\n".join(cards) + "\n    </div>"


def reform_capability_card(title: str, value: str, note: str, facts: list[tuple[str, str]]) -> str:
    rows = "\n".join(
        f"            <div><dt>{esc(name)}</dt><dd>{esc(text)}</dd></div>"
        for name, text in facts
    )
    return f"""        <article class="economy-stat">
          <p class="economy-stat-label">{esc(SHORT_NAMES.get(title.split(" ")[0], title))}{esc(" bridge" if title.endswith(" bridge") else "")}</p>
          <p class="economy-stat-value">{esc(value)}</p>
          <p class="economy-stat-change">{esc(note)}</p>
          <dl>
{rows}
          </dl>
        </article>"""


def reform_stands() -> str:
    microsim, obr, dynamic = MODELS["pe-microsim"], MODELS["obr-macro"], MODELS["og+microsim"]
    return route_grid([
        route_card("calculator", "Static costing", '<a href="/pe">PolicyEngine microsimulation</a>',
                   f"Applies the reform to household microdata: {', '.join(term_label(o) for o in microsim['outputs'])}.", "Exact for implemented rules",
                   [("Single year", microsim["horizon"]), ("Seconds to minutes", microsim["runtime"]),
                    ("Hosted", ", ".join(microsim["access"]))]),
        route_card("landmark", "Macro feedback", '<a href="/obr">OBR emulator</a>',
                   "Adds second-round GDP, consumption and investment effects.", "Checked: income tax and NICs",
                   [("3 to 5 years", obr["horizon"]), ("10+ min for a reform", obr["runtime"]),
                    ("Hosted", ", ".join(obr["access"]))]),
        route_card("hourglass", "Long-run dynamic", '<a href="/olg">OG-UK + microsimulation</a>',
                   "Feeds steady-state wage changes into a second microsimulation run.",
                   "Experimental, local only",
                   [("Steady state", dynamic["horizon"]), ("Tens of minutes (untimed)", dynamic["runtime"]),
                    ("CLI", ", ".join(dynamic["access"]))]),
    ])


def reform_model() -> str:
    microsim, obr, dynamic = MODELS["pe-microsim"], MODELS["obr-macro"], MODELS["og+microsim"]
    return f"""    <div class="prose">
      <h3 class="tp-sub">What each can&rsquo;t do</h3>
{icon_items([
        ("calculator", f"Microsimulation: no {esc(', '.join(microsim['cannot_answer'][:3]))}."),
        ("landmark", f"OBR emulator: no corporation-tax reforms; no {esc(obr['cannot_answer'][0])}, no {esc(obr['cannot_answer'][1])}."),
        ("hourglass", "OG-UK + microsimulation: steady state only, no transition path or price-level effects."),
    ])}
      <p class="verdict-chip">{site_nav.icon("alert", 14)}<strong>Side by side, never averaged.</strong>
        Different horizons and mechanisms. <a href="/models#score">How a score is built →</a></p>
    </div>"""


def reform_run() -> str:
    reform = '{"gov.hmrc.income_tax.rates.uk[0].rate":0.21}'
    return f"""    <div class="prose">
      <p>
        One reform vocabulary, three routes. The static costing first, then the
        same reform through the macro bridge, then both side by side:
      </p>
{codeblock(
        command("pe-macro parameters", "curated reform parameter paths, live-resolved"),
        command(f"pe-macro score --country uk --reform '{reform}' --model microsim", "static population costing"),
        command(f"pe-macro score --country uk --reform '{reform}' --model obr", "the same reform with OBR macro feedback"),
        command(f"pe-macro compare --country uk --reform '{reform}' --models microsim,obr", "both, with comparability warnings"),
    )}
      <p>
        Over MCP: {tool("list_reform_parameters")}, {tool("score_reform")},
        {tool("population_reform_impact")} for the population costing,
        {tool("household_reform_impact")} for a single household, and
        {tool("dynamic_reform_impact")} for the OG-UK + microsimulation overlay.
        {tool("recommend_model")} routes a question to a model, or refuses.
        <a href="/connect">Connect a client →</a>
      </p>
    </div>"""


def reform_data() -> str:
    microsim = MODELS["pe-microsim"]
    return f"""    <div class="prose">
      <p>Microdata and parameters come from the PolicyEngine country package, recorded per run.</p>
      <details class="about tg-info"><summary>Why there is no vintage table</summary>
      <p>No stored series feeds a reform score. The registry describes the package vintage as &ldquo;{esc(microsim["data_vintage"])}&rdquo;; every run records its own, so two scores months apart can differ without either being wrong. The store still holds the outturns the macro side is judged against, and the snapshots that make a past score reproducible.</p>
      </details>
      <p class="link-row">{site_nav.icon("database", 16)}<a href="/economy#data">Data store: every dated snapshot</a></p>
    </div>"""


# --------------------------------------------- the platform band on the hubs
#
# Band 01 of /forecasts and /forecasts/us: what a reader can actually produce
# here, with pe-microsim at the centre of it. Everything below is derived —
# the "core" claim from the registry, the commands from cli.py, the tool names
# from the golden surface — so the band cannot outlive the capability it
# advertises. The three raise-instead-of-print helpers are the same contract
# ``no_us_forecaster`` has held on the US topic pages.

# Registry key -> the model's page on this site.
MODEL_PAGES = {
    "pe-microsim": "/pe",
    "obr-macro": "/obr",
    "boe-svar": "/svar",
    "frb-us": "/frb-us",
    "us-hank": "/us-hank",
    "og-uk": "/olg",
    "og+microsim": "/olg",
}


def model_link(model_id: str) -> str:
    return f'<a href="{MODEL_PAGES[model_id]}">{esc(SHORT_NAMES.get(model_id, site_name(model_id)))}</a>'


def only_household_member() -> str:
    """pe-microsim is the only member that answers a household question."""
    members = sorted(
        model_id
        for model_id, model in MODELS.items()
        if "household" in model["question_types"]
    )
    if members != ["pe-microsim"]:
        raise RuntimeError(
            "the Forecasts hub is built on pe-microsim being the only member "
            'whose question_types include "household", but the registry now '
            f"lists {', '.join(members)} — rewrite the band rather than the claim"
        )
    return (
        'the only member whose question types include '
        f'<span class="mono">household</span>'
    )


def only_two_country_member() -> str:
    """pe-microsim is the only member covering both countries."""
    members = sorted(
        model_id
        for model_id, model in MODELS.items()
        if {"uk", "us"} <= set(model["geography"])
    )
    if members != ["pe-microsim"]:
        raise RuntimeError(
            "the Forecasts hub says pe-microsim is the only member covering "
            f"both countries, but the registry now lists {', '.join(members)}"
        )
    return "the only one that covers both countries"


def distribution_members() -> str:
    """The members that report a distribution — pe-microsim and its overlay."""
    members = sorted(
        model_id
        for model_id, model in MODELS.items()
        if any("distribution" in output for output in model["outputs"])
    )
    if members != ["og+microsim", "pe-microsim"]:
        raise RuntimeError(
            "the Forecasts hub says the only members reporting a distribution "
            "are pe-microsim and the og+microsim overlay that runs it, but the "
            f"registry now lists {', '.join(members)}"
        )
    return (
        f"The only two members that report a distribution are {model_link('pe-microsim')} "
        f"and {model_link('og+microsim')}, and the second is an overlay that "
        "runs the first."
    )


def route_row(title: str, chain: list[str], line: str, comment: str) -> str:
    """One producible output: what it is, which models run, and the command."""
    rendered_chain = (
        " &rarr; ".join(model_link(model_id) for model_id in chain)
        if chain
        else "&mdash;"
    )
    return (
        "          <tr>"
        f'<th scope="row">{esc(title)}</th>'
        f"<td>{rendered_chain}</td>"
        f"<td>{esc(comment)}</td>"
        f'<td><code class="mono">{command(line)}</code></td>'
        "</tr>"
    )


UK_REFORM = '{"gov.hmrc.income_tax.rates.uk[0].rate":0.21}'
US_REFORM = '{"gov.irs.credits.ctc.amount.adult_dependent":1000}'
PEOPLE = '[{"age":35,"employment_income":50000}]'
# policyengine-us 2.x needs a county (or an explicit SPM selection) for every
# US household result; a state alone is rejected.
US_HOUSEHOLD = '{"state_code":"CA","county_fips":"06037"}'


def uk_platform() -> str:
    """The /forecasts band: what the record is not, and where the routes live."""
    return f"""      <span><strong>Every row here is {model_link("boe-svar")};</strong> the microsimulation does not forecast. <a href="/models#score">How a score is built</a></span>"""


def uk_routes() -> str:
    """/models#routes: the six things the platform can produce for the UK."""
    microsim = MODELS["pe-microsim"]
    svar = MODELS["boe-svar"]
    rows = [
        route_row(
            "One household, exactly",
            ["pe-microsim"],
            f"pe-macro household-impact --country uk --people '{PEOPLE}' --reform '{UK_REFORM}'",
            "arithmetic over the statutory rules; no sampling, no weights",
        ),
        route_row(
            "The whole population, one policy year",
            ["pe-microsim"],
            f"pe-macro score --country uk --reform '{UK_REFORM}' --model microsim",
            "revenue and distribution; a static costing",
        ),
        route_row(
            "The same reform, with a macro second round",
            ["pe-microsim", "obr-macro"],
            f"pe-macro score --country uk --reform '{UK_REFORM}' --model obr",
            "the static costing becomes a held add-factor on household income",
        ),
        route_row(
            "The same reform, with long-run general equilibrium",
            ["og-uk", "pe-microsim"],
            f"pe-macro dynamic-score --reform '{UK_REFORM}'",
            "steady-state earnings ratio scales the microsim's income inputs",
        ),
        route_row(
            "A GDP and CPI forecast, standing alone",
            ["boe-svar"],
            "pe-macro forecast --horizons 8",
            "medians with 68% and 90% bands; archived and scored on /forecasts",
        ),
        route_row(
            "That forecast carried into household incomes",
            ["boe-svar", "pe-microsim"],
            "pe-macro svar-inflation-incidence --year 2027 --reference obr",
            "the model-versus-OBR CPI gap through the microsimulation: an experimental illustration, not a scored reform",
        ),
    ]
    html = f"""    <div class="prose">
      <details class="about route-details">
        <summary>The six routes, the models each runs in order, and the command</summary>
      <p>
        Each route names the models it runs, in order; the household engine,
        {model_link("pe-microsim")}, sits in four of the six.
      </p>
      <div class="table-scroll">
        <table class="route-table">
          <caption>What this section can produce for the UK. Every command is checked against <code>cli.py</code> when this page is generated; a route that stopped running would fail the build rather than sit here.</caption>
          <thead><tr><th scope="col">What you get</th><th scope="col">Models, in the order they run</th><th scope="col">What the chain does</th><th scope="col">Command</th></tr></thead>
          <tbody>
{chr(10).join(rows)}
          </tbody>
        </table>
      </div>
      </details>
      <details class="about">
        <summary>About the engine and the macro members, and the same routes over MCP</summary>
        <ul class="about-list">
          <li><strong>The engine:</strong> {model_link("pe-microsim")}, PolicyEngine's own
          {esc(microsim["model_class"])}, {only_household_member()} and
          {only_two_country_member()}. It reports {registry_terms(microsim["outputs"])} over a
          {esc(microsim["horizon"])}. {distribution_members()}</li>
          <li><strong>The macro members</strong> supply what it cannot: {(cannot('pe-microsim'))}.
          Four of the six routes put pe-microsim in the chain; two are a macro model standing alone.</li>
          <li><strong>Not a forecaster:</strong> pe-microsim&rsquo;s question types are
          {registry_terms(microsim["question_types"])}, without <span class="mono">forecast</span>;
          its predictive validation is recorded as
          {registry_terms([microsim["quality"]["predictive_validation"]["level"]])}.
          {model_link("boe-svar")} reports {esc(svar["uncertainty"])}.</li>
          <li><strong>Over MCP</strong> the six routes are {tool("household_reform_impact")},
          {tool("population_reform_impact")}, {tool("score_reform")},
          {tool("dynamic_reform_impact")}, {tool("forecast_uk")} and
          {tool("svar_inflation_incidence")}; {tool("recommend_model")} routes a
          question to a member, or refuses when none supports it.
          <a href="/connect">Connect a client →</a></li>
        </ul>
      </details>
    </div>"""
    return html.replace(
        "held add-factor on",
        'held <a class="gloss-link" href="/glossary#add-factor">add-factor</a> on',
    ).replace(
        "Over MCP the same",
        'Over <a class="gloss-link" href="/glossary#mcp">MCP</a> the same',
    )


def us_platform() -> str:
    """Band 01 of /forecasts/us: what runs, and the two things that do not."""
    microsim = MODELS["pe-microsim"]
    rows = [
        route_row(
            "One household, exactly",
            ["pe-microsim"],
            f"pe-macro household-impact --country us --people '{PEOPLE}' "
            f"--household '{US_HOUSEHOLD}' --reform '{US_REFORM}'",
            "arithmetic over the statutory rules; no sampling, no weights",
        ),
        route_row(
            "The whole population, one policy year",
            ["pe-microsim"],
            f"pe-macro score --country us --reform '{US_REFORM}' --model microsim",
            "revenue and distribution; a static costing",
        ),
        route_row(
            "A macro shock carried into household earnings",
            ["frb-us", "pe-microsim"],
            "pe-macro frbus-shock-incidence --var rffintay_aerr --shock 1.0 --year 2027",
            "the wage-bill change applied through the automatic stabilisers",
        ),
        route_row(
            "A rate shock in the HANK member (an easing, the opposite sign)",
            ["us-hank", "pe-microsim"],
            "pe-macro hank-shock-incidence --kind monetary --size -0.0025 --persistence 0.61 --year 2026",
            "impulse responses around a calibrated steady state; the size is a quarterly rate, about 13bp off the policy rate on impact",
        ),
    ]
    return f"""    <div class="prose">
{limits_list([
        "<strong>No reform with macro feedback.</strong> "
        f'{model_link("frb-us")} and {model_link("us-hank")} do not take PolicyEngine '
        "reforms; no mapping exists from a US statutory reform to a US macro model.",
    ])}
      <details class="about route-details">
        <summary>The routes, with the command for each</summary>
      <div class="table-scroll">
        <table class="route-table">
          <caption>What this section can produce for the US. Every command is checked against <code>cli.py</code> when this page is generated.</caption>
          <thead><tr><th scope="col">What you get</th><th scope="col">Models, in the order they run</th><th scope="col">What the chain does</th><th scope="col">Command</th></tr></thead>
          <tbody>
{chr(10).join(rows)}
          </tbody>
        </table>
      </div>
      </details>
      <details class="about tg-info">
        <summary>About the engine</summary>
        <ul>
          <li>{model_link("pe-microsim")} runs both countries; the US household rows are the UK commands with <span class="mono">--country us</span>.</li>
          <li>It reports {registry_terms(microsim["outputs"])} over a {esc(microsim["horizon"])}.</li>
          <li>The incidence rows take a macro shock, not a reform, and push its earnings effects through households: they answer who bears a shock, not what a reform does to output.</li>
          <li>Over MCP: {tool("household_reform_impact")}, {tool("population_reform_impact")}, {tool("frbus_shock_incidence")} and {tool("hank_shock_incidence")}; {tool("recommend_model")} declines a US reform that needs macro feedback.</li>
        </ul>
      </details>
    </div>"""


# ------------------------------------------------------ US: shared apparatus

LONGBASE_FILE = (
    ROOT / "papers" / "frb-us" / "figures" / "longbase_baseline_yoy.csv"
)


def longbase_meta() -> dict:
    """The baseline's vintage and extraction date, from the CSV's own header.

    Both used to be typed into this generator ("October 2026 vintage",
    "extracted 2026-07-29"); the file was re-extracted at a new model pin and
    the typed date went stale. Raises if the header stops stating either.
    """
    head = " ".join(
        line[1:].strip()
        for line in LONGBASE_FILE.read_text().splitlines()
        if line.startswith("#")
    )
    vintage = re.search(r"FRB/US ([A-Z][a-z]+ \d{4}) LONGBASE", head)
    extracted = re.search(r"Extracted (\d{4}-\d{2}-\d{2})", head)
    if vintage is None or extracted is None:
        raise RuntimeError(
            f"{LONGBASE_FILE.name}: the header no longer states the LONGBASE "
            "vintage and extraction date that the US topic pages print"
        )
    return {"vintage": vintage.group(1), "extracted": extracted.group(1)}


def longbase() -> list[dict]:
    """The committed FRB/US LONGBASE conditioning baseline, near-term path."""
    lines = [
        line
        for line in LONGBASE_FILE.read_text().splitlines()
        if line and not line.startswith("#")
    ]
    header = lines[0].split(",")
    return [
        {
            key: value if key == "quarter" else float(value)
            for key, value in zip(header, line.split(","))
        }
        for line in lines[1:]
    ]


def next_baseline(last_observed: str) -> dict:
    """First baseline quarter the official data has not printed yet."""
    edge = quarter_of(last_observed)
    rows = longbase()
    for row in rows:
        if row["quarter"] > edge:
            return row
    return rows[-1]


def forecasters(country: str) -> list[str]:
    """Registry models whose question types include a forecast, by country."""
    return sorted(
        model_id
        for model_id, model in MODELS.items()
        if "forecast" in model["question_types"] and country in model["geography"]
    )


def no_us_forecaster() -> str:
    """The sentence every US topic page is built on, checked before printing.

    boe-svar is the only member whose ``question_types`` include "forecast",
    and its geography is UK-only; both US models are shock models that say so
    themselves. If that stops being true this raises rather than letting five
    public pages keep printing a refusal that has quietly become false.
    """
    us = forecasters("us")
    if us:
        raise RuntimeError(
            "every US topic page states that no model here forecasts the US "
            f"economy, but the capability registry now lists {', '.join(us)} "
            'with "forecast" in question_types — write the forecast layer '
            "instead of shipping the refusal"
        )
    return (
        "No model in this suite forecasts the US economy. The only member "
        'whose question types include <span class="mono">forecast</span> is '
        f'<a href="/svar">{listed([SHORT_NAMES.get(m, m) for m in forecasters("uk")])}</a>, and its geography '
        "is UK-only."
    )


def us_hub_forecast_note() -> str:
    """The claim /economy/us is built on, re-derived on every render.

    The hub used to assert this in hand-written prose above six stat cards and
    a band of model cards. The cards are gone — every reading they carried is
    on the topic page that owns the series — so the claim is what remains, and
    it is generated rather than typed: ``no_us_forecaster`` fails the build,
    not the reader, if a US forecaster ever enters the registry.
    """
    frbus = MODELS["frb-us"]["quality"]["predictive_validation"]
    hank = MODELS["us-hank"]["quality"]["predictive_validation"]
    no_us_forecaster()  # raises if a US forecaster enters the registry
    return f"""      <p class="fc-note-row">{site_nav.icon("x-circle", 16)}<span><strong>No US forecast:</strong> only <a href="/svar">BoE SVAR</a> forecasts, and it is UK-only. <a href="/frb-us">FRB/US</a> predictive validation is {registry_terms([frbus["level"]])}; <a href="/us-hank">US HANK</a>, {registry_terms([hank["level"]])}.</span></p>"""


def us_model_limits(extra: list[str] | None = None) -> str:
    """Both US models, quoted out of the registry rather than characterised."""
    frbus, hank = MODELS["frb-us"], MODELS["us-hank"]
    frbus_quality = frbus["quality"]["predictive_validation"]
    hank_quality = hank["quality"]["predictive_validation"]
    return limits_list([
        f'<a href="/frb-us">FRB/US</a> answers '
        f'{registry_terms(frbus["question_types"])} questions only; predictive validation '
        f'{registry_terms([frbus_quality["level"]])} (its baseline is illustrative, not a Fed forecast).',
        f'<a href="/us-hank">US HANK</a> answers '
        f'{registry_terms(hank["question_types"])} questions; it cannot answer '
        f'{esc(hank["cannot_answer"][0])}. Predictive validation '
        f'{registry_terms([hank_quality["level"]])}: it makes no predictive claims.',
    ] + (extra or []))


LONGBASE_COLUMNS = {
    "gdp_yoy_pct": ("year-on-year real GDP growth", "%"),
    "cpi_yoy_pct": ("year-on-year CPI inflation", "%"),
    "unemployment_pct": ("the unemployment rate", "%"),
}


def longbase_layer(column: str, last_observed: str) -> str:
    """The conditioning baseline, framed as what it is: not a forecast.

    /economy/us and the homepage already show this path beside the outturns.
    It is repeated here rather than omitted because the alternative is a topic
    page that is silent about the one model artifact covering the series — but
    it carries no interval, because it has none, and the caption and the row
    labels say what it is every time it appears.
    """
    description, unit = LONGBASE_COLUMNS[column]
    edge = quarter_of(last_observed)
    rows = []
    for row in longbase():
        published = row["quarter"] <= edge
        rows.append(
            "          <tr>"
            f'<th scope="row">{esc(row["quarter"])}</th>'
            f"<td>{row[column]:.2f}{unit}</td>"
            f"<td>{'published' if published else 'not yet'}</td>"
            "</tr>"
        )
    return f"""      <div class="table-scroll">
        <table data-stack="no">
          <caption>FRB/US {esc(longbase_meta()["vintage"])} LONGBASE, {esc(description)}. This is the conditioning baseline that FRB/US shock experiments deviate from: it carries no uncertainty interval and is not scored on <a href="/forecasts">the forecast record</a>.</caption>
          <thead><tr><th scope="col">Quarter</th><th scope="col">Baseline</th><th scope="col">Outturn</th></tr></thead>
          <tbody>
{chr(10).join(rows)}
          </tbody>
        </table>
      </div>"""


LONGBASE_LABEL = f"FRB/US LONGBASE baseline (Fed staff, {longbase_meta()['vintage']} vintage)"
LONGBASE_SOURCE = (
    '<a href="https://github.com/PolicyEngine/macro/blob/main/'
    'papers/frb-us/figures/longbase_baseline_yoy.csv">FRB/US LONGBASE</a> '
    f"(extracted {longbase_meta()['extracted']}); no bands"
)


def month_index(period: str) -> float:
    """A period on one time axis, in months: quarters sit at their middle month.

    Monthly, quarterly and daily series share the US charts, so the x axis is
    time rather than position: a quarter (an FRB/US LONGBASE row or a GDP
    outturn) is drawn at the middle month it averages over, a month at itself
    and a day at its fraction of the month. Nothing is averaged or resampled.
    """
    if "Q" in period:
        return int(period[:4]) * 12 + (int(period[5]) - 1) * 3 + 1
    year, month = int(period[:4]), int(period[5:7])
    day = int(period[8:10]) if len(period) >= 10 else 1
    return year * 12 + month - 1 + (day - 1) / 31


def us_path_chart(chart_id: str, name: str, unit: str,
                  lines: list[tuple[str, str, list[dict]]],
                  baseline: list[dict] | None = None,
                  zero: bool = True, source: str = "",
                  notes: list[str] | None = None, source_short: str = "") -> str:
    """Outturn lines from the FRED snapshot, and the LONGBASE path if one exists.

    ``lines`` is (css class, legend label, observations) for each outturn
    series: ``vc-out-line`` for the first, the neutral ``vc-s3`` for a second.
    ``baseline`` is [(quarter, value)] dicts from the committed LONGBASE CSV,
    drawn dashed (``vc-s2``: published by someone else) over its own quarters
    only. It is never joined to the last outturn, unlike the UK fans: the UK
    median is conditioned on that outturn, while LONGBASE is a fixed October 2026
    vintage, so where an outturn now exists for a baseline quarter the gap
    between the two is the information. A gap in a stored monthly series (the
    missing 2025-10, say) breaks the line rather than being bridged.
    """
    import chartkit  # repo root, on sys.path above

    points = [month_index(o["period"]) for _, _, obs in lines for o in obs]
    values = [o["value"] for _, _, obs in lines for o in obs]
    if baseline:
        points += [month_index(b["period"]) for b in baseline]
        values += [b["value"] for b in baseline]
    t0, t1 = min(points), max(points)
    width, height = 760, 300
    left, right, top, bottom = 56, 16, 34, 40
    plot_w, plot_h = width - left - right, height - top - bottom
    lo, hi = min(values + ([0.0] if zero else [])), max(values)
    pad = (hi - lo) * 0.08 or 1.0
    lo, hi = lo - pad, hi + pad

    def x(t: float) -> float:
        return left + plot_w * (t - t0) / (t1 - t0)

    def y(v: float) -> float:
        return top + plot_h * (1 - (v - lo) / (hi - lo))

    grid = []
    step = next((s for s in (0.1, 0.2, 0.25, 0.5, 1.0, 2.0) if (hi - lo) / s <= 8), 5.0)
    decimals = 0 if step >= 1 else 2 if step == 0.25 else 1
    g = math.floor(lo / step) * step
    while g <= hi:
        if g >= lo:
            cls = "vc-zero" if abs(g) < 1e-9 else "vc-grid"
            grid.append(f'<line class="{cls}" x1="{left}" y1="{y(g):.1f}" '
                        f'x2="{width - right}" y2="{y(g):.1f}"/>')
            text = f"{g:.{decimals}f}" if decimals else f"{round(g):g}"
            grid.append(chartkit.ytick(left, y(g), text.replace("-", "−")))
        g = round(g + step, 6)

    # x labels: every quarter in the window, at its middle month.
    quarters = []
    q = int(t0 // 12), int((t0 % 12) // 3)
    while True:
        label = f"{q[0]}Q{q[1] + 1}"
        t = month_index(label)
        if t > t1 + 1e-9:
            break
        if t >= t0 - 1e-9:
            quarters.append((t, label))
        q = (q[0] + (q[1] + 1) // 4, (q[1] + 1) % 4)
    last = len(quarters) - 1
    ticks = [chartkit.xtick(x(quarters[i][0]), top + plot_h, quarters[i][1], i, last, minor=minor)
             for i, minor in chartkit.tick_plan(len(quarters))]

    marks, desc = [], []
    for cls, label, obs in lines:
        runs, run = [], []
        for o in obs:
            if run and "Q" not in o["period"] and len(o["period"]) == 7 and \
                    month_index(o["period"]) - month_index(run[-1]["period"]) > 1:
                runs.append(run)
                run = []
            run.append(o)
        runs.append(run)
        for r in runs:
            marks.append(f'<polyline class="{cls}" points="'
                         + " ".join(f"{x(month_index(o['period'])):.1f},{y(o['value']):.1f}" for o in r)
                         + '"/>')
        end = obs[-1]
        dot = "vc-out-dot" if cls == "vc-out-line" else "vc-s3-dot"
        marks.append(f'<circle class="{dot}" cx="{x(month_index(end["period"])):.1f}" '
                     f'cy="{y(end["value"]):.1f}" r="3"/>')
        desc.append(f"{label} runs {obs[0]['period']} to {end['period']} "
                    f"({obs[0]['value']:.2f} to {end['value']:.2f})")
    if baseline:
        marks.append('<polyline class="vc-s2" points="'
                     + " ".join(f"{x(month_index(b['period'])):.1f},{y(b['value']):.1f}" for b in baseline)
                     + '"/>')
        marks += [f'<circle class="vc-s2-dot" cx="{x(month_index(b["period"])):.1f}" '
                  f'cy="{y(b["value"]):.1f}" r="3"/>' for b in baseline]
        desc.append(f"the {LONGBASE_LABEL} runs {baseline[0]['period']} to "
                    f"{baseline[-1]['period']} ({baseline[0]['value']:.2f} to "
                    f"{baseline[-1]['value']:.2f}), with no bands")
    what = f"outturns and the {LONGBASE_LABEL}" if baseline else "outturns only, no model path"
    svg = "\n".join([
        f'<svg class="vchart" data-chart="{chart_id}" viewBox="{left - 4} {top - 4} '
        f'{plot_w + 8} {plot_h + 8}" role="img" aria-labelledby="{chart_id}-t {chart_id}-d">',
        f'<title id="{chart_id}-t">{esc(name)}: {what}</title>',
        f'<desc id="{chart_id}-d">{esc(unit)}. {esc("; ".join(desc))}. The quarter-by-quarter '
        "values are in the table under the chart.</desc>" if baseline else
        f'<desc id="{chart_id}-d">{esc(unit)}. {esc("; ".join(desc))}.</desc>',
        *grid,
        *marks,
        *ticks,
        "</svg>",
    ])
    legend = [("ln-out" if cls == "vc-out-line" else "ln-s3", label) for cls, label, _ in lines]
    if baseline:
        legend.append(("ln-s2", LONGBASE_LABEL))

    def label_position(obs: list[dict]) -> str | None:
        """Where the last point's value label touches no line, or None.

        The baseline is not joined to the outturn, so it can pass on either
        side of the last point; a fixed corner put the label on a line on two
        of the three charts. Each candidate corner is scored by how much of
        any drawn line falls inside the label's box, at a phone and a desktop
        plot width, and the clearest wins (ties go to the first listed). If
        every corner touches a line at one of the two widths the point is
        drawn without a label: its value is the stat tile above the chart and
        the hover, and a label run through by a line is worse than none.
        """
        polys = [[(month_index(o["period"]), o["value"]) for o in series] for _, _, series in lines]
        if baseline:
            polys.append([(month_index(b["period"]), b["value"]) for b in baseline])
        ta, tb = t0 - 0.04 * (t1 - t0), t1 + 0.04 * (t1 - t0)
        last_t, last_v = month_index(obs[-1]["period"]), obs[-1]["value"]
        box_w, box_h, plot_h = 36, 14, 252
        best = None
        for position in ("middle right", "top right", "bottom right", "top center",
                         "bottom center", "top left", "bottom left"):
            vert, horiz = position.split(" ")
            hits = 0
            for plot_px in (270, 900):
                def px(t: float) -> float:
                    return plot_px * (t - ta) / (tb - ta)

                def py(v: float) -> float:
                    return plot_h * (1 - (v - lo) / (hi - lo))

                cx, cy = px(last_t), py(last_v)
                x0 = cx + 8 if horiz == "right" else cx - 8 - box_w if horiz == "left" else cx - box_w / 2
                y0 = cy - 7 - box_h if vert == "top" else cy + 7 if vert == "bottom" else cy - box_h / 2
                for poly in polys:
                    for (a_t, a_v), (b_t, b_v) in zip(poly, poly[1:]):
                        ax, ay, bx, by = px(a_t), py(a_v), px(b_t), py(b_v)
                        steps = max(2, int(abs(bx - ax) + abs(by - ay)) // 2)
                        for k in range(steps + 1):
                            qx, qy = ax + (bx - ax) * k / steps, ay + (by - ay) * k / steps
                            if x0 - 3 <= qx <= x0 + box_w + 3 and y0 - 3 <= qy <= y0 + box_h + 3:
                                hits += 1
            if best is None or hits < best[0]:
                best = (hits, position)
        return best[1] if best[0] == 0 else None
    # Interactive version: the same lines, gaps kept as breaks, the LONGBASE
    # path dashed with its quarter dots.
    suffix = "%" if "%" in unit else ""
    traces = []
    for cls, label, obs in lines:
        pts: list = []
        for o in obs:
            if pts and pts[-1][0] and "Q" not in o["period"] and len(o["period"]) == 7 and \
                    month_index(o["period"]) - month_index(pts[-1][0]) > 1:
                pts.append((None, None))
            pts.append((o["period"], o["value"]))
        color = "var(--series-outturn)" if cls == "vc-out-line" else "var(--chart-2)"
        name_ = re.sub(r"<[^>]+>", "", html.unescape(label)).split(",")[0]
        dp = 2 if "rates" in chart_id else 1
        traces.append(chartkit.plot_line(pts, name_, color, width=2.25 if cls == "vc-out-line" else 1.75,
                                         unit=suffix, digits=dp))
        where = label_position(obs)
        last = chartkit.plot_last(obs[-1]["period"], obs[-1]["value"], color, unit=suffix, digits=dp,
                                  position=where or "middle right")
        if where is None:
            last["mode"] = "markers"
            del last["text"], last["textposition"], last["textfont"]
        traces.append(last)
    if baseline:
        base = chartkit.plot_line([(b["period"], b["value"]) for b in baseline], "LONGBASE baseline",
                                  "var(--series-official)", dash="dash", width=2, unit=suffix, digits=2)
        base["mode"] = "lines+markers"
        base["marker"]["size"] = 5
        traces.append(base)
    first_p = min((o["period"] for _, _, obs in lines for o in obs), key=month_index)
    last_p = max([o["period"] for _, _, obs in lines for o in obs]
                 + [b["period"] for b in (baseline or [])], key=month_index)
    spec = chartkit.plot_spec(traces, unit=suffix, height=300, zero=zero and lo < 0 < hi,
                              y_range=(lo, hi), x_span=(first_p, last_p))
    return chartkit.attach_plot(
        chartkit.figure(svg, legend=legend, unit=f"{name}, {unit}", source=source,
                        source_short=source_short or None, notes=notes, y_gutter=True), spec)


def missing_months(obs: list[dict]) -> list[str]:
    """Months absent from a stored monthly window, so a chart can say so."""
    out = []
    if not obs or len(obs[0]["period"]) != 7:
        return out  # quarterly or daily: no month to miss
    for a, b in zip(obs, obs[1:]):
        t = month_index(a["period"]) + 1
        while t < month_index(b["period"]):
            out.append(f"{int(t // 12)}-{int(t % 12) + 1:02d}")
            t += 1
    return out


def gap_note(obs: list[dict]) -> list[str]:
    gaps = missing_months(obs)
    if not gaps:
        return []
    return [f"{listed(gaps)} {'is' if len(gaps) == 1 else 'are'} missing from the "
            "stored series, so the line breaks there."]


FRED_PUBLISHER = {"GDPC1": "BEA", "CPIAUCSL": "BLS", "UNRATE": "BLS", "PAYEMS": "BLS"}


def us_baseline_chart(chart_id: str, name: str, unit: str, column: str,
                      series: dict, outturns: list[dict], derived: str = "") -> str:
    """One US topic chart: a FRED outturn line plus the LONGBASE path."""
    baseline = [{"period": r["quarter"], "value": r[column]} for r in longbase()]
    source = (f'FRED <a class="mono" href="{esc(series["url"])}">{esc(series["cdid"])}</a>, '
              f"snapshot {esc(series['vintage'])}{derived}; " + LONGBASE_SOURCE)
    return us_path_chart(
        chart_id, name, unit,
        [("vc-out-line", f"Outturn, FRED snapshot {esc(series['vintage'])}", outturns)],
        baseline=baseline, zero=False, source=source,
        source_short=f"{FRED_PUBLISHER.get(series['cdid'], 'FRED')} via FRED · FRB/US LONGBASE, {longbase_meta()['vintage']}",
        notes=gap_note(outturns) + ["Baseline quarters are drawn at their middle month."]
        if "Q" not in outturns[0]["period"] else gap_note(outturns))



def us_run_note() -> str:
    return f"""      <p>
        Over MCP the same two models are {tool("frbus_shock")} and
        {tool("hank_shock")}, their metadata and scope limits are
        {tool("frbus_summary")} and {tool("hank_summary")}, and
        {tool("get_model_status")} returns the limitations quoted above as
        structured data rather than prose. {tool("recommend_model")} returns an
        explicit warning rather than a guess when no model supports a request.
        <a href="/connect">Connect a client →</a>
      </p>"""


US_DATA_CLOSING = (
    "FRED gives no next-release date."
)


# ------------------------------------------------------------- US 01 growth

def us_growth_facts() -> dict:
    gdp = load("us_real_gdp")
    return {"gdp": gdp, "now": yoy(gdp, 4)[-1]}


def us_growth_hook() -> str:
    facts = us_growth_facts()
    now = latest(facts["gdp"])
    baseline = next_baseline(facts["now"]["period"])
    return (
        f"US real GDP is {facts['now']['value']:.1f}% up on the year in "
        f"{facts['now']['period']}, from a stored level of "
        f"{stored(now['value'])}. No model here forecasts it; the "
        f"{baseline['quarter']} figure is a baseline."
    )


def us_growth_note() -> str:
    gdp = load("us_real_gdp")
    now, year_ago, unmatched = latest_year_on_year(gdp)
    change = 100 * (now["value"] / year_ago["value"] - 1)
    return (
        "GDPC1 is a level, not a growth rate: FRED stores it as "
        f"{esc(gdp['units'])}. The UK growth topic can print a published "
        "year-on-year rate because the ONS publishes one; there is no "
        "equivalent series in this store for the US, so the rate above is "
        f"derived from the stored levels — {stored(now['value'])} in "
        f"{esc(now['period'])} against {stored(year_ago['value'])} in "
        f"{esc(year_ago['period'])} is {change:.1f}%."
        + no_year_earlier(gdp, unmatched)
    )


def icon_items(items: list[tuple[str, str]]) -> str:
    """One-line facts, each with an icon: the topic pages' model view."""
    rows = "\n".join(
        f'        <li><span class="ii-ic" aria-hidden="true">{site_nav.icon(icon, 16)}</span><span>{text}</span></li>'
        for icon, text in items
    )
    return f'      <ul class="icon-items">\n{rows}\n      </ul>'


def us_model_items(extra: list[tuple[str, str]] | None = None) -> str:
    """The shared US lines: no forecaster, and what each US model is."""
    no_us_forecaster()  # raises if a US forecaster enters the registry
    frbus = MODELS["frb-us"]["quality"]["predictive_validation"]["level"]
    hank = MODELS["us-hank"]["quality"]["predictive_validation"]["level"]
    return icon_items([
        ("x-circle", "<strong>No US forecaster in the suite.</strong>"),
        ("building", f'<a href="/frb-us">FRB/US</a>: shock responses under a declared policy rule · predictive validation {registry_terms([frbus])}'),
        ("users", f'<a href="/us-hank">US HANK</a>: shock responses around a steady state · predictive validation {registry_terms([hank])}'),
    ] + (extra or []))


def us_growth_model() -> str:
    facts = us_growth_facts()
    frbus = MODELS["frb-us"]
    return f"""    <div class="prose">
{us_model_items([("forecasts", f"Baseline: FRB/US LONGBASE (Fed staff, {longbase_meta()['vintage']}), with no bands.")])}
      <figure class="vchart-figure">
{chartkit.attach_table(us_baseline_chart("us-topic-gdp-path", "US real GDP", "% change on a year earlier", "gdp_yoy_pct", facts["gdp"], yoy(facts["gdp"], 4)[-8:], ", growth derived from the stored level"), longbase_layer("gdp_yoy_pct", facts["now"]["period"]))}
      </figure>
      <p class="verdict-chip">{site_nav.icon("alert", 14)}<strong>Not a forecast.</strong>
        LONGBASE is an illustrative Fed baseline. <a href="/frb-us/validation">Validation →</a>
      </p>
    </div>"""


def us_growth_run() -> str:
    return f"""    <div class="prose">
      <p>
        There is no forecast command to run. What is runnable is the model's
        own account of itself, the levers it exposes, and a shock: a 1
        percentage-point funds-rate surprise under the default inertial Taylor
        rule, read out over twenty quarters.
      </p>
{codeblock(
        command("pe-macro frbus-summary", "implementation, provenance and scope limits"),
        command("pe-macro frbus-variables", "the shockable FRB/US levers and their units"),
        command("pe-macro frbus-shock --var rffintay_aerr --shock 1.0 --horizon 20", "output response to a 1pp policy surprise"),
        command("pe-macro hank-shock --kind monetary --size -0.0025 --persistence 0.61", "HANK: an easing shock to the Taylor-rule intercept (quarterly policy rate about 13bp lower on impact)"),
    )}
{us_run_note()}
    </div>"""


# ---------------------------------------------------------- US 02 inflation

def us_inflation_facts() -> dict:
    cpi = load("us_cpi")
    return {"cpi": cpi, "now": yoy(cpi, 12)[-1]}


def us_inflation_hook() -> str:
    facts = us_inflation_facts()
    # The index the rate is derived from: the rate's own month, which is not
    # the newest stored month when that one has no year-earlier counterpart.
    now, _, _ = latest_year_on_year(facts["cpi"])
    return (
        f"US CPI is {facts['now']['value']:.1f}% up on the year in "
        f"{facts['now']['period']}, from a stored index of "
        f"{stored(now['value'])}. No model here forecasts it."
    )


def us_inflation_note() -> str:
    cpi = load("us_cpi")
    now, year_ago, unmatched = latest_year_on_year(cpi)
    change = 100 * (now["value"] / year_ago["value"] - 1)
    newest = latest(cpi)
    months = len(cpi["observations"])
    span = 12 * (int(newest["period"][:4]) - int(cpi["first_period"][:4])) + (
        int(newest["period"][5:]) - int(cpi["first_period"][5:])
    ) + 1
    missing = span - months
    hole = (
        f" {'One' if missing == 1 else missing} month"
        f"{'s are' if missing != 1 else ' is'} missing from "
        f"the stored index between {esc(cpi['first_period'])} and "
        f"{esc(newest['period'])}, which is why the comparison above is matched "
        "on the period it names rather than counted back twelve rows."
        if missing > 0
        else ""
    )
    return (
        f"CPIAUCSL is an index ({esc(cpi['units'])}), not a rate. The UK "
        "inflation topic shows two published rates because the ONS publishes "
        "them as rates; the figure above is derived from the stored index "
        f"instead — {stored(now['value'])} in {esc(now['period'])} against "
        f"{stored(year_ago['value'])} in {esc(year_ago['period'])} is "
        f"{change:.1f}%.{hole}{no_year_earlier(cpi, unmatched)}"
    )


def us_inflation_model() -> str:
    facts = us_inflation_facts()
    hank = MODELS["us-hank"]
    no_us_forecaster()  # raises if a US forecaster enters the registry
    return f"""    <div class="prose">
      <p class="model-chips"><span class="mchip mchip-none">{site_nav.icon("x-circle", 14)}No forecast</span><a class="mchip" href="/frb-us">{site_nav.icon("building", 14)}FRB/US baseline</a><span class="mchip-t">the CPI path FRB/US shocks deviate from; not a forecast</span></p>
      <figure class="vchart-figure">
{chartkit.attach_table(us_baseline_chart("us-topic-cpi-path", "US CPI inflation", "% change on a year earlier", "cpi_yoy_pct", facts["cpi"], yoy(facts["cpi"], 12)[-24:], ", inflation derived from the stored index"), longbase_layer("cpi_yoy_pct", facts["now"]["period"]))}
      </figure>
      <details class="about tg-layers"><summary>Why there is no US price path</summary>
      <p>Only <a href="/svar">BoE SVAR</a> forecasts, and it is UK-only. Both US models report a price response, and neither reports a price <em>path</em>:</p>
{us_model_limits([
        f'US HANK outputs {registry_terms(hank["outputs"])} as '
        f'{esc(hank["horizon"])} around a calibrated steady state, with '
        f'uncertainty {esc(hank["uncertainty"])}.',
        "Neither model is scored against an inflation outturn anywhere on this "
        "site, because neither produces one to score.",
    ])}
      </details>
      <details class="about tg-info"><summary>No core CPI</summary>
      <p>There is no US core series in the store, so this page shows headline CPI only. Adding one means adding CPILFESL to the FRED table in <span class="mono">data/fetch.py</span> and letting vintages accumulate.</p>
      </details>
    </div>"""


def us_inflation_run() -> str:
    return f"""    <div class="prose">
      <p>
        The price response to a policy surprise, in both models. The FRB/US
        run is a reviewed add-factor shock in model units; the HANK run is a
        first-order impulse response around the paper's calibration.
      </p>
{codeblock(
        command("pe-macro frbus-shock --var rffintay_aerr --shock 1.0 --horizon 20", "price response to a 1pp policy surprise"),
        command("pe-macro hank-summary", "shock catalogue, units and scope limits"),
        command("pe-macro hank-shock --kind monetary --size -0.0025 --persistence 0.61", "HANK: an easing shock to the Taylor-rule intercept (quarterly policy rate about 13bp lower on impact)"),
    )}
{us_run_note()}
    </div>"""


# --------------------------------------------------------------- US 03 jobs

def us_jobs_hook() -> str:
    unemployment = load("us_unemployment_rate")
    payrolls = load("us_payroll_employment")
    now = latest(unemployment)
    return (
        f"Unemployment is {stored(now['value'])}% in {now['period']} and "
        f"payrolls {display(payrolls, latest(payrolls)['value'])} in "
        f"{latest(payrolls)['period']}; there is no US vacancies series in the "
        "store, and no model here forecasts either number."
    )


def registry_output(model_id: str, needle: str) -> str:
    """One named output, found by what it is rather than by list position."""
    for output in MODELS[model_id]["outputs"]:
        if needle in output.lower():
            return output
    raise RuntimeError(
        f"{model_id} no longer lists an output matching {needle!r}; a US topic "
        "page names it, so update the page rather than the claim"
    )


def us_jobs_model() -> str:
    unemployment = load("us_unemployment_rate")
    return f"""    <div class="prose">
{us_model_items([
        ("list", "FRB/US gives unemployment only as a deviation from its baseline."),
        ("x-circle", "US HANK has no labor-market output; neither model covers payrolls."),
        ("forecasts", "Baseline: the LONGBASE unemployment path, with no bands."),
    ])}
      <figure class="vchart-figure">
{chartkit.attach_table(us_baseline_chart("us-topic-unemployment-path", "US unemployment rate", "%", "unemployment_pct", unemployment, unemployment["observations"][-24:]), longbase_layer("unemployment_pct", latest(unemployment)["period"]))}
      </figure>
      <p class="link-row">{site_nav.icon("database", 16)}<span>No US vacancies or earnings series in the store.</span></p>
    </div>"""


def us_jobs_run() -> str:
    return f"""    <div class="prose">
      <p>
        <span class="mono">lur</span> is the FRB/US unemployment rate, so the
        runnable question on this topic is what a policy or spending surprise
        does to it — and, through the incidence bridge, whose earnings move
        when it does.
      </p>
{codeblock(
        command("pe-macro frbus-variables", "the shockable levers and their units"),
        command("pe-macro frbus-shock --var rffintay_aerr --shock 1.0 --horizon 20", "unemployment response to a 1pp policy surprise"),
        command("pe-macro frbus-shock-incidence --var rffintay_aerr --shock 1.0 --year 2027", "the same shock carried into household earnings, by decile"),
    )}
      <p>
        Over MCP: {tool("frbus_shock")} for the macro response and
        {tool("frbus_shock_incidence")} for the household overlay, which
        applies the wage-bill change uniformly and reports that it did.
        {tool("hank_shock_incidence")} is the same bridge for the HANK model.
        <a href="/connect">Connect a client →</a>
      </p>
    </div>"""


# -------------------------------------------------------------- US 04 rates

def us_rates_hook() -> str:
    funds = load("us_federal_funds_rate")
    ten = load("us_treasury_10y")
    return (
        f"The effective federal funds rate is {stored(latest(funds)['value'])}% "
        f"in {latest(funds)['period']} and the 10-year Treasury "
        f"{stored(latest(ten)['value'])}% on {latest(ten)['period']} — and no "
        "model on this site forecasts either."
    )


def us_rates_chart() -> str:
    """Two years of both rates, outturn only: no committed model path exists."""
    funds = load("us_federal_funds_rate")
    ten = load("us_treasury_10y")
    monthly = funds["observations"][-24:]
    daily = [o for o in ten["observations"] if o["period"] >= monthly[0]["period"]]
    source = (f'FRED <a class="mono" href="{esc(funds["url"])}">{esc(funds["cdid"])}</a>, '
              f'snapshot {esc(funds["vintage"])}; FRED <a class="mono" href="{esc(ten["url"])}">'
              f'{esc(ten["cdid"])}</a>, snapshot {esc(ten["vintage"])}')
    return us_path_chart(
        "us-topic-rates", "US policy rate and 10-year Treasury yield", "%",
        [("vc-out-line", f"Effective federal funds rate, monthly, snapshot {esc(funds['vintage'])}", monthly),
         ("vc-s3", f"10-year Treasury yield, daily, snapshot {esc(ten['vintage'])}", daily)],
        zero=False, source=source, notes=gap_note(monthly),
        source_short="Federal Reserve via FRED")


def us_rates_model() -> str:
    microsim = MODELS["pe-microsim"]
    return f"""    <div class="prose">
{icon_items([
        ("x-circle", "<strong>No model forecasts the funds rate or Treasury yields.</strong>"),
        ("building", '<a href="/frb-us">FRB/US</a>: the funds rate only as a policy-rule response to a shock.'),
        ("users", '<a href="/us-hank">US HANK</a>: model-consistent policy and real rates in a shock response, not a market yield.'),
        ("calculator", f'<a href="/pe">Microsimulation</a>: cannot answer {esc(microsim["cannot_answer"][2])}.'),
        ("table", "No model of the Treasury curve at any maturity."),
    ])}
      <figure class="vchart-figure">
{us_rates_chart()}
      </figure>
      <p class="link-row">{site_nav.icon("models", 16)}<a href="/models">Outturns only. See what the models cover</a></p>
    </div>"""


def us_rates_run() -> str:
    funds = load("us_federal_funds_rate")
    dirs = source_dirs()
    path = (
        f"vintages/{dirs['us_federal_funds_rate']}/us_federal_funds_rate/"
        f"{funds['vintage']}.json"
    )
    return f"""    <div class="prose">
      <p>
        With no model to run, what is runnable is the data itself and the claim
        above. The vintage store is static files over HTTPS — no key, no
        account, stdlib only:
      </p>
{codeblock(
        esc("import json, urllib.request"),
        "",
        esc(f'BASE = "{SITE}/data"'),
        esc(f'with urllib.request.urlopen(f"{{BASE}}/{path}") as response:'),
        esc("    fed_funds = json.load(response)"),
        esc('print(fed_funds["vintage"], fed_funds["observations"][-1])')
        + f'   <span class="cm"># {esc(funds["vintage"])} '
        + f'{esc(repr(latest(funds)))}</span>',
    )}
      <p>And the refusal is checkable rather than asserted:</p>
{codeblock(
        command("pe-macro model-status", "every model, its country, status and access"),
        command("pe-macro model-status frb-us --json", "outputs, question types and cannot_answer, verbatim"),
        command("pe-macro model-status us-hank --json", "the same for the HANK member"),
    )}
      <p>
        Over MCP the same registry is {tool("list_model_capabilities")} and
        {tool("get_model_status")}; {tool("recommend_model")} returns an
        explicit warning rather than a guess when no model supports a request.
        <a href="/connect">Connect a client →</a>
      </p>
    </div>"""


# ------------------------------------------------------------- US 05 reform

def registry_cannot(model_id: str, needle: str) -> str:
    """One cannot-answer entry, found by what it says rather than its index."""
    for item in MODELS[model_id]["cannot_answer"]:
        if needle in item.lower():
            return item
    raise RuntimeError(
        f"{model_id} no longer records a cannot_answer entry matching "
        f"{needle!r}, but the US reform page quotes it"
    )


def us_reform_hook() -> str:
    microsim = MODELS["pe-microsim"]
    return (
        "No series stands behind this one: pe-microsim scores a US reform over "
        f"a {microsim['horizon']}, and neither US macro model accepts a "
        "PolicyEngine reform at all."
    )


def us_reform_stands() -> str:
    microsim, frbus, hank = MODELS["pe-microsim"], MODELS["frb-us"], MODELS["us-hank"]
    return route_grid([
        route_card("calculator", "Static costing", '<a href="/pe">PolicyEngine microsimulation</a>',
                   f"Applies the reform to US household microdata: {', '.join(term_label(o) for o in microsim['outputs'])}.", "Exact for implemented rules",
                   [("Single year", microsim["horizon"]), ("Seconds to minutes", microsim["runtime"]),
                    ("Hosted", ", ".join(microsim["access"]))]),
        route_card("x-circle", "Macro feedback", "None for the US",
                   "FRB/US and US HANK take shocks, not PolicyEngine reforms.", "Not available",
                   [("No mapping", f"FRB/US cannot answer: {registry_cannot('frb-us', 'policyengine')}"),
                    ("No tax levers", f"US HANK cannot answer: {registry_cannot('us-hank', 'detailed tax')}"),
                    ("UK only", "The UK bridges (OBR emulator, OG-UK) are UK-only")]),
        route_card("users", "Shock incidence", '<a href="/frb-us">FRB/US</a> · <a href="/us-hank">US HANK</a>',
                   "Pushes a macro shock's earnings effects through households.", "Experimental",
                   [("Quarterly", frbus["horizon"]), ("Seconds to minutes", frbus["runtime"]),
                    ("Hosted", ", ".join(hank["access"]))]),
    ])


def us_reform_model() -> str:
    microsim = MODELS["pe-microsim"]
    return f"""    <div class="prose">
      <h3 class="tp-sub">What each can&rsquo;t do</h3>
{icon_items([
        ("calculator", f"Microsimulation: no {esc(', '.join(microsim['cannot_answer'][:3]))}; a static costing."),
        ("building", "FRB/US: no PolicyEngine reforms; shocks under a declared policy rule only."),
        ("users", "US HANK: no detailed tax reforms; monetary, fiscal-spending and productivity shocks only."),
    ])}
      <p class="verdict-chip">{site_nav.icon("alert", 14)}<strong>Side by side, never averaged.</strong>
        A shock&rsquo;s incidence is not a reform score. <a href="/models#score">How a score is built →</a></p>
    </div>"""


def us_reform_run() -> str:
    reform = '{"gov.irs.credits.ctc.amount.adult_dependent":1000}'
    return f"""    <div class="prose">
      <p>
        One reform vocabulary, and for the US one scoring route. A $1,000
        adult-dependent credit, scored statically on the population, then the
        macro-to-household bridge that does exist:
      </p>
{codeblock(
        command("pe-macro parameters", "curated reform parameter paths, live-resolved, both countries"),
        command(f"pe-macro score --country us --reform '{reform}' --model microsim", "static population costing"),
        command(f"pe-macro population-impact --country us --reform '{reform}' --year 2027", "revenue and distribution for one policy year"),
        command("pe-macro frbus-shock-incidence --var rffintay_aerr --shock 1.0 --year 2027", "a macro shock's earnings incidence — not a reform"),
    )}
      <p>
        Over MCP: {tool("list_reform_parameters")}, {tool("score_reform")},
        {tool("population_reform_impact")} for the population costing and
        {tool("household_reform_impact")} for a single household.
        {tool("recommend_model")} routes a question to a model, or refuses —
        and for a US reform needing macro feedback it refuses, which is the
        correct answer.
        <a href="/connect">Connect a client →</a>
      </p>
    </div>"""


def us_reform_data() -> str:
    microsim = MODELS["pe-microsim"]
    return f"""    <div class="prose">
      <p>Microdata and parameters come from the PolicyEngine US package, recorded per run.</p>
      <details class="about tg-info"><summary>Why there is no vintage table</summary>
      <p>No stored series feeds a reform score. The registry describes the package vintage as &ldquo;{esc(microsim["data_vintage"])}&rdquo;; every run records its own, so two scores months apart can differ without either being wrong.</p>
      </details>
      <p class="link-row">{site_nav.icon("database", 16)}<a href="/economy#data">Data store: every dated snapshot</a></p>
    </div>"""


# ------------------------------------------------------------ the UK's six

UK_TOPICS = [
    {
        "slug": "growth",
        "title": "Growth",
        "eyebrow": "UK topic · output and investment",
        "heading": "Is the economy growing, and what does the model expect next?",
        "series": ("uk_gdp_cvm", "uk_monthly_gva", "uk_business_investment"),
        "hook": growth_hook,
        "stands_note": growth_note,
        "model": growth_model,
        "run": growth_run,
        "data_note": (
            "Quarterly national accounts are revised for years after first "
            "publication, which is why the snapshot date matters as much as the "
            "observation period."
        ),
    },
    {
        "slug": "inflation",
        "title": "Inflation",
        "eyebrow": "UK topic · prices",
        "heading": "Where are prices now, and where does the model put them?",
        "series": ("uk_cpi_yoy", "uk_core_cpi_yoy"),
        "hook": inflation_hook,
        "stands_note": (
            ""
        ),
        "model": inflation_model,
        "run": inflation_run,
        "data_note": (
            "Headline CPI is stored quarterly and core CPI monthly, so the two "
            "observation periods above do not line up."
        ),
    },
    {
        "slug": "jobs",
        "title": "Jobs",
        "eyebrow": "UK topic · labour market",
        "heading": "What is happening to work, pay, and hiring?",
        "series": ("uk_unemployment_rate", "uk_vacancies",
                   "uk_average_weekly_earnings"),
        "hook": jobs_hook,
        "stands_note": (
            "Vacancies are a seasonally adjusted three-month average in "
            "thousands and earnings are £ per week in cash terms — neither is "
            "deflated here, and neither is annualised."
        ),
        "model": jobs_model,
        "run": jobs_run,
        "data_note": (
            "The labour market series are survey based and revised; the "
            "unemployment rate is the only one of the three that the satellite "
            "forecast touches."
        ),
    },
    {
        "slug": "rates",
        "title": "Rates and gilts",
        "eyebrow": "UK topic · policy rate and the gilt curve",
        "heading": "What do rates say, and what can these models say about them?",
        "series_phrase": "official Bank Rate and the 5-, 10- and 20-year nominal par gilt yields",
        "series": ("uk_bank_rate", "uk_gilt_5y", "uk_gilt_10y", "uk_gilt_20y"),
        "hook": rates_hook,
        "stands_note": (
            "Bank of England daily observations, to the precision the Bank "
            "publishes them. Nothing is rounded on the way in or out, so the "
            "yields carry four decimal places."
        ),
        "model": rates_model,
        "run": rates_run,
        "data_note": (
            "The Bank publishes no next-release date for these series."
        ),
    },
    {
        "slug": "public-finances",
        "title": "Public finances",
        "eyebrow": "UK topic · borrowing and debt",
        "heading": "How much is being borrowed, and what can a model add?",
        "series": ("uk_public_sector_net_borrowing",
                   "uk_public_sector_net_debt_gdp"),
        "hook": public_finances_hook,
        "stands_note": public_finances_note,
        "model": public_finances_model,
        "run": public_finances_run,
        "data_note": (
            "Public-sector finance series are revised heavily and often; the "
            "snapshot column is the difference between a reproducible number "
            "and a moving one."
        ),
    },
    {
        "slug": "reform",
        "title": "Tax and benefit reform",
        # the sub-tab label: the full title cut the strip at 1440 px (#220 item 6)
        "tab": "Tax and benefits",
        "eyebrow": "UK topic · scoring a policy change",
        "heading": "What would a reform do, and how far can the models follow it?",
        "series": (),
        "hook": reform_hook,
        "stands": reform_stands,
        "stands_sub": "Three routes to a score, each with its status.",
        "model_sub": "What each route leaves out.",
        "model": reform_model,
        "run": reform_run,
        "data": reform_data,
    },
]


# ------------------------------------------------------------ the US's five
#
# Five, not six. The UK's public-finances topic has no US counterpart and this
# is a deliberate omission rather than an oversight: `data/vintages/` holds no
# US fiscal series at all — no federal balance, no debt-to-GDP — so layer 01
# of that page would have no number, no period and no vintage in it, and layer
# 02 no model either (obr-macro is UK-only, and neither US model outputs a
# fiscal balance). Every other page here can fill at least one layer from a
# dated artifact. A sixth tab leading to four empty layers would be a worse
# answer than an absent tab and a stated reason, so the reason is stated: on
# /economy/us, in the topic directory, where a reader comparing the two
# countries meets it.

US_TOPICS = [
    {
        "slug": "growth",
        "title": "Growth",
        "eyebrow": "US topic · output",
        "heading": "Is the US economy growing, and what can these models say?",
        "series": ("us_real_gdp",),
        "cards": (("us_real_gdp", "yoy"), ("us_real_gdp", None)),
        "hook": us_growth_hook,
        "stands_note": us_growth_note,
        "model": us_growth_model,
        "run": us_growth_run,
        "data_note": (
            "BEA revises the national accounts three times in the quarter "
            "after a first estimate and again at annual and comprehensive "
            "revisions, so the snapshot date matters as much as the "
            "observation quarter. " + US_DATA_CLOSING
        ),
    },
    {
        "slug": "inflation",
        "title": "Inflation",
        "eyebrow": "US topic · prices",
        "heading": "Where are US prices now?",
        "series": ("us_cpi",),
        "cards": (("us_cpi", "yoy"), ("us_cpi", None)),
        "hook": us_inflation_hook,
        "stands_note": us_inflation_note,
        "model": us_inflation_model,
        "run": us_inflation_run,
        "data_note": (
            "One series, where the UK inflation topic has two: no US core CPI "
            "is tracked in this store. " + US_DATA_CLOSING
        ),
    },
    {
        "slug": "jobs",
        "title": "Jobs",
        "eyebrow": "US topic · labor market",
        "heading": "What is happening to US work and hiring?",
        "series": ("us_unemployment_rate", "us_payroll_employment"),
        "cards": (
            ("us_unemployment_rate", None),
            ("us_payroll_employment", None),
            ("us_payroll_employment", "yoy"),
        ),
        "hook": us_jobs_hook,
        "stands_note": (
            "The unemployment rate is published as a rate and is shown as "
            "stored. Payroll employment is a level in thousands of persons: "
            "the headline reads it in millions and the year-on-year card is "
            "derived from the stored levels, neither of which is a "
            "transformation the publisher applied."
        ),
        "model": us_jobs_model,
        "run": us_jobs_run,
        "data_note": (
            "PAYEMS is revised twice after first publication and again at the "
            "annual benchmark, and UNRATE comes from a household survey with "
            "its own sampling error; the snapshot column is the difference "
            "between a reproducible number and a moving one. " + US_DATA_CLOSING
        ),
    },
    {
        "slug": "rates",
        "title": "Rates and Treasuries",
        "eyebrow": "US topic · policy rate and the Treasury curve",
        "heading": "What do US rates say, and what can these models say about them?",
        "series": ("us_federal_funds_rate", "us_treasury_10y"),
        "hook": us_rates_hook,
        "stands_note": (
            "Federal Reserve observations as FRED distributes them: FEDFUNDS "
            "is a monthly average of the effective rate and DGS10 a "
            "business-day constant-maturity quote. Nothing is rounded on the "
            "way in or out."
        ),
        "model": us_rates_model,
        "run": us_rates_run,
        "data_note": (
            "One monthly series and one daily series, so the two observation "
            "dates above never line up. " + US_DATA_CLOSING
        ),
    },
    {
        "slug": "reform",
        "title": "Tax and benefit reform",
        # the sub-tab label: the full title cut the strip at 1440 px (#220 item 6)
        "tab": "Tax and benefits",
        "eyebrow": "US topic · scoring a policy change",
        "heading": "What would a US reform do, and how far can the models follow it?",
        "series": (),
        "hook": us_reform_hook,
        "stands": us_reform_stands,
        "stands_sub": "The routes to a US score, each with its status.",
        "model_sub": "What each route leaves out.",
        "model": us_reform_model,
        "run": us_reform_run,
        "data": us_reform_data,
    },
]

for _topic in UK_TOPICS:
    _topic["country"] = "uk"
for _topic in US_TOPICS:
    _topic["country"] = "us"

TOPICS = UK_TOPICS + US_TOPICS
TOPIC_BY_SLUG = {(topic["country"], topic["slug"]): topic for topic in TOPICS}


def topics_for(country: str) -> list[dict]:
    return [topic for topic in TOPICS if topic["country"] == country]


def hook(country: str, slug: str) -> str:
    return TOPIC_BY_SLUG[(country, slug)]["hook"]()


# --------------------------------------------------------------- page render

def scope_target(country: str, current: str | None) -> str:
    """Where the UK/US switch goes: the same kind of page, other country.

    The switch used to land on the country hub from everywhere, so a reader
    comparing the two inflation pages went topic -> hub -> topic. Here it is
    the counterpart of the page they are on, and it falls back to that
    country's data hub only when the counterpart does not exist — which is
    exactly the two UK-only cases, public finances and (on the US side) a
    scored record.
    """
    entry = COUNTRIES[country]
    if current is None:
        return entry["hub"]
    if current == "data":
        return entry["data"]
    topic = TOPIC_BY_SLUG.get((country, current))
    return topic_url(topic) if topic else entry["data"]


def subnav(country: str, current: str | None) -> str:
    """The one control shared by all fifteen pages of the Forecasts section.

    Same markup, same vocabulary, same order in both countries, so moving
    between a hub and a topic reads as one section rather than a page swap.
    Two groups: the scope switch (UK / US) and the page strip for the scope
    the reader is in.

    ``current`` is ``None`` on the section hub (/forecasts), ``"data"`` on the
    country data hub (/economy), or a topic slug. Track record and Data exist as
    tabs because the strip is a tab set and a tab set with nothing selected
    tells the reader they are nowhere; they are also the way back.

    The strip names pages, not in-page anchors. /forecasts used to carry its
    own anchor bar here and /economy a page bar, which is how one section
    ended up with two different controls in the same slot. The bands on
    /forecasts keep every id they had — /data and /notes still redirect onto
    them — they are simply no longer the section's navigation.

    The page the reader is on is the only element carrying
    ``aria-current="page"``. On a topic page the country scope link is an
    ancestor, not the current URL, so it takes ``aria-current="true"``.
    """
    entry = COUNTRIES[country]
    # r14 (Vahid: grouped UK/US pairs were "confusing how to choose"): two
    # independent controls. Left, section tabs: Forecasts · Data · Topics ▾.
    # Right, one UK | US toggle that switches the country for the page open
    # (scope_target picks the counterpart); a topic with no US page shows US
    # disabled rather than jumping somewhere else.
    TOPIC_ICONS = {"growth": "forecasts", "inflation": "activity", "jobs": "users",
                   "rates": "landmark", "public-finances": "scale", "reform": "calculator"}
    fc_attr = ' aria-current="page"' if current is None else ""
    data_attr = ' aria-current="page"' if current == "data" else ""
    topic_links, current_title = [], None
    for topic in topics_for(country):
        title = esc(topic.get("tab", topic["title"]))
        attr = ' aria-current="page"' if topic["slug"] == current else ""
        if attr:
            current_title = title
        topic_links.append(
            f'          <a class="model-tabs-link"{attr} href="{topic_url(topic)}">'
            f'{site_nav.icon(TOPIC_ICONS.get(topic["slug"], "book-open"), 16)}{title}</a>')
    btn_attr = ' aria-current="true"' if current_title else ""
    btn_label = current_title or "Topics"
    toggle = []
    for code, other in COUNTRIES.items():
        is_topic = current not in (None, "data")
        has_page = (not is_topic) or (code, current) in TOPIC_BY_SLUG
        if code == country:
            toggle.append(f'      <span class="cc-tog is-on" aria-current="page">{site_nav.flag(code)}{other["label"]}</span>')
        elif has_page:
            toggle.append(f'      <a class="cc-tog" href="{scope_target(code, current)}">{site_nav.flag(code)}{other["label"]}</a>')
        else:
            toggle.append(f'      <span class="cc-tog is-off" role="link" aria-disabled="true" tabindex="0" data-tip="No {other["label"]} page for this topic yet">{site_nav.flag(code)}{other["label"]}</span>')
    return f"""  <nav class="economy-subnav sn3" aria-label="Forecasts and data">
    <div class="economy-subnav-row">
      <div class="sn-tabs">
        <a class="model-tabs-link"{fc_attr} href="{entry["hub"]}">{site_nav.icon("forecasts", 16)}Forecasts</a>
        <a class="model-tabs-link"{data_attr} href="{entry["data"]}">{site_nav.icon("database", 16)}Data</a>
        <div class="sn-menu" data-sn-menu>
          <button type="button" class="model-tabs-link sn-menu-btn" aria-expanded="false"{btn_attr}>{site_nav.icon("book-open", 16)}<span class="sn-lbl">{btn_label}</span><span class="sn-chev" aria-hidden="true"></span></button>
          <div class="sn-pop" role="group" aria-label="Topics">
{chr(10).join(topic_links)}
          </div>
        </div>
      </div>
      <div class="sn-country seg" role="group" aria-label="Country">
{chr(10).join(toggle)}
      </div>
    </div>
  </nav>"""


def _self_url(country: str, current: str | None) -> str:
    """The URL of the page ``subnav`` is being rendered into."""
    entry = COUNTRIES[country]
    if current is None:
        return entry["hub"]
    if current == "data":
        return entry["data"]
    return topic_url(TOPIC_BY_SLUG[(country, current)])


def topic_lede(topic: dict) -> str:
    """One sentence on what the page holds, with no reading in it.

    The readings live once, in the stat row below (DESIGN.md §7.0); the hook
    that used to be the lede restated them and stays as the meta description.
    """
    names = [esc(sentence_case_inline(label(load(name)))) for name in topic["series"]]
    if not names:
        return "What the models can score here, and how to run it yourself."
    # A topic may name its series in one phrase where the stored labels,
    # listed one by one, read as a garbled template (the gilt-yield labels).
    phrase = topic.get("series_phrase") or listed(names)
    them = "them" if len(names) > 1 else "it"
    return (f"The latest {phrase} as stored, what the "
            f"models make of {them}, and how to run it yourself.")


def sentence_case_inline(text: str) -> str:
    """A label as it reads mid-sentence: lower the first letter of an
    ordinary word, keep acronyms and proper nouns ("UK", "CPI", "Bank Rate")."""
    if len(text) > 1 and text[0].isupper() and text[1].islower():
        return text[0].lower() + text[1:]
    return text




SHORT_LEDES = {
    ("uk", "growth"): "UK output now, and the model's near-term path.",
    ("uk", "inflation"): "UK CPI and core CPI now, and the model's path.",
    ("uk", "jobs"): "UK unemployment, pay and vacancies, as last published.",
    ("uk", "rates"): "Bank Rate and gilt yields, as last published.",
    ("uk", "public-finances"): "UK borrowing as published, and what the models add.",
    ("uk", "reform"): "Score a UK tax or benefit reform: static cost first, then macro feedback.",
    ("us", "growth"): "US output now, and what the US models can say.",
    ("us", "inflation"): "US CPI as published, with no US forecast beside it.",
    ("us", "jobs"): "US unemployment and payrolls, as last published.",
    ("us", "rates"): "The fed funds rate and Treasury yields, as last published.",
    ("us", "reform"): "Score a US tax or benefit reform: a static cost, with no US macro feedback.",
}


def page(topic: dict) -> str:
    slug = topic["slug"]
    url = topic_url(topic)
    lede = topic["hook"]()
    note = topic.get("stands_note")
    cards = topic.get("cards") or tuple((name, None) for name in topic["series"])
    stands_body = (
        topic["stands"]()
        if "stands" in topic
        else stands(cards, note() if callable(note) else note, topic["series"])
    )
    data_body = (
        topic["data"]()
        if "data" in topic
        else data_layer(topic["series"], topic["data_note"])
    )
    moved = re.search(r'\s*<p class="economy-method">Change: (.*?)\.</p>', stands_body, re.S)
    stands_main = stands_body.replace(moved.group(0), "") if moved else stands_body
    xp_moved = ""
    if moved:
        rows = "".join(
            f"<li>{part.strip()}</li>" for part in moved.group(1).split(";") if part.strip()
        )
        xp_moved = site_nav.expander(
            "activity", "How it moved", "Change since the previous reading.",
            f'<ul class="xp-list">{rows}</ul>',
        )
    short = SHORT_LEDES.get((topic["country"], slug))
    # The same words as the <h1>: "UK growth", "US growth". The bare topic
    # title gave four UK/US pairs one <title> each, so two browser tabs or two
    # search results could not be told apart.
    page_title = f'{topic["country"].upper()} {topic["title"][0].lower() + topic["title"][1:]}'
    head = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{esc(page_title)} — PolicyEngine Macro</title>
<meta name="description" content="{esc(lede)}" />
<link rel="canonical" href="{SITE}{url}" />
<meta property="og:type" content="website" />
<meta property="og:url" content="{SITE}{url}" />
<meta property="og:site_name" content="PolicyEngine Macro" />
<meta property="og:title" content="PolicyEngine Macro — {esc(page_title)}" />
<meta property="og:description" content="{esc(lede)}" />
<meta property="og:image" content="{SITE}/assets/og-image.png" />
<meta property="og:image:alt" content="PolicyEngine Macro — open economic models for the UK and US" />
<meta name="twitter:card" content="summary_large_image" />
<link rel="icon" type="image/svg+xml" href="/assets/policyengine-mark.svg" />
<meta name="theme-color" content="#FFFFFF" />
{site_nav.FONT_PRELOAD}
<link rel="stylesheet" href="/vendor/fonts/fonts.css" />
<link rel="stylesheet" href="/vendor/ui-kit-tokens.css" />
<link rel="stylesheet" href="{site_nav.STYLE_HREF}" />
<link rel="stylesheet" href="/economy/topic-page.css?v=23" />
{site_nav.THEME_LINK}
</head>
<body class="doc economy-page">
<a class="skip-link" href="#top">Skip to main content</a>

"""
    body = f"""<main id="top">
  <section class="hero model-hero">
    <div class="hero-inner">
      <h1 class="page-title tp-h1">{topic_icon(slug, 24)}{esc(page_title)}</h1>
      <p class="lede">{esc(short) if short else esc(topic["heading"])}</p>
    </div>
  </section>

{subnav(topic["country"], slug)}
{STALE.block(topic["series"], PUBLIC_LABELS)}
{band("stands", "01", "where it stands", topic.get("stands_sub", "Latest readings from the stored snapshot."), stands_main)}

{band("model", "02", "what the models see", topic.get("model_sub", "The model view, with its limits beside it."), topic["model"](), alt=True)}

  <section class="band xp-stack" aria-label="More detail">
{xp_moved}
{site_nav.expander("terminal", "Run it yourself", "The commands and MCP tools behind this page.", topic["run"](), id_="run")}
{site_nav.expander("database", "Data and sources", "Series, coverage and the append-only snapshot files.", data_body, id_="data")}
  </section>

</main>

<footer class="foot foot-bar">
  <p class="footer-legal">© 2026 PolicyEngine</p>
  <nav class="footer-links" aria-label="PolicyEngine links">
{site_nav.FOOTER_LINKS}
  </nav>
</footer>
<script src="/reveal.js?v=9" defer></script>
{site_nav.SUBNAV_TAG}
</body>
</html>
"""
    path = COUNTRIES[topic["country"]]["dir"] / slug / "index.html"
    if "pe-plot-json" in body:   # plotly.js only on pages with an interactive chart
        cut = body.rindex("</body>")
        body = body[:cut] + chartkit.plot_scripts() + "\n" + body[cut:]
    return head + site_nav.header(path) + body


# --------------------------------------------------- economy page + sitemap

TOPIC_ICONS = {
    "growth": '<path d="m22 7-8.5 8.5-5-5L2 17"/><path d="M16 7h6v6"/>',
    "inflation": '<circle cx="8" cy="21" r="1"/><circle cx="19" cy="21" r="1"/><path d="M2.05 2.05h2l2.66 12.42a2 2 0 0 0 2 1.58h9.78a2 2 0 0 0 1.95-1.57l1.65-7.43H5.12"/>',
    "jobs": '<path d="M16 20V4a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v16"/><rect width="20" height="14" x="2" y="6" rx="2"/>',
    "rates": '<path d="M19 5 5 19"/><circle cx="6.5" cy="6.5" r="2.5"/><circle cx="17.5" cy="17.5" r="2.5"/>',
    "public-finances": '<path d="M19 7V4a1 1 0 0 0-1-1H5a2 2 0 0 0 0 4h15a1 1 0 0 1 1 1v4h-3a2 2 0 0 0 0 4h3a1 1 0 0 0 1-1v-2a1 1 0 0 0-1-1"/><path d="M3 5v14a2 2 0 0 0 2 2h15a1 1 0 0 0 1-1v-4"/>',
    "reform": '<path d="m16 16 3-8 3 8c-.87.65-1.92 1-3 1s-2.13-.35-3-1Z"/><path d="m2 16 3-8 3 8c-.87.65-1.92 1-3 1s-2.13-.35-3-1Z"/><path d="M7 21h10"/><path d="M12 3v18"/><path d="M3 7h2c2 0 5-1 7-2 2 1 5 2 7 2h2"/>',
}


def topic_icon(slug: str, size: int = 20) -> str:
    """The one icon for a topic, wherever it appears (bare, accent colour)."""
    return (f'<svg class="tp-icon" viewBox="0 0 24 24" width="{size}" height="{size}" fill="none" '
            'stroke="currentColor" stroke-width="1.75" stroke-linecap="round" '
            f'stroke-linejoin="round" aria-hidden="true">{TOPIC_ICONS.get(slug, TOPIC_ICONS["growth"])}</svg>')


def directory_block(country: str) -> str:
    """The hub's topic cards: icon, short name, the question as a subtitle.

    The readings are not restated here; they live on the topic page.
    """
    rows = []
    for topic in topics_for(country):
        rows.append(
            f'        <a class="tp-card" href="{topic_url(topic)}">{topic_icon(topic["slug"], 22)}'
            f'<span class="tp-card-t"><strong>{esc(topic.get("tab", topic["title"]))}</strong>'
            f'<small>{esc(topic["heading"])}</small></span>'
            '<svg class="tp-chev" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" '
            'stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m9 18 6-6-6-6"/></svg></a>'
        )
    return "\n".join(rows)


# Words that would identify a US fiscal series if one were ever added to the
# store. Checked rather than assumed, so the reason the US has five topics
# cannot outlive the fact behind it.
US_FISCAL_HINTS = ("borrow", "deficit", "surplus", "net debt", "fiscal")


def us_public_finance_gap() -> str:
    """The sixth UK topic, and why /economy/us does not have it."""
    index = manifest()
    found = sorted(
        name
        for name, entry in index.items()
        if name.startswith("us_")
        and any(hint in entry["title"].lower() for hint in US_FISCAL_HINTS)
    )
    if found:
        raise RuntimeError(
            f"{', '.join(found)} looks like a US fiscal series in the store, "
            "but /economy/us still tells readers there is none — give public "
            "finances a US topic page or narrow US_FISCAL_HINTS"
        )
    obr = MODELS["obr-macro"]
    return f"""      <p class="fc-note-row">{site_nav.icon("database", 16)}<span><strong>No public finances tab:</strong> no US fiscal series or model.</span></p>"""


def sitemap_block() -> str:
    return "\n".join(
        f"  <url><loc>{SITE}{topic_url(topic)}</loc>"
        "<priority>0.8</priority></url>"
        for topic in TOPICS
    )


# First prose use of a glossary term on each generated page links to its
# /glossary entry (headings, labels, links, code, svg and summaries are
# skipped). Terms and anchors come from the glossary pass on #204.
GLOSSARY_LINKS = {
    ("uk", "growth"): (("posterior", "prior-posterior"),),
    ("uk", "inflation"): (("posterior", "prior-posterior"),),
    ("uk", "jobs"): (("RMSE", "rmse"), ("Okun", "okun")),
    ("us", "growth"): (("IRFs", "irf"), ("inertial Taylor", "taylor-rule")),
    ("us", "inflation"): (("IRFs", "irf"),),
    ("us", "jobs"): (("IRFs", "irf"), ("Okun", "okun")),
    ("us", "rates"): (
        ("impulse responses", "irf"),
        ("model-consistent", "expectations"),
    ),
    # "impulse responses" on the US reform page sits in the HANK card next to
    # the runtime line #206 regenerates; add ("impulse responses", "irf") here
    # once #206 is in, so the two branches merge without a conflict.
    ("us", "reform"): (("endogenous", "exogenous"),),
    "us-platform": (("impulse responses", "irf"), ("endogenous", "exogenous")),
    "uk-routes": (("posterior", "prior-posterior"),),
}
_GLOSS_SKIP = {
    "a", "svg", "code", "pre", "script", "style", "h1", "h2", "h3", "h4",
    "h5", "h6", "title", "desc", "summary", "button", "label", "kbd",
}
_GLOSS_VOID = {"br", "img", "input", "meta", "link", "hr", "source", "wbr", "col"}
_GLOSS_CLASS = re.compile(r'class="[^"]*\b[\w-]*(title|label|eyebrow|kicker)\b')
_GLOSS_TOKEN = re.compile(r"<!--.*?-->|<[^>]+>|[^<]+", re.S)


def glossary_links(text: str, pairs) -> str:
    """Link the first prose use of each (term, anchor) to /glossary#anchor."""
    for term, anchor in pairs:
        start = max(text.find("<main"), 0)
        if f'href="/glossary#{anchor}"' in text[start:]:
            continue
        word = re.compile(
            r"(?<![\w-])" + re.escape(term) + r"s?(?![\w-])", re.I
        )
        depth: dict[str, int] = {}
        skipped: list[tuple[str, int]] = []
        for token in _GLOSS_TOKEN.finditer(text, start):
            raw = token.group(0)
            if raw.startswith("<!--"):
                continue
            if raw.startswith("</"):
                name = raw[2:-1].strip().lower()
                if name == "main":
                    break
                if skipped and skipped[-1] == (name, depth.get(name, 0)):
                    skipped.pop()
                depth[name] = depth.get(name, 0) - 1
                continue
            if raw.startswith("<"):
                tag = re.match(r"<([\w-]+)", raw)
                if not tag:
                    continue
                name = tag.group(1).lower()
                if name in _GLOSS_VOID or raw.endswith("/>"):
                    continue
                depth[name] = depth.get(name, 0) + 1
                if name in _GLOSS_SKIP or _GLOSS_CLASS.search(raw):
                    skipped.append((name, depth[name]))
                continue
            if skipped:
                continue
            hit = word.search(raw)
            if hit:
                a, b = token.start() + hit.start(), token.start() + hit.end()
                text = (
                    f'{text[:a]}<a class="gloss-link" href="/glossary#{anchor}">'
                    f"{text[a:b]}</a>{text[b:]}"
                )
                break
    return text


def replace(text: str, name: str, value: str) -> str:
    start, end = f"<!-- {name}:begin -->", f"<!-- {name}:end -->"
    updated, count = re.subn(
        re.escape(start) + ".*?" + re.escape(end),
        lambda _: f"{start}\n{value}\n{end}",
        text,
        flags=re.S,
    )
    if count != 1:
        raise RuntimeError(f"expected one {name} block, found {count}")
    return updated


def rendered() -> list[tuple[Path, str]]:
    artifacts = [
        (COUNTRIES[topic["country"]]["dir"] / topic["slug"] / "index.html",
         glossary_links(
             page(topic),
             GLOSSARY_LINKS.get((topic["country"], topic["slug"]), ()),
         ))
        for topic in TOPICS
    ]
    # The topic cards and the shared bar on each data hub belong to this
    # generator. economy/build.py owns the readings and the provenance tables
    # on the same two pages and touches neither marker, so the two --check
    # gates never contend for the same region.
    platform = {"uk": uk_platform, "us": us_platform}
    for country, entry in COUNTRIES.items():
        data_hub = entry["data_page"].read_text()
        data_hub = replace(
            data_hub, entry["directory_marker"], directory_block(country)
        )
        data_hub = replace(data_hub, entry["nav_marker"], subnav(country, "data"))
        if country == "uk":
            every = dict.fromkeys(name for topic in topics_for("uk") for name in topic["series"])
            data_hub = replace(data_hub, "economy-stale", STALE.block(tuple(every), PUBLIC_LABELS))
        if country == "us":
            data_hub = replace(data_hub, "us-economy-gaps", us_public_finance_gap())
            data_hub = replace(
                data_hub, "us-economy-forecast-note", us_hub_forecast_note()
            )
        artifacts.append((entry["data_page"], data_hub))

        # The section hub carries the same bar and the platform band.
        # forecasts/score.py and data/build_page.py own other markers on the
        # UK one; none of the three regions overlap.
        section_hub = entry["hub_page"].read_text()
        section_hub = replace(
            section_hub, entry["hub_nav_marker"], subnav(country, None)
        )
        section_hub = replace(
            section_hub,
            entry["platform_marker"],
            glossary_links(
                platform[country](), GLOSSARY_LINKS.get(f"{country}-platform", ())
            ),
        )
        artifacts.append((entry["hub_page"], section_hub))
        if "routes_page" in entry:
            routes_page = entry["routes_page"]
            artifacts.append(
                (
                    routes_page,
                    replace(
                        routes_page.read_text(),
                        entry["routes_marker"],
                        glossary_links(uk_routes(), GLOSSARY_LINKS["uk-routes"]),
                    ),
                )
            )
    artifacts.append(
        (SITEMAP, replace(SITEMAP.read_text(), "economy-topics", sitemap_block()))
    )
    return artifacts


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()

    artifacts = rendered()
    if args.check:
        stale = [
            str(path.relative_to(ROOT))
            for path, content in artifacts
            if not path.exists() or content != path.read_text()
        ]
        if stale:
            print(f"{', '.join(stale)} stale; run python3 economy/topics.py")
            return 1
        print(f"{len(TOPICS)} topic pages ({len(topics_for('uk'))} UK, "
              f"{len(topics_for('us'))} US), both section hubs, both data "
              "hubs and the sitemap match committed data")
        return 0
    for path, content in artifacts:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    print(f"updated {len(TOPICS)} topic pages, both section hubs, both data "
          "hubs and the sitemap")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
