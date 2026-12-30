#!/usr/bin/env python3
"""Regenerate current-outlook SVGs on the OBR and boe-svar model pages."""

from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import chartkit  # noqa: E402  (stdlib-only, repo root)


def points(values, xs, ymap):
    return " ".join(f"{x:.1f},{ymap(v):.1f}" for x, v in zip(xs, values))


def obr_chart() -> str:
    source = ROOT / "papers/obr-macro/figures/current_outlook.csv"
    rows = list(csv.DictReader(source.open()))
    q = [r["quarter"] for r in rows]
    g0, c0 = float(rows[0]["real_gdp_m"]), float(rows[0]["consumption_m"])
    g = [100 * float(r["real_gdp_m"]) / g0 for r in rows]
    c = [100 * float(r["consumption_m"]) / c0 for r in rows]
    x0, x1, top, bot = 62, 738, 42, 278
    xs = [x0 + i * (x1 - x0) / (len(q) - 1) for i in range(len(q))]

    def ymap(v):
        return bot - (v - 99) / 11 * (bot - top)

    top_v = ymap(110)
    out = [
        f'<svg class="vchart" data-chart="obr-current-outlook" viewBox="{x0 - 6} {top_v - 6:.1f} '
        f'{x1 - x0 + 12} {bot - top_v + 12:.1f}" role="img" aria-labelledby="obr-current-t obr-current-d">',
        '<title id="obr-current-t">October 2026 OBR outlook for real GDP and household consumption</title>',
        '<desc id="obr-current-d">Indexed line chart from 2026Q1 to 2031Q1. Real GDP rises from 100 to %.1f and household consumption from 100 to %.1f.</desc>'
        % (g[-1], c[-1]),
    ]
    for tick in (100, 102, 104, 106, 108, 110):
        y = ymap(tick)
        out += [
            f'<line class="vc-grid" x1="{x0}" y1="{y:.1f}" x2="{x1}" y2="{y:.1f}"/>',
            chartkit.ytick(x0, y, str(tick)),
        ]
    # Both series are the OBR's published outlook, nothing here is "ours":
    # GDP in the official ink, drawn solid (no model to contrast it with),
    # consumption as the neutral. A legend, not end labels: the two paths
    # cross and end close together, both rising into the edge.
    out += [
        f'<polyline class="vc-s2 vc-solid" points="{points(g, xs, ymap)}"/>',
        f'<polyline class="vc-s3" points="{points(c, xs, ymap)}"/>',
        f'<circle class="vc-s2-dot" cx="{xs[-1]:.1f}" cy="{ymap(g[-1]):.1f}" r="3.5"/>',
        f'<circle class="vc-s3-dot" cx="{xs[-1]:.1f}" cy="{ymap(c[-1]):.1f}" r="3.5"/>',
    ]
    ticks_at = (0, 4, 8, 12, 16, 20)
    for j, i in enumerate(ticks_at):
        # Narrow: keep 2026Q1, 2028Q1 and the last tick (2030Q1 would touch it).
        out.append(chartkit.xtick(xs[i], bot, q[i], j, len(ticks_at) - 1,
                                  minor=j % 2 == 1 or j == len(ticks_at) - 2))
    out.append("</svg>")
    return "\n".join([
        '<figure class="vfig current-outlook">',
        chartkit.figure("\n".join(out), unit="October 2026 EFO outlook, index, 2026Q1 = 100",
                        legend=[("ln-s2s", "Real GDP"), ("ln-s3", "Household consumption")],
                        source_short='OBR October 2026 EFO, <a href="/papers/obr-macro/figures/current_outlook.csv">'
                                     'current_outlook.csv</a>',
                        source='<a class="mono" href="/papers/obr-macro/figures/current_outlook.csv">'
                               'papers/obr-macro/figures/current_outlook.csv</a>'),
        "</figure>",
    ])


