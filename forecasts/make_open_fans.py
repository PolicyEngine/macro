#!/usr/bin/env python3
"""Render the open-round unemployment fan on the forecasts page.

Run:  python3 forecasts/make_open_fans.py          # rewrite forecasts/index.html
      python3 forecasts/make_open_fans.py --check  # exit 1 if the page is stale

Same contract as forecasts/score.py and validation/figures/make_charts.py: the
page is committed, the figure between the ``open-fan-unemployment`` markers is
generated from the committed round artifact, and --check fails if they drift
apart. GDP and CPI fans for the open boe-svar round are rendered by
forecasts/score.py (the model-vs-official block); this script covers the
svar-unemployment satellite's round, which has no official path to overlay.
The archived round artifact keeps its original filename.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import chartkit  # noqa: E402  (stdlib-only, repo root)
ROUNDS = HERE / "rounds"
PAGE = HERE / "index.html"

MARKER = "open-fan-unemployment"
CHART_ID = "open-unemployment-fan"


def _latest_round() -> Path:
    candidates = sorted(
        p
        for p in ROUNDS.glob("*/okun-unemployment.json")
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.parent.name)
    )
    if not candidates:
        raise SystemExit("no rounds/<date>/okun-unemployment.json artifact found")
    return candidates[-1]


def held(level: int, kind: str) -> str:
    """Share of outturns inside bands of this kind, 1 to 4 quarters ahead, from
    the pinned model's backtest (the figures /svar/validation uses)."""
    block = json.loads((ROOT / "evaluation/sources/boe-svar/unemployment_satellite_validation.json").read_text())
    cells = block["band_coverage"]["ex_covid_targets"][kind][str(level)]
    values = [100 * cells[f"h{h}"]["coverage"] for h in range(1, 5)]
    return f"{min(values):.0f}–{max(values):.0f}%"


def render() -> str:
    """Fan chart of the archived unemployment medians with 68/90% bands."""
    src = _latest_round()
    rnd = json.loads(src.read_text())
    # Rounds before 29 December 2026 left out the equation's own uncertainty.
    joint = rnd.get("bands") == "joint"
    kind = "joint" if joint else "gdp_only"
    carries = "GDP and equation uncertainty" if joint else "GDP uncertainty only"
    rows = [
        {"period": period, **block["unemployment"]}
        for period, block in sorted(rnd["forecast"].items())
        if "unemployment" in block
    ]
    if len(rows) < 2:
        return "      <!-- fewer than two forecast periods -->"

    # SVG geometry mirrors the validation-page vchart conventions.
    width, height = 760, 300
    left, right, top, bottom = 56, 16, 34, 40
    plot_w, plot_h = width - left - right, height - top - bottom
    # Realised data as dots (DESIGN.md §6.1), newest stored vintage per period.
    seen: dict[str, tuple[str, float]] = {}
    for obs in json.loads((HERE / "outturns.json").read_text())["observations"]:
        if obs["variable"] == "unemployment":
            prior = seen.get(obs["period"])
            if prior is None or obs["vintage"] >= prior[0]:
                seen[obs["period"]] = (obs["vintage"], obs["value"])
    dots = [(i, seen[r["period"]][1]) for i, r in enumerate(rows) if r["period"] in seen]
    values = [v for r in rows for v in (r["lo90"], r["hi90"])] + [v for _, v in dots]
    lo, hi = min(values), max(values)
    span = (hi - lo) or 1.0
    lo -= span * 0.15
    hi += span * 0.15
    span = hi - lo

    def x(i: int) -> float:
        return left + plot_w * i / (len(rows) - 1)

    def y(v: float) -> float:
        return top + plot_h * (1 - (v - lo) / span)

    def band(lo_key: str, hi_key: str) -> str:
        pts = " ".join(f"{x(i):.1f},{y(r[hi_key]):.1f}" for i, r in enumerate(rows))
        return pts + " " + " ".join(
            f"{x(i):.1f},{y(r[lo_key]):.1f}"
            for i, r in reversed(list(enumerate(rows)))
        )

    median = " ".join(f"{x(i):.1f},{y(r['median']):.1f}" for i, r in enumerate(rows))

    gridlines = []
    step = 0.1 if span > 0.45 else 0.05
    v = round(lo / step) * step
    while v <= hi:
        if v >= lo:
            gridlines.append(
                f'<line class="vc-grid" x1="{left}" y1="{y(v):.1f}" '
                f'x2="{width - right}" y2="{y(v):.1f}"/>'
            )
            gridlines.append(chartkit.ytick(left, y(v), f"{v:.2f}"))
        v += step
    last = len(rows) - 1
    # About seven quarter labels when wide, three when the chart is narrower
    # than 520 px (chartkit.tick_plan).
    xticks = [chartkit.xtick(x(i), top + plot_h, rows[i]["period"], i, last, minor=minor)
              for i, minor in chartkit.tick_plan(len(rows))]

    desc = (
        f"Fan chart of the UK unemployment rate, percent, from the "
        f"BoE SVAR unemployment satellite round of {src.parent.name}: the archived median "
        f"with its 68 and 90 percent bands, {rows[0]['period']} to "
        f"{rows[-1]['period']}. The median runs from {rows[0]['median']:.2f}% "
        f"to {rows[-1]['median']:.2f}%."
        + "".join(f" ONS outturn for {rows[i]['period']}: {v:.2f}%." for i, v in dots)
    )

    return "\n".join(
        [
            # The home of the measured coverage figures on this page: the
            # limits list links here instead of restating them.
            '      <p class="chart-intro" id="unemployment-bands">Unemployment, satellite round '
            f"{src.parent.name}; no official path to overlay. Bands carry "
            f"{carries} and {'still ' if joint else ''}run narrow: in a "
            '<a href="/svar/validation#rolling">backtest</a> excluding Covid quarters, '
            f"68% bands built this way held {held(68, kind)} of outturns and 90% bands {held(90, kind)} "
            '(<a href="/glossary#coverage">coverage</a>: the share inside a band).'
            + (f" Bands like July's, with GDP uncertainty only, held {held(68, 'gdp_only')} "
               f"and {held(90, 'gdp_only')}." if joint else "") + "</p>",
            '      <figure class="vchart-figure">',
            # Same footer as the GDP and CPI fans: one "Details" disclosure
            # holding the archived numbers and the full source line.
            chartkit.attach_table(chartkit.attach_plot(
            chartkit.figure("\n".join([
                f'<svg class="vchart" data-chart="{CHART_ID}" '
                f'viewBox="{left - 4} {top - 4} {plot_w + 8} {plot_h + 8}" role="img" '
                f'aria-labelledby="{CHART_ID}-t {CHART_ID}-d">',
                f'<title id="{CHART_ID}-t">BoE SVAR unemployment satellite: UK '
                "unemployment rate forecast, median with 68% and 90% bands</title>",
                f'<desc id="{CHART_ID}-d">{desc}</desc>',
                *gridlines,
                f'<polygon class="vc-band90" points="{band("lo90", "hi90")}"/>',
                f'<polygon class="vc-band68" points="{band("lo68", "hi68")}"/>',
                f'<polyline class="vc-s1" points="{median}"/>',
                *(f'<circle class="vc-out-dot" cx="{x(i):.1f}" cy="{y(v):.1f}" r="4"/>'
                  for i, v in dots),
                *xticks,
                "</svg>",
            ]), legend=[
                ("ln-s1", "BoE SVAR unemployment satellite median"),
                ("sw-band68", f"68% band ({carries})"),
                ("sw-band90", f"90% band ({carries})"),
                *([("sw-dot-out", "ONS outturn")] if dots else []),
            ], unit="UK unemployment rate, %", y_gutter=True,
               source_short=f"BoE SVAR unemployment satellite, {chartkit.short_date(src.parent.name)} · ONS",
               source=(f'archived round <a class="mono" href="/forecasts/rounds/'
                       f'{src.parent.name}/{src.name}">{src.parent.name}/{src.name}</a>'
                       + ('; outturn, ONS series MGSX from the <a href="/economy#data">data store</a>'
                          if dots else ""))),
                chartkit.fan_plot(rows, median_name="BoE SVAR unemployment satellite median", band_note=f"({carries})",
                                  dots=[(rows[i]["period"], v) for i, v in dots], y_range=(lo, hi),
                                  dots_name=("ONS outturn (published after the round)"
                                             if all(seen[rows[i]["period"]][0] > src.parent.name for i, _ in dots)
                                             else "ONS outturn"))),
                _table(src, rows, carries)),
            "      </figure>",
        ]
    )


def _table(src: Path, rows: list[dict], carries: str) -> str:
    """The fan's own numbers, quarter by quarter, exactly as archived."""

    def pc(v: float) -> str:
        return f"{v:.2f}%"

    body = "\n".join(
        "          <tr>"
        f'<th scope="row">{r["period"]}</th>'
        f'<td class="num">{pc(r["median"])}</td>'
        f'<td class="num">{pc(r["lo68"])}–{pc(r["hi68"])}</td>'
        f'<td class="num">{pc(r["lo90"])}–{pc(r["hi90"])}</td>'
        "</tr>"
        for r in rows
    )
    return f"""      <div class="table-scroll">
        <table>
          <caption>BoE SVAR unemployment satellite, round {src.parent.name}: UK unemployment rate, %. Bands as archived ({carries}).</caption>
          <thead><tr><th scope="col">Quarter</th><th scope="col">Median</th><th scope="col">68% band</th><th scope="col">90% band</th></tr></thead>
          <tbody>
{body}
          </tbody>
        </table>
      </div>"""


def render_page(html: str) -> str:
    pattern = re.compile(
        rf"(<!-- {MARKER}:begin -->\n).*?(<!-- {MARKER}:end -->)", re.DOTALL
    )
    if not pattern.search(html):
        raise SystemExit(f"{PAGE}: marker {MARKER} not found")
    body = render()
    return pattern.sub(lambda m: m.group(1) + body + "\n" + m.group(2), html, count=1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument(
        "--check", action="store_true", help="exit 1 if the page is stale"
    )
    args = ap.parse_args()

    page_now = PAGE.read_text()
    page_fresh = render_page(page_now)

    if args.check:
        if page_now != page_fresh:
            print(
                "FAIL forecasts/index.html open-fan-unemployment block is stale "
                "— run forecasts/make_open_fans.py",
                file=sys.stderr,
            )
            return 1
        print("OK — open-round unemployment fan current")
        return 0

    if page_now != page_fresh:
        PAGE.write_text(page_fresh)
        print(f"updated {PAGE.relative_to(ROOT)}")
    else:
        print("no change")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