def boe_chart() -> str:
    source = ROOT / "papers/boe-svar/figures/current_forecast.json"
    data = json.loads(source.read_text())
    calibration = json.loads((ROOT / "forecasts" / "band_calibration.json").read_text())
    table = chartkit.widened_forecast(calibration, data["forecast"], data["source_round"], data["data_edge"])
    q = list(table)
    med = [table[x]["gdp"]["median"] for x in q]
    lo68 = [table[x]["gdp"]["lo68"] for x in q]
    hi68 = [table[x]["gdp"]["hi68"] for x in q]
    lo90 = [table[x]["gdp"]["lo90"] for x in q]
    hi90 = [table[x]["gdp"]["hi90"] for x in q]
    x0, x1, top, bot = 62, 738, 42, 278
    xs = [x0 + i * (x1 - x0) / (len(q) - 1) for i in range(len(q))]
    vlo = min(lo90) - 0.25
    vhi = max(hi90) + 0.25

    def ymap(v):
        return bot - (v - vlo) / (vhi - vlo) * (bot - top)

    def band(lo, hi):
        upper = " L".join(f"{x:.1f} {ymap(v):.1f}" for x, v in zip(xs, hi))
        lower = " L".join(
            f"{x:.1f} {ymap(v):.1f}" for x, v in reversed(list(zip(xs, lo)))
        )
        return f"M{upper} L{lower} Z"

    ticks = range(int(vlo), int(vhi) + 1)
    out = [
        f'<svg class="vchart" data-chart="boe-current-outlook" viewBox="{x0 - 6} {top - 6} '
        f'{x1 - x0 + 12} {bot - top + 12}" role="img" aria-labelledby="boe-current-t boe-current-d">',
        '<title id="boe-current-t">Current BoE SVAR UK real GDP growth forecast</title>',
        f'<desc id="boe-current-d">Fan chart from the latest complete quarterly data edge, {data["data_edge"]}, forecasting {q[0]} to {q[-1]}. Median with 68 and 90 percent bands, re-calibrated for measured coverage.</desc>',
    ]
    for tick in ticks:
        y = ymap(tick)
        cls = "vc-zero" if tick == 0 else "vc-grid"
        label = f"{tick:+d}%".replace("-", "\u2212") if tick else "0%"
        out += [
            f'<line class="{cls}" x1="{x0}" y1="{y:.1f}" x2="{x1}" y2="{y:.1f}"/>',
            chartkit.ytick(x0, y, label),
        ]
    out += [
        f'<path class="vc-band90" d="{band(lo90, hi90)}"/>',
        f'<path class="vc-band68" d="{band(lo68, hi68)}"/>',
        f'<polyline class="vc-s1" points="{points(med, xs, ymap)}"/>',
        f'<circle class="vc-s1-dot" cx="{xs[-1]:.1f}" cy="{ymap(med[-1]):.1f}" r="3.5"/>',
    ]
    ticks_at = (0, 4, 8, 12)
    for j, i in enumerate(ticks_at):
        out.append(chartkit.xtick(xs[i], bot, q[i], j, len(ticks_at) - 1))
    out.append("</svg>")
    return "\n".join([
        '<figure class="vfig current-outlook">',
        chartkit.add_source(chartkit.figure("\n".join(out), legend=[
            ("ln-s1", "median"), ("sw-band68", "68% band (re-calibrated)"), ("sw-band90", "90% band (re-calibrated)"),
        ], unit="UK real GDP, % change on a year earlier",
            notes=[f"Forecast made {chartkit.short_date(data['generated'])} from data through {data['data_edge']}."]),
            chartkit.file_source((f"forecasts/rounds/{data['source_round']}/boe-svar.json", "forecasts/band_calibration.json"))),
        f"<figcaption>Bands are re-calibrated: the model&rsquo;s own are widened or narrowed for how often past ones held. The 90% band <a href='/svar/validation#rolling'>may still be a little narrow</a>. The CPI fan is on the <a href='/forecasts#open'>forecast record</a>."
        f"<details class=\"expander\"><summary>Run details</summary><p>Live-facing forecast, distinct from the frozen 2024Q2 validation experiment. Data through {data['data_edge']}; forecast begins {data['forecast_start']}. Estimated on {data['estimation_sample'].replace('-', '&ndash;')}; a separate forecast run, {data['accepted']} of {data['draws']:,} posterior draws accepted, not the production estimation run behind the <a href='/svar/methodology'>methodology</a> and validation figures. {_shock_run_note(data)} Source: the archived round <a href='/forecasts/rounds/{data['source_round']}/boe-svar.json'><code>forecasts/rounds/{data['source_round']}/boe-svar.json</code></a>, shown through <code>papers/boe-svar/figures/current_forecast.json</code>.</p></details></figcaption>",
        "</figure>",
    ])



def _shock_run_note(data: dict) -> str:
    """Say how the forecast run relates to the shock-probability run, from the two files."""
    try:
        shocks = json.loads((ROOT / "papers" / "boe-svar" / "figures" / "latest_shocks.json").read_text())
    except (OSError, ValueError):
        return ""
    if shocks.get("draws") == data.get("draws") and shocks.get("accepted_draws") == data.get("accepted"):
        return ("A separate run from the shock probabilities with the same draw settings, "
                f"so both show {data['draws']:,} draws and {data['accepted']} accepted.")
    # The shock file can be newer than the archived round (it was after the
    # 17f5d82 re-pin, which seasonally adjusted world CPI): say which run is
    # which from the two files' own provenance rather than implying one model.
    prov = shocks.get("provenance", {})
    run_date, rev = str(prov.get("run_at", ""))[:10], str(prov.get("source_revision", ""))[:7]
    if run_date and rev and run_date > str(data.get("generated", "")):
        return (f"The shock probabilities are a later run ({run_date}, boe-var-model {rev}, "
                f"{shocks.get('accepted_draws')} of {shocks.get('draws'):,} accepted), "
                "so the draw counts differ and this forecast predates that model version.")
    return "A separate run from the shock probabilities, so the draw counts differ."

def render(page: Path, name: str, content: str) -> str:
    start, end = f"<!-- {name}:begin -->", f"<!-- {name}:end -->"
    html = page.read_text()
    replacement = f"{start}\n{content}\n{end}"
    updated, count = re.subn(
        re.escape(start) + ".*?" + re.escape(end),
        lambda _: replacement,
        html,
        flags=re.S,
    )
    if count != 1:
        raise RuntimeError(f"expected one {name} block in {page}, found {count}")
    return updated


if __name__ == "__main__":
    import sys

    targets = (
        (ROOT / "obr/methodology/index.html", "obr-current-outlook", obr_chart()),
        (ROOT / "svar/index.html", "boe-current-outlook", boe_chart()),
    )
    if "--check" in sys.argv[1:]:
        stale = [
            str(page.relative_to(ROOT))
            for page, name, content in targets
            if render(page, name, content) != page.read_text()
        ]
        if stale:
            print(
                f"{', '.join(stale)} stale; run python3 assets/make_current_outlooks.py",
                file=sys.stderr,
            )
            raise SystemExit(1)
        print("current-outlook charts match committed data")
    else:
        for page, name, content in targets:
            page.write_text(render(page, name, content))
        print("updated current-outlook charts")
